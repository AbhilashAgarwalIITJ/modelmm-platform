"""LinkedIn document carousel, 7 pages at 1080x1350, grounded in the platform."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand as b

W, H = 1080, 1350


def wrap(s, width):
    words, lines, cur = s.split(), [], ""
    for word in words:
        if len(cur) + len(word) + 1 > width:
            lines.append(cur); cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    return lines


def frame(index, total, kicker, title, body_svg):
    out = [b.grid_dots(W, H)]
    out.append(b.wordmark(64, 92, 40))
    out.append(b.text(W - 64, 92, f"{index}/{total}", size=24, fill=b.MUTE, anchor="end", weight=600))
    out.append(b.line(64, 120, W - 64, 120, stroke=b.LINE_SOLID))
    out.append(b.text(64, 196, kicker, size=22, fill=b.ACCENT, weight=700, spacing="0.14em"))
    ty = 250
    for ln in wrap(title, 24):
        out.append(b.text(64, ty, ln, size=52, fill=b.TEXT, weight=800))
        ty += 60
    out.append(body_svg(ty + 20))
    out.append(b.text(64, H - 56, b.REPO, size=20, fill=b.MUTE, font=b.MONO))
    out.append(b.text(W - 64, H - 56, "Apache-2.0", size=20, fill=b.ACCENT, anchor="end", weight=600))
    return b.svg(W, H, "".join(out))


def bullets(items, color=b.ACCENT):
    def render(y):
        out = []
        for head, sub in items:
            out.append(b.dot(80, y - 8, 6, fill=color))
            out.append(b.text(108, y, head, size=30, fill=b.TEXT, weight=700))
            y += 40
            for ln in wrap(sub, 46):
                out.append(b.text(108, y, ln, size=23, fill=b.MUTE))
                y += 32
            y += 26
        return "".join(out)
    return render


def paragraph(text, extra=None):
    def render(y):
        out = []
        for ln in wrap(text, 42):
            out.append(b.text(64, y, ln, size=30, fill=b.TEXT))
            y += 44
        if extra:
            y += 20
            out.append(extra(y))
        return "".join(out)
    return render


def code_card(title, lines):
    def render(y):
        h = 70 + len(lines) * 36
        out = [b.rect(64, y, W - 128, h, fill="#0B1611", stroke=b.LINE_SOLID, rx=14)]
        out.append(b.text(88, y + 44, title, size=20, fill=b.MUTE, weight=600))
        for i, ln in enumerate(lines):
            out.append(b.text(88, y + 80 + i * 36, ln, size=22, fill=b.ACCENT_2, font=b.MONO))
        return "".join(out)
    return render


PAGES = [
    (1, "WHY IT EXISTS", "There is plenty on single agentic concepts, little on how they fit together.",
     paragraph("ModelMM is a working platform where each concept runs beside a live trace, so you can see "
               "how orchestration, tools, memory, evaluation and governance combine in one enterprise use case.")),
    (2, "ARCHITECTURE", "One workflow engine, many pluggable layers.",
     bullets([("Typed workflow engine", "Declarative graphs, approvals, claims, retries and cancellation."),
              ("Agents and teams", "A bounded tool-calling loop, model routing and a supervised board."),
              ("Tools, memory, knowledge", "Typed registry, local MCP, scoped memory and lexical retrieval."),
              ("Evaluation and governance", "Paired statistics, grounding, judge calibration, redaction, audit.")])),
    (3, "CONCEPTS IN ACTION", "Eight runnable workbench labs.",
     bullets([("See it, don't just read it", "knowledge, review, screening, agent, dataset, finetune, team."),
              ("Inspect every run", "Tool calls, approvals, evidence, token cost and an execution trace."),
              ("Break it on purpose", "Each lab has a failure to trigger: stale approval, outage, budget cut."),
              ("Concept to code", "Every lesson links to its source file and its tests.")])),
    (4, "FLAGSHIP WORKFLOW", "Fine-tuning, inference-first.",
     paragraph("Compare the checkpoints you already have before paying to train. Only a measured gap, on clean "
               "data, justifies training. Then one sealed evaluation decides release.",
               code_card("one run, one budget", ["screen \u2192 check data \u2192 train",
                                                 "\u2192 develop \u2192 one sealed eval \u2192 release"]))),
    (5, "LEARN & INTERVIEW", "Built for senior AI architecture prep.",
     bullets([("Trade-offs, not slogans", "When an agent, a workflow or a team fits, and when it does not."),
              ("Scenario questions", "Each concept pairs with an interview question and a senior answer."),
              ("Grounded in evidence", "Answer from a real trace you ran, not from memory."),
              ("A capstone base", "Extend a tested platform instead of starting from a blank page.")])),
    (6, "ADOPT IT", "A reference to extend, not a black box.",
     bullets([("Clone and run offline", "No GPU or paid API for the examples. 111 tests across Python 3.10\u20133.13."),
              ("Plug in your stack", "Model adapters, knowledge and trainer behind typed contracts."),
              ("Keep the guardrails", "Approvals, budgets, scoped tools, one sealed eval and redaction stay."),
              ("Know the boundaries", "SSO, tenant auth and hosted deployment are documented as your work.")])),
    (7, "GET STARTED", "Try it, and tell me what to build next.",
     paragraph("Clone the repo, start the workbench, and run a lab beside its trace. Issues, ideas and new "
               "reference use cases are welcome.",
               code_card("quick start", ["git clone .../modelmm-platform",
                                         "python -m unittest -v",
                                         "python -m modelmm_platform.workbench"]))),
]


def build(index):
    num, kicker, title, body = PAGES[index]
    return frame(num, len(PAGES), kicker, title, body)
