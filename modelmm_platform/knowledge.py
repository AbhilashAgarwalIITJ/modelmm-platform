"""Namespace-scoped lexical knowledge retrieval with optional linked documents."""
from dataclasses import dataclass
import json
import re
import sqlite3
from typing import Protocol


@dataclass(frozen=True)
class Document:
    id: str
    text: str
    related: tuple[str, ...] = ()


class Knowledge(Protocol):
    def search(self, namespace: str, query: str, limit: int = 4) -> list[Document]: ...


class SqliteKnowledge:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS knowledge(
                namespace TEXT, id TEXT, text TEXT, related TEXT, PRIMARY KEY(namespace,id))""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def replace(self, namespace, documents):
        documents = list(documents)
        if (not namespace or len(documents) > 1000
                or any(not doc.id or not 0 < len(doc.text) <= 4000 for doc in documents)):
            raise ValueError("Invalid knowledge collection")
        with self.connect() as db:
            db.execute("DELETE FROM knowledge WHERE namespace=?", (namespace,))
            db.executemany("INSERT INTO knowledge VALUES (?,?,?,?)",
                           [(namespace, doc.id, doc.text, json.dumps(doc.related)) for doc in documents])

    def search(self, namespace, query, limit=4):
        if not 1 <= limit <= 12 or len(query) > 2000:
            raise ValueError("Retrieval bounds exceeded")
        terms = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
        with self.connect() as db:
            docs = {row[0]: Document(row[0], row[1], tuple(json.loads(row[2])))
                    for row in db.execute("SELECT id,text,related FROM knowledge WHERE namespace=?",
                                          (namespace,))}
        ranked = [(len(terms.intersection(re.findall(r"[a-z0-9]{3,}", doc.text.lower()))), doc.id)
                  for doc in docs.values()]
        matched = [key for count, key in sorted(ranked, key=lambda row: (-row[0], row[1])) if count]
        results = matched[:limit]
        for key in list(results):
            for linked in docs[key].related:
                if linked in docs and linked not in results and len(results) < limit:
                    results.append(linked)
        return [docs[key] for key in results]
