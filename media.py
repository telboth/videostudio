"""Finds ffmpeg and reads the length of video files. Shared by the other programs."""
import glob, os, shutil, subprocess

VIDEO = (".mp4", ".mov", ".webm")

def find_ffmpeg():
    """True when ffmpeg can be used. winget does not always make it visible to programs that were already open."""
    if not shutil.which("ffmpeg"):
        found = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\**\ffmpeg.exe"), recursive=True)
        if found: os.environ["PATH"] = os.path.dirname(found[0]) + os.pathsep + os.environ["PATH"]
    return bool(shutil.which("ffmpeg"))

def is_video(name): return str(name).lower().endswith(VIDEO)

def probe(path):
    """(width, height, seconds) as shown on screen, or None when the file is not a video that can be read."""
    if not find_ffmpeg(): return None
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    # Reads it the same way as the video is made, so turned phone films come out right
    head = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-c:v", "ppm", "-"], capture_output=True, stdin=subprocess.DEVNULL, **extra).stdout[:40].split()
    length = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True, stdin=subprocess.DEVNULL, **extra).stdout.strip()
    try: return int(head[1]), int(head[2]), float(length)
    except (IndexError, ValueError): return None
