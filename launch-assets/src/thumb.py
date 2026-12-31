"""YouTube thumbnail (1280x720) and GitHub social preview (1280x640)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand as b


def panel_mini(x, y, w, h, title, accent=b.ACCENT):
    nodes = ["screen", "train", "eval"]
    out = [b.rect(x, y, w, h, fill=b.PANEL, stroke=b.LINE_SOLID, rx=16)]
    out.append(b.text(x + 24, y + 42, title, size=20, fill=b.MUTE, weight=600, font=b.MONO))
    cy = y + 92
    for i, n in enumerate(nodes):
        nx = x + 24 + i * ((w - 48) / 3)
        out.append(b.rect(nx, cy, (w - 48) / 3 - 16, 56, fill=b.PANEL_2, stroke=accent if i == 0 else b.LINE_SOLID,
                          rx=10))
        out.append(b.text(nx + 18, cy + 36, n, size=22, fill=b.TEXT, font=b.MONO))
    out.append(b.text(x + 24, y + h - 26, "approve \u2713   trace \u25b8   budget 24\u21927", size=18,
                      fill=b.ACCENT_2, font=b.MONO))
    return "".join(out)


def thumbnail():
    W, H = 1280, 720
    body = [b.grid_dots(W, H, step=56, opacity=0.06)]
    body.append(b.wordmark(72, 110, 58))
    body.append(b.rect(72, 140, 300, 44, fill=b.PANEL_2, rx=22, stroke=b.LINE_SOLID))
    body.append(b.text(94, 170, "Agentic AI, built in the open", size=20, fill=b.ACCENT, weight=600))
    body.append(b.text(72, 300, "See agentic AI", size=82, fill=b.TEXT, weight=800))
    body.append(b.text(72, 390, "architecture", size=82, fill=b.TEXT, weight=800))
    body.append(b.text(72, 480, "actually run", size=82, fill=b.ACCENT, weight=800))
    body.append(b.text(72, 560, "Agents · tools · memory · evaluation · the fine-tuning lifecycle", size=24,
                       fill=b.MUTE))
    body.append(b.text(72, 650, "Open source · Apache-2.0", size=22, fill=b.ACCENT_2, weight=600))
    body.append(panel_mini(812, 150, 400, 420, "workbench / finetune"))
    return b.svg(W, H, "".join(body))


def social():
    W, H = 1280, 640
    body = [b.grid_dots(W, H, step=56, opacity=0.06)]
    body.append(b.wordmark(72, 150, 64))
    body.append(b.text(72, 210, "Agentic AI Architecture Reference Platform", size=30, fill=b.MUTE))
    body.append(b.text(72, 320, "Learn the architecture.", size=46, fill=b.TEXT, weight=800))
    body.append(b.text(72, 378, "See it in action. Build your own.", size=46, fill=b.ACCENT, weight=800))
    chips = ["agents", "tools & MCP", "memory", "evaluation", "governance", "fine-tuning"]
    x = 72
    for c in chips:
        w = int(len(c) * 15) + 44
        body.append(b.rect(x, 430, w, 50, fill=b.PANEL, stroke=b.LINE_SOLID, rx=25))
        body.append(b.text(x + 22, 462, c, size=22, fill=b.TEXT))
        x += w + 16
    body.append(b.text(72, 560, b.REPO, size=24, fill=b.ACCENT_2, font=b.MONO))
    body.append(b.text(W - 72, 560, "Apache-2.0", size=24, fill=b.ACCENT, anchor="end", weight=600))
    return b.svg(W, H, "".join(body))
