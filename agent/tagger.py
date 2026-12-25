"""Keyword tagger: decides which sections an item belongs to and whether it is
cinema-tech at all. Claude refines this when rewriting is on; this is the
fallback and a first filter, so it should be fast and predictable.

Edit CATEGORIES to add a section or a keyword.
"""
from __future__ import annotations

import re

# id -> (label shown on the site, short blurb, keyword patterns)
CATEGORIES: dict[str, tuple[str, str, list[str]]] = {
    "imax": ("IMAX", "Laser, GT, 1.43:1, 1.90:1 and the screens that earn the logo.", [
        r"imax", r"1\.43", r"1\.90", r"gt laser", r"15/70", r"commercial laser",
    ]),
    "dolby": ("Dolby Cinema", "Dolby Vision projection, Dolby Cinema rooms and their DCPs.", [
        r"dolby cinema", r"dolby vision", r"dvis\b", r"\bdolby\b",
    ]),
    "led": ("LED Cinema", "Direct-view LED screens: Onyx, true blacks and real HDR.", [
        r"led cinema", r"\bled screen", r"\bonyx\b", r"\bled\b", r"micro ?led", r"direct[- ]view",
    ]),
    "projection": ("Projection & HDR", "Projectors, lasers, nits, contrast and what HDR really means.", [
        r"\bhdr\b", r"projector", r"projection", r"rgb laser", r"\blaser\b", r"\bbarco\b", r"christie",
        r"\bnec\b", r"\bnits?\b", r"foot ?lamberts?", r"\bfl\b", r"contrast", r"\bdci\b", r"\bdcp\b",
        r"lumens?", r"\b4k\b", r"\b2k\b", r"ls4k", r"xenon", r"color volume", r"colour volume",
    ]),
    "sound": ("Sound & Theatre Audio", "Atmos, DTS:X, speakers and how a hall should sound.", [
        r"atmos", r"dts[:\- ]?x", r"auro", r"\bsound\b", r"speakers?", r"subwoofer", r"\baudio\b",
        r"\b7\.1\b", r"\b5\.1\b", r"decibel", r"\bdb\b", r"\bjbl\b", r"\bqsc\b", r"meyer", r"acoustic",
    ]),
    "premium": ("Premium Formats", "4DX, ScreenX, PXL, EPIQ, ICE and other premium large formats.", [
        r"\b4dx\b", r"screenx", r"\bpxl\b", r"p\[xl\]", r"\bepiq\b", r"\bice\b", r"insignia",
        r"\bplf\b", r"premium large format", r"\bluxe\b", r"recliner", r"\bmx4d\b",
    ]),
    "formats": ("Film & Aspect Ratios", "70mm, 35mm, shot-on-film and framing details.", [
        r"70 ?mm", r"35 ?mm", r"aspect ratio", r"\b2\.39", r"\b1\.85", r"expanded aspect",
        r"shot on film", r"celluloid", r"\bframe rate\b", r"\bhfr\b", r"\b48 ?fps", r"\b24 ?fps",
    ]),
    "updates": ("Cinema Updates", "New screens, chains, openings and theatre news.", [
        r"\bpvr\b", r"\binox\b", r"cinepolis", r"miraj", r"\bmall\b", r"opening", r"\blaunch",
        r"\bnew screen", r"coming soon", r"box office", r"\bshowtimes?\b", r"\bbookings?\b",
        r"\bmultiplex", r"\bsingle screen", r"\bauditorium", r"\btheat(er|re)s?\b", r"\bcinemas?\b",
    ]),
}

CATEGORY_IDS = list(CATEGORIES)
_COMPILED = {cid: [re.compile(p, re.I) for p in pats] for cid, (_, _, pats) in CATEGORIES.items()}

# Words that alone never make something cinema-tech (e.g. a movie opinion).
_WEAK = {"updates"}


def score(text: str) -> dict[str, int]:
    return {cid: sum(len(p.findall(text)) for p in pats) for cid, pats in _COMPILED.items()}


def tag(text: str) -> tuple[list[str], bool]:
    """Return (tags ordered by strength, is_cinema_tech)."""
    s = score(text)
    tags = [c for c, n in sorted(s.items(), key=lambda kv: -kv[1]) if n > 0]
    strong = sum(n for c, n in s.items() if c not in _WEAK)
    relevant = strong > 0 or s["updates"] >= 2
    # LED also matches lots of non-cinema talk; only keep it beside other signals.
    if tags == ["led"] and s["led"] == 1 and not re.search(r"led cinema|onyx", text, re.I):
        relevant = False
    if relevant and "updates" in tags and strong >= max(1, s["updates"]):
        tags.remove("updates")
    return tags or ["updates"], relevant
