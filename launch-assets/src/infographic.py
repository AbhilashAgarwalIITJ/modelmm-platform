"""LinkedIn portrait infographic, 1080x1350, grounded in the platform."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand as b
from qr import qr_svg

W, H = 1080, 1350

LAYERS = ["Agent orchestration", "Tools & MCP", "Memory & context", "Knowledge & RAG",
          "Model management", "Evaluation & reliability", "Security & governance",
          "Observability", "Deployment & extensibility"]

PATHS = [
    ("LEARN", "Explore concepts beside live traces, with interview prep.", b.ACCENT),
    ("BUILD", "Create your own agents, tools and workflows on typed interfaces.", b.ACCENT_2),
    ("ADOPT", "Clone, configure models and data, and extend for your product.", b.WARN),
]


def chip(x, y, w, label):
    h = 64
    return (b.rect(x, y, w, h, fill=b.PANEL, stroke=b.LINE_SOLID, sw=1, rx=12) +
            b.dot(x + 22, y + h / 2, 5, fill=b.ACCENT) +
            b.text(x + 40, y + h / 2 + 7, label, size=22, fill=b.TEXT))


def build():
    body = [b.grid_dots(W, H)]
    # Identity
    body.append(b.wordmark(64, 108, 64))
    body.append(b.text(64, 150, "Agentic AI Architecture Reference Platform", size=24, fill=b.MUTE))
    body.append(b.rect(64, 178, 230, 40, fill=b.PANEL_2, rx=20, stroke=b.LINE_SOLID))
    body.append(b.text(84, 205, "Open source · Apache-2.0", size=18, fill=b.ACCENT, weight=600))
    # Headline band
    body.append(b.text(64, 272, "Learn the architecture.", size=30, fill=b.TEXT, weight=700))
    body.append(b.text(64, 312, "See it in action. Build your own.", size=30, fill=b.ACCENT, weight=700))
    # Core architecture chips (3x3)
    y0 = 356
    body.append(b.text(64, y0, "CORE ARCHITECTURE", size=18, fill=b.MUTE, weight=700, spacing="0.12em"))
    cols, gap, x0, top = 3, 16, 64, y0 + 24
    cw = (W - 128 - gap * (cols - 1)) / cols
    for i, name in enumerate(LAYERS):
        gx = x0 + (i % cols) * (cw + gap)
        gy = top + (i // cols) * (64 + gap)
        # shorten labels to fit
        label = name.replace(" & ", " &\u200b")
        body.append(chip(gx, gy, cw, name.split(" & ")[0] if len(name) > 20 else name))
    # Flagship band
    fy = top + 3 * (64 + gap) + 20
    body.append(b.rect(64, fy, W - 128, 120, fill="#14241C", stroke=b.ACCENT, sw=1.5, rx=16))
    body.append(b.text(88, fy + 40, "FLAGSHIP USE CASE", size=16, fill=b.ACCENT, weight=700, spacing="0.12em"))
    body.append(b.text(88, fy + 76, "LLM fine-tuning & evaluation lifecycle", size=26, fill=b.TEXT, weight=700))
    body.append(b.text(88, fy + 104, "screen → check data → train → develop → one sealed eval → release",
                       size=18, fill=b.MUTE, font=b.MONO))
    # Three paths
    py = fy + 150
    body.append(b.text(64, py, "THREE WAYS TO USE IT", size=18, fill=b.MUTE, weight=700, spacing="0.12em"))
    cardw = (W - 128 - 2 * gap) / 3
    for i, (name, desc, color) in enumerate(PATHS):
        cx = 64 + i * (cardw + gap)
        cardh = 196
        body.append(b.rect(cx, py + 20, cardw, cardh, fill=b.PANEL, stroke=b.LINE_SOLID, rx=14))
        body.append(b.text(cx + 20, py + 66, name, size=28, fill=color, weight=800))
        body.append(b.line(cx + 20, py + 80, cx + cardw - 20, py + 80, stroke=b.LINE_SOLID))
        words, lines, cur = desc.split(), [], ""
        for word in words:
            if len(cur) + len(word) > 20:
                lines.append(cur); cur = word
            else:
                cur = f"{cur} {word}".strip()
        lines.append(cur)
        for j, ln in enumerate(lines[:5]):
            body.append(b.text(cx + 20, py + 112 + j * 24, ln, size=17, fill=b.MUTE))
    # Stats strip (grounded)
    sy = py + 20 + 196 + 40
    stats = [("8", "workbench labs"), ("111", "automated tests"), ("3.10–3.13", "Python"),
             ("0", "required paid APIs")]
    sw = (W - 128 - 3 * gap) / 4
    for i, (num, label) in enumerate(stats):
        sx = 64 + i * (sw + gap)
        body.append(b.rect(sx, sy, sw, 92, fill=b.PANEL, stroke=b.LINE_SOLID, rx=12))
        body.append(b.text(sx + sw / 2, sy + 46, num, size=30, fill=b.ACCENT, weight=800, anchor="middle"))
        body.append(b.text(sx + sw / 2, sy + 74, label, size=15, fill=b.MUTE, anchor="middle"))
    # Footer with QR
    foot = H - 150
    body.append(b.line(64, foot, W - 64, foot, stroke=b.LINE_SOLID))
    body.append(qr_svg("https://github.com/AbhilashAgarwalIITJ/modelmm-platform",
                       64, foot + 24, 100, dark=b.INK, light=b.TEXT))
    body.append(b.text(184, foot + 58, "Clone and try it", size=24, fill=b.TEXT, weight=700))
    body.append(b.text(184, foot + 90, b.REPO, size=18, fill=b.ACCENT, font=b.MONO))
    body.append(b.text(184, foot + 116, "No GPU or paid API required for the examples", size=16, fill=b.MUTE))
    return b.svg(W, H, "".join(body))
