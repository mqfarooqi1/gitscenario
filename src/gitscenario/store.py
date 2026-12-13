"""SQLite FTS5 index over an atlas, for fast offline scenario search."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from gitscenario.bir.models import Atlas, Scenario

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scenario (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, file TEXT NOT NULL, framework TEXT NOT NULL,
  qualname TEXT NOT NULL, line INTEGER NOT NULL, assertions INTEGER NOT NULL,
  exceptions INTEGER NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS scenario_fts USING fts5(
  id UNINDEXED, title, suite, qualname, inputs, assertions, exceptions, subjects, file,
  tokenize = 'unicode61 remove_diacritics 2 tokenchars ''_'''
);
"""

TOKEN = re.compile(r"[\w]+", re.UNICODE)


@dataclass(frozen=True)
class Hit:
    id: str
    title: str
    file: str
    line: int
    framework: str
    score: float


def _doc(sc: Scenario) -> tuple[str, ...]:
    return (
        sc.id,
        sc.title,
        " ".join(sc.suite),
        sc.qualname.replace("_", " ") + " " + sc.qualname,
        " ".join(f"{i.name} {i.value}" for i in sc.inputs),
        " ".join(f"{a.actual} {a.operator} {a.expected or ''}" for a in sc.assertions),
        " ".join(f"{x.exception} {x.match or ''}" for x in sc.exceptions),
        " ".join(sc.subjects),
        sc.file,
    )


def build_index(atlas: Atlas, path: Path) -> None:
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        con.execute("INSERT INTO meta VALUES ('content_hash', ?)", (atlas.content_hash,))
        con.executemany(
            "INSERT INTO scenario VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    s.id,
                    s.title,
                    s.file,
                    s.framework,
                    s.qualname,
                    s.evidence.span.start_line,
                    len(s.assertions),
                    len(s.exceptions),
                )
                for s in atlas.scenarios
            ],
        )
        con.executemany(
            "INSERT INTO scenario_fts VALUES (?,?,?,?,?,?,?,?,?)",
            [_doc(s) for s in atlas.scenarios],
        )
        con.commit()
    finally:
        con.close()


def fts_query(text: str) -> str | None:
    """Turn free text into a safe FTS5 query: every token quoted, prefix-matched, OR-ed.

    User input never reaches FTS5 syntax unescaped, so operators in a query cannot error
    or change meaning; bm25 ranks scenarios matching more tokens first.
    """
    tokens = [t for t in TOKEN.findall(text.lower()) if len(t) > 1 or t.isdigit()]
    if not tokens:
        return None
    return " OR ".join(f'"{t}"*' for t in tokens[:32])


def search(path: Path, query: str, limit: int = 20) -> list[Hit]:
    q = fts_query(query)
    if q is None:
        return []
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        rows = con.execute(
            """SELECT s.id, s.title, s.file, s.line, s.framework,
                      bm25(scenario_fts, 0, 8.0, 3.0, 4.0, 1.0, 2.0, 3.0, 2.0, 1.0) AS score
               FROM scenario_fts JOIN scenario s ON s.id = scenario_fts.id
               WHERE scenario_fts MATCH ? ORDER BY score LIMIT ?""",
            (q, limit),
        ).fetchall()
    finally:
        con.close()
    return [
        Hit(id=r[0], title=r[1], file=r[2], line=r[3], framework=r[4], score=-r[5]) for r in rows
    ]


def index_hash(path: Path) -> str | None:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT value FROM meta WHERE key='content_hash'").fetchone()
    except sqlite3.DatabaseError:
        return None
    finally:
        con.close()
    return str(row[0]) if row else None
