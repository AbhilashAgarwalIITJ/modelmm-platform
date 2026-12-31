"""Working, episodic and semantic memory with scoped retrieval and summaries.

Each store is namespaced, so one tenant's memory never reaches another. Text is
redacted on write. Retrieval ranks by term overlap and recency, and compresses a
long set of notes into a bounded, cited summary for a model's context window.
"""
from dataclasses import dataclass
import json
import math
import re
import sqlite3
import time

import modelmm as core

from .redaction import redact, scrub

KINDS = frozenset({"working", "episodic", "semantic"})
NAMESPACE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")


def terms(text):
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


@dataclass(frozen=True)
class Note:
    id: int
    kind: str
    text: str
    time_ns: int
    tags: tuple


class Memory:
    """SQLite-backed memory for one workspace. Namespaces isolate tenants."""

    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS memory(
                id INTEGER PRIMARY KEY, namespace TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
                tags TEXT NOT NULL, time_ns INTEGER NOT NULL, redactions TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS memory_scope ON memory(namespace, kind)")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def check(namespace, kind):
        core.require(isinstance(namespace, str) and NAMESPACE.fullmatch(namespace), "Invalid namespace")
        core.require(kind in KINDS, "Unknown memory kind")

    def write(self, namespace, kind, text, tags=(), *, limit=200):
        self.check(namespace, kind)
        core.require(isinstance(text, str) and 0 < len(text) <= 8000, "Note text must be 1 to 8000 characters")
        tags = list(tags)
        core.require(all(isinstance(tag, str) and tag.strip() for tag in tags) and len(tags) <= 16, "Invalid tags")
        clean, found = redact(text)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            note = db.execute("INSERT INTO memory(namespace,kind,text,tags,time_ns,redactions) VALUES (?,?,?,?,?,?)",
                              (namespace, kind, clean, core.encode(tags), time.time_ns(),
                               core.encode(found))).lastrowid
            # Working memory is a bounded recency window. Older notes fall out.
            if kind == "working":
                db.execute("""DELETE FROM memory WHERE namespace=? AND kind='working' AND id NOT IN
                    (SELECT id FROM memory WHERE namespace=? AND kind='working' ORDER BY id DESC LIMIT ?)""",
                           (namespace, namespace, limit))
            db.execute("COMMIT")
        return {"id": note, "redactions": found}

    def recall(self, namespace, query, *, kinds=KINDS, limit=5, half_life_hours=72):
        self.check(namespace, next(iter(kinds)))
        core.require(1 <= limit <= 50 and len(query) <= 2000, "Retrieval bounds exceeded")
        wanted = terms(query)
        now = time.time_ns()
        decay = half_life_hours * 3600 * 1e9
        scored = []
        with self.connect() as db:
            rows = db.execute("SELECT * FROM memory WHERE namespace=? AND kind IN (%s)" %
                              ",".join("?" * len(kinds)), (namespace, *sorted(kinds))).fetchall()
        for row in rows:
            overlap = len(wanted & terms(row["text"])) / (len(wanted) or 1)
            recency = 0.5 ** ((now - row["time_ns"]) / decay)
            score = 0.7 * overlap + 0.3 * recency
            if overlap or not wanted:
                scored.append((round(score, 6), row))
        scored.sort(key=lambda item: (-item[0], -item[1]["time_ns"]))
        return [Note(row["id"], row["kind"], row["text"], row["time_ns"], tuple(json.loads(row["tags"])))
                for _, row in scored[:limit]]

    def consolidate(self, namespace, tag, *, keep=20):
        """Fold old episodic notes under a tag into one semantic summary note."""
        self.check(namespace, "episodic")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("""SELECT * FROM memory WHERE namespace=? AND kind='episodic'
                ORDER BY id""", (namespace,)).fetchall()
            tagged = [row for row in rows if tag in json.loads(row["tags"])]
            if len(tagged) <= keep:
                db.execute("COMMIT")
                return None
            old = tagged[:-keep]
            summary = summarize([Note(row["id"], row["kind"], row["text"], row["time_ns"],
                                      tuple(json.loads(row["tags"]))) for row in old])
            note = db.execute("INSERT INTO memory(namespace,kind,text,tags,time_ns,redactions) VALUES "
                              "(?,?,?,?,?,?)", (namespace, "semantic", summary, core.encode([tag, "summary"]),
                                               time.time_ns(), core.encode({}))).lastrowid
            db.executemany("DELETE FROM memory WHERE id=?", [(row["id"],) for row in old])
            db.execute("COMMIT")
        return {"summary": note, "folded": len(old)}


def summarize(notes):
    """A deterministic extractive summary: the most frequent sentences, in order."""
    sentences = []
    for note in notes:
        for piece in re.split(r"(?<=[.!?])\s+", note.text.strip()):
            if piece:
                sentences.append(piece)
    counts = {}
    for sentence in sentences:
        counts[sentence] = counts.get(sentence, 0) + 1
    ranked = sorted(dict.fromkeys(sentences), key=lambda item: (-counts[item], sentences.index(item)))
    chosen, size = [], 0
    for sentence in ranked[:8]:
        if size + len(sentence) > 1200:
            break
        chosen.append(sentence)
        size += len(sentence)
    ordered = sorted(chosen, key=sentences.index)
    return f"Summary of {len(notes)} earlier notes: " + " ".join(ordered)


def compress(notes, budget=1500):
    """Fit retrieved notes into a character budget, newest first, with citations."""
    lines, size, cited = [], 0, []
    for index, note in enumerate(sorted(notes, key=lambda item: -item.time_ns), 1):
        tag = f"M{note.id}"
        line = f"[{tag}] {note.text}"
        if size + len(line) > budget and lines:
            break
        if len(line) > budget:
            line = line[:budget]
        lines.append(line)
        cited.append(tag)
        size += len(line)
    return {"context": "\n".join(lines), "sources": cited, "notes": len(lines)}
