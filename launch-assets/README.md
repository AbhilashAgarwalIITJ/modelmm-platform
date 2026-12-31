# ModelMM launch assets

A grounded launch package for ModelMM. Every claim here is backed by the
repository: 8 workbench labs, 111 automated tests across Python 3.10–3.13, and
examples that run offline with no GPU or paid API.

> Nothing here has been published. Review it, then post it yourself. Replace the
> YouTube link in the LinkedIn/metadata files once the video is uploaded.

## What is rendered vs. what you record
- **Rendered MP4s** (synthetic voiceover via the open Kokoro TTS model,
  Apache-2.0; burned-in captions): the 60-second promo, and a ~3m40s narrated
  slide version of the full video.
- **Your part for the long-form video:** record the live terminal/workbench
  capture and interleave it with the narrated slides, following the cues in
  `youtube/script.md`. Re-record the voice in your own if you prefer; the script
  and SRT already match the timings.

## Files
| File | Use |
| --- | --- |
| `video/modelmm-promo-60s.mp4` | 60s promo for LinkedIn / YouTube Shorts (1080p, captioned) |
| `video/modelmm-full-narrated.mp4` | Narrated slide base for the full video (1080p, captioned) |
| `youtube/script.md` | Full script + scene-by-scene storyboard + capture cues |
| `youtube/metadata.md` | Title, description, chapters, hashtags, pinned comment |
| `youtube/captions-full.srt`, `youtube/captions-promo.srt` | Caption files |
| `video/full.srt`, `video/promo.srt` | Captions timed to the rendered MP4s |
| `images/youtube-thumbnail.png` | 1280×720 thumbnail |
| `images/linkedin-infographic.png` | 1080×1350 infographic (PDF + SVG alongside) |
| `images/carousel-1..7.png`, `pdf/linkedin-carousel.pdf` | 7-page LinkedIn document carousel |
| `images/architecture.png` | 1600×900 landscape architecture diagram (README-ready) |
| `images/github-social-preview.png` | 1280×640 GitHub social preview |
| `linkedin/posts.md` | Three launch posts (primary, short, technical) |
| `BRAND.md` | Colours, type, wordmark, tagline, diagram styling |
| `src/*.py`, `src/*.svg` | Editable sources; all images regenerate from these |
| `pdf/*.pdf` | Print/share versions |

## Regenerate everything
```sh
pip install cairosvg qrcode pillow            # images
pip install kokoro-onnx onnxruntime soundfile # voiceover (optional)
python launch-assets/src/make_all.py          # see header for per-asset calls
```
The slides, captions and voiceover all read `src/scenes.py`, so edit narration
there and everything stays in sync.

## Honest scope
ModelMM is a reference platform, not a hardened production system. The bundled
models and data are generated stand-ins; SSO, tenant isolation, distributed
execution, live GPU training and hosted deployment are documented as adopter
work, not claimed as done. Keep the launch copy consistent with that.
