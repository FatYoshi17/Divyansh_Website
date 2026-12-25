"""Hand-picked bold / italics / underline, layered onto his exact words.

agent/emphasis.json maps an article id to a list of [style, phrase] pairs:
    "b"  **bold**      the key spec, number or verdict
    "i"  *italics*     film titles, asides
    "u"  __underline__ the one takeaway or warning (rare)
Each phrase must appear word for word in that article. Nothing is ever reworded:
apply() only wraps existing text in markers, and checks that removing the
markers gives back exactly his original text.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SPEC = Path(__file__).with_name("emphasis.json")
MARK = {"b": "**", "i": "*", "u": "__"}
_STRIP = re.compile(r"\*\*|__|(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*])")
_PROTECTED = re.compile(r"https?://\S+|[#@]\w+")


def load() -> dict:
    return json.loads(SPEC.read_text()) if SPEC.is_file() else {}


def strip(text: str) -> str:
    return _STRIP.sub("", text)


def _wrap(body: str, style: str, phrase: str) -> str | None:
    blocked = [(m.start(), m.end()) for m in _PROTECTED.finditer(body)]
    for m in re.finditer(r"(?<![\w*_])" + re.escape(phrase) + r"(?![\w*_])", body):
        if any(a < m.end() and m.start() < b for a, b in blocked):
            continue
        if body[max(0, m.start() - 2):m.start()] in ("**", "__") or body[m.start() - 1:m.start()] == "*":
            continue                                    # already marked
        k = MARK[style]
        return body[:m.start()] + k + phrase + k + body[m.end():]
    return None


def apply(article_id: str, sections: list[dict], spec: dict) -> None:
    """Wrap each phrase's first unmarked occurrence; never change a word."""
    for style, phrase in spec.get(article_id, []):
        for s in sections:
            new = _wrap(s["body"], style, phrase)
            if new is not None:
                s["body"] = new
                break
        else:
            print(f"  emphasis: '{phrase}' not found in {article_id}", file=sys.stderr)
    for s in sections:
        if strip(s["body"]) != strip(s["original"]):
            raise SystemExit(f"emphasis changed the words of {article_id}; fix agent/emphasis.json")
