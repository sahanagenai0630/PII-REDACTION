"""Original soundtrack for the Privacy Gateway film, synthesised from scratch (no samples, no licences).

96 BPM, so one bar is 2.5 s, the same grid the film's cuts use (film.js). Writes out/music.wav
(48 kHz stereo). Needs numpy and scipy.

Structure (bars of 2.5 s):
  0-8   the problem: soft pad in B minor, sparse piano, a low pulse from bar 4, a riser into bar 9
  9     the reveal: impact on D major
  9-31  how it works, the product, the numbers: piano arpeggios, sub bass, a soft four-on-the-floor kick
        from bar 11, off-beat hats from bar 19, snaps from bar 25, a bell on each new number
  32-33 trust: the beat drops out
  34-36 end card: D major 9 rings out
"""

from pathlib import Path

import numpy as np
from scipy.signal import butter, oaconvolve, sosfilt

SR = 48_000
BAR = 2.5
BEAT = BAR / 4
DUR = 92.5
N = int(DUR * SR) + SR * 4
rng = np.random.default_rng(7)

L = np.zeros(N)
R = np.zeros(N)
SEND_L = np.zeros(N)  # reverb send
SEND_R = np.zeros(N)


def hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def add(sig: np.ndarray, t0: float, gain: float, pan: float = 0.0, send: float = 0.25) -> None:
    i = int(t0 * SR)
    if i >= N:
        return
    sig = sig[: N - i]
    gl, gr = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    L[i : i + len(sig)] += sig * gain * gl
    R[i : i + len(sig)] += sig * gain * gr
    SEND_L[i : i + len(sig)] += sig * gain * gl * send
    SEND_R[i : i + len(sig)] += sig * gain * gr * send


def lowpass(x: np.ndarray, fc: float, order: int = 2) -> np.ndarray:
    return sosfilt(butter(order, fc, "low", fs=SR, output="sos"), x)


def highpass(x: np.ndarray, fc: float, order: int = 2) -> np.ndarray:
    return sosfilt(butter(order, fc, "high", fs=SR, output="sos"), x)


def bandpass(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)


# ------------------------------------------------------------------ instruments
def pad_note(m: float, dur: float, bright: float = 1.0) -> np.ndarray:
    n = int((dur + 1.6) * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    f0 = hz(m)
    for cents in (-7.0, 0.0, 6.0):
        f = f0 * 2 ** (cents / 1200)
        ph = rng.uniform(0, 2 * np.pi, 16)
        for k in range(1, 15):
            if f * k > 7000:
                break
            out += np.sin(2 * np.pi * f * k * t + ph[k]) * (1 / k) * np.exp(-k / (5 * bright))
    a, r = 0.9, 1.6
    env = np.clip(t / a, 0, 1) * np.clip((dur + r - t) / r, 0, 1)
    env *= 1 + 0.05 * np.sin(2 * np.pi * 0.21 * t)
    return lowpass(out * env, 2600 * bright, 2) / 6


def piano(m: float, vel: float = 0.6, dur: float = 2.6) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = hz(m)
    out = np.zeros(n)
    for k in range(1, 9):
        fk = f * k * (1 + 0.0004 * k * k)
        if fk > 12000:
            break
        out += np.sin(2 * np.pi * fk * t) * (1 / k**1.15) * np.exp(-t * (1.4 + 0.6 * k))
    out *= np.clip(t / 0.004, 0, 1)
    out *= np.exp(-t * 0.7)
    return out * vel


def bell(m: float, vel: float = 0.5) -> np.ndarray:
    n = int(2.2 * SR)
    t = np.arange(n) / SR
    f = hz(m)
    out = sum(
        np.sin(2 * np.pi * f * r * t) * a * np.exp(-t * d)
        for r, a, d in ((1, 1, 2.2), (2.76, 0.4, 4), (5.4, 0.2, 7), (2, 0.3, 3))
    )
    return out * np.clip(t / 0.002, 0, 1) * vel


def sub(m: float, dur: float) -> np.ndarray:
    n = int((dur + 0.3) * SR)
    t = np.arange(n) / SR
    f = hz(m)
    out = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)
    env = np.clip(t / 0.03, 0, 1) * np.clip((dur + 0.3 - t) / 0.3, 0, 1)
    return out * env


def kick() -> np.ndarray:
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 44 + 90 * np.exp(-t * 32)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t * 8)
    click = lowpass(rng.standard_normal(n), 3000) * np.exp(-t * 180) * 0.25
    return body + click


