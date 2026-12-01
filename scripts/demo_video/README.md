# Demo video

The finished video is `docs/demo/privacy_gateway_demo.mp4` (1 min 56 s, 1920×1080, with voice-over).

It is a real recording of the product: one insurance claim letter goes through Redact (masked, sent to
the local AI, restored), then the Results and How it works pages. Everything plays in real time except
the wait for the local AI's reply, which is fast-forwarded and labelled on screen as such. The cursor is
drawn into the page so it shows in the recording.

## Re-recording it (Windows)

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
