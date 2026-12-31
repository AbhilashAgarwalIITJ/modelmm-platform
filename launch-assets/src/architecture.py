"""Landscape architecture diagram grounded in the actual modules."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand as b

W, H = 1600, 900

LAYERS = [
    ("Interfaces", "CLI · REST API · workbench", "graph_cli.py · workbench.py", 1),
    ("Agents & teams", "bounded tool loop · routing · supervised board", "agent.py · team.py · models.py", 2),
    ("Workflow engine", "typed graph · approvals · claims · retries · cancel", "engine.py", 3),
    ("Tools & MCP", "typed registry · effects · local MCP adapter", "workflows.py · mcp_adapter.py", 2),
    ("Knowledge & memory", "lexical retrieval · working/episodic/semantic", "knowledge.py · memory.py", 2),
    ("Evaluation", "paired stats · grounding · judge calibration", "benchmark.py · judge.py", 2),
    ("Security & governance", "approvals · redaction · namespaces · audit", "redaction.py · service.py", 2),
    ("Observability", "OTLP traces · metrics · redacted logs", "telemetry.py · metrics.py", 1),
]
FLAGSHIP = ("Flagship: fine-tuning lifecycle", "screen existing checkpoints  →  check data  →  train  →  "
            "develop  →  one sealed evaluation  →  release review", "lifecycle.py · screening.py · dataset.py")


def bar(x, y, w, h, title, sub, files):
    out = [b.rect(x, y, w, h, fill=b.PANEL, stroke=b.LINE_SOLID, sw=1, rx=14)]
    out.append(b.text(x + 20, y + h / 2 + 8, title, size=24, weight=700, fill=b.TEXT))
    out.append(b.text(x + 240, y + h / 2 + 7, sub, size=18, fill=b.MUTE))
    out.append(b.text(x + w - 20, y + h / 2 + 7, files, size=15, fill=b.ACCENT_2, anchor="end", font=b.MONO))
    return "".join(out)


def column(x, y, w, h, title, sub, files, tone):
    fill = b.PANEL_2 if tone == 3 else b.PANEL
    stroke = b.ACCENT if tone == 3 else b.LINE_SOLID
    out = [b.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.5 if tone == 3 else 1, rx=14)]
    out.append(b.text(x + 20, y + 40, title, size=25, weight=700, fill=b.ACCENT if tone == 3 else b.TEXT))
    # wrap sub
    words, lines, cur = sub.split(), [], ""
    for word in words:
        if len(cur) + len(word) > 34:
            lines.append(cur); cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines.append(cur)
    for i, ln in enumerate(lines[:3]):
        out.append(b.text(x + 20, y + 72 + i * 26, ln, size=18, fill=b.MUTE))
    out.append(b.text(x + 20, y + h - 18, files, size=15, fill=b.ACCENT_2, font=b.MONO))
    return "".join(out)


def build():
    body = [b.grid_dots(W, H)]
    body.append(b.wordmark(60, 78, 46))
    body.append(b.text(60, 112, "Agentic AI Architecture Reference Platform", size=22, fill=b.MUTE))
    body.append(b.text(W - 60, 78, "Apache-2.0", size=20, fill=b.ACCENT, anchor="end", weight=600))
    body.append(b.text(W - 60, 108, b.REPO, size=17, fill=b.MUTE, anchor="end", font=b.MONO))
    # three stacked rows: interfaces (top), core grid (middle), observability (bottom)
    top = LAYERS[0]
    body.append(bar(60, 150, W - 120, 68, top[0], top[1], top[2]))
    # middle grid of 6
    cols, gap, x0, y0 = 3, 24, 60, 246
    cw = (W - 120 - gap * (cols - 1)) / cols
    ch = 150
    for idx, layer in enumerate(LAYERS[1:7]):
        gx = x0 + (idx % cols) * (cw + gap)
        gy = y0 + (idx // cols) * (ch + gap)
        body.append(column(gx, gy, cw, ch, layer[0], layer[1], layer[2], layer[3]))
    obs = LAYERS[7]
    body.append(bar(60, y0 + 2 * (ch + gap), W - 120, 68, obs[0], obs[1], obs[2]))
    # flagship band
    fy = y0 + 2 * (ch + gap) + 86
    body.append(b.rect(60, fy, W - 120, 92, fill="#14241C", stroke=b.ACCENT, sw=1.5, rx=14))
    body.append(b.text(84, fy + 38, FLAGSHIP[0], size=24, weight=700, fill=b.ACCENT))
    body.append(b.text(84, fy + 70, FLAGSHIP[1], size=19, fill=b.TEXT))
    body.append(b.text(W - 84, fy + 70, FLAGSHIP[2], size=15, fill=b.ACCENT_2, anchor="end", font=b.MONO))
    return b.svg(W, H, "".join(body))
