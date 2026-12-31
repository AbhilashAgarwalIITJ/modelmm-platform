"""1920x1080 video slides and SRT captions from scenes."""
import sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand as b

W, H = 1920, 1080


def slide(scene, cut="full"):
    out = [b.grid_dots(W, H, step=64, opacity=0.05)]
    out.append(b.wordmark(96, 118, 46))
    out.append(b.text(W - 96, 118, "Apache-2.0" if cut == "full" else "modelmm", size=26,
                      fill=b.MUTE, anchor="end", weight=600, font=b.MONO))
    out.append(b.line(96, 150, W - 96, 150, stroke=b.LINE_SOLID))
    out.append(b.text(96, 300, scene["kicker"], size=30, fill=b.ACCENT, weight=700, spacing="0.16em"))
    ty = 392
    for ln in scene["title"].split("\n"):
        out.append(b.text(96, ty, ln, size=84, fill=b.TEXT, weight=800))
        ty += 100
    ly = ty + 60
    for ln in scene["lines"]:
        mono = any(c in ln for c in "\u2192/") or ln[:1].islower()
        out.append(b.dot(112, ly - 12, 7, fill=b.ACCENT))
        out.append(b.text(146, ly, ln, size=40, fill=b.TEXT if not mono else b.ACCENT_2,
                          font=b.MONO if mono else b.FONT))
        ly += 70
    out.append(b.text(96, H - 72, b.REPO, size=28, fill=b.MUTE, font=b.MONO))
    return b.svg(W, H, "".join(out))


def _ts(t):
    h = int(t // 3600); m = int((t % 3600) // 60); s = t % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def srt(scenes):
    cues, t, n = [], 0.0, 0
    for sc in scenes:
        dur = sc["seconds"]
        parts = re.split(r"(?<=[.!?]) +", sc["narration"].strip())
        parts = [p for p in parts if p]
        each = dur / len(parts)
        for p in parts:
            n += 1
            cues.append(f"{n}\n{_ts(t)} --> {_ts(t + each)}\n{p}\n")
            t += each
    return "\n".join(cues)
