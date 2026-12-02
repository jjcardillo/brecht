# The shared script format (Brecht and the Writer's Room)

Brecht and the Writer's Room are two apps that write the same scripts. Brecht is the script page on its own; the
Writer's Room is the whole research-to-script app, with the same script page inside it. A script started in one opens
in the other because both save it **the same way, in the same files**.

**The one rule:** never change anything on this page in one app without making the same change in the other, in the
same week. Everything else in either app (new pages, new tools, research, scene cards, looks) can change freely.

Written 2 Dec 2026. Both apps matched this page that day.

## Where a script lives

A script is a folder (a "project"). Everything the apps write about the script is under `00_HUB/` inside it, and
every change is committed to that folder's own git history.

| File or folder | What it holds |
|---|---|
| `00_HUB/brief.json` | The project's title (`title`) and one line about it (`logline`). The Writer's Room keeps more here (its brief); Brecht reads only those two and never removes the rest. |
| `00_HUB/script/current.json` | Which draft is current: `{"current": "draft-2"}`. |
| `00_HUB/script/draft-<n>.json` | One draft (see below). Drafts are numbered `draft-1`, `draft-2`…; only files named `draft-*.json` are drafts. |
| `00_HUB/script/history/draft-<n>/<time>.json` | Past versions of that draft: `{at, why, words, scenes, doc, title_page}`. One is kept every 10 minutes while writing, on every Save, and before going back. |
| `06_DRAFTS/_SUPERSEDED/script_versions/` | Versions more than 30 days old, gzipped, with `index.json`. Kept on the Mac only (the folder ignores itself in git). |
| `00_HUB/script/notes.json` | Notes on the script (post-its beside the page): see below. |
| `00_HUB/script/side.json` | The Drawer: `{"items": [...]}`. |
| `00_HUB/script/photos/` | Photos put in the Drawer. |
| `00_HUB/script/goals.json` | Writing goals: `{daily, total, deadline, days: {"2026-12-02": words at the start of that day}}`. |
| `00_HUB/script/settings.json` | `page` ("letter" or "a4"), `scene_numbers`, `contd`, `mode` ("classical", "art", "ensemble", "nonlinear"), `dismissed` (Tips set aside), `languages`. |
| `00_HUB/for_claude.json` | Requests for Claude (notes on the script), and Claude's answers. |

## A draft

`draft-<n>.json`:

```json
{"name": "Draft 2", "made": "2026-12-02T14:10:00", "saved": "2026-12-02T15:31:12", "started": true, "rev": 41,
 "title_page": {"title": "", "by": "Written by", "author": "", "based": "", "contact": "", "draft_date": ""},
 "doc": {"type": "doc", "content": [ ... ]}}
```

- `rev` counts the saves. A page sends the `rev` it read; if the draft was saved since (in the other app, or another
  window), the save is refused and the writer chooses. **Both apps must keep doing this**, or one will write over the
  other.
- `undo_reorder` (Writer's Room only) may be present: the script as it was before "Match the cards' order". Brecht
  leaves it alone.

## The document (`doc`)

The editor's own document (ProseMirror JSON). Each line is a node; its `type` is its kind of line:

`scene_heading`, `action`, `character`, `parenthetical`, `dialogue`, `transition`, `shot`, `act`, `general`,
`centered`, `lyric`, `page_break`, `note`, `section`, `synopsis`. (`note`, `section` and `synopsis` never print.)

- Two speeches side by side: a `dual` node holding two `speech` nodes, each holding `character`, `parenthetical` and
  `dialogue` lines.
- Words can carry the marks `strong` (bold), `em` (italic), `underline`, and `comment` (`{"id": "n…"}`: the words a
  note sits on).
- A `scene_heading` carries `attrs`: `cards` (ids of the Writer's Room scene cards it came from), `pulled` (a snapshot
  of each card as it was when pulled) and `sid`. **Brecht never shows these but must keep them exactly as they are**,
  so the link to the cards survives a visit to Brecht.
- A speech in Spanish: a `parenthetical` "in Spanish" under the name. A scene played in Basque: a `note` straight
  under the heading. Other languages work the same way.

## Notes on the script

`notes.json`: `{"notes": [{id, draft, author, at, on: "words" | "scene" | "draft", quote, text, status: "open" |
"done" | "dismissed" | "next", status_by, status_at, replies: [{author, at, text}], carried_from}]}`.
Note ids look like `n` plus ten hex letters. Nothing is ever deleted. Notes marked `next` (and open ones) come into a
new draft, on the same words.

## The code that must stay the same

These files are the script itself and are kept identical in both apps (apart from comments and the name stamped on
an exported PDF):

| Writer's Room | Brecht |
|---|---|
| `app/static/scripteditor.js` | `brecht/static/scripteditor.js` |
| `app/screenplay.py` (the parts above) | `brecht/screenplay.py` |
| `app/scriptformat.py` | `brecht/scriptformat.py` |
| `app/scriptpdf.py` | `brecht/scriptpdf.py` |
| `app/scriptcheck.py` | `brecht/scriptcheck.py` |
| `app/scriptnotes.py` | `brecht/scriptnotes.py` |

A fix to any of them is made in both. Exports (PDF, Fountain, Final Draft .fdx) must come out the same from both apps.

## Opening a Brecht script in the Writer's Room, and back

- Brecht keeps its scripts in `~/Documents/Brecht/` and its list of script folders in its own `projects.json`. In the
  Writer's Room, add the folder as an existing project; in Brecht, add a Writer's Room project's folder to its
  `projects.json`.
- Both apps can have the same script open; the `rev` check keeps either from writing over the other.
