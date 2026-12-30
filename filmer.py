"""The page with all finished films: sort, search, and play one by pressing it. Used by app.py."""
import json, os, re, subprocess, time
import streamlit as st, yaml
from PIL import Image
from media import find_ffmpeg, probe

SORTS = {"new": "Nyeste først", "old": "Eldste først", "long": "Lengste først", "short": "Korteste først", "az": "Navn A–Å", "za": "Navn Å–A"}
TONGUES = {"no": "Norsk", "en": "Engelsk"}
PAGE = 24                                                            # films shown at a time
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}

def alphabet(text):
    """Norwegian order: æ, ø and å last, and 2 before 10."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", text.lower().translate(str.maketrans("æøå", "{|}"))) if p]

def title_of(folder):
    """The title the user has given, or the folder name as ordinary words."""
    try: own = (folder / "tittel.txt").read_text(encoding="utf-8").strip()
    except OSError: own = ""
    words = folder.name.replace("-", " ").replace("_", " ").strip(); return own or words[:1].upper() + words[1:]

def set_title(folder, text):
    text = " ".join(text.split())[:120]
    if text: (folder / "tittel.txt").write_text(text, encoding="utf-8")
    else: (folder / "tittel.txt").unlink(missing_ok=True)

def clock(seconds): s = round(seconds); return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
MONTHS = "jan. feb. mars april mai juni juli aug. sep. okt. nov. des.".split()
def day(stamp): t = time.localtime(stamp); return f"{t.tm_mday}. {MONTHS[t.tm_mon - 1]}" + (f" {t.tm_year}" if t.tm_year != time.localtime().tm_year else "")

def language_of(folder):
    """no or en, from the voice the film was made with."""
    for f in (folder / "out" / "video.yaml", folder / "script.yaml"):
        try: name = str(yaml.safe_load(f.read_text(encoding="utf-8"))["voice"]["name"]); return "no" if name.startswith("no_") else "en"
        except (OSError, KeyError, TypeError, yaml.YAMLError): continue
    return "en"

def facts(film):
    """Length, size and language. Measured once for each film, and kept in out/film.json."""
    kept = film.with_name("film.json"); stamp = film.stat().st_mtime
    try:
        x = json.loads(kept.read_text(encoding="utf-8"))
        if x["stamp"] == stamp: return x
    except (OSError, ValueError, KeyError, TypeError): pass
    size = probe(film)
    x = {"stamp": stamp, "seconds": size[2] if size else 0, "width": size[0] if size else 0, "height": size[1] if size else 0, "language": language_of(film.parent.parent)}
    if size: kept.write_text(json.dumps(x), encoding="utf-8")
    return x

def cover(film, x):
    """A picture from a little way into the film, always 16:9 so that all cards are alike."""
    jpg = film.with_name("film.jpg")
    if jpg.exists() and jpg.stat().st_mtime >= x["stamp"]: return jpg
    if not find_ffmpeg(): return None
    raw = film.with_name("film.part.png"); subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{x['seconds'] * 0.12 + 1 if x['seconds'] > 5 else 0:.2f}", "-i", str(film), "-frames:v", "1", str(raw)], stdin=subprocess.DEVNULL, capture_output=True, **QUIET)
    if not raw.exists(): return None
    try:
        with Image.open(raw) as im: im = im.convert("RGB")
        im.thumbnail((640, 360)); card = Image.new("RGB", (640, 360), (32, 36, 46)); card.paste(im, ((640 - im.width) // 2, (360 - im.height) // 2)); card.save(jpg, quality=85); return jpg
    except OSError: return None
    finally: raw.unlink(missing_ok=True)

def collect(root):
    """[{name, folder, film, title, stamp, seconds, language ...}] for every finished film."""
    out = []
    for f in root.glob("*/out/video.mp4"):
        folder = f.parent.parent
        try: out.append({"name": folder.name, "folder": folder, "film": f, "title": title_of(folder), **facts(f)})
        except OSError: continue                                     # being replaced right now
    return out

def ordered(films, how):
    if how in ("az", "za"): return sorted(films, key=lambda x: alphabet(x["title"]), reverse=how == "za")
    return sorted(films, key=lambda x: x["stamp"] if how in ("new", "old") else x["seconds"], reverse=how in ("new", "long"))

def matches(x, words): text = f"{x['title']} {x['name'].replace('-', ' ')}".lower(); return all(w in text for w in words.lower().split())

def reveal(film, key):
    if st.button("Vis i mappe", icon=":material/folder_open:", width="stretch", key=key, help="Åpner Utforsker med filen markert, så du kan kopiere eller sende den."):
        if os.name == "nt": subprocess.Popen(f'explorer /select,"{film}"')
        else: st.caption(str(film))

@st.dialog("Film", width="large", on_dismiss="rerun")
def play(x, editable, in_use, remove, recycle):
    if not x["film"].exists(): st.rerun()                            # it was just deleted
    if wrong := st.session_state.pop("trouble", None): st.error(wrong)
    folder = x["folder"]; versions = [x["film"], *sorted((folder / "out" / "tidligere").glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)]; chosen = versions[0]
    seen = st.container()
    if len(versions) > 1: chosen = st.selectbox("Versjon", versions, format_func=lambda p: ("Nyeste, " if p == versions[0] else "") + day(p.stat().st_mtime) + time.strftime(" kl. %H:%M", time.localtime(p.stat().st_mtime)), key=f"version-{x['name']}")
    with seen:
        if x["height"] > x["width"]: _, middle, _ = st.columns([1, 1.1, 1]); middle.video(str(chosen), autoplay=True)
        else: st.video(str(chosen), autoplay=True)
    box = f"title-{x['name']}"; st.text_input("Tittel", x["title"], key=box, on_change=lambda: set_title(folder, st.session_state[box]))
    st.caption(f"{TONGUES[x['language']]}, {clock(x['seconds'])}, {chosen.stat().st_size / 2 ** 20:.0f} MB, laget {day(chosen.stat().st_mtime)} Mappe: {x['name']}")
    a, b, c = st.columns(3)
    if a.button("Rediger videoen", icon=":material/edit:", width="stretch", disabled=not editable, help=None if editable else "Denne er laget før Videostudio og kan ikke redigeres her."):
        st.session_state.goto = x["name"]; st.session_state.page = "video"; st.rerun()
    with b: reveal(chosen, "reveal-film")
    with c.popover("Slett", icon=":material/delete:", width="stretch"):
        def drop(p):
            if not recycle(p): st.session_state.trouble = "Versjonen kunne ikke slettes. Lukk den hvis den er åpen i et annet program, og prøv igjen."; return
            p.with_suffix(".yaml").unlink(missing_ok=True)
        if in_use(x["name"]): st.write("Videoen er i bruk nå. Vent til jobben er ferdig, eller avbryt den først.")
        else:
            if chosen != versions[0]: st.button("Slett bare denne versjonen", key="drop-version", on_click=drop, args=(chosen,), width="stretch"); st.divider()
            st.write(f"Slette **hele videoen**? Manus, bilder og {'alle ' + str(len(versions)) + ' versjonene' if len(versions) > 1 else 'filmen'} flyttes til papirkurven i Windows, så du kan angre.")
            st.button("Ja, slett hele videoen", key="drop-all", type="primary", on_click=remove, args=(x["name"],), width="stretch")

# The whole card is the button: it lies over the picture and the text, and can be reached with the keyboard as well
STYLE = """<style>
[class*="st-key-card-"]{position:relative;border-radius:.6rem;overflow:hidden;transition:background .15s}
[class*="st-key-card-"]:hover,[class*="st-key-card-"]:focus-within{background:rgba(128,128,128,.14)}
[class*="st-key-card-"] [data-testid="stElementContainer"]:has(.stButton),[class*="st-key-card-"] .stButton,[class*="st-key-card-"] .stButton>div{position:absolute!important;inset:0;width:100%!important;height:100%!important;z-index:2}
[class*="st-key-card-"] button[kind="secondary"]{position:absolute;inset:0;width:100%;height:100%;background:transparent!important;border:2px solid transparent!important;color:transparent!important}
[class*="st-key-card-"] button[kind="secondary"]:focus-visible{border-color:currentColor!important;outline:3px solid #4A90D9!important;outline-offset:-3px}
[class*="st-key-card-"] button[kind="secondary"] *{color:transparent!important}
[class*="st-key-card-"] [data-testid="stElementToolbar"]{display:none}
</style>"""

def page(root, editable, making, in_use, remove, recycle):
    """editable: names of videos that can be opened in the editor."""
    memory = st.session_state.setdefault("films-view", {"sort": "new", "language": "all", "search": "", "count": PAGE})      # widgets are forgotten when the page is left, this is not
    with st.spinner("Henter filmene"): films = collect(root)
    st.header("Alle filmer", anchor=False)
    if making: st.caption(f"Lager «{title_of(root / making)}» nå. Den kommer hit når den er ferdig.")
    if not films: st.info("Du har ingen ferdige filmer ennå. Lag den første i «5. Film».")
    a, b, c = st.columns([3, 1.2, 1.2])
    def changed(field, widget): memory[field] = st.session_state[widget]; memory["count"] = PAGE
    a.text_input("Søk", memory["search"], key="films-search", placeholder="Søk i titlene", on_change=changed, args=("search", "films-search"))
    b.selectbox("Sorter", list(SORTS), list(SORTS).index(memory["sort"]), format_func=SORTS.get, key="films-sort", on_change=changed, args=("sort", "films-sort"))
    c.selectbox("Språk", ["all", *TONGUES], ["all", *TONGUES].index(memory["language"]), format_func=lambda x: TONGUES.get(x, "Alle språk"), key="films-language", on_change=changed, args=("language", "films-language"))
    found = ordered([x for x in films if matches(x, memory["search"]) and memory["language"] in ("all", x["language"])], memory["sort"]); shown = found[:memory["count"]]
    st.caption(f"{len(found)} av {len(films)} filmer" if len(found) != len(films) else f"{len(films)} {'film' if len(films) == 1 else 'filmer'}, {clock(sum(x['seconds'] for x in films))} til sammen")
    if not found: st.info("Ingen filmer passer til søket.")
    wanted = None
    for i in range(0, len(shown), 4):
        for column, x in zip(st.columns(4), shown[i:i + 4]):
            with column.container(key=f"card-{x['name']}"):
                if st.button(f"Spill av {x['title']}", key=f"play-{x['name']}"): wanted = x
                if picture := cover(x["film"], x): st.image(str(picture), width="stretch")
                st.markdown(f"**{re.sub(r'([\\`*_\[\]<>#$:])', r'\\\1', x['title'])}**  \n:gray[{clock(x['seconds'])} · {TONGUES[x['language']]} · {day(x['stamp'])}]")
    if len(found) > len(shown):
        def more(): memory["count"] += PAGE
        st.button(f"Vis flere ({len(found) - len(shown)} til)", on_click=more, width="stretch")
    lacking = sorted(set(editable) - {x["name"] for x in films}, key=alphabet)
    if lacking:
        with st.expander(f"{len(lacking)} {'video' if len(lacking) == 1 else 'videoer'} uten ferdig film"):
            for n in lacking:
                a, b = st.columns([5, 1.3], vertical_alignment="center")
                if a.button(title_of(root / n), key=f"open-{n}", type="tertiary", icon=":material/edit:", help="Åpne og rediger"): st.session_state.goto = n; st.session_state.page = "video"; st.rerun()
                with b.popover("Slett", icon=":material/delete:", width="stretch"):
                    if in_use(n): st.write("Videoen er i bruk nå. Vent til jobben er ferdig, eller avbryt den først.")
                    else: st.write("Slette videoen? Manus og bilder flyttes til papirkurven i Windows."); st.button("Ja, slett", key=f"drop-{n}", type="primary", on_click=remove, args=(n,))
    if wanted: play(wanted, wanted["name"] in editable, in_use, remove, recycle)