def hat(open_: bool = False) -> np.ndarray:
    n = int((0.25 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    return highpass(rng.standard_normal(n), 7000, 2) * np.exp(-t * (14 if open_ else 70))


def snap() -> np.ndarray:
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    nz = bandpass(rng.standard_normal(n), 1200, 5000)
    env = np.zeros(n)
    for d in (0.0, 0.009, 0.018):
        env += np.where(t >= d, np.exp(-(t - d) * 60), 0)
    env += np.exp(-t * 14) * 0.3
    return nz * env


def noise_sweep(dur: float, f_from: float, f_to: float, shape: str = "up") -> np.ndarray:
    """Noise through a one-pole low-pass whose cutoff glides (riser / whoosh)."""
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    if shape == "up":
        fc = f_from * (f_to / f_from) ** (t**2)
        env = t**2.2
    else:  # whoosh: up and down
        bump = np.sin(np.pi * t) ** 2
        fc = f_from + (f_to - f_from) * bump
        env = bump
    nz = rng.standard_normal(n)
    a = np.exp(-2 * np.pi * fc / SR)
    y = np.zeros(n)
    acc = 0.0
    for i in range(n):  # time-varying filter: a short Python loop is fine at this length
        acc = (1 - a[i]) * nz[i] + a[i] * acc
        y[i] = acc
    return y * env * 3


def impact() -> np.ndarray:
    n = int(3.5 * SR)
    t = np.arange(n) / SR
    f = 32 + 40 * np.exp(-t * 6)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.3)
    crack = lowpass(rng.standard_normal(n), 2500) * np.exp(-t * 9) * 0.3
    return boom + crack


# ------------------------------------------------------------------ the score
CH = {
    "Bm7": ([59, 62, 66, 69], 35),
    "Gmaj7": ([55, 59, 62, 66], 31),
    "Em7": ([55, 59, 62, 64], 28 + 12),
    "F#sus4": ([54, 59, 61, 66], 30 + 12),
    "F#7": ([54, 58, 61, 64], 30 + 12),
    "Dmaj7": ([57, 61, 62, 66], 38),
    "Aadd9": ([57, 59, 61, 64], 33),
    "Dmaj9": ([57, 61, 64, 66], 38),
}
# (start bar, length in bars, chord)
PROG = [(0, 2, "Bm7"), (2, 2, "Gmaj7"), (4, 2, "Em7"), (6, 2, "F#sus4"), (8, 1, "F#7")]
cyc = ["Dmaj7", "Bm7", "Gmaj7", "Aadd9"]
b = 9
while b < 32:
    PROG.append((b, 2 if b + 2 <= 32 else 32 - b, cyc[((b - 9) // 2) % 4]))
    b += 2
PROG += [(32, 2, "Gmaj7"), (34, 3, "Dmaj9")]

ARP = [0, 1, 2, 3, 1, 2, 3, 2]
for start, length, name in PROG:
    notes, bass = CH[name]
    t0, dur = start * BAR, length * BAR
    bright = 0.7 if start < 9 else 1.0
    for j, m in enumerate(notes):
        add(pad_note(m, dur, bright), t0, 0.16 if start < 9 else 0.13, pan=(-0.5 + j / 3), send=0.55)
    # sub bass: a soft pulse in the problem section, then held roots
    if 4 <= start < 9:
        for q in range(length * 4):
            add(
                sub(bass, 0.32) * np.exp(-np.arange(int(0.62 * SR)) / SR * 6)[: int(0.62 * SR)],
                t0 + q * BEAT,
                0.16,
                send=0.05,
            )
    elif 11 <= start < 34:
        for h in range(length * 2):
            add(sub(bass, BAR / 2 - 0.05), t0 + h * BAR / 2, 0.15, send=0.0)
    # piano
    for bb in range(length):
        tb = t0 + bb * BAR
        if start + bb < 4:
            for q in (0, 2):
                add(piano(notes[-1 - q // 2] + 12, 0.32), tb + q * BEAT, 0.5, pan=0.2, send=0.6)
        elif start + bb < 9:
            for e in range(8):
                add(
                    piano(notes[ARP[e]] + 12, 0.18 + 0.06 * (e % 4 == 0)),
                    tb + e * BEAT / 2,
                    0.5,
                    pan=-0.25 + 0.5 * (e % 2),
                    send=0.5,
                )
        elif start + bb < 34:
            for e in range(8):
                v = 0.26 + 0.1 * (e % 4 == 0)
                add(piano(notes[ARP[e]] + 12, v), tb + e * BEAT / 2, 0.55, pan=-0.3 + 0.6 * (e % 2), send=0.45)
        else:  # ending: one slow upward arpeggio, then let it ring
            if start + bb == 34:
                for e, m in enumerate(notes + [notes[0] + 12, notes[1] + 12]):
                    add(piano(m + 12, 0.34, 4.0), tb + e * BEAT * 0.75, 0.55, pan=-0.3 + 0.12 * e, send=0.7)

# drums
for bar in range(11, 32):
    tb = bar * BAR
    for q in range(4):
        add(kick(), tb + q * BEAT, 0.30 if bar < 19 else 0.36, send=0.04)
        if bar >= 19:
            add(hat(), tb + q * BEAT + BEAT / 2, 0.09, pan=0.3, send=0.1)
        if bar >= 25 and q in (1, 3):
            add(snap(), tb + q * BEAT, 0.14, pan=-0.1, send=0.35)
    if bar >= 25:
        add(hat(True), tb + 3.5 * BEAT, 0.05, pan=0.35, send=0.2)
for bar in (32, 33):
    for q in range(4):
        add(hat(), bar * BAR + q * BEAT + BEAT / 2, 0.05, pan=0.3, send=0.15)

# riser into the reveal, impact on it, and the moments in between
add(lowpass(noise_sweep(2.6, 200, 4200), 5000), 22.5 - 2.6, 0.10, send=0.45)
t = np.arange(int(2.6 * SR)) / SR
glide = np.sin(2 * np.pi * np.cumsum(180 * (1 + 4 * (t / 2.6) ** 2)) / SR) * (t / 2.6) ** 2
add(glide, 22.5 - 2.6, 0.05, send=0.5)
add(impact(), 22.5, 0.55, send=0.5)
for m in (74, 78, 81):
    add(bell(m, 0.35), 22.5, 0.4, pan=0.0, send=0.8)
for at, gain in ((27.45, 0.1), (34.4, 0.08), (47.35, 0.14), (62.15, 0.16), (79.55, 0.14), (84.9, 0.08)):
    add(
        lowpass(noise_sweep(0.9, 250, 2200, "whoosh"), 3500),
        at - 0.35,
        gain * 0.6,
        pan=rng.uniform(-0.4, 0.4),
        send=0.3,
    )
add(impact() * 0.5, 62.5, 0.4, send=0.4)
for at, m in ((67.5, 86), (70.0, 88), (72.5, 90), (75.0, 93)):
    add(bell(m, 0.3), at, 0.35, pan=0.15, send=0.6)
add(bell(81, 0.3), 85.3, 0.4, send=0.8)
add(bell(86, 0.22), 85.3 + BEAT, 0.35, send=0.8)


# ------------------------------------------------------------------ reverb and master
def ir(seconds: float, seed: int) -> np.ndarray:
    r = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    x = r.standard_normal(n) * np.exp(-t * 6.9 / seconds)
    x = lowpass(x, 6500)
    x[: int(0.012 * SR)] = 0  # pre-delay
    return x / np.sqrt(np.sum(x**2))


wet_l = oaconvolve(SEND_L, ir(3.2, 1))[:N]
wet_r = oaconvolve(SEND_R, ir(3.2, 2))[:N]
mix_l = highpass(L + wet_l * 0.9, 28)
mix_r = highpass(R + wet_r * 0.9, 28)
out = np.stack([mix_l, mix_r], 1)[: int(DUR * SR)]
tt = np.arange(len(out)) / SR
fade = np.clip(tt / 1.2, 0, 1) * np.clip((DUR - tt) / 2.5, 0, 1)
out *= fade[:, None]
out /= np.sqrt(np.mean(out**2)) * 10 ** (16 / 20)  # about -16 dBFS RMS
out = np.tanh(out * 1.15) / np.tanh(1.15)
out *= 0.89 / max(1e-9, np.abs(out).max())  # about -1 dBFS peak

dest = Path(__file__).parent.parent / "out" / "music.wav"
pcm = (out * 32767).astype("<i2")
import wave  # noqa: E402

with wave.open(str(dest), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print("wrote", dest, f"{len(out) / SR:.1f} s")
