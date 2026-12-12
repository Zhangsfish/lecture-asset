"""Score & mix the 24 s Lecture Asset spot, using previously approved local voice takes."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy import ndimage, signal
from scipy.io import wavfile

VIDEO = Path(__file__).resolve().parents[2]
ROOT = VIDEO.parents[1]
RATE = 48_000
LENGTH = 24
TEMPO = 120
STEP = 60 / TEMPO / 4
SIZE = RATE * LENGTH
CUES = (0.25, 4.25, 8.5, 10.75, 13, 15.75, 19.5)
TAKES = {"zh": "r3-caption-male/zh-Hans", "en": "r3-opening/en"}
TAU = np.pi * 2


def clock(seconds):
    return np.arange(round(RATE * seconds)) / RATE


def envelope(t, attack, release):
    ramp = np.minimum(t / attack, 1) * np.minimum((t[-1] - t) / release, 1)
    return np.sin(np.pi / 2 * ramp) ** 2


def note(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def filtered(x, edges, kind="bandpass"):
    return signal.sosfilt(signal.butter(2, edges, btype=kind, fs=RATE, output="sos"), x, axis=0)


def db(x):
    return 20 * np.log10(np.maximum(1e-9, x))


def level(x, rms_db):
    return x * (10 ** (rms_db / 20) / np.std(x))


def place(bus, pos, mono, gain, pan=0):
    start = round(RATE * pos)
    n = min(len(mono), SIZE - start)
    if n <= 0:
        return
    angle = (1 + pan) * np.pi / 4
    bus[start : start + n] += mono[:n, None] * gain * np.array([np.cos(angle), np.sin(angle)])


def air(rng, t, lo, hi):
    return level(filtered(rng.normal(size=len(t)), [lo, hi]), 0)


def drum(rng, kind):
    if kind == "kick":
        t = clock(.305)
        phase = TAU * (51 * t + 2.3 * (1 - np.exp(-t / .021)) + .315 * (1 - np.exp(-t / .0017)))
        shell = np.tanh(1.35 * np.sin(phase) + .22 * np.sin(2 * phase)) * np.exp(-13 * t)
        beater = .10 * air(rng, t, 450, 3500) * np.exp(-210 * t)
        return (shell + beater) * envelope(t, .0007, .062)
    if kind == "rim":
        t = clock(.163)
        wood = np.sin(TAU * (183 * t + .44 * (1 - np.exp(-t / .007))))
        wood += .27 * np.sin(TAU * 456 * t) + .15 * np.sin(TAU * 1171 * t)
        hands = air(rng, t, 890, 7500)
        bursts = sum(np.exp(-np.abs(t - s) * 490) for s in (.003, .011, .020))
        return (.50 * wood * np.exp(-35 * t) + hands * (.22 * bursts + .18 * np.exp(-20 * t))) * envelope(t, .0008, .06)
    t = clock(.15)
    shaker = air(rng, t, 6100, 13700)
    return shaker * envelope(t, .006, .045) * np.exp(-t * (78 if kind == "tick" else 34))


def bass(midi, length):
    t = clock(length)
    phase = TAU * note(midi) * (t + .00052 * (1 - np.exp(-96 * t)))
    tone = .95 * np.sin(phase) + .42 * np.sin(2 * phase)
    tone += (.30 * np.sin(3 * phase) + .12 * np.sin(5 * phase)) * np.exp(-11 * t)
    return np.tanh(tone) * envelope(t, .008, .053) * np.exp(-1.9 * t)


def keys(midi, length, bright):
    """Mallet attack on a soft tine, plus two gently detuned reeds."""
    t = clock(length)
    phase = TAU * note(midi) * (t + .00010 * np.sin(TAU * 2.33 * t))
    hammer = (1.18 if bright else .45) * np.exp(-19 * t) * np.sin(2.007 * phase)
    tone = np.sin(phase + hammer) + .22 * np.exp(-6 * t) * np.sin(2.003 * phase)
    tone += .28 * np.sin(phase * .996) + .19 * np.sin(phase * 1.005)
    return tone * envelope(t, .002 if bright else .012, min(length * .45, .25)) * np.exp(-t * (4.4 if bright else 2.45))


def bowed(midi, length, attack):
    t = clock(length)
    phase = TAU * note(midi) * t
    drift = .15 * np.sin(TAU * (4.3 + midi / 100) * t)
    # Two instruments with opposed tuning and a little delayed vibrato.
    phase += drift * np.minimum(t / .42, 1)
    body = np.sin(phase * .998) + np.sin(phase * 1.003)
    body += .21 * np.sin(2.009 * phase) + .12 * np.sin(3.011 * phase)
    return body * envelope(t, attack, length * .42)


def room(rng, stereo, length, amount):
    # Short stereo reflections soften the cuts without filling the dialogue gaps.
    t = clock(length)
    for channel in (0, 1):
        ir = air(rng, t, 340, 7600) * np.exp(-6 * t / length) * envelope(t, .028, .05)
        ir[:round(.012 * RATE)] = 0
        ir /= np.linalg.norm(ir)
        stereo[:, channel] += amount * signal.fftconvolve(stereo[:, channel], ir)[:SIZE]


# Twelve two-second bars. Extended voicings keep the inner voices moving by step.
# The E–F#–A pickup returns in half-time over the final D6/9.
HARMONY = (
    (35, (54, 57, 62, 73)), (31, (55, 59, 66, 69)),
    (38, (54, 61, 64, 69)), (33, (55, 59, 62, 64)),
    (31, (54, 59, 62, 69)), (35, (54, 57, 62, 73)),
    (28, (55, 59, 62, 66)), (33, (55, 59, 61, 64)),
    (35, (54, 57, 62, 73)), (31, (55, 59, 66, 69)),
    (38, (54, 57, 61, 64)), (38, (54, 57, 59, 64, 69)),
)
HOOK = (
    (.026, 78), (.38, 76), (.75, 74), (1.38, 81), (1.63, 78),
    (2.26, 74), (2.75, 71), (3.26, 76), (3.50, 78), (3.75, 81),
    (4.00, 86), (4.38, 81), (4.76, 78), (5.50, 76), (5.75, 78),
    (6.25, 76), (6.88, 74), (7.25, 71), (7.63, 69), (7.75, 73),
    (8.00, 74), (8.38, 71), (9.26, 69), (9.75, 66),
    (10.25, 74), (10.51, 78), (11.25, 81), (11.75, 78),
    (12.00, 76), (12.38, 78), (12.75, 83), (13.38, 81), (13.75, 78),
    (14.25, 76), (14.75, 73), (15.00, 76), (15.38, 78), (15.63, 81),
    (16.00, 83), (16.38, 78), (16.75, 74), (17.25, 71),
    (18.00, 67), (18.50, 71), (19.00, 74), (19.25, 76),
    (20.00, 78), (20.75, 76), (21.50, 74), (22.00, 76), (22.25, 78),
    (22.50, 81), (22.88, 86),
)


def score(rng):
    rhythm = np.zeros((SIZE, 2))
    harmony = np.zeros_like(rhythm)
    for bar, (root, voicing) in enumerate(HARMONY):
        start = 2 * bar
        intensity = (1, 1, 1.14, 1.05, .72, .90, 1.00, 1.11, 1, .85, .85, .67)[bar]
        # Stagger the chord onsets. Release the meter on the handoff and final logo.
        chord_steps = (0, 6, 11) if bar % 2 == 0 else (0, 7, 10, 14)
        if bar in (4, 9, 10, 11):
            chord_steps = (0, 8) if bar < 11 else (0, 6)
        for step in chord_steps:
            length = 1.28 if bar >= 9 else (.72 if not step else .34)
            for i, pitch in enumerate(voicing):
                offset = step * STEP + i * .008
                volume = .21 if not step else .129
                place(harmony, start + offset, keys(pitch, length, False),
                      volume * intensity, pan=(i - 1.5) * .32)
        kick_steps = ((0, 6, 10), (0, 3, 8, 11), (0, 6, 8, 14), (0, 3, 8, 10),
                      (0, 10), (0, 6, 11), (0, 3, 8, 14), (0, 6, 10, 11),
                      (0, 6, 8), (0, 10), (0, 6, 12), (0, 7))[bar]
        for step in kick_steps:
            place(rhythm, start + step * STEP, drum(rng, "kick"), (.92 if not step else .77) * intensity)
        for step in ((4, 12) if bar not in (4, 9, 10, 11) else (8,) if bar < 11 else ()):
            place(rhythm, start + step * STEP + .008, drum(rng, "rim"), .61 * intensity, .05)
        if bar not in (4, 9, 11):
            for step in (0, 2, 3, 6, 8, 10, 11, 14):
                pan = .42 if step % 4 else -.45
                loose = rng.uniform(-.005, .005) + (.014 if step % 2 else .001)
                gain = .093 if step % 4 == 2 else .045
                place(rhythm, max(0, start + step * STEP + loose), drum(rng, "swing" if step == 6 else "tick"),
                      intensity * gain, pan)
        groove = ((0, 0, .33), (3, 12, .18), (6, 0, .19), (9, 7, .22), (12, 0, .30), (15, 12, .11))
        if bar in (4, 9, 10, 11):
            groove = ((0, 0, .78), (8, 7, .23), (11, 12, .51)) if bar != 11 else ((0, 0, 1.38),)
        for step, pitch, length in groove:
            place(rhythm, start + step * STEP + .024, bass(root + pitch, length),
                  (.52 if pitch == 0 else .32) * intensity)

    for at, pitch in HOOK:
        presence = 1.18 if at >= 18 or at in (3.75, 4, 8, 12, 16) else .82
        pan = .18 * np.sin(3 * at)
        line = keys(pitch, 1.12 if at >= 18 else .55, True)
        place(harmony, at, line, .32 * presence, pan)
        place(harmony, at + .375, line, .062 * presence, -.61)
        place(harmony, at + .625, line, .033 * presence, .67)
    # Little breaths before each change of scale, then a wider held resolution.
    for at, length, pitches in (
        (3.16, 1.29, (57, 62, 66)), (7.32, 1.21, (55, 59, 64)),
        (11.33, 1.14, (59, 62, 66)), (15.08, 1.36, (57, 61, 64)),
        (17.53, 2.71, (50, 55, 59, 66)), (19.52, 2.87, (50, 57, 61, 66)),
        (21.72, 2.25, (50, 57, 62, 66, 71)),
    ):
        for i, pitch in enumerate(pitches):
            strength = .104 if at > 17 else .085
            place(harmony, at, bowed(pitch, length, length * .53), strength, -.64 + i * .32)
    room(rng, harmony, 1.06, .32)
    return level(rhythm, -23), level(harmony, -25)


def effects(rng):
    bus = np.zeros((SIZE, 2))

    def paper(at, length, volume, pan):
        t = clock(length)
        flap = air(rng, t, 155, 1180)
        grain = air(rng, t, 900, 4900)
        shape = t / length
        breeze = .62 * flap * np.sin(np.pi * shape) ** 2
        crease = (.20 * grain + .12 * flap) * np.exp(-np.abs(shape - .64) * 10)
        texture = (breeze + crease) * (1 + .15 * np.sin(TAU * (25 * t + 30 * t * t)))
        place(bus, at, texture * envelope(t, .014, .028), volume, pan)

    def shutter(at, gain, pan):
        for delay, pitch, amount in ((0, 970, 1), (.032, 511, .8), (.085, 680, .6)):
            t = clock(.084)
            wood = np.sin(TAU * pitch * t) + .38 * np.sin(TAU * pitch * 1.702 * t)
            clack = air(rng, t, 790, 9200) + .74 * wood
            place(bus, at + delay, clack * np.exp(-t * 99) * envelope(t, .0006, .03),
                  gain * amount, pan)

    shutter(.024, .29, -.10)
    for i, at in enumerate((.41, .68, .89, 1.06, 1.21, 1.34, 1.46, 1.53)):
        paper(at, .18, .073, (-1)**i * .56)
    shutter(1.62, .15, .29)

    # Photo edges align, then the PDF and archive land on opposite sides.
    paper(3.56, .51, .083, -.35)
    for i in range(7):
        shutter(3.64 + i * .058, .059 + .008 * i, -.67 + .2 * i)
    paper(5.18, .31, .10, -.52)
    shutter(5.54, .12, -.45)
    paper(6.66, .33, .10, .52)
    zipper = clock(.39)
    teeth = (1 + np.cos(TAU * (39 * zipper + 167 * zipper**2))) ** 4 / 16
    zip_sound = air(rng, zipper, 800, 6900) * teeth
    place(bus, 6.76, zip_sound * envelope(zipper, .11, .07), .18, .41)
    shutter(7.14, .13, .32)
    for i in range(4):
        paper(8.20 + .112 * i, .156, .070, .6 - .4 * i)

    # Send/receive, typed reply and report page.
    paper(10.54, .48, .082, .36)
    for i, pitch in enumerate((74, 81)):
        place(bus, 10.94 + .069 * i, keys(pitch, .49, True), .121, .30 - .60 * i)
    for i in range(11):
        shutter(12.20 + i * .089 + rng.uniform(-.02, .02), rng.uniform(.014, .034), -.34 + .061 * i)
    paper(14.01, .48, .10, -.14)
    shutter(14.43, .14, .04)
    for i, pitch in enumerate((74, 78, 83)):
        place(bus, 16.023 + .059 * i, keys(pitch, .60, True), .116, .18 * (i - 1))

    # Photos lift away. The end mark answers the camera with a two-note chime.
    for i in range(8):
        paper(16.79 + i * .16, .36, .049, (-1)**i * .60)
    paper(19.23, .73, .060, 0)
    place(bus, 20.00, keys(74, .85, True), .14, -.32)
    place(bus, 20.19, keys(81, 1.22, True), .12, .30)
    room(rng, bus, .42, .145)
    return level(bus, -35)


def narration(lang):
    voice = np.zeros(SIZE)
    phrases = []
    for i, start in enumerate(CUES, 1):
        src = VIDEO / "v2/assets/voice" / TAKES[lang] / f"N{i:02}.wav"
        meta = json.loads(src.with_suffix(".json").read_text(encoding="utf8"))
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        if digest != meta["sha256"]:
            raise ValueError(f"Unexpected voice source: {src}")
        rate, data = wavfile.read(src)
        if rate != 24000 or data.ndim != 1:
            raise ValueError(f"Expected a 24 kHz mono recording: {src}")
        take = signal.resample_poly(data.astype(float) / 32768, 2, 1)
        take = filtered(take, 77, "highpass")
        # Gentle articulation lift and moving-RMS compression for conversational delivery.
        take += .19 * filtered(take, [1700, 5300])
        take = level(take, -18)
        rms = np.sqrt(ndimage.uniform_filter1d(take**2, int(.072 * RATE)).clip(0))
        take /= np.maximum(1, rms / .11) ** .49
        pos = round(RATE * start)
        end = pos + len(take)
        if end > (CUES[i] if i < len(CUES) else LENGTH) * RATE:
            raise ValueError(f"The complete {src.name} no longer fits")
        voice[pos:end] = level(take, -17.9)
        phrases.append(dict(take=src.stem, speaker=meta["speaker"], text=meta["spoken_text"],
                            sha256=digest, start=start, end=end / RATE, samples=len(take)))
    return voice, phrases


def mix(voice, rhythm, harmony, foley):
    # Compute the gain rider at 5 ms resolution with ~55 ms lookahead.
    hop = RATE // 200
    activity = np.sqrt(np.mean(voice.reshape(-1, hop)**2, axis=1))
    detection = ndimage.maximum_filter1d(activity, 29, origin=3)
    reduction = ndimage.gaussian_filter1d(np.clip((db(detection) + 47) / 26, 0, 1), 9)
    duck = np.interp(np.arange(SIZE) / hop, np.arange(len(reduction)), reduction)[:, None]
    backing = rhythm * 10 ** (-4 * duck / 20) + harmony * 10 ** (-6 * duck / 20)
    backing += foley * 10 ** (-3.1 * duck / 20)
    release = np.minimum((LENGTH - clock(LENGTH)) / .67, 1)
    backing *= np.sin(release * np.pi / 2)[:, None] ** 2
    return voice[:, None] + backing, backing


def loudness(tool, samples):
    raw = samples.astype("<f4").tobytes()
    args = [tool, "-hide_banner", "-f", "f32le", "-ar", str(RATE), "-ac", "2",
            "-i", "pipe:0", "-af", "loudnorm=I=-14.5:TP=-1.4:LRA=8:print_format=json",
            "-f", "null", "-"]
    log = subprocess.run(args, input=raw, capture_output=True, check=True).stderr.decode("utf8")
    result = json.loads(log[log.rfind("{"):log.rfind("}") + 1])
    return float(result["input_i"]), float(result["input_tp"])


def master(tool, mixture):
    lufs, _ = loudness(tool, mixture)
    boosted = mixture * 10 ** ((-14.5 - lufs) / 20)
    # Stereo-linked peak control. The lookahead runs on the envelope, never the speech.
    peaks = ndimage.maximum_filter1d(np.max(np.abs(boosted), axis=1), 1441)
    gain = ndimage.uniform_filter1d(.76 / np.maximum(peaks, .76), 881)
    output = boosted * gain[:, None]
    level_i, peak = loudness(tool, output)
    output *= 10 ** (min(-14.5 - level_i, -1.60 - peak) / 20)
    if np.max(np.abs(output)) >= 1:
        raise ValueError("Clipping before PCM conversion")
    pcm = np.rint(output * 32767).astype("<i2")
    level_i, peak = loudness(tool, pcm / 32768)
    if not -15.5 <= level_i <= -13.5 or peak > -1.35:
        raise ValueError(f"Mastering outside target {level_i} LUFS / {peak} dBTP")
    return pcm, level_i, peak


def render():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--instrumental-only", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / ".work")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(6816814541)
    rhythm, harmony = score(rng)
    foley = effects(rng)
    for lang in (["music"] if args.instrumental_only else TAKES):
        # With no voice the gain rider stays open. Mix the original stems again,
        # so no syllable-shaped dips or source separation artifacts are audible.
        voice, phrases = (np.zeros(SIZE), []) if lang == "music" else narration(lang)
        raw, accompaniment = mix(voice, rhythm, harmony, foley)
        result, integrated, peak = master(args.ffmpeg, raw)
        output = args.out / f"mix-{lang}.wav"
        wavfile.write(output, RATE, result)
        for cue in phrases:
            section = slice(round(cue["start"] * RATE), round(cue["end"] * RATE))
            center = result[section].mean(axis=1)
            cue["voice_to_bed_db"] = round(db(voice[section].std() / accompaniment[section].std()), 2)
            cue["voice_center_correlation"] = round(np.corrcoef(center, voice[section])[0, 1], 3)
        report = dict(file=output.name, rate=RATE, samples_per_channel=len(result),
                      seconds=len(result) / RATE, tempo=TEMPO, lufs=integrated, true_peak_dbtp=peak,
                      sha256=hashlib.sha256(output.read_bytes()).hexdigest(), phrases=phrases)
        output.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                               encoding="utf8")
        print(output.name, integrated, peak, [p["voice_to_bed_db"] for p in phrases])


if __name__ == "__main__":
    render()
