"""The page «Om Videostudio»: how the program works, which models it uses, and what the PC needs. Sizes and hardware are measured on this PC."""
import ctypes, os, pathlib, platform, shutil, subprocess
import streamlit as st

ROOT = pathlib.Path(__file__).resolve().parent
GB = 1e9                                                             # as on the download pages
# name, what it does, who made it, parameters, where it is, size in GB when it is not here, licence
MODELS = (
    ("FLUX.2 klein 4B", "Lager AI-bilder", "Black Forest Labs", "4 milliarder", ["models--black-forest-labs--FLUX.2-klein-4B"], 16, "Apache 2.0"),
    ("Wan 2.2 TI2V 5B, FastWan", "Gjør bilder om til levende scener", "Wan-AI og FastVideo", "5 milliarder", ["models--Wan-AI--Wan2.2-TI2V-5B-Diffusers", "models--FastVideo--FastWan2.2-TI2V-5B-FullAttn-Diffusers"], 24, "Apache 2.0"),
    ("VoxCPM2", "Norske stemmer, og egne stemmer på begge språk", "OpenBMB", "2 milliarder", ["models--openbmb--VoxCPM2"], 5, "Apache 2.0"),
    ("Kokoro", "Engelske stemmer", "hexgrad", "82 millioner", ["models--hexgrad--Kokoro-82M"], 0.3, "Apache 2.0"),
    ("Canora Norwegian", "Finner når hvert norske ord blir sagt, til tekstingen", "EmpirioLabs.ai, bygget på Kokoro", "82 millioner", [ROOT / "norsk"], 0.3, "Apache 2.0"),
)

def number(x): return (f"{x:.1f}" if x < 10 else f"{x:.0f}").replace(".", ",")

def store():
    """The folder where the models are downloaded."""
    if x := os.environ.get("HF_HUB_CACHE"): return pathlib.Path(x)
    return pathlib.Path(os.environ.get("HF_HOME") or pathlib.Path.home() / ".cache" / "huggingface") / "hub"

def weight(folder):
    """Bytes in a folder. Links are skipped, so no file is counted twice."""
    total = 0
    for here, _, files in os.walk(folder):
        for f in files:
            p = os.path.join(here, f)
            try: total += 0 if os.path.islink(p) else os.path.getsize(p)
            except OSError: pass
    return total

@st.cache_data(ttl=600, show_spinner="Måler modellene")
def sizes(): return [sum(weight(store() / x if isinstance(x, str) else x) for x in m[4]) / GB for m in MODELS]

@st.cache_data(ttl=600, show_spinner="Ser på maskinen")
def machine():
    """What this PC has. A part that cannot be read is None."""
    found = {"card": None, "video": None, "memory": None, "free": None, "cpu": platform.processor() or None}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().splitlines()
        if out: name, mb = out[0].rsplit(",", 1); found["card"], found["video"] = name.strip(), float(mb) / 1024
    except (OSError, ValueError, subprocess.SubprocessError): pass
    try:
        if os.name == "nt":
            import winreg
            class Memory(ctypes.Structure): _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e"))]
            m = Memory(); m.length = ctypes.sizeof(m); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); found["memory"] = m.total / 2 ** 30
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k: found["cpu"] = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        else: found["memory"] = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (OSError, ValueError, AttributeError): pass
    try: found["free"] = shutil.disk_usage(ROOT).free / GB
    except OSError: pass
    return found

