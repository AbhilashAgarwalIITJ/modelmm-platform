# ModelMM brand kit

A small, reusable kit so the GitHub repo, the LinkedIn assets and the YouTube
video read as one product. Everything here is generated from `launch-assets/src/`.

## Wordmark
**ModelMM** — "Model" in text white, "MM" in accent lime. No icon is required;
the wordmark alone is the mark. Minimum height 28 px on screen.

## Tagline
> Learn the architecture. See it in action. Build your own.

Short form: *Agentic AI Architecture Reference Platform.*

## Colour palette
| Token | Hex | Use |
| --- | --- | --- |
| Ink | `#0E1A16` | Page background |
| Panel | `#16261F` | Cards |
| Panel 2 | `#0B1611` | Nested panels, code blocks |
| Accent | `#C8F28D` | Primary accent (lime), headings highlight |
| Accent 2 | `#7FD0A8` | Secondary accent, code, "Build" |
| Warn | `#FFD591` | Tertiary accent, "Adopt" |
| Text | `#ECF7ED` | Primary text |
| Mute | `#9FBCAC` | Secondary text |
| Line | `rgba(255,255,255,0.08)` | Hairlines, card borders |

Contrast: Text on Ink ~13:1, Accent on Ink ~11:1, Mute on Ink ~5.5:1 — all pass
WCAG AA for their sizes.

## Typography
- **Inter** — all UI and headings (weights 600/700/800).
- **DejaVu Sans Mono** — code, pipelines, URLs, metrics.
Both are open-licensed and bundled on the render host; substitute any
grotesque sans + monospace if unavailable.

## Diagram styling
- Rounded cards (`rx` 12–16) on Ink, hairline borders, lime for the active
  node and the flagship frame.
- Faint dot grid at 6% opacity for texture; never busy.
- Arrows are thin monospace `→`; avoid heavy connectors and drop shadows.

## Asset sizes
| Asset | Size | File |
| --- | --- | --- |
| LinkedIn infographic | 1080×1350 | `images/linkedin-infographic.png` |
| Carousel page | 1080×1350 | `images/carousel-1..7.png` |
| Landscape architecture | 1600×900 | `images/architecture.png` |
| YouTube thumbnail | 1280×720 | `images/youtube-thumbnail.png` |
| GitHub social preview | 1280×640 | `images/github-social-preview.png` |

Rule of thumb: no claim on any asset that the repository cannot back up.
