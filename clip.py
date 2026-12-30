"""Makes a still picture move, with Wan 2.2 5B on the local graphics card.

Usage:  image-flux\\Scripts\\python.exe clip.py picture.png "what should move, in English" clip.mp4
        options: --size 1280x704   --seconds 5   --seed 1   --model fast|full   --start 0.95,0.88,0.80
'--start' (fast only) is how freely the model may leave the picture: 1 = freely, 0.80 = stays close, with less movement. Several values give one clip each.
        image-flux\\Scripts\\python.exe clip.py --batch clips.json        (used by run.py)
'fast' is FastWan, 3 steps. 'full' is the original model, 30 steps, much slower and an extra 10 GB download.
Both are Apache 2.0. The first run downloads about 24 GB.
The three large parts are on the card one at a time, and the main one has 4-bit weights, to fit in 8 GB.
"""
import argparse, gc, json, os, subprocess, sys, time
os.environ["USE_HUB_KERNELS"] = "NO"; os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
import numpy as np, torch
from PIL import Image, ImageOps
from diffusers import AutoencoderKLWan, BitsAndBytesConfig, UniPCMultistepScheduler, WanTransformer3DModel
from media import find_ffmpeg

BASE = os.environ.get("WAN_BASE", "Wan-AI/Wan2.2-TI2V-5B-Diffusers"); FAST = os.environ.get("WAN_FAST", "FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers")
GPU = "cuda" if torch.cuda.is_available() else "cpu"; FPS = 24
SKIP = 12              # the model repaints the picture during the first 10 frames, so they are cut away in a batch
MOTION, DECODE = 142, 282        # seconds on an RTX PRO 2000 laptop card, only used to show progress
AVOID = "text, letters, subtitles, distorted, deformed, blurry, low quality, flickering, jump cut"

# ---------- the main model, with less memory ----------
@torch.no_grad()
def predict(model, x, t, text):
    """Same result as model.forward for picture-to-video. There every one of 27 000 image pieces carries its own copy of the time signal,
    although only two values exist: 0 for the given first frame and t for the rest. Two copies save several GB."""
    _, _, frames, h, w = x.shape; ph, pw = h // 2, w // 2; first = ph * pw; parts = ((slice(0, first), 0), (slice(first, None), 1))
    rope = model.rope(x); y = model.patch_embedding(x).flatten(2).transpose(1, 2).contiguous()
    temb, proj, text, _ = model.condition_embedder(torch.tensor([0.0, float(t)], device=x.device), text); proj = proj.unflatten(1, (6, -1)).float()
    def scaled(norm, table, i):
        out = torch.empty_like(y)
        for s, k in parts: out[:, s] = (norm(y[:, s].float()) * (1 + table[k, i + 1]) + table[k, i]).to(y.dtype)
        return out
    def add(value, table, i):
        for s, k in parts: y[:, s] = (y[:, s].float() + value[:, s].float() * table[k, i]).to(y.dtype)
    for b in model.blocks:
        table = b.scale_shift_table.float() + proj
        add(b.attn1(scaled(b.norm1, table, 0), None, None, rope), table, 2)
        y += b.attn2(b.norm2(y.float()).to(y.dtype), text, None, None)
        z = scaled(b.norm3, table, 3)
        for s in range(0, z.shape[1], 4096): z[:, s:s + 4096] = b.ffn(z[:, s:s + 4096])
        add(z, table, 5); del z
    table = model.scale_shift_table.float() + temb.float().unsqueeze(1)
    y = model.proj_out(scaled(model.norm_out, table, 0))
    return y.reshape(1, frames, ph, pw, 1, 2, 2, -1).permute(0, 7, 1, 4, 2, 5, 3, 6).flatten(6, 7).flatten(4, 5).flatten(2, 3).float()

# ---------- the steps ----------
def free():
    gc.collect()
    if GPU == "cuda": torch.cuda.empty_cache()

