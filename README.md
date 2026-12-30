# Videostudio

Lager korte forklaringsvideoer på norsk og engelsk, på din egen PC. Du skriver hva videoen skal handle om. Claude skriver manuset og tegner figurene, og PC-en lager bilder, levende scener, stemme og ferdig film.

Programmet kjører i nettleseren, men bare lokalt. Skjermbildene er på norsk.

## Hva det kan

- Forklare et tema ut fra et stikkord, nettsider eller dokumenter
- Vise noe i Excel, Word eller PowerPoint, der Claude styrer programmet og hvert steg blir et bilde
- Lage AI-bilder, korte levende scener, figurer og animasjoner i 19 stiler
- Lese opp med norske og engelske stemmer, med teksting ord for ord
- Legge til din egen stemme fra et kort opptak, og bruke den på norsk og engelsk
- Oversette en ferdig video til det andre språket

## Hva du trenger

| Del | Krav |
|---|---|
| System | Windows 11 |
| Skjermkort | NVIDIA med minst 8 GB minne |
| Minne | 32 GB anbefales |
| Disk | Rundt 100 GB ledig |
| Claude | Claude Code, innlogget med egen konto |

Programmet er bare prøvd på én PC, med RTX PRO 2000 (8 GB) og 64 GB minne. Tallene for minne og disk er anslag.

## Installere

> Kommandoene er satt sammen fra oppsettet på PC-en der programmet ble laget. De er ikke prøvd fra bunnen av på en ny maskin.

**1. Programmer.** Åpne PowerShell:

```powershell
winget install -e --id Gyan.FFmpeg
winget install -e --id astral-sh.uv
winget install -e --id Git.Git
irm https://claude.ai/install.ps1 | iex
```

Åpne et nytt PowerShell-vindu, og logg inn med `claude auth login`.

**2. Koden og Python-miljøene.** Hver del har sitt eget miljø, fordi modellene krever ulike versjoner.

```powershell
git clone https://github.com/telboth/videostudio
cd videostudio

uv venv --python 3.12 studio
uv pip install --python studio\Scripts\python.exe streamlit==1.69.0 opencv-python-headless pillow pyyaml matplotlib numpy

uv venv --python 3.12 voice-kokoro
uv pip install --python voice-kokoro\Scripts\python.exe kokoro==0.9.4 pip torch==2.11.0 soundfile pyyaml num2words truststore --torch-backend cu128

uv venv --python 3.12 image-flux
uv pip install --python image-flux\Scripts\python.exe torch==2.11.0 torchvision diffusers==0.43.0 transformers==5.27.1 accelerate bitsandbytes pillow pyyaml truststore --torch-backend cu128

uv venv --python 3.12 voice-voxcpm
uv pip install --python voice-voxcpm\Scripts\python.exe voxcpm==2.0.3 torch==2.11.0 torchaudio==2.11.0 transformers==4.57.6 soundfile pyyaml --torch-backend cu128

uv venv --python 3.12 styring
uv pip install --python styring\Scripts\python.exe comtypes pillow openpyxl python-docx python-pptx
```

`styring` trengs bare for opptak i andre programmer.

**3. Norsk.** Modellen som finner når hvert norske ord blir sagt, er for stor for GitHub. Uten den kan du bare lage engelske videoer.

```powershell
uvx --from huggingface_hub hf download empiriolabsai/canora-norwegian canora-norwegian.pth config.json g2p_no.py LICENSE NOTICE voices/ingrid.pt voices/lars.pt --local-dir norsk
Move-Item norsk\voices\*.pt norsk
```

**4. Start** med `start.bat`. De andre modellene, til sammen rundt 45 GB, lastes ned første gang de trengs.

## Modellene

| Modell | Oppgave | Størrelse | Lisens |
|---|---|---|---|
| [FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) | AI-bilder | ca. 16 GB | Apache 2.0 |
| [Wan 2.2 TI2V 5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers) med [FastWan](https://huggingface.co/FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers) | Levende scener | ca. 24 GB | Apache 2.0 |
| [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) | Norske stemmer, og egne stemmer på begge språk | ca. 5 GB | Apache 2.0 |
| [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) | Engelske stemmer | ca. 0,3 GB | Apache 2.0 |
| [Canora Norwegian](https://huggingface.co/empiriolabsai/canora-norwegian) | Ordtider på norsk | ca. 0,3 GB | Apache 2.0 |

Bilde- og filmmodellen pakkes til 4 bit når de lastes inn, så de får plass på et skjermkort med 8 GB.

## Personvern og sikkerhet

- **Dette sendes til Anthropic:** temaet, dokumentene du legger ved, manuset, AI-bilder som kontrolleres, og skjermbilder når Claude styrer et program. Resten lages lokalt.
- **Claude kjører Python på PC-en** for å tegne figurer. Den får bare skrive filer i mappen til oppdraget, men selve Python-programmene er ikke sperret inne. Bruk bare kilder du stoler på.
- **Når Claude styrer et program,** er blant annet e-post, chat, terminal og passordprogrammer sperret. Følg likevel med på skjermen.
- `.gitignore` slipper bare gjennom selve koden. Videoer, dokumenter, opptak og egne stemmer blir ikke med til GitHub.

## Stemmene

Magnus, Henrik, Nora og Maja er laget av VoxCPM2 fra en skriftlig beskrivelse. De er ikke opptak av virkelige personer.

Din egen stemme legger du til i programmet, under «3. Stemme». Les inn en kort tekst eller last opp en lydfil på 20 til 30 sekunder. Stemmen kan brukes i både norske og engelske videoer. Opptaket blir liggende på PC-en, i `stemmer`, og er utelatt fra Git. Bruk aldri andres stemme uten samtykke.

## Filene

| Fil | Oppgave |
|---|---|
| `app.py`, `filmer.py`, `om.py` | Skjermbildene |
| `writer.py`, `kontroll.py`, `styr.py` | Claude: manus, kontroll av bilder, styring av programmer |
| `run.py` | Kjører alle stegene fra manus til film |
| `image.py`, `clip.py` | AI-bilder og levende scener |
| `norsktale.py`, `speak.py`, `voice.py`, `timing.py`, `samples.py` | Stemmer og ordtider |
| `slides.py`, `stiler.py`, `animasjon.py`, `media.py` | Tegner scenene og setter sammen filmen |
| `kit.py`, `finish.py` | Eldre løype for 3D-scener i Blender, brukes ikke av skjermbildene |

Skrifttypen Poppins har lisensen SIL Open Font License, se `Poppins-OFL.txt`.
