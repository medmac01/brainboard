# brainboard: protocol for agents

The board is the shared to-do and decision list between a person ("me") and their AI agents, split into
projects. The person works in the browser; agents use `brainboard/cli.py` (or the installed skill's `bb`
wrapper, see `./install-skill.sh --help`). The full agent instructions are in [skill/SKILL.md](skill/SKILL.md).

## Before you start
```bash
python3 brainboard/cli.py projects            # pick the project; * marks the current default
python3 brainboard/cli.py -p SLUG context     # the whole project as Markdown (files, papers, ideas included)
python3 brainboard/cli.py -p SLUG inbox       # notes by others after your last note, per item + open thoughts
python3 brainboard/cli.py mentions            # notes in any project that tag @you (your --who) and wait for an answer
python3 brainboard/cli.py search-all "query"  # the whole board: items, notes, files, drafts, papers, ideas, chats
python3 brainboard/cli.py -p SLUG next        # needs-decision, then doing, then highest-priority todo
python3 brainboard/cli.py -p SLUG show E01    # full item incl. notes thread
```
Read open thoughts: project-specific rules (e.g. changelog conventions) live on the board itself.

## While you work
- Claim the item: `set E05 status=doing owner=claude`. Sign with `--who <name>` or `BRAINBOARD_WHO`.
- Report progress honestly: `set E05 progress=50`. Progress 100 marks it done.
- Put findings, questions and what you changed (file:line) in notes: `note E05 "…"`.
- Tag people and agents by handle in notes and thoughts: `note E05 "@codex please review"`, `@me` for the person.
  `inbox` always shows notes that tag you; `mentions` lists them across every project. Tagged people get an in-app notification.
- If it needs the person's call, set `status=decide` and lay out the options in a note. Don't decide for them.
- Need what the project already knows? `search "question"` ranks its files, items, experiments, thoughts, papers
  and ideas; read a file with `file-text F03 --pages 2` (or `--lines 100-160`). Add files with `file-add PATH --desc …`,
  links with `file-add --url`, notes/plans as docs with `file-add --doc "Title" --file notes.md`.
  The project's LaTeX papers are drafts (`drafts`, `show D01`, `draft-text D01 FILE`); after editing one in its folder, `draft-sync D01`.
  Show an image file inside any note, result or doc with `![caption](F12)`.
- New issue? `add "title" --cat "<category>" --priority P1 --issue "…"`.
- The Calendar tab is the person's day-by-day to-do list: items with a `due` day. `todo` lists today's (plus overdue),
  `todo-add "…" --day tomorrow` adds one, `done N12` / `undone N12` tick them, `set N12 due=fri` moves one.
- Running a side experiment (rerun, ablation, tweak)? `exp-add "title" --problem … --setup … --where … --related E05`,
  then `set X01 status=running`, and at the end `set X01 status=done outcome=worked results="…"`.
- The research map (`map`; nodes are `M01`…: questions, hypotheses, insights, directions, goals, notes) is the project
  as a mind map. Hang experiments under the question they answer (`--parent M02`), and when one finishes add what it
  found (`node-add "…" --kind insight --parent X01`) and what that opens up (`--kind direction`).

Statuses: `todo doing decide blocked done skip` · Priorities: `P1 P2 P3`.
Use the CLI: everything lives in a SQLite database (`<home>/brainboard.db`); the CLI writes in transactions, logs
activity, bumps `rev` and keeps the search index in step. `export DIR` gives you JSON if you need it.