def table(head, rows): st.markdown("\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(r) + " |" for r in rows)]))

def page(clip_minutes):
    st.header("Om Videostudio", anchor=False)
    st.markdown("Videostudio lager korte forklaringsvideoer på norsk og engelsk. **Claude** skriver manuset og tegner figurene. Bilder, levende scener, stemme og ferdig film lages på din egen PC.")

    st.subheader("Slik blir en film til", anchor=False)
    table(("Steg", "Hva skjer", "Hvor"), (
        ("1. Manus", "Claude leser kildene dine, skriver teksten og deler den i scener. Claude tegner også figurer og animasjoner ved å skrive små programmer.", "Claude skriver over nettet, tegneprogrammene kjører på PC-en"),
        ("2. Opptak", "Bare når du viser noe i et program: Claude styrer programmet, og hvert steg blir et skjermbilde.", "PC-en, med Claude over nettet"),
        ("3. AI-bilder", "Bildemodellen lager et bilde fra beskrivelsen i hver scene. Claude ser over bildet og ber om et nytt hvis det er feil.", "PC-en, kontrollen over nettet"),
        ("4. Levende scener", f"Filmmodellen gjør bildet om til et klipp på under 5 sekunder. Det tar omtrent {clip_minutes} minutter per klipp og er det som tar lengst tid.", "PC-en"),
        ("5. Stemme", "Stemmemodellen leser teksten, og programmet finner når hvert ord blir sagt.", "PC-en"),
        ("6. Film", "Bilder, klipp, stemme og teksting settes sammen til en MP4-fil.", "PC-en")))
    st.caption("Det som er laget før, brukes om igjen. Endrer du én scene, lages bare det som hører til den på nytt, før filmen settes sammen.")

    st.subheader("Hva som sendes ut av PC-en", anchor=False)
    st.markdown("- **Til Claude (Anthropic):** temaet, dokumentene du legger ved, manuset, AI-bildene som kontrolleres, og skjermbilder når Claude styrer et program.\n"
                "- **Blir på PC-en:** stemmeprøvene, lyden og de ferdige filmene. Modellene i tabellen under kjører lokalt, uten kostnad per film.\n"
                "- Claude brukes med din egen innlogging og teller på kvoten din. Ikke legg ved konfidensielt innhold uten at det er avklart.")

    st.subheader("Modellene", anchor=False)
    real = sizes(); rows = []
    for (name, job, maker, count, _, guess, licence), size in zip(MODELS, real):
        rows.append((f"**{name}**", job, maker, count, f"{number(size)} GB" if size > guess * 0.5 else f"ca. {number(guess)} GB, ikke funnet her", licence))
    table(("Modell", "Oppgave", "Laget av", "Parametre", "På disken", "Lisens"), rows)
    st.caption(f"Til sammen {number(sum(real))} GB på denne PC-en, målt nå. Modellene lastes ned én gang, første gang de trengs, og ligger i `{store()}`. Canora ligger i mappen `norsk`. Claude kjører hos Anthropic og tar ingen plass her.")
    st.markdown("Bilde- og filmmodellen er for store for et vanlig skjermkort. Derfor pakkes de til **4 bit** når de lastes inn, og bare den delen som er i bruk, ligger på skjermkortet. Det gjør at de får plass i 8 GB, men også at det går saktere enn på et større kort.")

    st.subheader("Krav til maskinen", anchor=False)
    m = machine(); mark = lambda ok: ":material/check_circle:" if ok else ":material/warning:"
    def has(value, ok, text): return "Kunne ikke leses" if value is None else f"{mark(ok)} {text}"
    table(("Del", "Krav", "Denne PC-en"), (
        ("Skjermkort", "NVIDIA med minst 8 GB minne. Mer minne gir bedre plass.", has(m["video"], (m["video"] or 0) >= 7.5, f"{m['card']}, {number(m['video'] or 0)} GB") if m["card"] else f"{mark(False)} Fant ikke noe NVIDIA-kort"),
        ("Minne (RAM)", "32 GB anbefales", has(m["memory"], (m["memory"] or 0) >= 31, f"{number(m['memory'] or 0)} GB")),
        ("Ledig disk", "Rundt 100 GB før installasjon, til modeller, programpakker og filmer", has(m["free"], (m["free"] or 0) >= 20, f"{number(m['free'] or 0)} GB ledig nå")),
        ("Prosessor", "En nyere prosessor med flere kjerner. Den tegner bildene i filmen.", m["cpu"] or "Kunne ikke leses"),
        ("System", "Windows 11", f"{platform.system()} {platform.release()}"),
        ("Nett", "Trengs til Claude og første nedlasting", "–")))
    st.caption("Programmet er bare prøvd på PC-en det ble laget på, med 8 GB skjermkort og 64 GB minne. Kravene til minne og disk er derfor anslag. Uten NVIDIA-kort virker ikke AI-bilder og levende scener, og de norske stemmene blir svært trege. Figurer, punktlister og engelske stemmer virker.")

    with st.expander("Andre programmer som brukes"):
        st.markdown("- **Claude Code** kjører Claude i bakgrunnen.\n- **ffmpeg** setter sammen lyd og bilde.\n- **PyTorch** og **Diffusers** kjører modellene på skjermkortet.\n- **Streamlit** viser denne siden i nettleseren.\n- **Microsoft Office** trengs bare for opptak i Excel, Word og PowerPoint.")
    st.caption("Lisensene er lest på modellenes egne sider i desember 2026. Sjekk dem på nytt før du gir ut noe kommersielt.")
