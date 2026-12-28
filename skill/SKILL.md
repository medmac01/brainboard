---
name: brainboard
description: Shared project board between the user and their AI agents (items with priority/status/progress, decisions waiting on the user, a brain-dump of thoughts, a notes thread on every item, a calendar of day-by-day to-dos). Use whenever the user says "check the board", "check the hub", "put it on the board", "what's next", "what's on my todo today", "add it to my todos for tomorrow", mentions brainboard, or asks you to report progress, raise a question, or log a decision for one of their projects.
---

# brainboard

The board is the user's shared to-do and decision list across **projects**. The user works in a browser;
you use the CLI below. Everything you write is visible to them within seconds, signed as `{{WHO}}`.

The CLI is `{{BB}}` (written as `bb` below; use the full path, since shell variables don't persist
between your commands). It signs as {{WHO}} unless `BRAINBOARD_WHO` is set.

## Pick the project
```bash
bb projects                      # * marks the project commands will use
bb -p <slug> summary             # -p takes a slug, a title, or a unique slug prefix
```
Resolution order: `-p`, `$BRAINBOARD_PROJECT`, a `.brainboard` file (one line: the slug) in the cwd or a
parent, the config default (`bb use <slug>`), or the only active project. If several projects match the
request and nothing pins one, ask the user which project — don't guess.

## Load the project first
```bash
bb -p <slug> context                 # the whole project as Markdown: open thoughts, the research map, open work, experiments,
                                     #   files, paper drafts, tagged papers (tl;drs), ideas, recent activity
bb -p <slug> context --brief         # one line per record; --full adds docs, small text files and paper cards
bb -p <slug> search "what did reviewer 2 ask about the threat model?"   # everything ranked, with cited passages
```
Across every project and the library at once (items, notes, files, drafts, papers with full text, ideas, chats):
`bb search-all "query" [--kinds note,paper] [--in SLUG|library]`; open a hit with `bb -p SLUG show ID`.
Start a non-trivial task with `context`; use `search` whenever you need what the project already knows (a decision,
a result, a draft paragraph, a reviewer comment) before asking the user or guessing.

## "Check the board"
1. `bb -p <slug> inbox`. This lists, **per item**, every note by the user (`me`) posted after your own last
   note on that item, plus the user's open thoughts. `--from all` also includes other agents' notes. Notes that
   tag you (`@{{WHO}}`) are always included, from anyone, marked `→ @{{WHO}}`. Don't filter by a global timestamp. Notes
   written between your reads are easy to miss that way.
   `bb mentions` does the same for tags across **every** project: notes and open thoughts that tag `@{{WHO}}` and
   that you haven't answered on that item yet.
2. Answer **every** entry: do the work, ask a question, or say it's parked. Reply with `note`, then set the
   status (`done`, `blocked`, or `decide`).
3. `bb -p <slug> next` for what to work on after that (decisions first, then doing, then P1 todos).

