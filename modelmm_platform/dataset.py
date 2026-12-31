"""Deterministic training-data checks: targets, duplicates, leakage and coverage.

Checks compare training rows with development rows only. The sealed evaluator
owns its data and runs its own overlap check, so sealed text never reaches here.
"""
from collections import Counter, defaultdict
import re

import modelmm as core

from .artifacts import publish
from .engine import Tool

LIMIT = 2000
FIELDS = {"id", "family", "category", "behavior", "prompt", "target"}


def words(text):
    return re.findall(r"\w+", text.casefold())


def shingles(text, size=3):
    tokens = words(text)
    return {tuple(tokens[index:index + size]) for index in range(max(1, len(tokens) - size + 1))}


def check_rows(rows):
    core.require(isinstance(rows, list) and 0 < len(rows) <= LIMIT, f"Supply 1 to {LIMIT} rows")
    core.require(all(isinstance(row, dict) and row.keys() == FIELDS and
                     all(isinstance(value, str) and value.strip() for value in row.values()) for row in rows),
                 "Each row needs these text fields: " + ", ".join(sorted(FIELDS)))
    core.require(len({row["id"] for row in rows}) == len(rows), "Row ids must be unique")
    return rows


def similar(left, right, threshold):
    """Yield (left id, right id, score) for pairs whose word shingles overlap enough.

    With right=None, compare left with itself. An index of shared shingles avoids
    scoring pairs that have nothing in common.
    """
    same = right is None
    index = defaultdict(list)
    sets = {}
    for row in left if same else right:
        sets[row["id"]] = shingles(row["prompt"])
    if not same:
        for identity, values in sets.items():
            for value in values:
                index[value].append(identity)
    for row in left:
        mine = sets[row["id"]] if same else shingles(row["prompt"])
        shared = Counter(identity for value in mine for identity in index[value])
        for identity, count in sorted(shared.items()):
            score = count / (len(mine) + len(sets[identity]) - count)
            if score >= threshold:
                yield row["id"], identity, round(score, 3)
        if same:
            for value in mine:
                index[value].append(row["id"])


