"""Turn recorded frames + scene markers + voice clips into one MP4.

Real time everywhere, except the AI-reply wait, which is squeezed into FF_SECONDS (fast-forward).
Each voice clip starts where its scene starts on the final timeline.
"""

import json
import subprocess
import wave
from pathlib import Path

HERE = Path(__file__).parent / "out"
import imageio_ffmpeg  # noqa: E402  (pip install imageio-ffmpeg)

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
frames = json.loads((HERE / "frames.json").read_text())
marks = json.loads((HERE / "marks.json").read_text())
dur = json.loads((HERE / "durations.json").read_text(encoding="utf-8-sig"))  # PowerShell writes a BOM

t0, ffs, ffe, end = marks["t0"], marks["ffStart"], marks["ffEnd"], marks["end"]
FF_SECONDS = max(4.0, dur["wait"] + 0.8)
k = FF_SECONDS / max(0.001, ffe - ffs)


def mapped(t: float) -> float:
    """Wall-clock time -> position in the final video."""
    if t <= ffs:
        return t - t0
    if t <= ffe:
        return (ffs - t0) + (t - ffs) * k
    return (ffs - t0) + FF_SECONDS + (t - ffe)


total = mapped(end)
frames = [f for f in frames if f["ts"] >= t0 - 1]
frames.sort(key=lambda f: f["ts"])
# video: each frame shown until the next one (constant 30 fps after encoding)
lines = []
for i, f in enumerate(frames):
    a = max(0.0, mapped(f["ts"]))
    b = mapped(frames[i + 1]["ts"]) if i + 1 < len(frames) else total
    d = max(0.0, b - a)
    if i == 0 and a > 0:
        d += a  # show the first frame from 0
    if d <= 0:
        continue
    lines.append(f"file 'frames/{f['file']}'\nduration {d:.4f}")
lines.append(f"file 'frames/{frames[-1]['file']}'")
(HERE / "frames.txt").write_text("\n".join(lines) + "\n")

# audio: silence with each clip placed at its scene's start
RATE = 22050
pcm = bytearray(int(total * RATE) * 2 + RATE * 2)
for sid, ts in marks["scenes"].items():
    wav = HERE / "voice" / f"{sid}.wav"
    if not wav.exists():
        continue
    with wave.open(str(wav)) as w:
        assert w.getframerate() == RATE and w.getsampwidth() == 2 and w.getnchannels() == 1
        data = w.readframes(w.getnframes())
    at = int((mapped(ts) + 0.25) * RATE) * 2
    pcm[at : at + len(data)] = data
with wave.open(str(HERE / "narration.wav"), "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(RATE)
    w.writeframes(bytes(pcm))

out = HERE / "privacy_gateway_demo.mp4"
cmd = [
    FFMPEG,
    "-y",
    "-loglevel",
    "error",
    "-f",
    "concat",
    "-safe",
    "0",
    "-i",
    str(HERE / "frames.txt"),
    "-i",
    str(HERE / "narration.wav"),
    "-vf",
    "fps=30,scale=1920:1080:flags=lanczos,format=yuv420p",
    "-c:v",
    "libx264",
    "-preset",
    "slow",
    "-crf",
    "18",
    "-c:a",
    "aac",
    "-b:a",
    "160k",
    "-shortest",
    "-movflags",
    "+faststart",
    str(out),
]
subprocess.run(cmd, check=True, cwd=HERE)
print(f"{out}  {total:.1f} s  (AI wait {ffe - ffs:.1f} s shown as {FF_SECONDS:.1f} s, x{1 / k:.1f})")
