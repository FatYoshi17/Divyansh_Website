"""The agent: X archive in, website out.

    .venv/bin/python agent/build.py path/to/twitter-archive.zip

What it does
  1. reads the archive and rebuilds his threads, standalone tweets and replies
  2. keeps only cinema-tech posts and tags them (IMAX, Dolby Cinema, LED Cinema, ...)
  3. asks Claude for a title, a one-line intro, subheadings and tags for each post,
     and which of his replies under a thread belong in that thread's article
     (Claude edits each article for grammar, flow and formatting while keeping his
     structure and intent; pass --verbatim to publish his tweets word for word)
  4. copies the photos and videos he posted next to the site and saves everything to data/archive.db and exports site/data/articles.json

Every thread becomes one article. Every standalone tweet becomes its own article.
His replies that continue a thread's discussion are added to the end of that
thread's article, word for word. Replies he made on other people's posts are left out.

Options
  --no-claude       skip Claude: titles come from his first line, tags from keywords
  --verbatim        publish his tweets word for word (default: Claude edits them into a
                    grammatical, engaging article with the same structure, facts and intent)
  --keep-all        keep posts even when they are not about cinema tech
  --include-other-replies  also give his replies on other people's posts their own entries
  --conversations F JSON {thread_id: [reply_id, ...]} saying exactly which replies sit under
                    which thread (written by the X collector); used before Claude's judgement
  --download-media  save photos that are only on X's image server into site/media
                    (needed for hosting; archives from X already include them)
  --model ID        Claude model (default claude-opus-5-6)
  --limit N         only the N newest threads/tweets (for a quick test run)
  --workers N       posts sent to Claude at once (default 4)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from archive import Item, load_archive  # noqa: E402
import db
from tagger import CATEGORIES, tag  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
REPLY_WINDOW = timedelta(days=30)   # how long after a thread his replies can still belong to it
MAX_CANDIDATES = 25
_FILLER = re.compile(r"^\s*(a\s*)?🧵\s*$|^\s*thread\s*[:👇⬇️]*\s*$", re.I)


def snowflake_time(tweet_id: str) -> datetime | None:
    """X ids encode their own creation time."""
    try:
        return datetime.fromtimestamp(((int(tweet_id) >> 22) + 1288834974657) / 1000, timezone.utc)
    except (TypeError, ValueError):
        return None


def plain_frame(item: Item, tags: list[str]) -> dict:
    """Title and intro without Claude: his opening line and the next thing he says."""
    lead = item.tweets[0].text.split("\n")[0].strip(" :")
    first = next((t.text for t in item.tweets if t.text and not _FILLER.match(t.text.split("\n")[-1])),
                 item.tweets[0].text)
    if len(item.tweets) > 1 and 8 <= len(lead) <= 70:
        title = lead
        rest = first[len(lead):] if first.startswith(lead) else first
    else:
        sentence = re.split(r"(?<=[.!?])\s|\n", first.strip())[0]
        title = sentence if len(sentence) <= 70 else sentence[:67].rsplit(" ", 1)[0] + "…"
        rest = first[len(sentence):] or first
    dek = re.sub(r"\s+", " ", rest).strip(" .:-&>")
    dek = dek if len(dek) <= 160 else dek[:157].rsplit(" ", 1)[0] + "…"
    return {"title": title, "dek": dek, "tags": tags, "is_cinema_tech": True, "reply_ids": [],
            "sections": [{"tweet_id": t.id, "heading": "", "body": t.text} for t in item.tweets],
            "polished": False}


def reply_candidates(thread: Item, replies: list[Item]) -> list[Item]:
    """His replies to other people that were posted in the weeks after the thread,
    answering something that was itself posted after the thread started."""
    start, end = thread.date, thread.date + REPLY_WINDOW
    out = []
    for r in replies:
        parent_time = snowflake_time(r.tweets[0].reply_to_id or "")
        if start <= r.date <= end and (parent_time is None or parent_time >= start):
            out.append(r)
    out.sort(key=lambda r: r.date)
    return out[:MAX_CANDIDATES]


DOWNLOAD = False  # set by --download-media


def is_placeholder(path: Path) -> bool:
    """X serves a grey "Media not displayed" card for photos taken down (e.g. after a
    copyright report). Spot it so it never shows up as one of his photos."""
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        im = Image.open(path).convert("RGB")
    except Exception:
        return True                                    # unreadable: treat as unusable
    w, h = im.size
    px = list(im.resize((60, max(1, int(60 * h / w)))).getdata())
    grey = sum(1 for r, g, b in px if abs(r - g) < 6 and abs(g - b) < 6 and 215 <= r <= 245) / len(px)
    return grey > 0.8


def _download(url: str, dest: Path) -> bool:
    """Save one image from X's image server (pbs.twimg.com) next to the site.
    Returns False for failures and for X's "media removed" placeholder."""
    if dest.exists():
        if is_placeholder(dest):
            dest.unlink()
            print(f"  removed X placeholder {dest.name} (photo was taken down on X)", file=sys.stderr)
            return False
        return True
    if not re.match(r"^https://pbs\.twimg\.com/", url):
        return False
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CinemaTechArchive/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            dest.write_bytes(r.read())
        if is_placeholder(dest):
            dest.unlink()
            print(f"  skipped {url}: X shows it as removed", file=sys.stderr)
            return False
        return True
    except Exception as e:
        print(f"  could not download {url}: {e}", file=sys.stderr)
        return False


