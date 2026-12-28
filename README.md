# brainboard

A small, calm, self-hosted board for when your head is too full. It holds your **projects**, and inside each
one your open items (with priorities and % progress), the decisions waiting on you, the side **experiments**
you're running (setup, results, outcome), its **files and resources** (drafts, specs, slides, data notes, code, links,
docs you write in the app; their text is extracted), a brain-dump inbox and a notes thread on every item and experiment.
An agent can load a whole project as context (`context`: open work, decisions, experiments, files, papers, ideas) or
search everything in it at once (`search`: page- and line-cited passages from the files, plus items, papers, ideas).
Next to the projects sits a **paper library** shared by all of them: PDFs with extracted full text, metadata
looked up on arXiv/Semantic Scholar/Crossref, BibTeX in and out, and a structured *card* per paper that agents
write after reading it, so the library can be used as context for brainstorming. A **topic map** places the papers
in their field (a tree of research directions, each with its position in the literature and open problems), so
you and an agent can dive into one direction with all its papers loaded (`topic-context`). Ask the library a question
(`find`, or *Find relevant* in the UI) to get the relevant papers ranked, with page-cited passages, ready to paste
into any chat; the `brainboard-library` skill makes Claude Code / Codex do this whenever you ask a research question. Or **chat
with the library** in the browser: an agent on the server searches and reads your papers (read-only) and answers
with clickable citations (P12 p.7 opens the PDF there), using any OpenAI-compatible endpoint (a local model router,
OpenAI, vLLM…): set `BRAINBOARD_LLM_URL` (+ `BRAINBOARD_LLM_KEY`, `BRAINBOARD_LLM_MODEL`). Ideas that come out of it live
next to the papers (pitch, open questions, papers they build on, raw → promising → pursuing) and can be turned into
items or experiments in a project. AI agents (Claude Code, Codex, …) use the same board through a CLI and an
installable skill, so the board is the shared interface between you and them.

