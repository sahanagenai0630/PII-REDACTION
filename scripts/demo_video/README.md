# Demo video

The finished video is `docs/demo/privacy_gateway_demo.mp4`: a 92-second product film (1920×1080, 30 fps,
music, no voice-over). Animated text tells the story: the problem, how Privacy Gateway hides and restores
personal details, the real product, the measured results and the safeguards.

## How the film is made (`film/`)

The film is a web page whose every frame is a function of time, so it renders the same way every time.

| File | What it does |
|---|---|
| `film/capture.js`, `film/capture_review.js` | Take sharp stills (2× pixel density) of the real app: a letter masked, the restored reply, and a held letter in Review |
| `film/index.html`, `film/film.js` | The film: kinetic type, the letter whose details turn into placeholders and back, the network boundary, the product shots and the numbers |
| `film/render.js` | Steps through the film frame by frame in Edge and encodes it with ffmpeg |
| `film/music.py` | The soundtrack, synthesised from scratch in Python (no samples, no licences), on the same 2.5 s bar grid as the cuts |

Every number in the film comes from the sealed test run (`docs/results/test/report.md`) or the robustness
run on practice letters, and matches `docs/project_document.md`.

### Rebuilding it (Windows)

Needs the gateway on port 8010 (`python scripts/demo.py --port 8010`) with the local AI running, Microsoft
Edge, Node 20+, Python with numpy and scipy, and `pip install imageio-ffmpeg` (for ffmpeg).

```sh
cd scripts/demo_video
npm install puppeteer-core                 # once; uses the installed Edge
node film/capture.js                       # product stills -> out/shots/
node film/capture_review.js                # the held letter in Review
python film/music.py                       # out/music.wav
set FFMPEG=<path from: python -c "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())">
node film/render.js preview 14 31 66       # optional: single frames -> out/preview_*.png
node film/render.js full 30                # out/film_video.mp4 (about 5 minutes)
%FFMPEG% -i out/film_video.mp4 -i out/music.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -shortest ../../docs/demo/privacy_gateway_demo.mp4
```

## The product film (MVP)

`docs/demo/privacy_gateway_product.mp4`: a 152-second film (1920×1080, 30 fps, music, no voice-over) in the
same style. It opens with how the proof of concept worked (a letter masked inside the bank, its sealed-test
numbers and the original screen), then shows every product feature on the real app: details hidden on
paste, one tap to ask the AI, the answer with the real details, follow-up questions, the proof behind the
answer, spreadsheets and files, To check, your company's words, the dock, and the browser extension
(protect on Send, one numbering per chat, put back). It ends with the product's measured numbers
(`docs/mvp_document.md`, section 2.7) and the safeguards.

| File | What it does |
|---|---|
| `film/capture_product.js` | 2× stills of every feature and the extension (`out/product/`); a fresh gateway keeps To check to one example |
| `film/copy_stills.py` | The same stills at full 2× resolution for the documents (`docs/mvp/screens/`) |
| `film/product.html`, `film/product.js` | The film |
| `film/product_music.py` | Its soundtrack (`out/product_music.wav`), on the same 2.5 s bar grid |

```sh
cd scripts/demo_video
python ../demo.py                          # in another window: the gateway on :8000, local AI running
set DSF=2
node film/capture_product.js               # out/product/ (about 10 minutes on a laptop CPU: real AI answers)
python film/copy_stills.py                # docs/mvp/screens/ at 2x (needs Pillow)
python film/product_music.py               # out/product_music.wav
set FILM=product
node film/render.js preview 25 60 110      # optional: out/product_preview_*.png
node film/render.js full 30                # out/product_video.mp4
%FFMPEG% -i out/product_video.mp4 -i out/product_music.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -shortest ../../docs/demo/privacy_gateway_product.mp4
```

## The earlier narrated walkthrough

`record.js`, `build.py`, `tts.ps1` and `narration.json` record a real-time walkthrough of the app with a
synthetic voice-over. They still work and are kept for a step-by-step demo:

### Re-recording the walkthrough (Windows)

Needs: the gateway running on port 8010 (`python scripts/demo.py --port 8010`), Microsoft Edge, Node 20+,
and `pip install imageio-ffmpeg`.

```sh
cd scripts/demo_video
npm install puppeteer-core            # once; uses the installed Edge, downloads no browser
powershell -File tts.ps1              # voice clips and their lengths, from narration.json
node record.js                        # drives the app and records frames (takes the AI's real reply time)
python build.py                       # out/privacy_gateway_demo.mp4
```

Warm the gateway up first (redact one letter), and record on an idle machine: the first redaction after a
restart and a busy CPU both make the masking step look slow.