def media_for(item: Item, src, media_dir: Path) -> dict[str, list[dict]]:
    out = {}
    for t in item.tweets:
        lst = []
        for i, m in enumerate(t.media):
            if m.local:
                dest = media_dir / m.local
                if not dest.exists():
                    dest.write_bytes(src.read(f"data/tweets_media/{m.local}"))
                lst.append({"kind": m.kind, "src": f"media/{m.local}", "alt": m.alt})
            elif m.kind == "photo" and m.remote:
                name = f"{t.id}-{Path(m.remote.split('?')[0]).name}"
                if DOWNLOAD:
                    # Local copies only: a photo that can't be saved (or was taken down) is left out.
                    if _download(m.remote.split("?")[0] + "?name=medium", media_dir / name):
                        lst.append({"kind": "photo", "src": f"media/{name}", "alt": m.alt})
                else:
                    lst.append({"kind": "photo", "src": m.remote, "alt": m.alt})
            elif m.kind in ("video", "gif"):
                # Videos stay on X: show the preview frame and link to the post.
                thumb = next((x for x in [m.thumb] if x), "")
                name = f"{t.id}-{i}-poster.jpg"
                if thumb and DOWNLOAD:
                    ok = _download(thumb.split("?")[0] + "?name=medium", media_dir / name)
                    thumb = f"media/{name}" if ok else ""      # never fall back to X
                lst.append({"kind": "video", "poster": thumb, "href": f"https://x.com/{item.handle}/status/{t.id}",
                            "src": m.remote if not DOWNLOAD else "", "alt": m.alt})
        out[t.id] = lst
    return out


