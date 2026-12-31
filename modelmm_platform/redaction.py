"""Deterministic redaction of common personal identifiers.

Pattern-based masking lowers exposure of obvious identifiers in text that is
stored, retrieved or sent to a model. It is not a complete privacy control: it
misses names, addresses, paraphrased identifiers and anything out of pattern.
"""
import re

PATTERNS = (
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("ipv4", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("card", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("phone", re.compile(r"(?<!\w)\+?\d[\d -]{8,}\d(?!\w)")),
    ("secret", re.compile(r"\b(?:sk|key|token|bearer)[-_][A-Za-z0-9]{12,}\b", re.I)),
)


def redact(text):
    """Return the text with identifiers masked, and a sorted count by kind."""
    if not isinstance(text, str):
        return text, {}
    found = {}
    for name, pattern in PATTERNS:
        def replace(match, name=name):
            found[name] = found.get(name, 0) + 1
            return f"[{name}]"
        text = pattern.sub(replace, text)
    return text, dict(sorted(found.items()))


def scrub(value):
    """Redact every string inside a nested structure. Returns the value and total counts."""
    totals = {}

    def walk(node):
        if isinstance(node, str):
            clean, found = redact(node)
            for key, count in found.items():
                totals[key] = totals.get(key, 0) + count
            return clean
        if isinstance(node, dict):
            return {key: walk(item) for key, item in node.items()}
        if isinstance(node, list):
            return [walk(item) for item in node]
        return node

    return walk(value), dict(sorted(totals.items()))
