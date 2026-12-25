"""SQLite store for the site, and the JSON feed the site fetches.

data/archive.db is the source of truth. build.py fills it; `export` turns it into
site/data/articles.json. Fix a title or a tag in the database, run export, and
the site picks it up without re-reading the X archive.

    python agent/db.py export            # archive.db -> site/data/articles.json
    python agent/db.py stats             # quick counts
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "archive.db"
FEED = ROOT / "site" / "data" / "articles.json"

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS categories (
  id TEXT PRIMARY KEY, label TEXT NOT NULL, blurb TEXT NOT NULL, position INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS articles (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('thread','tweet','reply')),
  url TEXT NOT NULL, date TEXT NOT NULL, replying_to TEXT, title TEXT NOT NULL, dek TEXT NOT NULL,
  polished INTEGER NOT NULL DEFAULT 0, tweet_count INTEGER NOT NULL, likes INTEGER NOT NULL DEFAULT 0,
  read_min INTEGER NOT NULL, hidden INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS articles_date ON articles(date);
CREATE TABLE IF NOT EXISTS article_tags (
  article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  category_id TEXT NOT NULL REFERENCES categories(id), position INTEGER NOT NULL,
  PRIMARY KEY (article_id, category_id));
CREATE TABLE IF NOT EXISTS posts (            -- one row per tweet: thread parts and replies
  tweet_id TEXT PRIMARY KEY, article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('section','reply')), position INTEGER NOT NULL,
  url TEXT NOT NULL, date TEXT NOT NULL, replying_to TEXT, heading TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL, original TEXT NOT NULL, quote_url TEXT);
CREATE TABLE IF NOT EXISTS media (
  tweet_id TEXT NOT NULL REFERENCES posts(tweet_id) ON DELETE CASCADE, position INTEGER NOT NULL,
  kind TEXT NOT NULL, src TEXT NOT NULL DEFAULT '', poster TEXT, href TEXT, alt TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (tweet_id, position));
"""


def connect(path: Path = DB) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def save(data: dict, path: Path = DB) -> None:
    """Replace the database contents with one build's output (keeps rows marked hidden hidden)."""
    con = connect(path)
    with con:
        hidden = {r[0] for r in con.execute("SELECT id FROM articles WHERE hidden = 1")}
        for t in ("media", "posts", "article_tags", "articles", "categories", "meta"):
            con.execute(f"DELETE FROM {t}")
        con.executemany("INSERT INTO meta VALUES (?, ?)", [
            ("generated", data["generated"]), ("handle", data["author"]["handle"]), ("name", data["author"]["name"])])
        con.executemany("INSERT INTO categories VALUES (?, ?, ?, ?)",
                        [(c["id"], c["label"], c["blurb"], i) for i, c in enumerate(data["categories"])])
        for a in data["articles"]:
            con.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                a["id"], a["kind"], a["url"], a["date"], a.get("replying_to"), a["title"], a["dek"],
                int(a.get("polished", False)), a["tweet_count"], a.get("likes", 0), a["read_min"], int(a["id"] in hidden)))
            con.executemany("INSERT INTO article_tags VALUES (?, ?, ?)", [(a["id"], t, i) for i, t in enumerate(a["tags"])])
            rows = [("section", i, s) for i, s in enumerate(a["sections"])] + [("reply", i, r) for i, r in enumerate(a.get("replies", []))]
            for role, i, p in rows:
                con.execute("INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    p["tweet_id"], a["id"], role, i, p["url"], p["date"], p.get("replying_to"),
                    p.get("heading", ""), p["body"], p.get("original", p["body"]), p.get("quote_url")))
                con.executemany("INSERT OR IGNORE INTO media VALUES (?,?,?,?,?,?,?)", [
                    (p["tweet_id"], j, m["kind"], m.get("src", ""), m.get("poster"), m.get("href"), m.get("alt", ""))
                    for j, m in enumerate(p.get("media", []))])
    con.close()


def load(path: Path = DB) -> dict:
    """Read the database back into the feed shape the site expects."""
    con = connect(path)
    meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
    cats = [dict(r) for r in con.execute("SELECT id, label, blurb FROM categories ORDER BY position")]
    tags: dict[str, list[str]] = {}
    for r in con.execute("SELECT article_id, category_id FROM article_tags ORDER BY article_id, position"):
        tags.setdefault(r[0], []).append(r[1])
    media: dict[str, list[dict]] = {}
    for r in con.execute("SELECT * FROM media ORDER BY tweet_id, position"):
        m = {"kind": r["kind"], "src": r["src"], "alt": r["alt"]}
        if r["poster"]: m["poster"] = r["poster"]
        if r["href"]: m["href"] = r["href"]
        media.setdefault(r["tweet_id"], []).append(m)
    posts: dict[str, dict[str, list]] = {}
    for r in con.execute("SELECT * FROM posts ORDER BY article_id, role, position"):
        p = {"tweet_id": r["tweet_id"], "url": r["url"], "date": r["date"], "body": r["body"],
             "media": media.get(r["tweet_id"], []), "quote_url": r["quote_url"]}
        if r["role"] == "section":
            p.update(heading=r["heading"], original=r["original"])
        else:
            p["replying_to"] = r["replying_to"]
        posts.setdefault(r["article_id"], {"section": [], "reply": []})[r["role"]].append(p)
    arts = []
    for r in con.execute("SELECT * FROM articles WHERE hidden = 0 ORDER BY date DESC"):
        p = posts.get(r["id"], {"section": [], "reply": []})
        arts.append({"id": r["id"], "kind": r["kind"], "url": r["url"], "date": r["date"], "replying_to": r["replying_to"],
                     "title": r["title"], "dek": r["dek"], "tags": tags.get(r["id"], []), "polished": bool(r["polished"]),
                     "tweet_count": r["tweet_count"], "likes": r["likes"], "read_min": r["read_min"],
                     "sections": p["section"], "replies": p["reply"]})
    con.close()
    return {"generated": meta.get("generated") or datetime.now(timezone.utc).isoformat(),
            "author": {"handle": meta.get("handle", ""), "name": meta.get("name", "")},
            "categories": cats, "articles": arts}


def export(path: Path = DB, feed: Path = FEED) -> int:
    data = load(path)
    feed.parent.mkdir(parents=True, exist_ok=True)
    feed.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return len(data["articles"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["export", "stats"])
    ap.add_argument("--db", type=Path, default=DB)
    args = ap.parse_args()
    if args.command == "export":
        print(f"Exported {export(args.db)} articles to {FEED.relative_to(ROOT)}")
    else:
        con = connect(args.db)
        for t in ("articles", "posts", "media", "article_tags"):
            print(f"{t:13} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")
        print("hidden       ", con.execute("SELECT COUNT(*) FROM articles WHERE hidden=1").fetchone()[0])
