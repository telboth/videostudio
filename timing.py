"""Finds when every word is said in a recording, by comparing it with another reading of the same text where the times are known."""
import numpy as np, torch

HOP = 0.01      # seconds per step

def sound(a, sr):
    """What the recording sounds like in every step, evened out so that two different voices can be compared: the shape of the sound, how it changes, and loudness."""
    n, hop = int(sr * 0.032), int(round(sr * HOP)); size = 2 ** int(np.ceil(np.log2(n)))
    power = torch.stft(torch.as_tensor(np.asarray(a, np.float32)), size, hop, n, torch.hann_window(n), center=True, return_complex=True).abs().numpy() ** 2
    mel = lambda f: 2595 * np.log10(1 + f / 700); edges = 700 * (10 ** (np.linspace(mel(80), mel(7600), 42) / 2595) - 1); f = np.arange(size // 2 + 1) * sr / size
    bank = np.stack([np.clip(np.minimum((f - l) / (c - l), (r - f) / (r - c)), 0, None) for l, c, r in zip(edges, edges[1:], edges[2:])])
    x = (bank @ power).T; total = 10 * np.log10(x.sum(1) + 1e-12); loud = np.clip((total - np.percentile(total, 95) + 45) / 45, 0, 1.1)[:, None]; talk = loud[:, 0] > 0.25
    x = np.log(x + x.max() * 1e-5 + 1e-12); x = (x - x[talk].mean(0)) / (x[talk].std(0) + 1e-6); k = np.arange(1, 13)[:, None]; m = x.shape[1]      # only speech decides what is normal
    c = x @ np.cos(np.pi * k * (np.arange(m) + .5) / m).T * np.sqrt(2 / m) * np.clip(loud * 2 - 0.3, 0, 1)       # silence is the same whatever hiss there is
    return np.concatenate([c, 1.5 * np.gradient(c, axis=0), 5.0 * loud], 1).astype(np.float32)

def match(a, b):
    """Dynamic time warping. For every step in a: the step in b where the same is said."""
    n, m = len(a), len(b); cost = np.sqrt(np.maximum((a ** 2).sum(1)[:, None] + (b ** 2).sum(1)[None] - 2 * a @ b.T, 0))
    total = np.full((n + 1, m + 1), np.inf, np.float32); total[0, 0] = 0; way = np.zeros((n + 1, m + 1), np.uint8)
    for s in range(2, n + m + 1):                                    # one diagonal at a time, so numpy can do a whole one at once
        i = np.arange(max(1, s - m), min(n, s - 1) + 1); j = s - i; c = cost[i - 1, j - 1]
        three = np.stack([total[i - 1, j - 1] + 2 * c, total[i - 1, j] + c + 0.1, total[i, j - 1] + c + 0.1]); w = three.argmin(0)
        total[i, j] = three[w, np.arange(len(i))]; way[i, j] = w
    i, j, first, last = n, m, np.full(n, m), np.zeros(n, int)
    while i and j:
        first[i - 1] = min(first[i - 1], j - 1); last[i - 1] = max(last[i - 1], j - 1); w = way[i, j]; i, j = i - (w != 2), j - (w != 1)
    return np.maximum.accumulate((first + last) / 2)

def carry(words, guide, guide_sr, audio, sr):
    """The words with their times moved from the guide to the recording."""
    where = match(sound(guide, guide_sr), sound(audio, sr)); at = lambda t: float(np.interp(t / HOP, np.arange(len(where)), where) * HOP); end = len(audio) / sr
    out, last = [], 0.0
    for w in words:
        start = min(max(at(w["start"]), last), end); stop = min(max(at(w["end"]), start + 0.05), end); last = start; out.append({"word": w["word"], "start": start, "end": stop})
    return out

def spread(text, seconds):
    """Rough times from the length of the words, for when there is no guide."""
    words = text.split(); size = np.array([len(w) + 2 + 6 * w.endswith((".", "!", "?", ":", ",")) for w in words], float); at = np.concatenate([[0], np.cumsum(size)]) / size.sum() * seconds
    return [{"word": w, "start": float(a), "end": float(b)} for w, a, b in zip(words, at, at[1:])]