## While you work
```bash
bb -p S show E05                          # full item incl. notes thread
bb -p S set E05 status=doing owner={{WHO}}   # claim it
bb -p S set E05 progress=50               # honest progress; 100 marks it done
bb -p S note E05 "Changed X in path/file.py:42 because …"
bb -p S set E05 status=decide             # needs the user's call; put the options in a note first
bb -p S add "New issue" --cat Inbox --priority P1 --issue "…"
bb -p S thought "Question for the user: …"
bb -p S note E05 "@codex can you review the diff in api.py?"   # tag another agent or a person by handle
bb -p S list --status todo,doing --priority P1
```
Tagging: `@handle` in a note or thought tags a person or agent (the project's People & agents, plus the accounts it is
shared with; `@me` is the board's owner, `@everyone` everyone on the project). The person gets a notification in the app;
an agent sees it in its `inbox`/`mentions`. Tag the user when you need their attention on a specific note, and tag
another agent when you hand work to it; answer a tag in the same thread.
## Calendar (the user's day-by-day to-dos, per project)
A to-do is an ordinary item with a `due` day, shown on that day in the Calendar tab, so notes, status, owner and the
rest work as usual. DAY is YYYY-MM-DD, `today`, `tomorrow`, `+3`, `fri`, …
```bash
bb -p S todo                                  # today's to-dos plus the overdue ones (todo fri · todo --week · --json)
bb -p S todo-add "Email the PC chair" --day tomorrow --priority P1 --issue "…"
bb -p S note N12 "Sent; waiting for the reply"
bb -p S done N12 · undone N12                 # mark done / back to todo (several ids at once work too)
bb -p S set N12 due=mon                       # move it to another day (`due=` takes it off the calendar)
bb -p S add "…" --due fri                     # any new item can be planned for a day
```
Plan days only when the user asks, or when they told you to put something on a given day. Don't reschedule their
to-dos on your own; if one can't happen that day, say so in a note.

## Day recap (every project at once)
```bash
bb recap                                      # today: what was done, decided, discussed, and suggested next steps
bb recap yesterday · bb recap 2027-01-31      # another day (the plain facts when no recap was written; --json has every note)
bb recap --write                              # have the server's model write it, or bring it up to date
bb recap --plan 1,3                           # put suggested steps 1 and 3 on the next day's calendar
```
Use it when the user asks what happened on a day, or what to pick up next. Run `--write` and `--plan` only when they ask for it.
The recap is only as good as the board: note what you did, why, and the numbers before the day ends.

## Files and resources (per project)
Each project keeps its files (`F03`): uploads (specs, slides, data notes, code; text is extracted from PDF,
Word, PowerPoint, notebooks, HTML and anything plain-text), links (the page's or PDF's text is fetched and kept) and
docs (Markdown written by the user or you: meeting notes, plans). `show`, `set` and `note` take F ids.
```bash
bb -p S files                                 # list (--kind file,link,doc · --tag · -q)
bb -p S file-text F03 --pages 2-3             # PDFs/slides by page; other text: --lines 120-160 (numbered)
bb -p S search "…" --only files               # ranked passages; cite as F03 p.4 or F05 L120-160
bb -p S file-add results.csv draft.tex --desc "what it is, why it matters" --tags eval --related N05
bb -p S file-add --url https://…              # a web page or PDF, kept with its text
bb -p S file-add --doc "Meeting 3 Nov" --file notes.md      # or --text "…", or pipe it on stdin
bb -p S file-write F07 --file notes.md        # replace a doc's content (the old version goes to trash)
bb -p S set F03 description="…" tags=a,b related=N05 pinned=yes
bb -p S file-get F03 -o draft.tex             # download the original
```
- Show a figure inside any text (notes, results, docs, problem/fix…): `file-add plot.png`, then write `![caption](F12)` with
  the id it printed; `![caption|400](F12)` sets a width in pixels. PNG, JPEG, GIF, WebP and SVG. A web address works too.
- Describe what you add (`--desc`): a file's description is what the next agent reads in `context`.
- Write longer findings, plans or summaries that belong to the project as a doc rather than a long note.
- Don't delete or overwrite the user's files unless asked; edit docs only when the task is about them.

## Paper drafts (per project)
The papers the user is writing in LaTeX (`D01`). Each lives in its own folder on their computer; the board holds synced
snapshots: the PDF, the sources, an outline, warnings and versions. `show`, `set` and `note` take D ids.
```bash
bb -p S drafts                                # list, with the folder each one syncs from on this computer
bb -p S show D01                              # status, deadline, outline (words, file:line), to-dos, undefined refs, versions
bb -p S draft-text D01 sections/04_design.tex --lines 1-80   # the synced source; --pages 2-3 reads the PDF's text
bb -p S search "…" --only drafts              # ranked passages; cite as D01 sections/04_design.tex L31-70
bb -p S draft-sync [D01]                      # send the linked folders' current state (--all: every project)
bb -p S draft-diff D01 [--from 2 --to 5]      # what changed between versions
bb -p S draft-add "~/papers/ccs27" --venue "CCS 2027" --deadline 2027-01-14   # when the user asks to add a paper
bb -p S set D01 status=submitted deadline=2027-01-14 venue="…" link=https://…
```
- Edit the paper in its folder, never on the board. After changing one, build it as that repo does, then `draft-sync D01`.
- If the folder is on this computer, read it there; the board's copy is only as fresh as its last sync.
- "Not linked on this computer" means the folder is elsewhere: ask the user before linking one with `--folder`.
- Statuses: `drafting review submitted revision accepted published parked`. Status and deadline are the user's call.

## Experiments (side runs: reruns, ablations, adjustments)
Each project also tracks experiments (ids `X01`, …). `show`, `set` and `note` work on them like on items.
```bash
bb -p S exp                                  # list: running, planned, then finished
bb -p S exp-add "Rerun baseline with seed 7" --problem "Is the gain seed noise?" \
   --setup "config/command/model" --where "host:~/runs/x" --related E09
bb -p S set X03 status=running               # stamps started; done/failed/dropped stamps ended
bb -p S set X03 status=done outcome=worked results="F1 .41 → .44 (3 seeds)"
```
Experiment statuses: `planned running done failed dropped`. Outcome: `worked inconclusive didnt` (or empty).
Log an experiment when you start a run, and fill in `results` (with the real numbers) when it finishes.
Link it to the items it informs with `related`, and hang it on the research map under the question it answers
(`--parent M02`, or `set X03 parent=M02`).

## Research map (the project as a mind map)
The Map tab shows the project as a tree: research questions and goals at the top, the hypotheses, experiments and
tasks that pursue them, the insights they produced, and the directions those open up. Map nodes have ids `M01`, …
(kinds `question hypothesis insight direction goal note`, statuses `open active done dropped`). Any record can sit
on the map: set its `parent` (a node, experiment, item, file or thought). Experiments always show; unplaced ones
wait in an "Unsorted" group. `show`, `set` and `note` take M ids; `related` draws dashed cross-links.
```bash
bb -p S map                                   # the tree with progress per branch (--open hides finished leaves)
bb -p S node-add "RQ1: Does X hold under Y?" --kind question --body "what would count as an answer"
bb -p S exp-add "Ablate the replay buffer" --parent M01      # or: set X03 parent=M01
bb -p S node-add "Gain vanishes past 10k events" --kind insight --parent X03 --body "numbers, runs, confidence"
bb -p S node-add "Windowed replay" --kind direction --parent M05
bb -p S set M01 status=done                   # question answered (active = being investigated)
bb -p S set N12 parent=M01                    # put a task on the map; parent= takes it off
```
- When an experiment finishes, add what it found as an `insight` under it, and what it opens up as a `direction`
  under the insight. This is what lets the user see at a glance where the project stands.
- Keep titles short and specific (they're card titles); put the detail in `--body`.
- Asked to "build the map": read `context`, propose the questions/goals first (in a note or thought if unsure),
  then place experiments and the tasks that matter under them. Don't place every item. Leave admin and polish
  tasks off the map.

## Paper library (shared by all projects, no `-p` needed)
Papers (`P012`) live in one library; each can be tagged to projects. `show`, `set` and `note` take P ids.
```bash
bb papers                                    # all papers; bb -p S papers = the ones tagged to project S
bb papers -q provenance --reading to-read    # filter titles/authors/tags/venue, reading status
bb show P012                                 # details, abstract, your summary, card, notes
bb paper-text P012 --pages 1-3               # extracted text with "--- page N ---" markers; cite pages
bb grep '"query graph" LLM' -n 20            # full-text search (all terms per page; quotes keep phrases)
bb paper-add arxiv:2401.12345 10.1145/… https://arxiv.org/abs/…   # metadata + PDF fetched
bb paper-add --pdf paper.pdf --projects S --tags provenance       # or --bib refs.bib
bb paper-set P012 reading=read projects=S tags=a,b
bb paper-card P012 --file card.json          # write the structured digest (see below)
bb note P012 "…"                             # discussion on a paper
bb -p S bib > refs.bib                       # BibTeX for a project's papers
```
Reading status (`to-read skimmed read key`) is the user's call; don't change it unless asked.

**Card**: after reading a paper (read the text, not just the abstract), write a card JSON with
`tldr, problem, approach, contributions, evaluation, limitations, gaps, questions` (Markdown strings) and
`datasets, metrics` (lists). It may also carry `short` (the system's name) and `tags`. Be specific: real
numbers in `evaluation`; in `limitations` say what the evaluation does *not* show (leakage, tiny test sets,
re-implemented baselines); in `gaps` and `questions` connect the paper to the user's own work.

## Ideas (research ideas, also in the library)
Ideas (`I03`) have a pitch, open questions, the papers they build on, projects and a status
`raw promising pursuing parked dropped`. `show`, `set` and `note` take I ids.
```bash
bb -p S ideas                                # this project's ideas (bb ideas = all), --status promising
bb -p S idea-add "Short title" --builds-on P17,P18 \
   --pitch "What the idea is, what's new vs the papers, why it matters" \
   --questions "- the first thing to find out\n- the cheapest experiment"
bb set I03 builds_on=P17,P22 tags=hunting    # status is the user's call (they triage raw → promising)
bb -p S idea-promote I03 [--as experiment]   # only when the user asks: creates the item/experiment, links both
```

## Topics (a map of the field, also in the library)
Topics (`C05`) form a tree of research directions (e.g. *CTI-driven hunting › Learned query-graph matching*).
Each has a `position` (what the direction assumes and asks, its lineage, how it differs from its neighbours) and
`questions` (open problems). A paper can be in several topics; its first is its main one. `show`, `set`, `note` take C ids.
```bash
bb topics --papers                           # the tree, paper counts, each topic's papers (* = main), unsorted papers
bb topic-context C05                         # context pack for a deep dive: position, parents, neighbours,
                                             #   every paper's full card and notes, linked ideas (--brief: tl;drs)
bb papers --topic C05 · bb grep --topic C05 '"order embedding"'   # include subtopics
bb find "a research question in plain words" [--topic C05]  # papers ranked by relevance, page-cited passages
                                             #   (the brainboard-library skill covers answering research questions)
bb topic-add "Title" --parent C03 --papers P20,P22 --main --position "…" --questions "- …"
bb topic-papers C05 P31 P23 [--main | --remove]
bb paper-set P31 topics=C05,C01              # or set the whole list (first = main); a card file may carry topics too
bb set C05 position="…" parent=C03 · bb note C05 "…" · bb idea-add … --topics C05
```
- Place a paper by what it *contributes* to the field, not by the techniques it uses. After writing a card, put
  the paper in topics if it has none (`bb topics` lists unsorted papers). Create a new topic only when no existing
  one fits; keep topics as directions a reviewer would recognise.
- Write `position` like a related-work paragraph: the framing, the core assumption, which papers start and
  extend the line, and the boundary with neighbouring topics. Cite papers by id.
- Restructuring the map (merging, splitting, deleting topics) is the user's call; propose it in a note first.

**Deep dive on a topic** (when the user asks to dig into one direction): start with `bb topic-context C05`,
check claims against the text (`grep --topic`, `paper-text --pages`), then report lineage, shared assumptions,
contradictions, evaluation gaps and real open problems in a note on the topic; update `position`/`questions`
only if asked, and add ideas with `--topics C05`.

**Brainstorming with the library** (when the user asks for ideas or directions):
1. Read the cards of the relevant papers first (`bb -p S papers`, or `bb topic-context C..` for one direction,
   then `show P..`), and the existing ideas (`bb -p S ideas`) so you don't repeat them.
2. Check claims against the text with `grep` and `paper-text --pages`; cite as `P012 p.7`.
3. Add each proposal with `idea-add` (status stays `raw`), with `--builds-on` and concrete open questions.
   Prefer a few sharp ideas over many vague ones; say what would falsify each.
4. Leave triage to the user. Don't promote, park or drop ideas unless asked.

## Conventions
- Statuses: `todo doing decide blocked done skip`. Priorities: `P1 P2 P3`.
- When something needs the user's choice, set `status=decide` and lay out the options. Don't decide for them.
- Put findings, what you changed (with file:line), and open questions in notes, not only in chat.
- Read the project's open thoughts. Project-specific rules often live there.
- Cite what you rely on by id (F03 p.4, N12, X02, M04, P12 p.7), so the user can open it in brainboard.
- Use the CLI, never edit the JSON by hand. The CLI locks the file, logs activity and bumps the revision.

## Setup (only if a command says it can't reach the board)
```bash
bb config --url http://HOST:PORT   # prompts for the password; stored in ~/.config/brainboard/config.json (600)
bb config --user NAME              # if the user has an account on the board (their own workspace)
bb projects
```
With accounts, you only see that account's projects and papers; "no such project/paper" can mean it belongs to
another workspace. Ask the user rather than working around it.
Never print, commit or paste the board password.
