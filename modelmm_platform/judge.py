"""Calibrated judging and grounding checks for agent answers.

A judge scores answers. On its own a score means little, so it is calibrated
against a labeled set: the platform measures agreement, picks a threshold, and
reports where the judge and the labels disagree. A separate deterministic check
confirms that an answer's words are supported by its cited evidence.
"""
from dataclasses import dataclass
import math
import re

import modelmm as core


def terms(text):
    return set(re.findall(r"[a-z0-9]{3,}", (text or "").lower()))


def grounding(answer, evidence):
    """Fraction of the answer's content words that appear in the cited evidence.

    Deterministic and local. It catches words with no support, not every form of
    fabrication, since a paraphrase can be supported without sharing words.
    """
    cited = {item["id"]: item for item in evidence}
    supported = set()
    for identity in answer.get("sources", []):
        item = cited.get(identity)
        if item is not None:
            supported |= terms(core.encode(item.get("result", item)))
    claim = terms(answer.get("answer", ""))
    if not claim:
        return {"score": 0.0, "supported": [], "unsupported": []}
    hits = sorted(claim & supported)
    misses = sorted(claim - supported)
    return {"score": round(len(hits) / len(claim), 3), "supported": hits, "unsupported": misses}


@dataclass(frozen=True)
class Judgment:
    label: int        # 1 if the judge accepts the answer, else 0.
    score: float      # Continuous score in [0, 1].
    reason: str


class KeywordJudge:
    """Offline judge: accept when the answer covers the expected points and is grounded.

    A stand-in for a model judge. It returns the same Judgment shape, so the
    calibration harness works unchanged when a real judge is configured.
    """

    def assess(self, case, answer, evidence):
        ground = grounding(answer, evidence)
        expected = terms(" ".join(case.get("expects", [])))
        covered = len(expected & terms(answer.get("answer", ""))) / (len(expected) or 1)
        score = round(0.5 * covered + 0.5 * ground["score"], 3)
        answered = answer.get("answered", False)
        return Judgment(int(answered and score >= 0.5), score,
                        f"coverage {covered:.2f}, grounding {ground['score']:.2f}")


def confusion(pairs):
    """Counts of (judge label vs human label) over (label, truth) pairs."""
    counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    for label, truth in pairs:
        key = {(1, 1): "tp", (1, 0): "fp", (0, 0): "tn", (0, 1): "fn"}[(label, truth)]
        counts[key] += 1
    return counts


def agreement(counts):
    total = sum(counts.values())
    correct = counts["tp"] + counts["tn"]
    observed = correct / total if total else 0.0
    pos = (counts["tp"] + counts["fp"]) * (counts["tp"] + counts["fn"])
    neg = (counts["tn"] + counts["fn"]) * (counts["tn"] + counts["fp"])
    expected = (pos + neg) / (total * total) if total else 0.0
    kappa = (observed - expected) / (1 - expected) if expected < 1 else 1.0
    precision = counts["tp"] / (counts["tp"] + counts["fp"]) if counts["tp"] + counts["fp"] else 0.0
    recall = counts["tp"] / (counts["tp"] + counts["fn"]) if counts["tp"] + counts["fn"] else 0.0
    return {"accuracy": round(observed, 3), "cohen_kappa": round(kappa, 3),
            "precision": round(precision, 3), "recall": round(recall, 3), "count": total}


def calibrate(scored):
    """Choose the score threshold with the best labeled accuracy.

    scored is a list of (judge_score, human_label). Ties go to the lower
    threshold, which accepts more. Returns the threshold and its agreement.
    """
    core.require(len(scored) >= 4, "Calibrate on at least four labeled examples")
    core.require(all(0 <= score <= 1 and truth in (0, 1) for score, truth in scored), "Invalid calibration data")
    candidates = sorted({round(score, 3) for score, _ in scored} | {0.0, 1.01})
    best = None
    for threshold in candidates:
        counts = confusion([(int(score >= threshold), truth) for score, truth in scored])
        stats = agreement(counts)
        key = (stats["accuracy"], stats["cohen_kappa"], -threshold)
        if best is None or key > best[0]:
            best = (key, threshold, stats, counts)
    _, threshold, stats, counts = best
    disagreements = [index for index, (score, truth) in enumerate(scored)
                     if int(score >= threshold) != truth]
    return {"threshold": round(threshold, 3), "agreement": stats, "confusion": counts,
            "disagreements": disagreements, "trustworthy": stats["cohen_kappa"] >= 0.4}


def judge_cases(cases, runner, judge):
    """Run each labeled case, judge the answer, and return calibration and grounding."""
    scored, rows = [], []
    for case in cases:
        output = runner(case)
        verdict = judge.assess(case, output, output.get("evidence", []))
        ground = grounding(output, output.get("evidence", []))
        truth = case["acceptable"]
        scored.append((verdict.score, truth))
        rows.append({"case": case["name"], "judge_label": verdict.label, "human_label": truth,
                     "score": verdict.score, "grounding": ground["score"],
                     "unsupported": ground["unsupported"], "status": output.get("status")})
    result = calibrate(scored)
    result["cases"] = rows
    result["weak_grounding"] = [row["case"] for row in rows if row["human_label"] and row["grounding"] < 0.5]
    return result
