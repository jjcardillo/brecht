# Brecht.

A screenwriting app for the Mac. One page, the script: write in industry format, keep notes beside the page, and
export clean files for production.

- **The page:** scene headings, action, character cues, dialogue, parentheticals and transitions, with Tab and
  Enter moving between them, as in Final Draft or Beat. Speeches side by side, find and replace, bold, italic and
  underline, page count and (MORE)/(CONT'D) as they will print.
- **Drafts:** save as a new draft at any time; every draft keeps a history of past versions you can read and go
  back to.
- **Notes on the script:** sticky notes beside the page, on some words, a scene or the whole draft. Each writer has
  their own colour. Reply, mark done, dismiss, or keep a note for the next draft.
- **The Drawer:** sticky notes and photos to look at while writing.
- **Tips:** the checks a machine can make (long speeches, scene lengths, format slips), the script in numbers, and a
  way to ask Claude for notes or to read the draft through one storytelling method (McKee, Field, Snyder, and others).
- **Export and import:** PDF (Courier 12, US Letter or A4), Fountain (Beat, Highland, Slugline) and Final Draft
  (.fdx). Import takes Fountain, Final Draft or plain text.
- **Goals:** a daily word goal, and a total with a deadline.
- **Looks:** Standard and four Blue Sheep looks, including a night one.

## Run it

Needs macOS and [uv](https://docs.astral.sh/uv/).

```bash
./run.sh
```

It opens at http://localhost:8770. The first visit asks you to create the owner account.

## As a Mac app

`bash scripts/make_brecht_app.sh` builds `~/Applications/Brecht.app`: its own window and Dock icon, which starts
Brecht's server if it isn't running. Needs Xcode's command-line tools.

## Where your scripts are saved

Each script is its own folder, in `~/Documents/Brecht/` by default. Brecht keeps the drafts in plain files under
`00_HUB/script/` inside it, and commits every change to the folder's own git history. The list of script folders
this Mac knows is `projects.json` beside the app (not in git). Accounts are kept in
`~/Library/Application Support/Brecht/users.json`, outside every repo.

## Asking Claude for notes

There is no API key. "Ask Claude for notes" in Tips puts a request on a list in the script's folder
(`00_HUB/for_claude.json`). A Claude Code chat opened in this folder works through it, following
`prompts/script_notes.md`, and the notes appear in Tips.

## Where things are

- `brecht/server.py`: the FastAPI server.
- `brecht/screenplay.py`: drafts, history, goals, the Drawer, settings.
- `brecht/scriptformat.py`, `brecht/scriptpdf.py`: Fountain and Final Draft in and out; the PDF.
- `brecht/scriptcheck.py`, `brecht/methods.py`: Tips.
- `brecht/scriptnotes.py`: notes on the script.
- `brecht/auth.py`: the owner and invited collaborators.
- `brecht/static/brecht.js`, `brecht/static/scripteditor.js`: the page (vanilla JS; ProseMirror for the editor).
- `brecht/mac/Brecht.swift`: the Mac app.

## Checks

```bash
uv run --with pypdf python scripts/test_script_tools.py 50
```

Copyright Blue Sheep Films. All rights reserved.
