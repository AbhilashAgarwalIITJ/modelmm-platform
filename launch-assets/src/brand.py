"""ModelMM brand tokens and shared SVG helpers for every launch asset.

One source of truth for colour, type and spacing so the GitHub, LinkedIn and
YouTube assets look like one system. Values are documented in BRAND.md.
"""
import html

# Palette, consistent with the workbench console.
INK = "#0E1A16"        # Background
PANEL = "#16261F"      # Card surface
PANEL_2 = "#1E3329"    # Raised surface
LINE = "#33514295"     # Hairline (with alpha)
LINE_SOLID = "#2C4538"
ACCENT = "#C8F28D"     # Primary lime
ACCENT_2 = "#7FD0A8"   # Secondary mint
TEXT = "#ECF7ED"       # Primary text
MUTE = "#9FBCAC"       # Secondary text
WARN = "#FFD591"       # Caution / limitations

FONT = "Inter, 'Helvetica Neue', Arial, sans-serif"
MONO = "'DejaVu Sans Mono', monospace"

TAGLINE = "Learn the architecture. See it in action. Build your own."
REPO = "github.com/AbhilashAgarwalIITJ/modelmm-platform"


def esc(text):
    return html.escape(str(text))


def text(x, y, s, size=28, *, fill=TEXT, weight=400, font=FONT, anchor="start", spacing=None, opacity=1):
    extra = f' letter-spacing="{spacing}"' if spacing is not None else ""
    return (f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}" opacity="{opacity}"{extra}>{esc(s)}</text>')


def rect(x, y, w, h, *, fill=PANEL, rx=18, stroke=LINE, sw=1, opacity=1):
    s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{s} opacity="{opacity}"/>'


def wordmark(x, y, size=44):
    """ModelMM with the second M pair in the accent colour."""
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="800" '
            f'letter-spacing="-0.02em"><tspan fill="{TEXT}">Model</tspan><tspan fill="{ACCENT}">MM</tspan></text>')


def dot(cx, cy, r, fill=ACCENT, opacity=1):
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" opacity="{opacity}"/>'


def line(x1, y1, x2, y2, stroke=LINE_SOLID, sw=2, dash=None, opacity=1):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"{d} '
            f'opacity="{opacity}"/>')


def badge(x, y, label, *, fill=PANEL_2, stroke=LINE_SOLID, color=ACCENT, size=22, pad=16):
    w = int(len(label) * size * 0.62) + pad * 2
    return (rect(x, y, w, size + pad, fill=fill, rx=(size + pad) / 2, stroke=stroke, sw=1) +
            text(x + pad, y + size + pad / 2 - 4, label, size=size, fill=color, weight=600)), w


def svg(width, height, body, bg=INK):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}"><rect width="{width}" height="{height}" fill="{bg}"/>'
            f'{body}</svg>')


def grid_dots(width, height, step=48, fill=ACCENT, opacity=0.05):
    dots = []
    for gx in range(step, width, step):
        for gy in range(step, height, step):
            dots.append(dot(gx, gy, 1.4, fill=fill, opacity=opacity))
    return "".join(dots)
