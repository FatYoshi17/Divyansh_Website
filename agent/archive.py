"""Read an X/Twitter archive and rebuild threads, standalone tweets and replies.

Works with the ZIP that X gives you ("Download an archive of your data") or the
unzipped folder. Only these files are read:
  data/account.js          -> whose archive it is (user id + handle)
  data/tweets.js           -> every tweet (also tweets-part1.js, part2 ... for big archives)
  data/tweets_media/*      -> the photos / videos attached to those tweets
"""
from __future__ import annotations

import html
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


# ---------------------------------------------------------------- file access
class ArchiveSource:
    """Uniform read access to a zip archive or an unzipped folder."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        if not self.path.exists():
            raise FileNotFoundError(f"Archive not found: {self.path}")
        self.zip = zipfile.ZipFile(self.path) if self.path.is_file() else None
        # Archives are sometimes zipped with an extra top-level folder: find "data/".
        names = self._all_names()
        prefix = ""
        for n in names:
            m = re.match(r"^(.*?)data/(account|tweets)[^/]*\.js$", n)
            if m:
                prefix = m.group(1)
                break
        self.prefix = prefix
        self.names = {n[len(prefix):] for n in names if n.startswith(prefix)}

    def _all_names(self) -> list[str]:
        if self.zip:
            return [n for n in self.zip.namelist() if not n.endswith("/")]
        return [p.relative_to(self.path).as_posix() for p in self.path.rglob("*") if p.is_file()]

    def read(self, name: str) -> bytes:
        if self.zip:
            return self.zip.read(self.prefix + name)
        target = (self.path / (self.prefix + name)).resolve()
        if self.path.resolve() not in target.parents:
            raise ValueError(f"Refusing to read outside the archive: {name}")
        return target.read_bytes()

    def list(self, folder: str) -> list[str]:
        folder = folder.rstrip("/") + "/"
        return sorted(n for n in self.names if n.startswith(folder))


def _load_ytd(raw: bytes):
    """X wraps each JSON file as `window.YTD.tweets.part0 = [...]`."""
    text = raw.decode("utf-8-sig")
    return json.loads(text[text.index("=") + 1:].strip().rstrip(";"))


# ---------------------------------------------------------------- data model
@dataclass
class Media:
    kind: str            # photo | video | gif
    remote: str          # URL on pbs.twimg.com / video.twimg.com
    local: str | None    # file name inside data/tweets_media, if the archive has it
    alt: str = ""
    thumb: str = ""      # preview frame for videos


@dataclass
class Tweet:
    id: str
    date: datetime
    text: str
    media: list[Media] = field(default_factory=list)
    reply_to_id: str | None = None
    reply_to_user_id: str | None = None
    reply_to_handle: str | None = None
    quote_url: str | None = None
    links: list[str] = field(default_factory=list)
    likes: int = 0
    retweets: int = 0


@dataclass
class Item:
    """One thing on the website: a thread, a standalone tweet, or a reply."""
    kind: str                       # thread | tweet | reply
    tweets: list[Tweet]
    handle: str
    replying_to: str | None = None  # @handle when the first tweet answers someone else

    @property
    def id(self) -> str:
        return self.tweets[0].id

    @property
    def date(self) -> datetime:
        return self.tweets[0].date

    @property
    def url(self) -> str:
        return f"https://x.com/{self.handle}/status/{self.id}"

    @property
    def full_text(self) -> str:
        return "\n\n".join(t.text for t in self.tweets)


# ---------------------------------------------------------------- parsing
_TCO = re.compile(r"https?://t\.co/\w+")
_LEADING_MENTIONS = re.compile(r"^(?:@\w+\s+)+")


def _clean_text(t: dict) -> tuple[str, list[str], str | None]:
    text = t.get("full_text") or t.get("text") or ""
    ents = t.get("entities") or {}
    media_short = {m.get("url") for m in (t.get("extended_entities") or ents).get("media", [])}
    links, quote = [], None
    for u in ents.get("urls", []):
        short, full = u.get("url"), u.get("expanded_url") or u.get("url")
        if re.search(r"(twitter|x)\.com/\w+/status/\d+", full or ""):
            quote = quote or re.sub(r"^https?://(www\.)?twitter\.com", "https://x.com", full)
            text = text.replace(short, "")
        else:
            links.append(full)
            text = text.replace(short, full)
    for short in media_short:
        if short:
            text = text.replace(short, "")
    text = _TCO.sub("", text)
    if t.get("in_reply_to_status_id_str"):
        text = _LEADING_MENTIONS.sub("", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    return text, links, quote


def _media(t: dict, media_files: dict[str, list[str]]) -> list[Media]:
    out = []
    tid = t["id_str"]
    files = media_files.get(tid, [])
    for m in (t.get("extended_entities") or t.get("entities") or {}).get("media", []):
        mtype = {"animated_gif": "gif"}.get(m.get("type"), m.get("type", "photo"))
        remote = m.get("media_url_https") or m.get("media_url") or ""
        local = None
        if mtype == "photo":
            base = PurePosixPath(remote).name
            local = next((f for f in files if f.endswith("-" + base)), None)
        else:
            variants = (m.get("video_info") or {}).get("variants", [])
            mp4 = [v for v in variants if v.get("content_type") == "video/mp4"]
            if mp4:
                best = max(mp4, key=lambda v: int(v.get("bitrate", 0) or 0))
                remote = best["url"]
                base = PurePosixPath(remote.split("?")[0]).name
                local = next((f for f in files if f.endswith("-" + base)), None)
            local = local or next((f for f in files if f.endswith(".mp4")), None)
        out.append(Media(kind=mtype, remote=remote, local=local, alt=m.get("ext_alt_text") or "",
                         thumb=m.get("media_url_https") or ""))
    return out


def _date(s: str) -> datetime:
    try:
        return datetime.strptime(s, "%a %b %d %H:%M:%S %z %Y")
    except ValueError:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def load_archive(path: str | Path) -> tuple[list[Item], ArchiveSource, dict]:
    src = ArchiveSource(path)

    account = {}
    if "data/account.js" in src.names:
        account = _load_ytd(src.read("data/account.js"))[0]["account"]
    my_id = account.get("accountId", "")
    handle = account.get("username", "unknown")

    raw = []
    tweet_files = [n for n in src.names if re.fullmatch(r"data/tweets?(-part\d+)?\.js", n)]
    if not tweet_files:
        raise ValueError("No data/tweets.js found. Is this an X archive?")
    for name in sorted(tweet_files):
        raw += [r.get("tweet", r) for r in _load_ytd(src.read(name))]

    media_files: dict[str, list[str]] = {}
    for name in src.list("data/tweets_media"):
        fname = PurePosixPath(name).name
        media_files.setdefault(fname.split("-", 1)[0], []).append(fname)

    tweets: dict[str, Tweet] = {}
    for t in raw:
        text = t.get("full_text") or t.get("text") or ""
        if text.startswith("RT @") or t.get("retweeted_status"):
            continue  # plain retweets are not his writing
        clean, links, quote = _clean_text(t)
        tweets[t["id_str"]] = Tweet(
            id=t["id_str"], date=_date(t["created_at"]), text=clean,
            media=_media(t, media_files),
            reply_to_id=t.get("in_reply_to_status_id_str"),
            reply_to_user_id=t.get("in_reply_to_user_id_str"),
            reply_to_handle=t.get("in_reply_to_screen_name"),
            quote_url=quote, links=links,
            likes=int(t.get("favorite_count", 0) or 0),
            retweets=int(t.get("retweet_count", 0) or 0),
        )

    def is_self_reply(tw: Tweet) -> bool:
        if not tw.reply_to_id:
            return False
        if my_id and tw.reply_to_user_id == my_id:
            return True
        return (tw.reply_to_handle or "").lower() == handle.lower()

    # Children map: self-replies whose parent is also in the archive.
    children: dict[str, list[Tweet]] = {}
    for tw in tweets.values():
        if is_self_reply(tw) and tw.reply_to_id in tweets:
            children.setdefault(tw.reply_to_id, []).append(tw)

    items: list[Item] = []
    for tw in tweets.values():
        if is_self_reply(tw) and tw.reply_to_id in tweets:
            continue  # part of a thread; collected from its root
        chain, queue = [], [tw]
        while queue:  # every self-reply below the root, in time order
            cur = queue.pop(0)
            chain.append(cur)
            queue += sorted(children.get(cur.id, []), key=lambda c: c.date)
        chain.sort(key=lambda c: c.date)
        replying_to = None
        if tw.reply_to_id and not is_self_reply(tw):
            replying_to = tw.reply_to_handle
        kind = "thread" if len(chain) > 1 else ("reply" if replying_to else "tweet")
        items.append(Item(kind=kind, tweets=chain, handle=handle, replying_to=replying_to))

    items.sort(key=lambda i: i.date, reverse=True)
    meta = {"handle": handle, "name": account.get("accountDisplayName", handle),
            "tweets_read": len(raw), "own_tweets": len(tweets)}
    return items, src, meta
