"""Lets Claude write the script and draw the figures, by running Claude Code in the background with the user's own login.

Every order gets its own folder: <video>/claude/<time>/, with the documents in 'kilde'. Claude works there. A finished script is checked
and then moved into the video. <video>/claude/last.json remembers the latest order, so changes can be asked for later.
"""
import json, os, pathlib, re, shutil, subprocess, sys, threading, time, urllib.parse
import yaml
from PIL import Image
import stiler
from media import is_video, probe

ROOT = pathlib.Path(__file__).resolve().parent
MAX_MINUTES = 120        # a film of ten minutes has many figures
NOWINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}

def program():
    home = pathlib.Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    return shutil.which("claude") or (str(home) if home.is_file() else None)

def environment():
    """The login is the user's subscription, so a key meant for other programs is not used by accident. 'python' is the one in 'studio'."""
    env = {k: x for k, x in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    return {**env, "PATH": str(pathlib.Path(sys.executable).parent) + os.pathsep + env.get("PATH", ""), "PYTHONUTF8": "1", "MPLBACKEND": "Agg", "PYTHONDONTWRITEBYTECODE": "1"}

def ready():
    """'ok', 'missing' (not installed) or 'login'."""
    exe = program()
    if not exe: return "missing"
    try: return "ok" if subprocess.run([exe, "auth", "status"], capture_output=True, stdin=subprocess.DEVNULL, env=environment(), timeout=40, **NOWINDOW).returncode == 0 else "login"
    except (OSError, subprocess.TimeoutExpired): return "login"

def hosts(sites):
    """The addresses as permission rules, with and without www."""
    names = {(urllib.parse.urlsplit(x).hostname or "").removeprefix("www.") for x in sites} - {""}
    return [f"WebFetch(domain:{p}{n})" for n in sorted(names) for p in ("", "www.")]

def command(session=None, sites=None):
    # sites is None: the whole web is open. A list: no searching, and only those web sites can be opened.
    # Files can be written only in the order's own folder, and python is the only program that may be started.
    # python itself is not fenced in. safe-mode leaves out the user's own hooks, plugins and CLAUDE.md.
    return [program(), "-p", "--output-format", "stream-json", "--verbose", "--safe-mode", "--strict-mcp-config", "--permission-mode", "acceptEdits", "--permission-prompts", "none",
            "--max-turns", "400", *(["--resume", session] if session else []), "--tools", "Read,Write,Edit,Glob," + ("WebSearch,WebFetch," if sites is None else "WebFetch," if sites else "") + "Bash,PowerShell",
            "--allowedTools", *(["WebSearch", "WebFetch"] if sites is None else hosts(sites)), "Bash(python *)", "PowerShell(python *)"]

def doing(name, given):
    """What a tool call means, in the user's words."""
    if name == "WebFetch": return f"Leser {str(given.get('url', ''))[:90]}"
    if name == "WebSearch": return f"Søker: {str(given.get('query', ''))[:80]}"
    file = pathlib.PurePath(str(given.get("file_path", "")).replace("\\", "/")).name
    if name == "Read": return f"Ser på {file}"
    if name in ("Write", "Edit"): return "Skriver manuset" if file.endswith((".yaml", ".yml")) else f"Skriver {file}"
    if name in ("Bash", "PowerShell"): return "Tegner figurer eller regner"
    return "Arbeider"

def quick(prompt, seconds=90):
    """One short answer from Claude without any tools, or an empty text."""
    try: r = subprocess.run([program(), "-p", "--output-format", "json", "--restricted", "--strict-mcp-config", "--tools", "", "--permission-prompts", "none", "--max-turns", "2"], input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", env=environment(), timeout=seconds, **NOWINDOW); m = json.loads(r.stdout)
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired): return ""
    return "" if m.get("is_error") else str(m.get("result") or "")

def look(folder, prompt, seconds):
    """One answer from Claude, who may only read the files in that folder. An empty text when it did not work."""
    exe = program()
    if not exe: return ""
    try: r = subprocess.run([exe, "-p", "--output-format", "json", "--restricted", "--strict-mcp-config", "--tools", "Read", "--allowedTools", "Read(./**)", "--permission-prompts", "none", "--max-turns", "40"], cwd=folder, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", env=environment(), timeout=seconds, **NOWINDOW); m = json.loads(r.stdout)
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired): return ""
    return "" if m.get("is_error") else str(m.get("result") or "")

class Stopped(Exception): pass

class Writer:
    """One thread per video. 'publish(video, scenes, folder)' is given by the app and returns text about what happened next."""
    def __init__(self, check): self.check, self.runs, self.lock, self.gate = check, {}, threading.Lock(), threading.RLock()
    def run(self, video): return self.runs.get(video)
    def busy(self, video): return bool((r := self.runs.get(video)) and r["busy"])
    def last(self, video):
        try: return json.loads((ROOT / video / "claude" / "last.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): return None
    def start(self, video, prompt, publish, documents=(), change=False, sites=None, same=False):
        """same: the script may stay as it is, because only the pictures are drawn again."""
        with self.lock:
            if self.busy(video): return
            r = self.runs[video] = {"busy": True, "text": "Starter Claude", "steps": [], "error": None, "note": "", "began": time.time(), "process": None, "stop": False, "sites": sites, "id": time.time()}
        threading.Thread(target=self.work, args=(video, r, prompt, publish, documents, change, same), daemon=True).start()
    def stop(self, video):
        r = self.runs.get(video)
        if r: r["stop"] = True; self.kill(r["process"])
    @staticmethod
    def kill(p):
        if not p or p.poll() is not None: return
        if os.name == "nt": subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, **NOWINDOW)
        else: os.killpg(p.pid, 15)

    def work(self, video, r, prompt, publish, documents, change, same=False):
        try:
            before, folder = self.last(video), ROOT / video
            if change and before: r["sites"] = before.get("sites")      # a change follows the same limits as the order
            if change and before and (folder / "claude" / before["folder"]).is_dir():
                place, session = folder / "claude" / before["folder"], before.get("session"); self.share(folder, place)
            else:
                place, session = folder / "claude" / time.strftime("%Y%m%d-%H%M%S"), None; place.mkdir(parents=True)
                if documents: (place / "kilde").mkdir()
                for name, data in documents: (place / "kilde" / pathlib.PurePath(name).name).write_bytes(data)
                if change: self.share(folder, place)
            shutil.copy2(ROOT / "animasjon.py", place / "animasjon.py"); self.dress(folder, place)
            script = place / "script.yaml"; old = script.read_bytes() if script.is_file() else None
            answer, session = self.ask(r, place, prompt, session)
            for attempt in range(2):
                if not script.is_file(): raise RuntimeError(answer or "Claude laget ikke noe manus.")
                if old is not None and script.read_bytes() == old and not same: raise RuntimeError("Manuset ble ikke endret. Claude svarer: " + answer)
                scenes, error = self.read(place)
                if not error: break
                if attempt: raise RuntimeError(f"Manuset kan ikke brukes: {error}")
                r["text"] = "Retter manuset"
                more, session = self.ask(r, place, f"script.yaml cannot be used: {error}\nFix it. Then repeat your whole final answer.", session); answer = more or answer
            if r["stop"]: raise Stopped
            r["text"] = "Legger inn manuset"
            with self.gate:                                             # the page does not save its old copy in the middle of this
                r["note"] = publish(video, scenes, place)
                (folder / "claude" / "last.json").write_text(json.dumps({"folder": place.name, "session": session, "answer": answer, "sites": r["sites"], "time": time.time()}, ensure_ascii=False), encoding="utf-8")
        except Stopped: r["error"] = "Avbrutt. Det gamle manuset er ikke endret."
        except Exception as e: r["error"] = str(e) or type(e).__name__
        finally: r["seconds"] = time.time() - r["began"]; r["process"] = None; r["busy"] = False

    def dress(self, folder, place):
        """The picture style of the video: stil.json for animasjon.py, and stil.png, an example of what the AI pictures look like."""
        style = (yaml.safe_load((folder / "script.yaml").read_text(encoding="utf-8")) or {}).get("style") or stiler.STYLES["Flat illustrasjon"]
        (place / "stil.json").write_text(json.dumps(stiler.look(style, folder), ensure_ascii=False, indent=1), encoding="utf-8"); source = stiler.example(ROOT, style); (place / "stil.png").unlink(missing_ok=True)
        if not source.exists():                                      # a style of the user's own: one of the video's pictures, if there are any
            try: import slides; source = next(p for j in slides.image_jobs(folder, slides.load(folder)) if (p := pathlib.Path(j["file"])).exists())
            except (Exception, SystemExit): return
        with Image.open(source) as im: im = im.convert("RGB"); im.thumbnail((1000, 1000)); im.save(place / "stil.png")

    def share(self, folder, place):
        """Changes start from what the video looks like now, also when it was edited by hand."""
        shutil.copy2(folder / "script.yaml", place / "script.yaml")
        spec = yaml.safe_load((folder / "script.yaml").read_text(encoding="utf-8")) or {}
        for b in spec.get("beats") or []:
            name = pathlib.PurePath(str(b.get("file") or "x")).name
            if not is_video(name) and (folder / name).is_file(): shutil.copy2(folder / name, place / name)

    def read(self, place):
        try: spec = yaml.safe_load((place / "script.yaml").read_text(encoding="utf-8-sig"))
        except (yaml.YAMLError, UnicodeDecodeError) as e: return None, f"Not valid YAML: {e}"
        scenes, error = self.check(spec.get("beats") if isinstance(spec, dict) else spec)
        for s in scenes or []:
            p = place / s["file"] if s["type"] == "file" and s["file"] else None
            if p and p.is_file():
                try:
                    if is_video(p): assert probe(p)
                    else:
                        with Image.open(p) as im: im.load()
                except Exception: error = error or f"{p.name} cannot be read."
        return scenes, error

    def ask(self, r, place, prompt, session):
        """Runs Claude Code once. Returns (final answer, session)."""
        if r["stop"]: raise Stopped
        p = r["process"] = subprocess.Popen(command(session, r["sites"]), cwd=place, env=environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", **NOWINDOW)
        if r["stop"]: self.kill(p)
        faults, late = [], threading.Event()
        def expire(): late.set(); self.kill(p)
        threading.Thread(target=lambda: faults.extend(p.stderr), daemon=True).start(); clock = threading.Timer(MAX_MINUTES * 60, expire); clock.daemon = True; clock.start()
        result = None
        try: p.stdin.write(prompt); p.stdin.close()
        except OSError: pass
        for line in p.stdout:
            try: m = json.loads(line)
            except ValueError: continue
            if m.get("type") == "assistant":
                for c in m.get("message", {}).get("content", []):
                    if c.get("type") == "tool_use":
                        r["text"] = doing(c.get("name"), c.get("input") or {})
                        if not r["steps"] or r["steps"][-1] != r["text"]: r["steps"].append(r["text"])
            elif m.get("type") == "result": result = m
        p.wait(); clock.cancel()
        if r["stop"]: raise Stopped
        if late.is_set(): raise RuntimeError(f"Claude brukte mer enn {MAX_MINUTES} minutter og ble stoppet.")
        text = str((result or {}).get("result") or "").strip(); wrong = " ".join([text, *map(str, (result or {}).get("errors") or []), *faults]).strip()
        if session and re.search(r"no conversation found", wrong, re.I): return self.ask(r, place, prompt, None)       # an old order, the files are still there
        if not result or result.get("is_error") or result.get("subtype") != "success":
            if re.search(r"not logged in|/login|authentication", wrong, re.I): wrong = "Claude Code er ikke logget inn. Skriv «claude auth login» i PowerShell."
            elif (result or {}).get("subtype") == "error_max_turns": wrong = "Oppgaven ble for stor for ett oppdrag. Prøv en kortere video eller et snevrere tema."
            raise RuntimeError(wrong[-600:] or "Claude Code stoppet uten forklaring.")
        return text, result.get("session_id")