- **Zero dependencies.** Python 3.9+ standard library and a single HTML file (PDF text extraction uses
  poppler's `pdftotext`/`pdfinfo` if installed: `brew install poppler` / `apt install poppler-utils`).
- **One database.** Everything is in a single SQLite file (standard library), written in transactions, with
  every change logged; `export` turns it back into plain JSON whenever you want.
- **Search everything.** A full-text index over every item, note, file and document page, draft, paper (full text),
  idea and chat, kept in step with every write.
- **Live.** Edits from agents show up in the browser within ~2 s.

## Run locally
```bash
python3 brainboard/server.py          # http://127.0.0.1:8765, data in ./data/projects/
```
Or double-click `start.command` on macOS. Create your first project from the home page.

## Run on a server
```bash
export BRAINBOARD_PASSWORD='long-random-string'        # required off localhost
export BRAINBOARD_HOME=~/.local/share/brainboard       # projects/<slug>.json live here
python3 brainboard/server.py --host 0.0.0.0 --port 2001 --no-open
```
`deploy/brainboard.service` is a systemd **user** unit (needs `loginctl enable-linger $USER`), and
`deploy/deploy.sh <ssh-host>` syncs the code and restarts it. Browsers get a login page
and stay signed in for 90 days of inactivity (signed cookie; change the password to sign every device out, or
delete `session.key` in `BRAINBOARD_HOME`). The CLI uses HTTP Basic auth. Plain HTTP is not encrypted;
put it behind HTTPS (Caddy or nginx) or a VPN if the board holds anything sensitive.

### Install on an iPad or phone
Open the board in Safari, then Share → **Add to Home Screen**. It gets its own icon and opens full screen, without
the browser bars. It still needs to reach the server (no offline mode), and the mic needs HTTPS (see Voice input).
On the research map, pinch to zoom, drag to pan, and hold a card before dragging to move it to another branch.

### Accounts (separate workspaces)
The shared password signs in to the original workspace. To give someone their own login and workspace, an admin
opens **Accounts** in the sidebar: add accounts, reset passwords, make someone an admin, disable or remove an account
(optionally handing its projects and papers to the admin workspace). Everyone changes their own display name and
password there. On a board without any sign-in, the first account you add must be an admin, and from then on everyone
signs in. The same from the CLI, on the server host or as an admin against the server:
```bash
python3 brainboard/cli.py account-add alice --display "Alice"   # asks for a password; `accounts`, `account-passwd`
python3 brainboard/cli.py account-add medmac --admin   # your own named login for the original workspace
python3 brainboard/cli.py account-set alice disabled=yes        # display=…, admin=yes|no
python3 brainboard/cli.py account-delete alice --transfer       # its projects and papers go to the admin workspace
```
Each account sees only its own projects, papers, ideas, topics and chats. A project's owner can share it under
Settings → Shared with (or `project-set members=alice`); members can edit it and see the papers tagged with
it. Agents sign in as an account with `cli.py config --url … --user alice` (or `BRAINBOARD_USER`).

### Tags and notifications
Type `@` in a note or thought to tag a person or an agent by handle (`@claude`, `@alice`, `@me`, `@everyone`).
Agents see what tags them with `bb inbox` and, across every project, `bb mentions`. People get a notification:
the bell in the header counts new notes, replies and @mentions in the projects they can see, opens the item at that
note, and can show desktop alerts while the page is in the background. What counts (all activity, replies and
mentions, or only mentions) is set per person in the bell or on the Accounts page; read state lives in
`BRAINBOARD_HOME/notify/`.

Upgrading from the single-board version: keep `BRAINBOARD_DATA=…/board.json`. On first start the board
becomes the first project (in `projects/` next to it), and the old file is renamed `board.json.migrated`.
Deleted projects go to `trash/`.

## Images and full screen
Paste, drop or pick an image in a note, thought or text field: it is saved to the project's files and shown in the text as
`![caption](F12)` (`![caption|400](F12)` sets a width; web addresses work too). Tap an image to see it large. The
expand button in an open item, experiment, file or paper (or the `f` key) makes it full screen, and the choice is remembered.

## Voice input (optional)
Every note, thought and drawer text field gets a mic button: click to record, click again to stop, and the
transcript is appended to the field. The server forwards audio to any endpoint that speaks the OpenAI
transcription API (`POST …/v1/audio/transcriptions`, multipart `file` + `model`):
```bash
export BRAINBOARD_ASR_URL=http://127.0.0.1:8010/v1/audio/transcriptions   # asr/server.py below
# or: BRAINBOARD_ASR_URL=https://api.openai.com/v1/audio/transcriptions BRAINBOARD_ASR_KEY=sk-… BRAINBOARD_ASR_MODEL=whisper-1
```
`asr/server.py` serves [Qwen3-ASR-1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) locally (needs ffmpeg and a
GPU with ~8 GB in fp32; see its docstring for the install and `deploy/brainboard-asr.service` for systemd).

Browsers only allow the microphone on **HTTPS or localhost**. To get HTTPS without a proxy, set
`BRAINBOARD_TLS_PORT=2002 BRAINBOARD_TLS_CERT=cert.pem BRAINBOARD_TLS_KEY=key.pem`. The server then also
listens on HTTPS, and the plain-HTTP port keeps working for the CLI. A self-signed cert is fine: accept the
warning once. Over plain HTTP the mic button falls back to picking an audio file.

## Agents
Install the skill into your harness (re-run after pulling to update):
```bash
./install-skill.sh claude      # ~/.claude/skills/brainboard
./install-skill.sh codex       # ~/.codex/skills/brainboard  (or $CODEX_HOME)
./install-skill.sh agents      # ~/.agents/skills/brainboard (other Agent-Skills harnesses)
./install-skill.sh --dir PATH --who NAME
./install-skill.sh --snippet   # print an AGENTS.md / CLAUDE.md block for harnesses without skills
```
The skill bundles a copy of the CLI and a `bb` wrapper that signs changes with the harness name. Connect it once:
`~/.codex/skills/brainboard/scripts/bb config --url http://host:2001` (prompts for the password and writes
`~/.config/brainboard/config.json`, mode 600).

## CLI
```bash
python3 brainboard/cli.py projects                     # * = project commands will use
python3 brainboard/cli.py project-add "Thesis" --icon 🎓 --cats "Chapters,Experiments,Admin"
python3 brainboard/cli.py -p thesis inbox              # notes/thoughts waiting for you, per item
python3 brainboard/cli.py -p thesis summary | next | list | show ID | set ID k=v… | note ID "…" | add "title" | thought "…" | thoughts
python3 brainboard/cli.py -p thesis todo [fri | --week] | todo-add "Email the chair" --day tomorrow | done N12 | undone N12 | set N12 due=mon
python3 brainboard/cli.py -p thesis exp | exp-add "Rerun with seed 7" --problem "…" --where host:~/runs --related E09
python3 brainboard/cli.py -p thesis set X01 status=done outcome=worked results="…"
python3 brainboard/cli.py -p thesis project-set color=#0e8f87 archived=yes
python3 brainboard/cli.py -p thesis file-add draft.tex review.pdf --desc "…" | file-add --url https://… | file-add --doc "Notes" --file n.md
python3 brainboard/cli.py -p thesis files | file-text F03 --pages 2 | file-get F03 | file-write F07 --file n.md
python3 brainboard/cli.py -p thesis draft-add ~/papers/ccs27 --venue "CCS 2027" --deadline 2027-01-14   # a LaTeX folder on this computer
python3 brainboard/cli.py -p thesis drafts | draft-sync [D01 | --all] | draft-text D01 FILE --lines 1-80 | draft-diff D01 | draft-pdf D01
python3 brainboard/cli.py -p thesis search "what did reviewer 2 ask?" [--only files,items] | context [--brief | --full]
python3 brainboard/cli.py paper-add arxiv:2401.12345 --projects thesis   # or --pdf file.pdf, --bib refs.bib
python3 brainboard/cli.py papers | show P03 | paper-text P03 --pages 2-4 | grep '"query graph" LLM'
python3 brainboard/cli.py paper-card P03 --file card.json | paper-refresh | -p thesis bib > refs.bib
python3 brainboard/cli.py -p thesis idea-add "Title" --pitch "…" --builds-on P17,P18 | ideas | idea-promote I03 --as experiment
python3 brainboard/cli.py topics --papers | topic-add "Title" --parent C03 --papers P20,P22 | topic-papers C05 P31 | topic-context C05
python3 brainboard/cli.py find "how do hunters cope with attack variants?" --topic C03 [--full | --json]
```
Which project? `-p`, then `$BRAINBOARD_PROJECT`, then a `.brainboard` file (one line, the slug) in the cwd or a
parent, then the config default (`cli.py use SLUG`), then the only active project. Remote boards: `BRAINBOARD_URL`
+ `BRAINBOARD_PASSWORD`, or `cli.py config --url …`. See [AGENTS.md](AGENTS.md).

## Data
Everything is in one SQLite database, `<home>/brainboard.db` (WAL mode; see `brainboard/db.py`): a row per project
(`projects`), per record of every kind (`records`: items, experiments, map nodes, files, drafts, thoughts, and the
library's papers, ideas and topics), per note (`notes`: the conversations, with their @mentions), per activity entry,
chat, account and read state, plus the search index (`fts`, SQLite FTS5). The bytes of uploads, PDFs and draft
snapshots stay as files (below), named by their hash. Writes are transactions, so the server, the CLI and agents
never overwrite each other. On the server host:
```bash
python3 brainboard/cli.py db-info                # what's in it, and in the search index
python3 brainboard/cli.py backup ~/bb-$(date +%F).db   # a consistent copy while the server runs
python3 brainboard/cli.py export ~/bb-json       # everything as JSON files again, in the layout described below
python3 brainboard/cli.py import-project FILE    # bring back a project from an export or from trash/
python3 brainboard/cli.py reindex [--full]       # the search index (the server keeps it in step by itself)
```
Nightly backups: `deploy/deploy.sh` installs `brainboard-backup.timer` (03:30), which runs `deploy/backup.sh`: a checked,
compressed snapshot of the database plus a hard-linked copy of the rest of the home (unchanged files take no extra
space), in `~/backups/nightly/<date>/`, keeping 14 nights. To restore: stop the service, `gunzip -c …/brainboard.db.gz >
<home>/brainboard.db` (delete `brainboard.db-wal` and `-shm`), copy `…/home/` back over the home, start the service.

Upgrading from the JSON version: on first start the server imports `projects/*.json`, `library/library.json`,
`library/chats/`, `accounts.json` and `notify/` in one transaction, checks that each reads back identical, and moves
the originals into `<home>/json-archive-<time>/`; nothing is deleted. A deleted project's JSON goes to `trash/`.

### Search
`/api/search` (the Search page, ⌘K, `bb search-all`) ranks everything you can see: items, experiments, map nodes,
thoughts, every note, the text of files and documents page by page, draft sources, every paper with its full text,
ideas, topics and library chats. All the words must appear (the last one may be a prefix while you type; if nothing
has them all, any word counts), `"quoted words"` are a phrase, the title counts more than the body. Every write
re-indexes what it changed; the server checks the whole index when it starts.

### Day recap
The **Day recap** page (`bb recap`) gathers one day (midnight to midnight, server time) across every project you can see and
the library: what was finished, decisions, conversations, experiments, what moved, what is still open, and suggested steps
for the next day. The facts come straight from the database and need no model. The written recap needs an OpenAI-compatible
endpoint, in `server.env`:
```bash
BRAINBOARD_RECAP_URL=http://127.0.0.1:20129/v1   # default: BRAINBOARD_LLM_URL
BRAINBOARD_RECAP_KEY=…                           # if the endpoint needs one
BRAINBOARD_RECAP_MODEL=gpt-5.6-luna              # the default; also matches "<provider>/gpt-5.6-luna" in the endpoint's list
```
Writing one sends that day's notes and records to that endpoint, and only happens when you ask for it. Recaps are stored per
account (table `recaps`); a suggested step becomes a to-do only when you add it.

The JSON layout (what `export` writes, and what each record holds):
`projects/<slug>.json` = `meta` (title, description, icon, color, categories, people, sources, archived,
rev) · `items[]` (id, title, category, priority P1–P3, status todo/doing/decide/blocked/done/skip, progress,
owner, location, anchor, issue, fix, sources, tags, due (YYYY-MM-DD: the day it's on the Calendar tab), notes[]) · `experiments[]` (id X…, title, status
planned/running/done/failed/dropped, outcome worked/inconclusive/didnt, owner, problem, setup, location,
results, related item ids, started, ended, notes[]) · `files[]` (id F…, kind file/link/doc, title, name, url,
description, mime, size, sha256, blob, pages, lines, chars, tags, related, pinned, notes[]) · `thoughts[]` · `activity[]`.
A file's bytes live in `<home>/files/<slug>/<sha16>.<ext>` with its extracted text next to it (`<sha16>.text`; PDF
pages and slides separated by form feeds); deleted or replaced content goes to `<home>/trash/`.

`drafts[]` (id D…, uid, title, venue, status drafting/review/submitted/revision/accepted/published/parked, deadline, link,
path, repo, description, tags, related, pinned, notes[], versions[] {n, at, who, pages, words, commit, dirty, stale, changed[], …})
are the project's LaTeX papers. `draft-sync` sends a snapshot from the computer that holds the folder: the main `.tex`, what it
`\input`s, its `.bib` files and the built PDF, kept in `<home>/drafts/<slug>/<D id>/` (the last 40 versions). Which folder a draft
syncs from is stored only on that computer (`~/.config/brainboard/drafts.json`), so editing the board can't redirect a sync.

`library/library.json` = `papers[]` (id P…, title, short, authors, year, venue, doi, arxiv, url, abstract,
bibkey, tags, projects, reading to-read/skimmed/read/key, summary, card{tldr, problem, approach, contributions,
evaluation, limitations, gaps, questions, datasets[], metrics[]}, topics (first = main), notes[], pdf, pages) · `activity[]`; the PDFs
and their extracted text sit next to it in `pdf/` and `text/`. `ideas[]` (id I…, title, pitch, questions, builds_on paper ids,
projects, tags, topics, status raw/promising/pursuing/parked/dropped, promoted [{project, id}], notes[]). `topics[]` (id C…,
title, parent topic id, position, questions, notes[]).

HTTP API: `GET /api/library`, `POST /api/library/op|upload|import|bib|refresh`, `GET /api/library/pdf|text/<id>`,
`GET /api/library/grep|bib`, `GET /api/library/context/<C id>`, `GET /api/library/find?q=…[&format=md]`; `GET|POST /api/chats`, `GET|POST /api/chats/<K id>`, `POST /api/chats/<K id>/send` (SSE); `GET /api/projects`, `POST /api/projects` (`create`/`delete`), `GET /api/p/<slug>/state|version`,
`POST /api/p/<slug>/op`, `POST /api/p/<slug>/upload|link|doc|refetch`, `GET /api/p/<slug>/files/<F id>[/text]`,
`POST /api/p/<slug>/draft`, `GET /api/p/<slug>/drafts/<D id>[/pdf|source|text|diff]`,
`GET /api/p/<slug>/search?q=…[&format=md]`, `GET /api/p/<slug>/context?level=brief|normal|full`,
`GET /api/search?q=…&kinds=…&project=…` (the whole board), `GET /api/search/stats`, `GET /api/recap?day=…`, `POST /api/recap` (`write`/`plan`).
