# Lecture Asset · 24-second score

Run from the repository root with Python, NumPy, SciPy and FFmpeg. The default output directory is `.work/`. Pass `--ffmpeg` for a standalone executable or `--out` for a different output directory.

```sh
python marketing/video/v3/sound/mix.py
```

Use `mix-zh.wav` and `mix-en.wav` starting at time zero. The JSON next to each WAV lists all seven source hashes, sample counts, exact speech intervals, source transcripts and mix checks. The outputs are 24.000 s each, stereo 48 kHz PCM16, 1,152,000 samples per channel.

## Cue sheet

The two editions share the same original 120 BPM instrumental. A camera shutter starts the twelve bars. Syncopated bass and mallet tones accompany the photo grid. Chords open as the photos return, and the melody resolves over the end card. Foley, percussion and pitched instruments are synthesized in the script.

| Voice starts | Full take | Picture and sound |
| --- | --- | --- |
| 0.25 s | N01 | Shutter and fast photo flutter |
| 4.25 s | N02 | Sorting clicks, paper on the left, zipper on the right |
| 8.50 s | N03 | Reading instructions and four page turns |
| 10.75 s | N04 | Outgoing attachment, two-note reply and soft typing |
| 13.00 s | N05 | Report page settles |
| 15.75 s | N06 | Save chime, then loose pages lift away |
| 19.50 s | N07 | Brand line, mark at 20 s, musical resolution |

Narration uses the previously recorded Qwen3-TTS CustomVoice preset takes in `v2/assets/voice/r3-caption-male/zh-Hans` (Dylan) and `v2/assets/voice/r3-opening/en` (Ryan). The script verifies each original against its adjacent JSON and resamples the complete file to 48 kHz. It rides the accompaniment level under speech and preserves the original timing within each take.

## Mix verification

Reference render used NumPy 1.26.4 and SciPy 1.11.4. Loudness and true peaks were measured on the final PCM with FFmpeg. Separate 192 kbps AAC round trips retained all samples with zero measured lag and a correlation of at least 0.999 against the PCM in every spoken window. The listening check used full-length mono MP3 proxies for both languages. After the first listen, the second pass softened page sounds and added sustained harmony to the closing bars.

| Mix | LUFS integrated | True peak | WAV SHA-256 |
| --- | ---: | ---: | --- |
| zh | −14.5 | −1.83 dBTP | `013f7c00cd49859c5dbd1c880ca5507c2ff85aabfd06c1cd026574b91ab90abb` |
| en | −14.5 | −2.08 dBTP | `6c97b93f4a12d07c23345a3319435da5c21a248c99df4d6465693e8eb8a945d2` |

The alternate music-only edit is rendered from the same stems with `--instrumental-only`. The mix keeps the room, beat and paper sounds at full level without any voice ducking. The stereo master measures −14.5 LUFS and −1.82 dBTP.