def encode_text(prompts):
    from transformers import AutoTokenizer, BitsAndBytesConfig as TextConfig, UMT5EncoderModel
    tok = AutoTokenizer.from_pretrained(BASE, subfolder="tokenizer")
    enc = UMT5EncoderModel.from_pretrained(BASE, subfolder="text_encoder", dtype=torch.bfloat16,
        quantization_config=TextConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)).eval()
    if not torch.equal(enc.encoder.embed_tokens.weight, enc.shared.weight): sys.exit("STOPPED: the text model was not loaded correctly.")
    out = []
    for p in prompts:
        ids = tok(p, padding="max_length", max_length=512, truncation=True, return_tensors="pt")
        with torch.no_grad(): e = enc(ids.input_ids.to(enc.device), ids.attention_mask.to(enc.device)).last_hidden_state
        n = int(ids.attention_mask.sum()); e[:, n:] = 0; out.append(e.to(GPU, torch.bfloat16))
    return out

def load_vae():
    vae = AutoencoderKLWan.from_pretrained(BASE, subfolder="vae", torch_dtype=torch.bfloat16).to(GPU).eval(); vae.enable_tiling(512, 512, 384, 384)
    shape = (1, vae.config.z_dim, 1, 1, 1); mean, std = (torch.tensor(x, device=GPU).view(shape) for x in (vae.config.latents_mean, vae.config.latents_std))
    return vae, mean, std

def load_model(which):
    small = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, llm_int8_skip_modules=["condition_embedder", "patch_embedding", "proj_out"])
    return WanTransformer3DModel.from_pretrained(FAST if which == "fast" else BASE, subfolder="transformer", torch_dtype=torch.bfloat16, quantization_config=small if GPU == "cuda" else None).eval()

def make(model, which, text, first, shape, seed, tick, start=1.0):
    """Noise becomes video. The first frame is always the given picture."""
    rng = torch.Generator("cpu").manual_seed(seed); noise = lambda: torch.randn(shape, generator=rng).to(GPU)
    x = noise()
    def keep(x): x = x.clone(); x[:, :, :1] = first; return x
    if which == "fast":
        times = [t for t in (1000, 757, 522) if t < start * 1000 - 20]; times = [start * 1000] + times
        x = (1 - start) * first + start * x                          # below 1 the still picture shines through the noise in every frame
        for n, t in enumerate(times):
            x = keep(x); clean = x - t / 1000 * predict(model, x.to(torch.bfloat16), t, text[0])
            s = times[n + 1] / 1000 if n + 1 < len(times) else 0; x = (1 - s) * clean + s * noise() if s else clean
            tick(n + 1, len(times))
    else:
        sched = UniPCMultistepScheduler.from_pretrained(BASE, subfolder="scheduler"); sched.set_timesteps(30, device=GPU)
        for n, t in enumerate(sched.timesteps):
            z = keep(x).to(torch.bfloat16); yes, no = (predict(model, z, t, e) for e in text)
            x = sched.step(no + 5.0 * (yes - no), t, x, return_dict=False)[0]; tick(n + 1, len(sched.timesteps))
    return keep(x)

def write(video, path, skip=0):
    """Frames to an MP4 file. It gets its real name when it is complete."""
    _, _, n, h, w = video.shape; part = path + ".part"
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", part], stdin=subprocess.PIPE)
    for i in range(skip, n): ff.stdin.write(((video[0, :, i].float().clamp(-1, 1) + 1) * 127.5).round().byte().permute(1, 2, 0).cpu().numpy().tobytes())
    ff.stdin.close()
    if ff.wait(): sys.exit("STOPPED: ffmpeg failed, see the message above.")
    os.replace(part, path)

def latent(vae, mean, std, picture, w, h):
    fitted = np.asarray(ImageOps.fit(Image.open(picture).convert("RGB"), (w, h), Image.LANCZOS)).copy()
    pixels = (torch.from_numpy(fitted).permute(2, 0, 1)[None, :, None].to(GPU).float() / 127.5 - 1).to(torch.bfloat16)
    with torch.no_grad(): return (vae.encode(pixels).latent_dist.mode().float() - mean) / std

