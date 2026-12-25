"""Turn posts collected from his X profile page into X's archive format,
so agent/build.py can treat them exactly like a downloaded archive.

    python agent/collected_to_archive.py collected/*.json --out collected_archive

Each input file is a JSON list of posts as gathered by the browser collector:
  {id, ms, text, range, conv, reply_to, reply_to_user, reply_to_sn,
   urls:[{url, expanded_url}], media:[{type, id_str, media_url_https, url, alt, variants}],
   quote, likes, rts}
Writes data/account.js, data/tweets.js and conversations.json
({thread_id: [ids of his replies under that thread]}).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ACCOUNT = {"accountId": "780417917288448000", "username": "Speaks_Div", "accountDisplayName": "Divyansh"}


def to_tweet(p: dict) -> dict:
    created = datetime.fromtimestamp(p["ms"] / 1000, timezone.utc).strftime("%a %b %d %H:%M:%S +0000 %Y")
    urls = [u for u in p.get("urls", []) if u.get("url")]
    if p.get("quote"):
        urls.append({"url": "", "expanded_url": p["quote"]})
    media = []
    for m in p.get("media", []):
        item = {"id_str": m.get("id_str"), "media_url_https": m.get("media_url_https"), "url": m.get("url"),
                "type": m.get("type", "photo"), "ext_alt_text": m.get("alt") or None}
        if m.get("variants"):
            item["video_info"] = {"variants": m["variants"]}
        media.append(item)
    t = {
        "id_str": p["id"], "id": p["id"], "created_at": created, "full_text": p.get("text", ""),
        "display_text_range": [str(x) for x in (p.get("range") or [0, len(p.get("text", ""))])],
        "favorite_count": str(p.get("likes", 0)), "retweet_count": str(p.get("rts", 0)),
        "entities": {"urls": urls, "user_mentions": [], "hashtags": []},
        "conversation_id_str": p.get("conv"),
    }
    if media:
        t["entities"]["media"] = media
        t["extended_entities"] = {"media": media}
    if p.get("reply_to"):
        t.update({"in_reply_to_status_id_str": p["reply_to"], "in_reply_to_user_id_str": p.get("reply_to_user"),
                  "in_reply_to_screen_name": p.get("reply_to_sn")})
    return {"tweet": t}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", default="collected_archive")
    args = ap.parse_args()

    posts: dict[str, dict] = {}
    for f in args.inputs:
        for p in json.loads(Path(f).read_text()):
            posts[p["id"]] = posts.get(p["id"], {}) | p
    me = ACCOUNT["accountId"]

    # A thread = his tweets in one conversation that answer himself.
    # Replies under it = his tweets in that conversation that answer someone else.
    by_conv: dict[str, list[dict]] = {}
    for p in posts.values():
        if p.get("conv"):
            by_conv.setdefault(p["conv"], []).append(p)
    conversations = {}
    for conv, ps in by_conv.items():
        root = posts.get(conv)
        if not root or root.get("reply_to"):
            continue  # conversation started by someone else: not his thread
        replies = [p["id"] for p in ps if p["id"] != conv and p.get("reply_to_user") and p["reply_to_user"] != me]
        if replies:
            conversations[conv] = sorted(replies)

    out = Path(args.out)
    (out / "data").mkdir(parents=True, exist_ok=True)
    rows = [to_tweet(p) for p in sorted(posts.values(), key=lambda p: p["ms"])]
    (out / "data" / "tweets.js").write_text("window.YTD.tweets.part0 = " + json.dumps(rows, ensure_ascii=False, indent=1))
    (out / "data" / "account.js").write_text("window.YTD.account.part0 = " + json.dumps([{"account": ACCOUNT}], indent=1))
    (out / "conversations.json").write_text(json.dumps(conversations, indent=1))
    print(f"{len(rows)} posts -> {out}/data/tweets.js; replies under {len(conversations)} of his threads")


if __name__ == "__main__":
    main()