def profile(rows, targets):
    lengths = sorted(len(words(row["prompt"])) for row in rows)
    return {"rows": len(rows), "families": len({row["family"] for row in rows}),
            "by_category": dict(sorted(Counter(row["category"] for row in rows).items())),
            "by_target": dict(sorted(Counter(row["target"] for row in rows).items())),
            "median_words": lengths[len(lengths) // 2], "max_words": lengths[-1],
            "invalid_targets": [row["id"] for row in rows if row["target"] not in targets]}


def duplicates(rows, threshold):
    """Group each later copy under the first row it matches. Conflicting labels are reported apart."""
    by_id = {row["id"]: row for row in rows}
    repeats, conflicts = {}, []
    for later, earlier, score in similar(rows, None, threshold):
        if by_id[later]["target"] != by_id[earlier]["target"]:
            conflicts.append({"rows": [earlier, later], "similarity": score})
        elif later not in repeats and earlier not in repeats:
            repeats[later] = {"row": later, "copy_of": earlier, "similarity": score}
    return list(repeats.values()), conflicts


def leakage(rows, development, threshold):
    families = {row["family"] for row in development}
    leaked = {row["id"]: {"row": row["id"], "matches": row["family"], "kind": "family"}
              for row in rows if row["family"] in families}
    for train, dev, score in similar(rows, development, threshold):
        leaked.setdefault(train, {"row": train, "matches": dev, "kind": "prompt", "similarity": score})
    return list(leaked.values())


def coverage(rows, development, minimum):
    """Compare training examples with the behaviors that development expects."""
    have = Counter((row["category"], row["behavior"]) for row in rows)
    need = sorted({(row["category"], row["behavior"]) for row in development})
    return [{"category": category, "behavior": behavior, "examples": have[category, behavior], "minimum": minimum}
            for category, behavior in need if have[category, behavior] < minimum]


def assess(removed, conflicts, gaps, remaining):
    blockers = []
    if conflicts:
        blockers.append(f"{len(conflicts)} similar pairs carry different labels")
    if gaps:
        blockers.append(f"{len(gaps)} expected behaviors lack examples")
    if not remaining:
        blockers.append("no rows remain")
    return {"ready": not blockers, "blockers": blockers,
            "summary": f"Keep {remaining} rows and remove {len(removed)}. " +
            ("Ready for training review." if not blockers else "Not ready: " + "; ".join(blockers) + ".")}


def clean(data, invalid, repeats, conflicts, leaked, minimum):
    """Decide which rows to remove, then assess what is left."""
    reasons = {row: "invalid target" for row in invalid}
    for item in leaked:
        reasons.setdefault(item["row"], f"{item['kind']} overlap with development")
    gone, promoted = set(reasons), {}
    for item in repeats:
        original = item["copy_of"]
        if item["row"] in gone:
            continue
        if original in gone and original not in promoted:
            promoted[original] = item["row"]  # The first copy replaces a removed original.
        else:
            reasons[item["row"]] = f"copy of {promoted.get(original, original)}"
    kept = [row for row in data["train"] if row["id"] not in reasons]
    conflicts = [item for item in conflicts if not set(item["rows"]) & reasons.keys()]
    gaps = coverage(kept, data["development"], minimum)
    return {"rows": kept, "remove": [{"row": row, "reason": reason} for row, reason in sorted(reasons.items())],
            "assessment": {**assess(reasons, conflicts, gaps, len(kept)), "coverage_gaps": gaps,
                           "conflicts": conflicts}}


def inspect(data, *, threshold=0.7, minimum=3):
    """Run every check in one call and return the cleaned rows with the reasons."""
    rows, development = check_rows(data["train"]), check_rows(data["development"])
    repeats, conflicts = duplicates(rows, threshold)
    return clean(data, profile(rows, data["targets"])["invalid_targets"], repeats, conflicts,
                 leakage(rows, development, threshold), minimum)


def ref(name):
    return {"$ref": name}


GRAPH = {
    "name": "dataset-check", "inputs": {"dataset": "text"},
    "nodes": [
        {"id": "profile", "tool": "dataset_profile", "args": {"dataset": ref("input.dataset")}},
        *({"id": name, "tool": f"dataset_{name}", "after": ["profile"],
           "args": {"dataset": ref("input.dataset"), "digest": ref("profile.digest")}}
          for name in ("duplicates", "leakage")),
        {"id": "assess", "tool": "dataset_assess", "after": ["profile", "duplicates", "leakage"],
         "args": {"dataset": ref("input.dataset"), "digest": ref("profile.digest"),
                  "invalid": ref("profile.invalid"), "repeats": ref("duplicates.repeats"),
                  "conflicts": ref("duplicates.conflicts"), "leaked": ref("leakage.leaked")}},
        {"id": "save-clean", "tool": "dataset_save", "after": ["profile", "assess"], "when": ref("assess.changed"),
         "args": {"dataset": ref("input.dataset"), "digest": ref("profile.digest"),
                  "remove": ref("assess.remove"), "assessment": ref("assess.assessment")}},
    ],
}


def tools(directory, source, version="1", *, threshold=0.7, minimum=3):
    """Register the checks. source(name) returns train rows, development rows and allowed targets."""
    def load(args):
        data = source(args["dataset"])
        check_rows(data["train"])
        check_rows(data["development"])
        core.require("digest" not in args or core.fingerprint(data) == args["digest"],
                     "The dataset changed after it was profiled. Start a new run.")
        return data

    def describe(args, _request):
        data = load(args)
        report = profile(data["train"], data["targets"])
        return {"digest": core.fingerprint(data), "profile": report, "invalid": report["invalid_targets"]}

    def find_duplicates(args, _request):
        repeats, conflicts = duplicates(load(args)["train"], threshold)
        return {"repeats": repeats, "conflicts": conflicts}

    def find_leakage(args, _request):
        data = load(args)
        return {"leaked": leakage(data["train"], data["development"], threshold)}

    def summarize(args, _request):
        result = clean(load(args), args["invalid"], args["repeats"], args["conflicts"], args["leaked"], minimum)
        return {"assessment": result["assessment"], "remove": result["remove"],
                "changed": bool(result["remove"]) and bool(result["rows"])}

    def save(args, request):
        data = load(args)
        removed = {item["row"] for item in args["remove"]}
        rows = [row for row in data["train"] if row["id"] not in removed]
        return {"artifact": publish(directory, f"dataset-{request.key}.json", {
            "source": args["dataset"], "source_digest": args["digest"], "removed": args["remove"],
            "assessment": args["assessment"], "rows": rows})}

    # The thresholds are part of the version, so a run cannot resume under different rules.
    version = f"{version}-{threshold}-{minimum}"
    pinned = {"dataset": "text", "digest": "text"}
    return {
        "dataset_profile": Tool(version, {"dataset": "text"},
                                {"digest": "text", "profile": "object", "invalid": "array"}, describe),
        "dataset_duplicates": Tool(version, pinned, {"repeats": "array", "conflicts": "array"}, find_duplicates),
        "dataset_leakage": Tool(version, pinned, {"leaked": "array"}, find_leakage),
        "dataset_assess": Tool(version, {**pinned, "invalid": "array", "repeats": "array", "conflicts": "array",
                                         "leaked": "array"},
                               {"assessment": "object", "remove": "array", "changed": "boolean"}, summarize),
        "dataset_save": Tool(version, {**pinned, "remove": "array", "assessment": "object"},
                             {"artifact": "text"}, save, effect="write"),
    }


TOPICS = {"billing": ("invoice", "refund", "charge"), "account": ("password", "login", "profile"),
          "technical": ("crash", "error", "install")}
OPENINGS = ("Please help me with", "I have a question about", "Yesterday I noticed a problem with",
            "Can someone explain", "Our team is blocked by")


def example(name):
    """Generated tickets with planted defects. The clean version has none of them."""
    if name not in {"tickets-clean", "tickets-flawed"}:
        raise LookupError("Unknown dataset")

    def rows(phase, openings):
        return [{"id": f"{phase}-{category}-{behavior}-{index}", "family": f"{phase}-{category}-{index}",
                 "category": category, "behavior": behavior, "target": category,
                 "prompt": f"{opening} the {behavior} on workspace {phase} {category} number {index}"}
                for category, behaviors in TOPICS.items() for behavior in behaviors
                for index, opening in enumerate(openings)]

    train, development = rows("train", OPENINGS[:4]), rows("development", OPENINGS[4:])
    if name == "tickets-flawed":
        train = [row for row in train if row["behavior"] != "install"]
        first, second = train[0], train[5]
        train += [{**first, "id": "exact-copy", "prompt": first["prompt"].upper()},
                  {**second, "id": "near-copy", "prompt": second["prompt"] + " today"},
                  {**development[0], "id": "leaked-family"},
                  {**development[1], "id": "leaked-prompt", "family": "train-new"},
                  {**train[9], "id": "bad-target", "family": "train-typo", "target": "biling",
                   "prompt": "Where can I find the login page for my new office"},
                  {**train[13], "id": "conflict", "target": "technical"}]
    return {"train": train, "development": development, "targets": sorted(TOPICS)}
