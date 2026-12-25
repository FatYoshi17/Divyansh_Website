"""Keyword tagger: decides which sections a post belongs to and whether it is
cinema-tech at all. Claude refines this when it runs; this is the fallback and a
first filter, so it should be fast and predictable.

Context matters: "Dolby Vision", "HDR", "4K" and "5.1" mean one thing in a
theatre and another on JioHotstar or a 4K Blu-ray. A post about a home release
leads with Home & Streaming and keeps a cinema section only when it also talks
about theatres. Each post gets at most three sections, strongest first.

Edit CATEGORIES to add a section or a keyword. Patterns are case-insensitive
unless they start with (?-i: ... ).
"""
from __future__ import annotations

import re

# id -> (label shown on the site, short blurb, keyword patterns)
CATEGORIES: dict[str, tuple[str, str, list[str]]] = {
    "imax": ("IMAX", "Laser, GT, CoLa, 1.43 and 1.90, IMAX 70mm, and which IMAX is worth the trip.", [
        r"imax", r"\b1\.43", r"\b1\.90", r"gt laser", r"laser ?xt", r"15/70", r"commercial laser", r"\bcola\b",
    ]),
    "plf": ("Premium Formats", "Dolby Cinema, LED and Onyx, ScreenX, 4DX, PXL, EPIQ and ICE: what each one really gives you.", [
        r"dolby cinema", r"(?-i:\bDCs?\b)", r"dolby vision (?:projection|projector|laser|cinema|dcp)", r"\bonyx\b",
        r"led cinema", r"\bled screens?", r"micro ?led", r"direct[- ]view", r"\bvolt led\b", r"\bscreenx\b", r"\b4dx\b",
        r"\bpxl\b", r"p\[xl\]", r"\bepiq\b", r"\bice\b", r"insignia", r"\bplf\b", r"premium (?:large )?formats?",
        r"\bluxe\b", r"\bmx4d\b", r"\bbigpix\b", r"infinity ?vision",
    ]),
    "picture": ("Picture & Projection", "Projectors, lasers, HDR, brightness, 3D and why some shows look washed out.", [
        r"projector", r"projection", r"rgb laser", r"\blaser\b", r"\bbarco\b", r"christie", r"\bnec\b", r"\bnits?\b",
        r"foot ?lamberts?", r"(?-i:\bfL\b)", r"contrast", r"\bdci\b", r"lumens?", r"ls4k", r"xenon", r"colou?r volume",
        r"\bhdr\d?\b", r"\b4k\b", r"\b2k\b", r"\b3d\b", r"reald", r"brightness", r"\bdimm?(?:er|ed)?\b",
        r"washed[- ]out", r"black levels?", r"dark scenes", r"hdr\d? (?:2d |3d )?dcp",
    ]),
    "sound": ("Sound", "Atmos, DTS:X, AuroMax, IMAX 12-channel and how a hall should sound.", [
        r"atmos", r"dts[:\- ]?x", r"\bdts\b", r"auro ?max", r"auro ?3d", r"\bauro\b", r"sound (?:system|design|mix|quality)",
        r"sounding", r"\baudio\b", r"speakers?", r"subwoofer", r"\b7\.1\b", r"\b5\.1\b", r"(?-i:\bIAB\b)", r"\b12 ?ch\b",
        r"\b5 ?ch\b", r"decibel", r"\bjbl\b", r"\bqsc\b", r"meyer", r"acoustic", r"surround", r"\bbass\b", r"\bamps?\b",
        r"\bloud\b",
    ]),
    "framing": ("Aspect Ratios & Film", "Scope vs flat, expanding ratios, containers, 70mm and shot-on-film.", [
        r"aspect ratio", r"\b2\.39", r"\b1\.85", r"\b2\.2:1", r"\b2:1\b", r"\b1\.78", r"\b1\.33", r"\bscope\b",
        r"\bflat\b", r"\bexpand(?:ed|s)?\b", r"container", r"open matte", r"\b70 ?mm", r"\b65 ?mm", r"\b35 ?mm",
        r"\b16 ?mm", r"shot on film", r"celluloid", r"film camera", r"frame rate", r"\bhfr\b", r"\b\d\d ?fps\b",
        r"\bf-190\b", r"\b1\.43", r"\b1\.90",
    ]),
    "release": ("Release Watch", "DCP updates, CBFC runtimes, release dates, re-releases and paid previews.", [
        r"dcp ?updates?", r"dcp deliver", r"dedicated dcp", r"(?:received|receiving|getting) .{0,25}dcp", r"\bkdm\b", r"\bcbfc\b", r"certified (?:by cbfc|u\b|ua|a\b)", r"cbfc[- ]certified", r"\bruntime\b", r"release date",
        r"re-?releas", r"day (?:&|and) date", r"paid previews?", r"\bpremieres?\b", r"snippet", r"hits cinemas",
        r"changing dates", r"postponed", r"\bu/?a ?\d+", r"\brated\b",
    ]),
    "theatres": ("Theatres & Chains", "New multiplexes, openings, closures, ticket prices, bookings and collectibles.", [
        r"\bpvr\b", r"\binox\b", r"cinepolis", r"miraj", r"cinemagic", r"\bmall\b", r"\bopen(?:s|ing)\b", r"\blaunch",
        r"new (?:screen|multiplex|audi)", r"\bmultiplex", r"single screen", r"\baudis?\b", r"\bauditoriums?\b",
        r"box office", r"\bbookings?\b", r"\btickets?\b", r"₹ ?\d", r"\bpric(?:e|es|ing)\b", r"popcorn bucket",
        r"collectible", r"\bposters?\b", r"closing down", r"housefull", r"sold out", r"\bshowtimes?\b", r"\bbms\b",
        r"district",
    ]),
    "home": ("Home & Streaming", "OTT releases, 4K Blu-rays, bitrates and how films look at home.", [
        r"jio ?hotstar", r"\bhotstar\b", r"netflix", r"prime video", r"\bzee5\b", r"sony ?liv", r"apple ?tv",
        r"disney\+", r"sony pictures core", r"\bott\b", r"\bpvod\b", r"digital(?:ly)? (?:release|available)",
        r"release digitally", r"blu-?ray", r"\buhd\b", r"streaming", r"\bmbps\b", r"bitrate", r"\bremux\b",
        r"web-?dl", r"profile [578]\b", r"\bhdr10\+?", r"\bhevc\b", r"\bav1\b", r"purestream", r"home media",
        r"\boled\b", r"in-game", r"\bat home\b", r"\bon (?:my|your) tv\b",
    ]),
    "reports": ("Show Reports", "First-hand notes from his own shows: what worked and what didn't.", [
        r"(?-i:\bNW\b)", r"\bjust watched\b", r"\bwatched\b", r"\bi loved it\b", r"\bmy (?:show|seat|experience)",
        r"\bseated\b", r"\bmy most\b", r"tech review", r"in my show", r"\bdone with\b", r"\binterval\b",
    ]),
}