def run_parallel(fn, items, workers, label):
    results = {}
    if not items:
        return results
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(fn, it): it for it in items}
        for n, fut in enumerate(as_completed(futs), 1):
            it = futs[fut]
            try:
                results[it.id] = fut.result()
                print(f"  {label} {n}/{len(futs)}: {results[it.id]['title']}")
            except Exception as e:  # keep going with his own words as the article
                print(f"  {label} {n}/{len(futs)}: Claude failed for {it.url} ({e}); using plain title",
                      file=sys.stderr)
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive")
    ap.add_argument("--no-claude", action="store_true")
    ap.add_argument("--verbatim", action="store_true")
    ap.add_argument("--keep-all", action="store_true")
    ap.add_argument("--include-other-replies", action="store_true")
    ap.add_argument("--download-media", action="store_true")
    ap.add_argument("--conversations")
    ap.add_argument("--model")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    global DOWNLOAD
    DOWNLOAD = args.download_media
    items, src, meta = load_archive(args.archive)
    threads = [i for i in items if i.kind == "thread"]
    singles = [i for i in items if i.kind == "tweet"]
    replies = [i for i in items if i.kind == "reply"]
    print(f"Read {meta['tweets_read']} tweets by @{meta['handle']}: {len(threads)} threads, "
          f"{len(singles)} standalone tweets, {len(replies)} replies")

    kw = {i.id: tag(i.full_text) for i in items}
    keep = lambda i: args.keep_all or kw[i.id][1]  # noqa: E731

    # Exact thread -> replies map, if the collector wrote one.
    exact: dict[str, list[str]] = {}
    conv = Path(args.conversations) if args.conversations else Path(args.archive) / "conversations.json"
    if conv.is_file():
        exact = {k: list(v) for k, v in json.loads(conv.read_text()).items()}
        print(f"Using {conv.name}: replies mapped for {len(exact)} threads")
    exact_ids = {r for v in exact.values() for r in v}

    main_items = [i for i in threads + singles if keep(i)]
    main_items.sort(key=lambda i: i.date, reverse=True)
    if args.limit:
        main_items = main_items[: args.limit]
    print(f"{len(main_items)} threads/tweets look like cinema tech")

    # 1) threads and tweets
    frames: dict[str, dict] = {}
    candidates = {t.id: [r for r in reply_candidates(t, replies) if r.id not in exact_ids]
                  for t in main_items if t.kind == "thread"}
    if not args.no_claude:
        from editor import MODEL, Editor
        ed = Editor(args.model or MODEL, polish=not args.verbatim)
        frames = run_parallel(lambda it: ed.edit(it, candidates.get(it.id, [])), main_items, args.workers, "post")
    for it in main_items:
        frames.setdefault(it.id, plain_frame(it, kw[it.id][0]))

    # 2) attach his replies to threads: exact map first, then Claude's picks (closest thread wins)
    by_id = {i.id: i for i in items}
    attached: dict[str, list[Item]] = {}
    taken: set[str] = set()
    for tid, rids in exact.items():
        attached[tid] = [by_id[r] for r in rids if r in by_id]
        taken.update(rids)
    for it in sorted(main_items, key=lambda i: i.date, reverse=True):
        for rid in frames[it.id].get("reply_ids", []):
            if rid not in taken and rid in by_id:
                attached.setdefault(it.id, []).append(by_id[rid])
                taken.add(rid)

    # 3) replies on other people's posts are left out unless asked for
    loose = [r for r in replies if r.id not in taken and keep(r)] if args.include_other_replies else []
    if args.limit:
        loose = loose[: args.limit]
    if loose and not args.no_claude:
        frames |= run_parallel(lambda it: ed.edit(it, []), loose, args.workers, "reply")
    for r in loose:
        frames.setdefault(r.id, plain_frame(r, kw[r.id][0]))

    # 4) write the site data
    media_dir = SITE / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    articles = []
    for it in main_items + loose:
        f = frames[it.id]
        if f.get("is_cinema_tech") is False and not args.keep_all:
            continue
        media = media_for(it, src, media_dir)
        sections = [{
            "tweet_id": t.id, "url": f"https://x.com/{it.handle}/status/{t.id}", "date": t.date.isoformat(),
            "heading": s.get("heading", ""), "body": s.get("body", t.text), "original": t.text,
            "media": media.get(t.id, []), "quote_url": t.quote_url,
        } for s, t in zip(f["sections"], it.tweets)]
        reps = []
        for r in sorted(attached.get(it.id, []), key=lambda r: r.date):
            rm = media_for(r, src, media_dir)
            for t in r.tweets:
                reps.append({"tweet_id": t.id, "url": f"https://x.com/{it.handle}/status/{t.id}",
                             "date": t.date.isoformat(), "replying_to": r.replying_to, "body": t.text,
                             "media": rm.get(t.id, []), "quote_url": t.quote_url})
        words = sum(len(s["body"].split()) for s in sections) + sum(len(r["body"].split()) for r in reps)
        articles.append({
            "id": it.id, "kind": it.kind, "url": it.url, "date": it.date.isoformat(),
            "replying_to": it.replying_to, "title": f["title"], "dek": f.get("dek", ""),
            "tags": f.get("tags") or kw[it.id][0], "polished": f.get("polished", False),
            "tweet_count": len(it.tweets), "likes": sum(t.likes for t in it.tweets),
            "read_min": max(1, round(words / 220)), "sections": sections, "replies": reps,
        })

    data = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "author": {"handle": meta["handle"], "name": meta["name"]},
        "categories": [{"id": c, "label": v[0], "blurb": v[1]} for c, v in CATEGORIES.items()],
        "articles": articles,
    }
    db.save(data)
    n = db.export()
    n_rep = sum(len(a["replies"]) for a in articles)
    print(f"Saved {len(articles)} articles ({n_rep} replies attached to threads) to data/archive.db")
    print(f"Exported {n} to site/data/articles.json. Preview: python3 -m http.server -d site 8765")


if __name__ == "__main__":
    main()
