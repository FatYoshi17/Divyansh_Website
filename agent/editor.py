"""Claude as the editor of each article.

Default ("verbatim"): his tweets are published exactly as he wrote them.
Claude only writes the frame around them, in the same language he used:
  - a title and a one-line intro (dek)
  - optional subheadings for long threads
  - which site sections it belongs in, and whether it is cinema tech at all
  - which of his replies under the thread continue its discussion (added word for word)

With polish=True Claude also tightens the wording, keeping language and facts.

Results are cached in agent/cache/, so re-running only pays for new or changed items.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import anthropic

from archive import Item
from tagger import CATEGORIES, CATEGORY_IDS

MODEL = "claude-opus-5-6"
PROMPT_VERSION = "6"
CACHE_DIR = Path(__file__).parent / "cache"

_COMMON = f"""You are the editor of a website that collects an Indian cinema-technology writer's posts from X.

LANGUAGE
- Write everything in the same language and script he used. English stays English, Hinglish stays Hinglish in Roman script, Hindi in Devanagari stays Devanagari. Never translate.

FACTS
- Use only what he wrote. Add no facts, numbers, background, opinions or conclusions of your own.

YOUR OUTPUT
- title: punchy and specific, at most 70 characters, built from what he actually says. Not clickbait, not a question unless he asks one.
- dek: one line, at most 160 characters, that makes a reader want to read on. Sharp, not boring, in his tone.
- sections: one per source tweet, same order, with that tweet's id. heading is a short subheading or "" for none; use headings only when a thread is long enough to need them (about 5+ tweets), at the points where the topic turns.
- tags: the site sections this belongs in, strongest first: {", ".join(f"{c} = {CATEGORIES[c][0]}" for c in CATEGORY_IDS)}.
- is_cinema_tech: true for cinema technology, theatres, screens, formats, sound, projection, or cinema business news. false for pure movie opinions, memes, and unrelated talk.
- reply_ids: from candidate_replies (his own replies to other people, posted after this thread), the ids of those that continue THIS thread's discussion: answers, clarifications, extra specs, corrections. Leave out banter, thanks, jokes, and replies about other topics. [] when none fit or there are no candidates.
"""

VERBATIM = _COMMON + """
IMPORTANT: his tweets are published word for word under your title. Do not rewrite them; body must be "" in every section.
"""

POLISH = _COMMON + """
THE ARTICLE (body of each section)
Turn his tweets into one well-written article, following these rules:
1. Looks as is: keep his structure. Same order, same points, his lists stay lists, his hashtags, @handles, emojis and
   sign-offs stay where they are. It must still read like him, not like a press release.
2. Grammatically correct: fix spelling, grammar, punctuation and capitalisation. Expand shorthand only where it is
   unclear ("alot" -> "a lot", "aswell" -> "as well"); keep slang, Hinglish and his catchphrases as they are.
3. Engaging and creative: smooth the flow between tweets so it reads as one piece, vary sentence openings, tighten
   rambling lines, give it rhythm. Creativity is in how it reads, never in what it says.
4. Original intent remains: keep every fact, number, name, spec, opinion, joke and his edge. Never soften a
   complaint, never add praise, background or conclusions he did not write. If unsure, keep his wording.
5. Formatting, only where it genuinely helps a reader:
   - **bold** for the key spec, number or verdict in a paragraph (a few per article, not every line);
   - *italics* for film titles, emphasis he clearly meant, or asides;
   - __underline__ for the single most important takeaway or warning, at most once or twice per article.
   Use "- " bullets where he listed things. Short paragraphs, separated by a blank line.
Drop thread scaffolding ("A 🧵", "1/", "Thread:") only. A section's body may be "" only for a pure filler tweet.
"""


def _schema(polish: bool) -> dict:
    section = {"tweet_id": {"type": "string"}, "heading": {"type": "string"}, "body": {"type": "string"}}
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "dek": {"type": "string"},
            "is_cinema_tech": {"type": "boolean"},
            "tags": {"type": "array", "items": {"type": "string", "enum": CATEGORY_IDS}},
            "sections": {"type": "array", "items": {
                "type": "object", "properties": section,
                "required": list(section), "additionalProperties": False}},
            "reply_ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "dek", "is_cinema_tech", "tags", "sections", "reply_ids"],
        "additionalProperties": False,
    }


def _payload(item: Item, candidates: list[Item]) -> dict:
    return {
        "kind": item.kind,
        "replying_to": item.replying_to,
        "posted": item.date.date().isoformat(),
        "tweets": [{"id": t.id, "text": t.text, "has_photo_or_video": bool(t.media),
                    "quotes_another_post": bool(t.quote_url)} for t in item.tweets],
        "candidate_replies": [{"id": c.id, "posted": c.date.date().isoformat(),
                               "replying_to": c.replying_to, "text": c.full_text} for c in candidates],
    }


class Editor:
    def __init__(self, model: str = MODEL, polish: bool = False):
        self.model, self.polish = model, polish
        self.system = POLISH if polish else VERBATIM
        self.client = anthropic.Anthropic()
        CACHE_DIR.mkdir(exist_ok=True)

    def ask(self, system: str, content, schema: dict, max_tokens: int = 16000) -> dict:
        """One structured-output request; returns the parsed JSON."""
        last = ""
        for _ in range(2):  # schema_enforcement_failed can succeed on a resend
            r = self.client.beta.messages.create(
                model=self.model, max_tokens=max_tokens, system=system,
                thinking={"type": "adaptive"},
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                messages=[{"role": "user", "content": content}],
            )
            last = r.stop_reason
            if r.stop_reason == "end_turn":
                return json.loads(next(b.text for b in reversed(r.content) if b.type == "text"))
            if r.stop_reason != "schema_enforcement_failed":
                break
        raise RuntimeError(f"no usable answer from Claude (stop_reason={last})")

    def edit(self, item: Item, candidates: list[Item] = ()) -> dict:
        payload = _payload(item, list(candidates))
        key = hashlib.sha256(json.dumps([PROMPT_VERSION, self.model, self.system, payload],
                                        ensure_ascii=False).encode()).hexdigest()[:12]
        cached = CACHE_DIR / f"edit-{item.id}-{key}.json"
        if cached.exists():
            return json.loads(cached.read_text())
        result = self.ask(self.system, "Here is the post:\n\n" + json.dumps(payload, ensure_ascii=False, indent=1),
                          _schema(self.polish))
        result = _align(result, item, self.polish, {c.id for c in candidates})
        cached.write_text(json.dumps(result, ensure_ascii=False, indent=1))
        return result


def _align(result: dict, item: Item, polish: bool, candidate_ids: set[str]) -> dict:
    """One section per tweet, in order (so his photos land in the right place),
    and his own words wherever the text is meant to stay verbatim."""
    given = result.get("sections", [])
    by_id = {s.get("tweet_id"): s for s in given}
    sections = []
    for i, t in enumerate(item.tweets):
        s = by_id.get(t.id) or (given[i] if len(given) == len(item.tweets) else {})
        body = s.get("body", "") if polish and s else t.text
        sections.append({"tweet_id": t.id, "heading": s.get("heading", ""), "body": body})
    result["sections"] = sections
    result["tags"] = [c for c in dict.fromkeys(result.get("tags", [])) if c in CATEGORIES]
    result["reply_ids"] = [r for r in result.get("reply_ids", []) if r in candidate_ids]
    result["polished"] = polish
    return result
