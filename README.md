# Speaks_Div · cinema tech

A cinematic website of [@Speaks_Div](https://x.com/Speaks_Div)'s threads and posts about
cinema technology, and the agent that builds it from his X data.

- Every **thread** becomes one article, his tweets kept **word for word**.
- Every **standalone post** becomes its own article.
- His **replies inside his own threads** are added to the end of that article, word for word.
  Replies he made on other people's posts are left out.
- Only the **photos and videos he posted** are used, each placed right after the tweet it was attached to.
- Each article shows the **original date and time** it went up on X (Indian time) and links back to it.
- Posts are **auto-tagged** into IMAX, Dolby Cinema, LED Cinema, Projection & HDR, Sound & Theatre Audio,
  Premium Formats, Film & Aspect Ratios and Cinema Updates (`agent/tagger.py`).
- Search, format filters, threads/posts filter, newest/oldest sort.

## How it fits together

```
X archive (.zip)  ─┐
                   ├─► agent/build.py ─► data/archive.db (SQLite) ─► site/data/articles.json ─► site/ (fetches it)
collected posts  ──┘        │
                            └─► site/media/  (his photos and video frames)
```

`data/archive.db` is the source of truth. The site fetches `site/data/articles.json`, which is exported
from the database. To fix a title or hide a post without rebuilding, edit the database and export:

```bash
sqlite3 data/archive.db "UPDATE articles SET title = 'New title' WHERE id = '2133845663267868992';"
sqlite3 data/archive.db "UPDATE articles SET hidden = 1 WHERE id = '...';"   # kept hidden across rebuilds
.venv/bin/python agent/db.py export
```

Tables: `articles`, `posts` (one row per tweet, thread parts and replies), `media`, `categories`,
`article_tags`, `meta`.

## Setup

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

The Claude step (titles, intros and tag checks) needs an API sign-in. Without it, use `--no-claude`.

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

## Build

From his official X archive (Settings → Your account → Download an archive of your data):

```bash
.venv/bin/python agent/build.py ~/Downloads/twitter-2026-xx-xx.zip
```

From the posts collected off his profile (what the site has now: November–December 2026):

```bash
.venv/bin/python agent/collected_to_archive.py collected/posts.json --out collected_archive
.venv/bin/python agent/build.py collected_archive --no-claude --download-media
```

| Option | What it does |
|---|---|
| `--no-claude` | Skip Claude: titles come from his first line, sections stay verbatim |
| `--polish` | Let Claude tighten the wording (off by default: text stays word for word) |
| `--keep-all` | Keep posts even when they are not about cinema tech |
| `--include-other-replies` | Also give his replies on other people's posts their own entries |
| `--download-media` | Save photos that are only on X's image server into `site/media` |
| `--conversations F` | JSON map of thread → his replies inside it (default: `<archive>/conversations.json`) |
| `--model`, `--limit`, `--workers` | Claude model, how many items, parallel requests |

Preview locally:

```bash
python3 -m http.server -d site 8765
```

## Deploy on Vercel (free tier)

1. On vercel.com, sign in with GitHub → **Add New… → Project** → import this repository.
2. Leave the framework as **Other**. `vercel.json` already serves the `site/` folder, with no build step.
3. Deploy. Every push to `main` redeploys automatically.

After rebuilding the data, commit `data/archive.db`, `site/data/articles.json` and `site/media/`, then push.

## Files

| Path | What it is |
|---|---|
| `agent/archive.py` | Reads an X archive (zip or folder), rebuilds threads |
| `agent/tagger.py` | Keyword tagging into sections |
| `agent/editor.py` | Claude as editor: title, intro, tags, which replies belong |
| `agent/build.py` | Runs everything, writes the database and the feed |
| `agent/db.py` | SQLite schema, save/load, `export` and `stats` |
| `agent/collected_to_archive.py` | Turns posts collected from his profile into archive format |
| `site/` | The website: `index.html`, `style.css`, `app.js`, `data/articles.json`, `media/` |
| `vercel.json` | Vercel settings |