CATEGORY_IDS = list(CATEGORIES)
_COMPILED = {cid: [re.compile(p, re.I) for p in pats] for cid, (_, _, pats) in CATEGORIES.items()}

# Sections that alone never make something cinema-tech (a ticket price or a movie opinion).
_WEAK = {"theatres", "reports"}
# Talk of an actual theatre: cinema sections stay even in a post about a home release.
_THEATRE = re.compile(r"\b(?:theat(?:er|re)s?|cinemas?|auditoriums?|audis?|multiplex|pvr|inox|cinepolis|"
                      r"dolby cinema|dcps?|projector|in halls?|screens? \d)\b", re.I)
# In a home-release post these describe the stream or the disc, not a cinema.
_HOME_DEMOTES = {"plf", "picture", "sound", "theatres", "reports"}
MAX_TAGS = 3
# Not cinema: video games and the like, unless the post is also about a theatre.
_OFF_TOPIC = re.compile(r"\bgta ?(?:vi|6|v)\b|\bps5\b|\bxbox\b|\bgameplay\b|in-game|side missions|\bplayed day 1\b", re.I)


def score(text: str) -> dict[str, int]:
    return {cid: sum(len(p.findall(text)) for p in pats) for cid, pats in _COMPILED.items()}


def tag(text: str) -> tuple[list[str], bool]:
    """Return (tags ordered by strength, is_cinema_tech)."""
    s = score(text)
    in_theatre = bool(_THEATRE.search(text))
    if s["home"] and not in_theatre:
        for c in _HOME_DEMOTES:
            s[c] = 0
    if s["home"] >= 2 or (s["home"] and not in_theatre):
        s["home"] += 100                          # a home release leads with Home & Streaming
    if re.search(r"#?dcp ?update", text, re.I):
        s["release"] += 50                        # his #DCPUpdate posts lead with Release Watch
    order = {c: i for i, c in enumerate(CATEGORY_IDS)}
    tags = [c for c, n in sorted(s.items(), key=lambda kv: (-kv[1], order[kv[0]])) if n > 0]
    strong = sum(n for c, n in s.items() if c not in _WEAK)
    relevant = strong > 0 or s["theatres"] >= 2
    if tags and tags[0] == "home" and s["home"] < 102 and strong - s["home"] == 0:
        relevant = False                          # one passing mention of OTT is not a post about home releases
    if _OFF_TOPIC.search(text) and not in_theatre:
        relevant = False
    # Weak sections go last, and only when there is room.
    tags = [t for t in tags if t not in _WEAK] + [t for t in tags if t in _WEAK]
    return (tags or ["theatres"])[:MAX_TAGS], relevant
