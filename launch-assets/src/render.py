"""Render every SVG asset to PNG and PDF with cairosvg. Deterministic and offline."""
import sys
from pathlib import Path

import cairosvg

ROOT = Path(__file__).resolve().parent.parent


def save(name, markup, *, png=True, pdf=False, scale=2):
    (ROOT / "src" / f"{name}.svg").write_text(markup, encoding="utf-8")
    if png:
        cairosvg.svg2png(bytestring=markup.encode(), write_to=str(ROOT / "images" / f"{name}.png"),
                         scale=scale)
    if pdf:
        cairosvg.svg2pdf(bytestring=markup.encode(), write_to=str(ROOT / "pdf" / f"{name}.pdf"))
    return name
