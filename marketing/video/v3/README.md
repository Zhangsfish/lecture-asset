# 下课以后 / After class

Two 24-second portrait cuts for private review of Lecture Asset 0.2.0. Local masters are in `review/` after export. No posting or advertising is part of the preview.

## Story and timing

The first frame is a stack of snapshots. The same portraits, holiday and food prints survive the last pass. The only pages that lift out are the lecture pages. The bright zippered envelope plays the same role as the PDF binder, then opens into a reading guide. The external reply cites the same example pages used in the lecture fixtures.

| Time | Picture | Sound |
| --- | --- | --- |
| 0–3.5 / 3.7 | Lecture prints crowd the travel photos | Shutter, two short spoken lines |
| 3.5 / 3.7–5 | Actual selection and capture-order review | Sorting clicks, app name |
| 5–7.84 | Bound PDF, zipped AI folder | Paper hit, zipper |
| 7.84–10.28 | Page images, OCR index and visual checks | Guide and page accents |
| 10.28–12.48 | An attachment passes to an external AI | Reply figure, localized provider |
| 12.48–15.29 | Example summary becomes a study report | Percussion drops under the report |
| 15.29–19.5 | Real output screen, save reminder, separate user decision, prints lift away | Save chime and expanding harmony |
| 19.5–24 | Photo return, slogan and store link together | Last full take and musical resolve |

### What is real

The three visible app screens come from the bilingual 0.2.0 release simulator capture with fictional slides. The classroom, loose prints, zippered object, handoff and example notes are motion graphics. The illustration does not show a recorded response, an integrated provider, automatic uploading, or actual deletion. The user chooses the external destination. Source cleanup requires a verified ZIP, a reported share, external save confirmation and a separate action. No storage savings are quantified. The current public store destinations are separate from internal preview distribution.

### Production

1. Use the v2 local JS toolchain and fonts. Point `V2_RUNTIME` at the v2 folder with its existing node_modules and local InterVariable.ttf and SourceHanSansSC-{Bold,Regular}.otf inside assets/fonts. Set `CHROME` to a Chrome executable and `FFMPEG` to FFmpeg. No fonts are redistributed.
2. Copy the English and Simplified Chinese [release preview images](../../../reports/0.2.0/captures/) into `.work/en` and `.work/zh` at the repository root. Keep the original filenames. Compare with [the capture hashes](../../../reports/0.2.0/captures.json) before rendering.
3. Use Python with NumPy, SciPy, OpenCV and FFmpeg on the command path or pass its path to the Python scripts. All commands below start from the repository root.

```sh
python marketing/video/v3/sound/mix.py
python marketing/video/v3/sound/mix.py --instrumental-only
python marketing/video/v3/check.py --make-qr
node marketing/video/v3/render.cjs zh proof
node marketing/video/v3/render.cjs en proof
node marketing/video/v3/render.cjs zh master
node marketing/video/v3/render.cjs en master
python marketing/video/v3/check.py
python marketing/video/v3/check.py --instrumental
node marketing/video/v3/inspect.cjs
node marketing/video/v3/preview.cjs
```

The local Preview.html player expects the four MP4s alongside it (two languages, with and without voice). It includes both generations of UI images and requires no server or remote requests.

Review frames live in `.work/proof-*`. A paused GSAP clock drives the live canvas at 60 samples per second. The renderer checks a backward seek before encoding. The optional warm pass caches only shots outside the product UI windows. The inspection command builds proof sheets and copies `.work/film-zh.mp4` and `.work/film-en.mp4` into the local review directory as Lecture-Asset-0.2.0-zh.mp4 and Lecture-Asset-0.2.0-en.mp4. The -music editions reuse the same video stream and have the new score and sound effects without the spoken track.

### Assets and provenance

The life atlas, fictional lecture pages, icon, localized Apple badges and external product marks come from [v2 assets](../v2/assets/) and the [previous brand source log](../v2/assets/brands/SOURCES.json). Voice provenance and the new original score are listed in the [sound notes](sound/README.md). The two QR codes encode localized App Store product pages for 6816814541. Small text and art are drawn as vector type and shapes at delivery size. No private library material is used.

The new classroom atlas `hall.png` is synthetic. Only the left panels are used. Its example visuals are illustrative, never a source of measured or scientific results. Built-in ImageGen prompt follows.

> photorealistic-natural. Make ONE photographic film contact sheet, a pixel-aligned 2 by 2 grid of FOUR separate landscape 16:9 candid smartphone photographs. The whole raster is 16:9. Edge to edge with no borders, no graphic effects, no margin, equal quadrants. This is an asset atlas for a film about taking too many pictures of lecture slides. Every quadrant is a photo shot from student eye level of a real university lecture, in the SAME cozy modern oak-lined lecture theatre with warm ceiling lights. Large luminous mostly white projection screen covers at least 65% width of each photo, dark stage, 2-3 heavily out-of-focus audience heads visible mostly at very bottom edge, a small distant fictional lecturer to the side in a dark blazer. Messy human framing, realistic phone camera grain. View varies from slightly left, straight on but closer, near right with mild perspective, very close crop only sliver of wall. Projected slides are clean, high contrast, modern Swiss educational design, tiny type, white space, only short English headings, colorful research diagrams in navy blue with one accent of saffron yellow. Upper left slide: "How we learn" with a big anatomical brain engraving. Upper right slide: "Practice & recall" with an attractive annotated graph with curved blue and amber forgetting curves on off-white. Bottom left slide: "Connect ideas" with a beautiful network of ink blue and yellow nodes. Bottom right slide: "Review the evidence" with three bars chart and some tidy references. Natural falloff in the corners. The four photos should feel like different snapshots of the same presentation found on a phone. No phones in shot, no watermarks, no logos, no decorative borders or labels around the four photos, no branding or public figures.
