"""Makes a still picture with FLUX.2 klein 4B on the local graphics card.

Usage:  image-flux\\Scripts\\python.exe image.py "a quiet harbour at sunrise, flat illustration" harbour.png
        options: --size 1088x1920   --seed 1
        image-flux\\Scripts\\python.exe image.py --batch jobs.json        (used by run.py)
Both large parts are loaded with 4-bit weights, so they fit on a card with 8 GB.
"""
import argparse, json, os, time
os.environ["USE_HUB_KERNELS"] = "NO"                                      # optional add-ons that need triton; must be set before the imports
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
import torch
from diffusers import Flux2KleinPipeline
from diffusers.quantizers import PipelineQuantizationConfig

a = argparse.ArgumentParser()
a.add_argument("prompt", nargs="?"); a.add_argument("file", nargs="?"); a.add_argument("--batch")
a.add_argument("--size", default="1088x1920"); a.add_argument("--seed", type=int, default=1)
a = a.parse_args()
if a.batch: jobs = json.load(open(a.batch, encoding="utf-8"))
elif a.prompt and a.file:
    width, height = map(int, a.size.lower().split("x")); jobs = [dict(prompt=a.prompt, file=a.file, width=width, height=height, seed=a.seed)]
else: raise SystemExit("Give a prompt and a file name, or --batch jobs.json")

four_bit = PipelineQuantizationConfig(
    quant_backend="bitsandbytes_4bit",
    quant_kwargs={"load_in_4bit": True, "bnb_4bit_quant_type": "nf4", "bnb_4bit_compute_dtype": torch.bfloat16},
    components_to_quantize=["transformer", "text_encoder"])
pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", quantization_config=four_bit, dtype=torch.bfloat16)
pipe.enable_model_cpu_offload()                                           # only the part in use is on the card
pipe.vae.enable_tiling()

for n, job in enumerate(jobs, 1):
    t = time.time(); width, height = job["width"] // 16 * 16, job["height"] // 16 * 16       # the model needs multiples of 16
    image = pipe(prompt=job["prompt"], width=width, height=height, num_inference_steps=4, guidance_scale=1.0,
                 generator=torch.Generator("cpu").manual_seed(job["seed"])).images[0]
    os.makedirs(os.path.dirname(os.path.abspath(job["file"])), exist_ok=True); image.save(job["file"] + ".part", format="PNG")
    os.replace(job["file"] + ".part", job["file"])                        # others never see a half-written picture
    print(f"DONE {n}/{len(jobs)}: {job['file']}, {width}x{height}, {time.time() - t:.0f} s, peak {torch.cuda.max_memory_allocated() / 2**30:.1f} GiB", flush=True)