def main():
    a = argparse.ArgumentParser(); a.add_argument("picture", nargs="?"); a.add_argument("motion", nargs="?"); a.add_argument("file", nargs="?"); a.add_argument("--batch")
    a.add_argument("--size"); a.add_argument("--start", default="0.95"); a.add_argument("--seconds", type=float, default=5); a.add_argument("--seed", type=int, default=1); a.add_argument("--model", choices=["fast", "full"], default="fast")
    a = a.parse_args()
    if not find_ffmpeg(): sys.exit("STOPPED: ffmpeg not found.")
    starts = [float(x) for x in a.start.split(",")] if a.model == "fast" else [1.0]
    if not all(0.55 <= x <= 1 for x in starts): sys.exit("STOPPED: --start must be between 0.55 and 1.")
    if a.batch: jobs = [{**j, "start": starts[0]} for j in json.load(open(a.batch, encoding="utf-8"))]
    elif a.picture and a.motion and a.file:
        jobs = [{"picture": a.picture, "prompt": a.motion, "seed": a.seed, "start": x, "file": a.file if len(starts) == 1 else f"{os.path.splitext(a.file)[0]}-{round(x * 100)}.mp4"} for x in starts]
    else: sys.exit("Give a picture, what should move and a file name, or --batch clips.json")
    with Image.open(jobs[0]["picture"]) as im: wide = im.width > im.height                 # all pictures of one video have the same shape
    w, h = map(int, a.size.lower().split("x")) if a.size else (1280, 704) if wide else (704, 1280)
    w, h = w // 32 * 32, h // 32 * 32; frames = int(a.seconds * FPS) // 4 * 4 + 1
    print(f"{len(jobs)} x {frames} frames, {w}x{h}, model '{a.model}', {torch.cuda.get_device_name() if GPU == 'cuda' else 'NO GRAPHICS CARD'}", flush=True)
    begin = last = time.time(); top = 0; total = len(jobs) * (MOTION + DECODE)
    if GPU == "cuda": torch.cuda.set_per_process_memory_fraction(0.97)      # better to stop than to spill into normal memory, which is extremely slow
    def done(name):
        nonlocal last, top
        peak = torch.cuda.max_memory_reserved() / 2 ** 30 if GPU == "cuda" else 0; top = max(top, peak)
        print(f"--- {name}: {time.time() - last:.0f} s, {peak:.1f} GiB", flush=True)
        if GPU == "cuda": torch.cuda.reset_peak_memory_stats()
        last = time.time()
    try:
        prompts = list(dict.fromkeys(j["prompt"] for j in jobs)); texts = encode_text(prompts + ([AVOID] if a.model == "full" else [])); free(); done("Text")
        vae, mean, std = load_vae(); firsts = [latent(vae, mean, std, j["picture"], w, h) for j in jobs]; vae.to("cpu"); free(); done("Pictures in")
        model = load_model(a.model); done("Loading the model"); ready = []
        for n, (j, first) in enumerate(zip(jobs, firsts)):
            tick = lambda k, of: print(f"PROGRESS {100 * MOTION * (n + k / of) / total:.0f} %", flush=True)
            ready.append(make(model, a.model, [texts[prompts.index(j["prompt"])], texts[-1]], first, (1, first.shape[1], (frames - 1) // 4 + 1, h // 16, w // 16), j["seed"], tick, j["start"]).cpu())
        del model; free(); done("Motion"); vae.to(GPU)
        for n, (j, x) in enumerate(zip(jobs, ready), 1):
            with torch.no_grad(): video = vae.decode((x.to(GPU) * std + mean).to(torch.bfloat16), return_dict=False)[0].cpu()
            os.makedirs(os.path.dirname(os.path.abspath(j["file"])), exist_ok=True); write(video, j["file"], SKIP if a.batch else 0); del video; free()
            print(f"PROGRESS {100 * (len(jobs) * MOTION + n * DECODE) / total:.0f} %\nfinished {n}/{len(jobs)}: {os.path.abspath(j['file'])}", flush=True)
        done("Pictures out")
    except torch.cuda.OutOfMemoryError:
        sys.exit(f"STOPPED: not enough memory on the graphics card for {w}x{h}. Close other programs that use it" + ("." if a.batch else f", or try --size {'960x544' if w > h else '544x960'}"))
    print(f"RESULT: {len(jobs)} video file(s), {(time.time() - begin) / 60:.1f} minutes, highest memory {top:.1f} GiB")

if __name__ == "__main__": main()
