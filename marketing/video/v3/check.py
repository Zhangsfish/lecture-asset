"""Build the two App Store QR assets or check the encoded 24-second masters."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np
from scipy import signal
from scipy.io import wavfile


WORK = Path(__file__).resolve().parents[3] / ".work"
REGIONS = {"zh": "cn", "en": "us"}
FRAMES = (1170, 1439)
FPS = 60
LENGTH = 24
RATE = 48000


def link(lang):
    return f"https://apps.apple.com/{REGIONS[lang]}/app/lecture-asset/id6816814541"


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def make_qr(lang):
    parameters = cv2.QRCodeEncoder_Params()
    parameters.correction_level = cv2.QRCodeEncoder_CORRECT_LEVEL_M
    raw = cv2.QRCodeEncoder_create(parameters).encode(link(lang))
    x, y, width, height = cv2.boundingRect(255 - raw)
    modules = np.pad(raw[y:y + height, x:x + width], 4, constant_values=255)
    image = cv2.resize(modules, None, fx=16, fy=16, interpolation=cv2.INTER_NEAREST)
    path = WORK / f"qr-{lang}.png"
    if not cv2.imwrite(str(path), image):
        raise RuntimeError(f"Could not save {path.name}")
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.imread(str(path)))
    if decoded != link(lang):
        raise ValueError(f"QR mismatch in {path.name}")
    print(path.name, image.shape, decoded)


def inspect_qr(image, expected):
    detector = cv2.QRCodeDetector()
    candidates = [image]
    # If the layout distracts the detector, isolate the white field around the QR.
    contours, _ = cv2.findContours((image > 218).astype(np.uint8),
                                   cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for region in contours:
        x, y, w, h = cv2.boundingRect(region)
        if 90 < w < 560 and .81 < w / h < 1.22:
            candidates.append(image[y:y + h, x:x + w])
    for candidate in candidates:
        actual, _, _ = detector.detectAndDecode(candidate)
        if actual:
            return {"decoded": actual, "matches": actual == expected}
    return {"decoded": None, "matches": False}


def decode_frames(ffmpeg, path, lang):
    # Decode sequentially, so the checked image is the precise output frame even
    # when a seek lands on the previous keyframe. The lower half holds the QR.
    selection = "+".join(f"eq(n,{frame})" for frame in FRAMES)
    args = [ffmpeg, "-v", "error", "-xerror", "-i", str(path), "-an",
            "-vf", f"select='{selection}',crop=1080:960:0:960", "-fps_mode", "passthrough",
            "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"]
    data = subprocess.check_output(args)
    images = np.frombuffer(data, dtype=np.uint8).reshape(len(FRAMES), 960, 1080)
    return [dict(frame=i, seconds=round(i / FPS, 6), **inspect_qr(image, link(lang)))
            for i, image in zip(FRAMES, images)]


def audio_correlation(a, b):
    if not len(a) or a.std() < 1e-8 or b.std() < 1e-8:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def compare_audio(ffmpeg, path, mix_name):
    original = WORK / f"mix-{mix_name}.wav"
    rate, pcm = wavfile.read(original)
    if rate != RATE or pcm.shape != (RATE * LENGTH, 2):
        raise ValueError("Unexpected reference waveform")
    decoded = subprocess.check_output([ffmpeg, "-v", "error", "-xerror", "-i", str(path),
                                       "-vn", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "pipe:1"])
    recorded = np.frombuffer(decoded, dtype="<f4").reshape(-1, 2)
    channel = recorded.mean(axis=1)
    source = pcm.mean(axis=1) / 32768
    match = signal.correlate(channel, source, mode="full", method="fft")
    offset = int(np.argmax(match)) - (len(source) - 1)
    common = min(len(source), len(channel))
    correlation = audio_correlation(channel[:common], source[:common])
    # A high global score can mask a missing opening line. Check every second.
    seconds = [audio_correlation(channel[i:i + RATE], source[i:i + RATE])
               for i in range(0, common - RATE + 1, RATE)]
    verified = (abs(offset) <= 1 and len(seconds) == LENGTH and
                len(recorded) - len(pcm) < 1024 and min(seconds) >= .97 and correlation >= .99)
    return dict(reference=original.name, reference_sha256=digest(original),
                decoded_samples_per_channel=len(channel), lag_samples=offset,
                correlation=round(correlation, 6), min_second_correlation=round(min(seconds), 6),
                first_second_correlation=round(seconds[0], 6), matches=verified)


def check(args, lang):
    original = WORK / f"film-{lang}.mp4"
    path = original
    if args.instrumental:
        path = WORK / f"film-{lang}-music.mp4"
        subprocess.run([
            args.ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(original),
            "-i", str(WORK / "mix-music.wav"), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(path)
        ], check=True)
        def video_hash(file):
            return subprocess.check_output([
                args.ffmpeg, "-v", "error", "-i", str(file), "-map", "0:v:0",
                "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-"
            ])
        if video_hash(path) != video_hash(original):
            raise ValueError("Music cut video differs from the narrated master")
    metadata = json.loads(subprocess.check_output([
        args.ffprobe, "-v", "error", "-count_packets", "-show_streams", "-show_format",
        "-of", "json", str(path)]))
    video, = [s for s in metadata["streams"] if s["codec_type"] == "video"]
    audio, = [s for s in metadata["streams"] if s["codec_type"] == "audio"]
    duration = float(metadata["format"]["duration"])
    valid_streams = (
        (video["width"], video["height"]) == (1080, 1920)
        and Fraction(video["avg_frame_rate"]) == Fraction(video["r_frame_rate"]) == FPS
        and int(video["nb_read_packets"]) == int(video["nb_frames"]) == FPS * LENGTH
        and video.get("field_order") == "progressive"
        and audio["channels"] == 2 and int(audio["sample_rate"]) == RATE
        and abs(duration - LENGTH) < .001
        and all(abs(float(s["duration"]) - LENGTH) < .001 and abs(float(s["start_time"])) < .001
                for s in (video, audio))
    )
    frames = decode_frames(args.ffmpeg, path, lang)
    waveform = compare_audio(args.ffmpeg, path, "music" if args.instrumental else lang)
    passed = valid_streams and waveform["matches"] and all(f["matches"] for f in frames)
    fields = ("codec_name", "width", "height", "pix_fmt", "field_order", "avg_frame_rate",
              "r_frame_rate", "nb_frames", "nb_read_packets", "duration", "start_time",
              "sample_rate", "channels", "bit_rate")
    return dict(file=path.name, sha256=digest(path), bytes=path.stat().st_size,
                seconds=duration, streams_match=valid_streams,
                video={key: video[key] for key in fields if key in video},
                audio={key: audio[key] for key in fields if key in audio},
                mix=waveform, qr=frames, status="PASS" if passed else "FAIL")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--make-qr", action="store_true")
    parser.add_argument("--instrumental", action="store_true", help="Produce and check alternate music-only cuts")
    parser.add_argument("--ffmpeg", default=shutil.which("ffmpeg") or "ffmpeg")
    parser.add_argument("--ffprobe", help="Defaults to ffprobe next to ffmpeg")
    args = parser.parse_args()
    if args.make_qr:
        WORK.mkdir(exist_ok=True)
        for lang in REGIONS:
            make_qr(lang)
        return
    if args.ffprobe is None:
        args.ffprobe = str(Path(args.ffmpeg).with_stem("ffprobe"))
    results = {}
    for lang in REGIONS:
        try:
            results[lang] = check(args, lang)
        except (OSError, ValueError, KeyError, IndexError, subprocess.CalledProcessError, cv2.error) as exc:
            results[lang] = {"status": "FAIL", "error": type(exc).__name__}
            print(lang, exc)
    passed = all(row["status"] == "PASS" for row in results.values())
    report = dict(status="PASS" if passed else "FAIL", films=results)
    if args.instrumental:
        report["same_video_bitstream_as_voice_versions"] = passed
    name = "music-checks.json" if args.instrumental else "film-checks.json"
    (WORK / name).write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                           encoding="utf8")
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
