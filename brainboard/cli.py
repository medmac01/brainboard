#!/usr/bin/env python3
"""Command-line access to brainboard, for agents (and humans).

Works on a local data directory, or on a remote server when a URL is configured:
  BRAINBOARD_URL=http://host:2001 BRAINBOARD_PASSWORD=… python3 brainboard/cli.py projects
or run `cli.py config --url http://host:2001` once (writes ~/.config/brainboard/config.json, chmod 600).
With accounts on the server, sign in as yours: `cli.py config --url http://host:2001 --user alice`
(or BRAINBOARD_USER); without a user the password is the original (admin) workspace's.

Accounts (each one a separate workspace; on the server host, or as an admin against the server; or in the app)
  python3 brainboard/cli.py account-add alice              # asks for a password; --admin shares the original workspace
  python3 brainboard/cli.py accounts                       # account-passwd NAME · account-set NAME disabled=yes
  python3 brainboard/cli.py account-delete alice --transfer   # its projects and papers go to the admin workspace
  python3 brainboard/cli.py -p thesis project-set members=alice,bob   # let them open and edit a project

Which project? First match wins: -p/--project, $BRAINBOARD_PROJECT, a `.brainboard` file in this
directory or a parent (one line: the slug), the config default (`cli.py use SLUG`), or the only
active project.

Examples
  python3 brainboard/cli.py projects
  python3 brainboard/cli.py -p thesis summary
  python3 brainboard/cli.py inbox                    # notes and thoughts waiting for *you* (per item), @mentions included
  python3 brainboard/cli.py mentions                 # every project: notes that tag @you (your --who) not answered yet
  python3 brainboard/cli.py search-all "provenance graph"   # the whole board: items, notes, files, drafts, papers, chats
                                                     # (--kinds note,paper  --in SLUG|library  -k 30  --json)

Storage: everything is in BRAINBOARD_HOME/brainboard.db (SQLite); uploads, PDFs and draft snapshots stay as files.
On the server host: db-info · reindex [--full] · backup FILE · export DIR (all as JSON) · import-project FILE
  python3 brainboard/cli.py note E03 "@codex can you review the diff?"   # tag a person or agent by handle
  python3 brainboard/cli.py next                     # what to work on
  python3 brainboard/cli.py list --status todo,doing --priority P1
  python3 brainboard/cli.py show E03
  python3 brainboard/cli.py set E03 status=doing progress=30 owner=claude
  python3 brainboard/cli.py note E03 "Code uses /13 because ..."
  python3 brainboard/cli.py add "Fix Fig. 9 legend" --cat Writing --priority P3
  python3 brainboard/cli.py exp-add "Rerun baseline with seed 7" --problem "Is the gain seed noise?" --where gpu-box:~/runs
  python3 brainboard/cli.py set X01 status=running        # then: set X01 status=done outcome=worked results="…"
  python3 brainboard/cli.py thought "Ask whether to keep the baseline"
  python3 brainboard/cli.py project-add "Thesis" --icon 🎓 --cats "Chapters,Experiments,Admin"

Calendar: an item with a `due` day is a to-do for that day (DAY = YYYY-MM-DD, today, tomorrow, +3, fri, …)
  python3 brainboard/cli.py -p thesis todo                    # today's to-dos and the overdue ones (todo fri, todo --week)
  python3 brainboard/cli.py -p thesis todo-add "Email the PC chair" --day tomorrow --priority P1
  python3 brainboard/cli.py -p thesis done N12 · undone N12   # or note N12 "…", set N12 due=mon (due= unschedules)

Day recap, across every project: what was done, decided and discussed, and what to do the next day
  python3 brainboard/cli.py recap [DAY]              # the written recap, or that day's facts if there is none yet
  python3 brainboard/cli.py recap --write            # have the server's model write it (or bring it up to date)
  python3 brainboard/cli.py recap --plan 1,3         # make suggested steps 1 and 3 to-dos for the next day

Files and resources of a project (F ids work with show/set/note too)
  python3 brainboard/cli.py -p thesis file-add spec.pdf notes.md --desc "…" --tags eval --related N05
  python3 brainboard/cli.py -p thesis file-add --url https://example.org/post   # the page's text is kept
  python3 brainboard/cli.py -p thesis file-add --doc "Meeting 3 Nov" --file notes.md   # or --text "…", or stdin
  python3 brainboard/cli.py -p thesis files                   # list; file-text F03 --pages 2 | --lines 100-160
  python3 brainboard/cli.py -p thesis search "what did reviewer 2 ask about the threat model?"
  python3 brainboard/cli.py -p thesis context                 # the whole project as Markdown (--brief, --full)

Paper drafts (LaTeX folders on this computer; D ids work with show/set/note too)
  python3 brainboard/cli.py -p thesis draft-add ~/papers/ccs27 --venue "CCS 2027" --deadline 2027-01-14
  python3 brainboard/cli.py -p thesis draft-sync              # send what changed (D01 for one, --all for every project)
  python3 brainboard/cli.py -p thesis drafts                  # list; show D01 = outline, warnings, versions
  python3 brainboard/cli.py -p thesis draft-text D01 sections/04_design.tex --lines 1-80   # or --pages 2-3 of the PDF
  python3 brainboard/cli.py -p thesis draft-diff D01          # what the last synced version changed (--from 2 --to 5)

Research map of a project: questions, hypotheses, insights, directions (M ids work with show/set/note too)
  python3 brainboard/cli.py -p thesis map                     # the tree, with progress per branch
  python3 brainboard/cli.py -p thesis node-add "RQ1: does X hold under Y?" --kind question
  python3 brainboard/cli.py -p thesis set X03 parent=M01       # hang an experiment (item, file, thought) under it
  python3 brainboard/cli.py -p thesis node-add "Gain vanishes past 10k events" --kind insight --parent X03
  python3 brainboard/cli.py -p thesis node-add "Try windowed replay" --kind direction --parent M04

Paper library (shared by all projects; P ids work with show/set/note too)
  python3 brainboard/cli.py -p thesis papers                  # list (all without -p); -q filters titles/tags
  python3 brainboard/cli.py paper-add arxiv:2401.12345 10.1145/3576915.3623100 --projects thesis
  python3 brainboard/cli.py paper-add --pdf ~/Downloads/*.pdf --tags provenance
  python3 brainboard/cli.py show P012                         # details, card, summary, notes
  python3 brainboard/cli.py paper-text P012 --pages 3-5       # full text with page markers
  python3 brainboard/cli.py grep '"subgraph matching" LLM'    # full-text search across the library
  python3 brainboard/cli.py paper-card P012 --file card.json  # write the structured digest
  python3 brainboard/cli.py -p thesis bib > refs.bib
  python3 brainboard/cli.py -p thesis idea-add "Hunt generated variants" --pitch "…" --builds-on P17,P18
  python3 brainboard/cli.py -p thesis ideas      # then: set I03 status=promising · idea-promote -p thesis I03

Topics map the field (C ids, a tree; a paper's first topic is its main one)
  python3 brainboard/cli.py topics                             # the tree with paper counts, and unsorted papers
  python3 brainboard/cli.py topic-add "Learned query-graph matching" --parent C03 --papers P20,P22 --position "…"
  python3 brainboard/cli.py topic-papers C05 P31 P23 --main    # put papers in a topic (--remove takes them out)
  python3 brainboard/cli.py topic-context C05                  # context pack for a deep dive: cards, neighbours, ideas
  python3 brainboard/cli.py find "how do hunters cope with attack variants?" --topic C03   # relevant papers + passages

Author defaults to "claude"; override with --who or BRAINBOARD_WHO.
"""
import argparse
import base64
import datetime as dt
import getpass
import html
import re
import time
import json
import os
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import drafts  # noqa: E402
import files  # noqa: E402
import library  # noqa: E402
import recap  # noqa: E402

CONFIG = os.path.expanduser("~/.config/brainboard/config.json")
DRAFT_LINKS = os.path.join(os.path.dirname(CONFIG), "drafts.json")   # which folder on this computer each draft syncs from


def _read_config():
    if os.path.exists(CONFIG):
        with open(CONFIG) as fh:
            return json.load(fh)
    return {}


CFG = _read_config()
URL = os.environ.get("BRAINBOARD_URL", CFG.get("url", "")).rstrip("/")
PASSWORD = os.environ.get("BRAINBOARD_PASSWORD", CFG.get("password", ""))
USER = os.environ.get("BRAINBOARD_USER", CFG.get("user", "")) or "cli"
WHO = os.environ.get("BRAINBOARD_WHO") or os.environ.get("TRACKER_WHO") or CFG.get("who", "claude")


def _write_config(cfg):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(cfg, fh, indent=1)
        fh.write("\n")


# ---------- backend: remote server or local files ----------

def _http(path, body=None, raw=None, ctype="application/json", timeout=20, parse=True, headers=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(URL + path, data=data, headers=dict(headers or {}, **{"Content-Type": ctype}))
    if PASSWORD:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r) if parse else r.read()
    except urllib.error.HTTPError as e:
        raise ValueError(f"server said {e.code}: {e.read().decode()[:200]}")
    except urllib.error.URLError as e:
        raise ValueError(f"can't reach {URL}: {e.reason}")


def list_projects():
    if URL:
        return _http("/api/projects")["projects"]
    core.ensure_home()
    return core.list_projects()


def load(slug):
    if URL:
        return _http(f"/api/p/{urllib.parse.quote(slug)}/state")
    return core.load(slug)


def apply_op(slug, op, who):
    if URL:
        return _http(f"/api/p/{urllib.parse.quote(slug)}/op", dict(op, who=who))
    return core.apply_op(slug, op, who)


def create_project(fields, who):
    if URL:
        return _http("/api/projects", {"op": "create", "fields": fields, "who": who})["slug"]
    core.ensure_home()
    return core.create_project(fields, who)


# ---------- library backend ----------

def lib_load():
    return _http("/api/library") if URL else library.load()


def lib_op(op, who):
    return _http("/api/library/op", dict(op, who=who)) if URL else library.apply_op(op, who)


def lib_add_pdf(path, who, fields):
    with open(path, "rb") as fh:
        raw = fh.read()
    if URL:
        q = urllib.parse.urlencode(dict(fields, who=who))
        r = _http("/api/library/upload?" + q, raw=raw, ctype="application/pdf", timeout=180)
        return r["id"], r["existed"]
    _, pid, existed = library.add_pdf(raw, path, who, library._clean_paper(fields))
    return pid, existed


def lib_attach(pid, path, who):
    with open(path, "rb") as fh:
        raw = fh.read()
    if URL:
        return _http(f"/api/library/upload?id={pid}&who={urllib.parse.quote(who)}", raw=raw, ctype="application/pdf", timeout=180)
    return library.attach_pdf(pid, raw, who)


def lib_import(ref, who, fields):
    if URL:
        r = _http("/api/library/import", dict(fields, ref=ref, who=who), timeout=180)
        return r["id"], r["existed"]
    _, pid, existed = library.import_ref(ref, who, library._clean_paper(fields))
    return pid, existed


def lib_import_bib(src, who, fields):
    if URL:
        r = _http("/api/library/bib", dict(fields, bib=src, who=who), timeout=60)
        return r["added"], r["skipped"]
    _, added, skipped = library.import_bib(src, who, fields.get("tags"), fields.get("projects"))
    return added, skipped


def lib_refresh(pid, who):
    if URL:
        r = _http("/api/library/refresh", {"id": pid, "who": who}, timeout=120)
        return r["changed"]
    return library.refresh(pid, who)[1]


def lib_text(pid, pages):
    if URL:
        return _http(f"/api/library/text/{pid}?pages={urllib.parse.quote(pages or '')}")
    return library.text(pid, pages)


def lib_grep(q, project, limit, topic=""):
    if URL:
        return _http("/api/library/grep?" + urllib.parse.urlencode({"q": q, "project": project or "", "limit": limit,
                                                                    "topic": topic or ""}), timeout=60)["hits"]
    return library.grep(q, project=project or "", limit=limit, topic=topic or "")


def lib_find(q, topic, project, k, full, as_json):
    if URL:
        qs = {"q": q, "topic": topic or "", "project": project or "", "k": k}
        if not as_json:
            qs.update(format="md", full="1" if full else "")
        r = _http("/api/library/find?" + urllib.parse.urlencode(qs), parse=as_json, timeout=60)
        return r if as_json else r.decode()
    return library.find(q, topic or "", project or "", k) if as_json else library.find_md(q, topic or "", project or "", k, full)


def lib_context(tid, brief):
    if URL:
        return _http(f"/api/library/context/{tid.upper()}" + ("?brief=1" if brief else ""), parse=False).decode()
    return library.topic_context(tid, brief)


def lib_pdf(pid):
    if URL:
        return _http(f"/api/library/pdf/{pid}", parse=False, timeout=120)
    with open(library.pdf_path(pid), "rb") as fh:
        return fh.read()


# ---------- project files backend ----------

def _pq(slug, path):
    return f"/api/p/{urllib.parse.quote(slug)}/{path}"


def f_upload(slug, path, who, fields):
    with open(path, "rb") as fh:
        raw = fh.read()
    if URL:
        q = urllib.parse.urlencode(dict({k: (",".join(v) if isinstance(v, list) else v) for k, v in fields.items()}, who=who))
        r = _http(_pq(slug, "upload?") + q, raw=raw, ctype="application/octet-stream", timeout=300,
                  headers={"X-Filename": urllib.parse.quote(os.path.basename(path))})
        return r["id"], r["existed"]
    _, fid, existed = files.add_file(slug, raw, os.path.basename(path), who, fields)
    return fid, existed


def f_link(slug, url, who, fields):
    if URL:
        r = _http(_pq(slug, "link"), dict(fields=fields, url=url, who=who), timeout=120)
        return r["id"], r.get("warning", ""), r.get("existed", False)
    _, fid, warn, existed = files.add_link(slug, url, who, fields)
    return fid, warn, existed


def f_doc(slug, title, text, who, fields, fid=""):
    if URL:
        return _http(_pq(slug, "doc"), dict(fields=fields, title=title, text=text, id=fid, who=who), timeout=60)["id"]
    if fid:
        files.write_doc(slug, fid, text, who)
        return fid
    return files.add_doc(slug, title, text, who, fields)[1]


def f_refetch(slug, fid, who):
    if URL:
        return _http(_pq(slug, "refetch"), {"id": fid, "who": who}, timeout=120)["changed"]
    return files.refetch(slug, fid, who)[1]


def f_text(slug, fid, pages, lines):
    if URL:
        return _http(_pq(slug, f"files/{fid}/text?") + urllib.parse.urlencode({"pages": pages or "", "lines": lines or ""}))
    return files.text(slug, fid, pages, lines)


def f_get(slug, fid):
    if URL:
        return _http(_pq(slug, f"files/{fid}?download=1"), parse=False, timeout=300)
    return files.read(slug, fid)[1]


def f_search(slug, q, k, only, as_json):
    if URL:
        qs = {"q": q, "k": k, "only": only or ""}
        if not as_json:
            qs["format"] = "md"
        r = _http(_pq(slug, "search?") + urllib.parse.urlencode(qs), parse=as_json, timeout=60)
        return r if as_json else r.decode()
    return files.search(slug, q, k, only or "") if as_json else files.search_md(slug, q, k, only or "")


def f_context(slug, level):
    if URL:
        return _http(_pq(slug, f"context?level={level}"), parse=False, timeout=60).decode()
    return files.context(slug, level)


# ---------- paper drafts backend ----------

def d_send(slug, raw, who, did="", fields=None):
    if URL:
        q = {k: (",".join(v) if isinstance(v, list) else v) for k, v in (fields or {}).items()}
        r = _http(_pq(slug, "draft?") + urllib.parse.urlencode(dict(q, who=who, id=did)), raw=raw, ctype="application/zip", timeout=300)
        return r, r["id"], r["outcome"]
    return drafts.receive(slug, raw, who, did, fields)


def d_get(slug, did, what="", **q):
    """A draft's manifest, or its source / text / diff / pdf."""
    q = {k: v for k, v in q.items() if v not in (None, "")}
    if URL:
        return _http(_pq(slug, f"drafts/{did}{'/' + what if what else ''}?") + urllib.parse.urlencode(q), parse=what != "pdf", timeout=120)
    v = q.get("v")
    return {"": lambda: drafts.manifest(slug, did, v), "pdf": lambda: drafts.pdf(slug, did, v)[2],
            "source": lambda: drafts.source(slug, did, q.get("path", ""), q.get("lines", ""), v),
            "text": lambda: drafts.pages(slug, did, q.get("pages", ""), v),
            "diff": lambda: drafts.diff(slug, did, q.get("a"), q.get("b"))}[what]()


def _links():
    try:
        with open(DRAFT_LINKS, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def _link(uid, link):
    links = dict(_links(), **{uid: link})
    os.makedirs(os.path.dirname(DRAFT_LINKS), exist_ok=True)
    tmp = f"{DRAFT_LINKS}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(links, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, DRAFT_LINKS)


# ---------- project resolution ----------

def _pin_file():
    d = os.getcwd()
    while True:
        f = os.path.join(d, ".brainboard")
        if os.path.isfile(f):
            with open(f) as fh:
                words = fh.read().split()
            return words[0] if words else ""
        parent = os.path.dirname(d)
        if parent == d:
            return ""
        d = parent


def _match(spec, projects):
    s = spec.lower()
    for test in (lambda p: p["slug"] == s, lambda p: p["title"].lower() == s):
        hit = [p for p in projects if test(p)]
        if hit:
            return hit[0]["slug"]
    hit = [p for p in projects if p["slug"].startswith(s)]
    if len(hit) == 1:
        return hit[0]["slug"]
    known = ", ".join(p["slug"] for p in projects) or "none yet; create one with project-add"
    raise ValueError(f"no single project matches {spec!r} (projects: {known})")


def resolve(a):
    projects = list_projects()
    spec = a.project or os.environ.get("BRAINBOARD_PROJECT") or _pin_file() or CFG.get("project", "")
    if spec:
        return _match(spec, projects)
    live = [p for p in projects if not p.get("archived")]
    if len(live) == 1:
        return live[0]["slug"]
    if not live:
        raise ValueError("no projects yet; create one: cli.py project-add \"Title\"")
    raise ValueError("several projects; pick one with -p SLUG or `cli.py use SLUG`: "
                     + ", ".join(p["slug"] for p in live))


# ---------- output helpers ----------

PRI_ORDER = {"P1": 0, "P2": 1, "P3": 2}
STATUS_ORDER = {"decide": 0, "doing": 1, "blocked": 2, "todo": 3, "done": 4, "skip": 5}


OUTCOME_LABEL = {"worked": "worked", "inconclusive": "inconclusive", "didnt": "didn't work"}


NODE_ICON = {"goal": "◎", "question": "?", "hypothesis": "~", "insight": "!", "direction": "→", "note": "·"}


def line(it):
    if it["id"].startswith("M") and "kind" in it:
        st = "" if it["status"] == "open" or it["kind"] in ("insight", "note") else f" [{it['status']}]"
        return f"{it['id']:<4} {it['kind']:<10} {it['title']}{st}" + (f" @{it['owner']}" if it.get("owner") else "")
    if it["id"].startswith("T") and "text" in it:
        return f"{it['id']:<4} thought    {library._first_line(it['text'])}" + (" (handled)" if it.get("done") else "")
    if it["id"].startswith("F") and "blob" in it:
        return f"{it['id']:<4} {it['kind']:<4} {'★ ' if it.get('pinned') else ''}{it['title']}{files._size(it)}" \
            + (f"  #{' #'.join(it['tags'])}" if it.get("tags") else "")
    if it["id"].startswith("D") and "versions" in it:
        good, bad = drafts.facts(it)
        return f"{it['id']:<4} {it['status']:<9} {'★ ' if it.get('pinned') else ''}{it['title']}" + (f" · {it['venue']}" if it.get("venue") else "") \
            + (f" · due {it['deadline']}" if it.get("deadline") else "") + f"  ({', '.join(good + bad)})"
    if it["id"].startswith("X") and "outcome" in it:
        out = f" [{OUTCOME_LABEL[it['outcome']]}]" if it.get("outcome") else ""
        own = f" @{it['owner']}" if it.get("owner") else ""
        return f"{it['id']:<4} exp {it['status']:<8}  {it['title']}{out}{own}"
    own = f" @{it['owner']}" if it.get("owner") else ""
    due = f"  (due {it['due']})" if it.get("due") else ""
    return f"{it['id']:<4} {it['priority']} {it['status']:<7} {it.get('progress', 0):>3}%  {it['title']}{own}{due}"


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def day(s):
    """A day as YYYY-MM-DD from: 2027-01-31, 01-31, today, tomorrow, yesterday, +3, -1, mon…sun (the next one, today
    included). '' / none / - = no day."""
    s = str(s or "").strip().lower()
    if s in ("", "none", "-"):
        return ""
    t = dt.date.today()
    if s in ("today", "tod"):
        return t.isoformat()
    if s in ("tomorrow", "tmr", "tom"):
        return (t + dt.timedelta(days=1)).isoformat()
    if s == "yesterday":
        return (t - dt.timedelta(days=1)).isoformat()
    if s[:1] in "+-" and s[1:].isdigit():
        return (t + dt.timedelta(days=int(s))).isoformat()
    if s[:3] in WEEKDAYS and s.isalpha():
        return (t + dt.timedelta(days=(WEEKDAYS.index(s[:3]) - t.weekday()) % 7)).isoformat()
    for fmt in ("%Y-%m-%d", "%m-%d"):
        try:
            d = dt.datetime.strptime(s, fmt).date()
            return (d.replace(year=t.year) if fmt == "%m-%d" else d).isoformat()
        except ValueError:
            pass
    raise ValueError(f"not a day: {s!r} (try 2027-01-31, today, tomorrow, +3, fri)")


def wrap(text, indent="    "):
    return "\n".join(textwrap.indent(textwrap.fill(p, 96), indent) if p.strip() else ""
                     for p in text.split("\n"))


# ---------- project commands ----------

def cmd_projects(a):
    projects = list_projects()
    if a.json:
        return print(json.dumps(projects, indent=1, ensure_ascii=False))
    try:
        cur = resolve(a)
    except ValueError:
        cur = ""
    if not projects:
        return print("no projects yet; create one: cli.py project-add \"Title\"")
    for p in projects:
        s = p["stats"]
        opn = s["total"] - s["counts"]["done"] - s["counts"]["skip"]
        flags = " (archived)" if p.get("archived") else ""
        dec = f"  {len(p['decide'])} to decide" if p.get("decide") else ""
        print(f"{'*' if p['slug'] == cur else ' '} {p['slug']:<28} {s['percent']:>5.1f}%  {opn:>3} open{dec}  "
              f"{p.get('icon') or ''} {p['title']}{flags}")


def cmd_project_add(a):
    f = {"title": a.title}
    for k, v in (("slug", a.slug), ("description", a.desc), ("icon", a.icon), ("color", a.color),
                 ("categories", a.cats), ("people", a.people)):
        if v:
            f[k] = v
    print("created", create_project(f, a.who))


def cmd_project_set(a):
    slug = resolve(a)
    fields = dict(kv.partition("=")[::2] for kv in a.pairs)
    m = apply_op(slug, {"op": "meta", "fields": fields}, a.who)["meta"]
    print(f"{slug}: " + ", ".join(f"{k}={m.get(k)}" for k in fields))


def cmd_use(a):
    _match(a.slug, list_projects())
    cfg = _read_config()
    cfg["project"] = a.slug
    _write_config(cfg)
    print(f"default project → {a.slug}  (in {CONFIG})")


def cmd_config(a):
    cfg = _read_config()
    if a.url is not None:
        cfg["url"] = a.url.rstrip("/")
        pw = getpass.getpass("Board password (empty for none): ") if sys.stdin.isatty() else sys.stdin.readline().strip()
        if pw:
            cfg["password"] = pw
        else:
            cfg.pop("password", None)
    if a.user is not None:
        if a.user:
            cfg["user"] = a.user.lower()
        else:
            cfg.pop("user", None)
    if a.set_who:
        cfg["who"] = a.set_who
    if a.url is not None or a.set_who or a.user is not None:
        _write_config(cfg)
    shown = {k: ("••••" if k == "password" else v) for k, v in cfg.items()}
    print(f"{CONFIG}: {json.dumps(shown)}")


# ---------- item commands (inside one project) ----------

def cmd_list(a, data):
    items = data["items"]
    if a.status:
        items = [i for i in items if i["status"] in a.status.split(",")]
    if a.priority:
        items = [i for i in items if i["priority"] in a.priority.split(",")]
    if a.owner:
        items = [i for i in items if i.get("owner") == a.owner]
    if a.cat:
        items = [i for i in items if a.cat.lower() in i["category"].lower()]
    if a.json:
        return print(json.dumps(items, indent=1, ensure_ascii=False))
    for it in items:
        print(line(it))


def cmd_show(a, data):
    if a.id.upper().startswith("T"):
        it, coll = core._find(data.get("thoughts", []), a.id.upper()), "thoughts"
        if a.json:
            return print(json.dumps(it, indent=1, ensure_ascii=False))
        print(f"{it['id']}  thought by {it['who']}, {it['at'][:16]}" + (" (handled)" if it.get("done") else "")
              + (f"  under {it['parent']}" if it.get("parent") else "") + "\n" + wrap(it["text"]))
        return
    it, coll = core._locate(data, a.id)
    if a.json:
        return print(json.dumps(it, indent=1, ensure_ascii=False))
    print(line(it))
    if coll == "files":
        for k in ("name", "url", "mime", "tags", "related", "by", "added"):
            if it.get(k):
                print(f"  {k:<9} {', '.join(it[k]) if isinstance(it[k], list) else it[k]}")
        if it.get("chars"):
            print(f"  {'text':<9} {it['chars']} characters  (file-text {it['id']}" + (" --pages 1-3)" if it.get("pages") else " --lines 1-80)"))
        if it.get("description"):
            print("\n  DESCRIPTION\n" + wrap(it["description"]))
    if coll == "drafts":
        show_draft(a.slug, it)
    for k in ("category", "due", "kind" if coll != "nodes" else "-", "location", "sources", "tex", "tags", "related", "started", "ended"):
        if coll in ("files", "drafts"):
            break
        if it.get(k):
            print(f"  {k:<9} {', '.join(it[k]) if isinstance(it[k], list) else it[k]}")
    if it.get("parent"):
        print(f"  {'under':<9} {it['parent']}")
    kids = core.map_tree(data).get(it["id"], [])
    if kids:
        print(f"  {'below':<9} " + ", ".join(k["id"] for k in kids))
    for k in ("body", "anchor", "issue", "fix", "problem", "setup", "results"):
        if it.get(k):
            print(f"\n  {k.upper()}\n" + wrap(it[k]))
    for n in it.get("notes", []):
        print(f"\n  [{n['at'][:16]} {n['who']}]\n" + wrap(n["text"]))


def cmd_set(a, data):
    if a.id.upper().startswith("T"):   # thoughts: text, done, parent
        f = {k: v for k, _, v in (kv.partition("=") for kv in a.pairs)}
        bad = set(f) - {"text", "done", "parent"}
        if bad:
            raise ValueError(f"a thought takes text, done, parent (got {', '.join(sorted(bad))})")
        if "done" in f:
            f["done"] = f["done"].lower() in ("1", "true", "yes")
        new = apply_op(a.slug, {"op": "thought_update", "id": a.id.upper(), "fields": f}, a.who)
        return print(line(core._find(new["thoughts"], a.id.upper())))
    fields = {}
    for kv in a.pairs:
        k, _, v = kv.partition("=")
        if k == "where":
            k = "location"
        if k in ("sources", "tex", "tags", "related"):
            fields[k] = [x for x in v.split(",") if x]
        elif k == "pinned":
            fields[k] = v.lower() in ("1", "true", "yes")
        elif k == "due":
            fields[k] = day(v)
        else:
            fields[k] = v
    print(line(core._locate(apply_op(a.slug, {"op": "update", "id": a.id, "fields": fields}, a.who), a.id)[0]))


def cmd_note(a, data):
    apply_op(a.slug, {"op": "note", "id": a.id, "text": a.text}, a.who)
    print(f"noted on {a.id}")


def cmd_add(a, data):
    f = {"title": a.title, "priority": a.priority}
    if a.cat:
        f["category"] = a.cat
    for k in ("issue", "fix", "location", "owner", "parent"):
        if getattr(a, k):
            f[k] = getattr(a, k)
    if a.due:
        f["due"] = day(a.due)
    new = apply_op(a.slug, {"op": "add", "fields": f}, a.who)
    print(line(new["items"][-1]))


# ---------- calendar: items with a due day are that day's to-dos ----------
def cmd_todo(a, data):
    d0 = day(a.day or "today")
    days = [(dt.date.fromisoformat(d0) + dt.timedelta(days=i)).isoformat() for i in range(7 if a.week else 1)]
    today = dt.date.today().isoformat()
    its = [i for i in data["items"] if i.get("due")]
    late = [i for i in its if i["due"] < today and i["status"] not in ("done", "skip")] if today in days else []
    if a.json:
        return print(json.dumps({"days": {d: [i for i in its if i["due"] == d] for d in days}, "overdue": late}, indent=1, ensure_ascii=False))
    key = lambda i: (i["status"] in ("done", "skip"), PRI_ORDER[i["priority"]], i["id"])
    for d in days:
        xs = sorted((i for i in its if i["due"] == d), key=key)
        left = sum(i["status"] not in ("done", "skip") for i in xs)
        print(f"{dt.date.fromisoformat(d):%a %d %b %Y}" + (" (today)" if d == today else "") + f"  {len(xs) - left}/{len(xs)} done")
        for i in xs:
            print(f"  [{'x' if i['status'] in ('done', 'skip') else ' '}] " + line(i).replace(f"  (due {d})", ""))
    if late:
        print(f"Overdue ({len(late)})")
        for i in sorted(late, key=lambda i: (i["due"], PRI_ORDER[i["priority"]])):
            print("  [ ] " + line(i))


def cmd_todo_add(a, data):
    f = {"title": a.title, "priority": a.priority, "due": day(a.day or "today")}
    for k in ("issue", "owner", "parent"):
        if getattr(a, k):
            f[k] = getattr(a, k)
    if a.cat:
        f["category"] = a.cat
    new = apply_op(a.slug, {"op": "add", "fields": f}, a.who)
    print(line(new["items"][-1]))


def _mark(a, status):
    for id_ in a.ids:
        it, coll = core._locate(load(a.slug), id_.upper())
        if coll != "items":
            raise ValueError(f"{id_} isn't an item (use set for experiments and map nodes)")
        print(line(core._find(apply_op(a.slug, {"op": "update", "id": it["id"], "fields": {"status": status}}, a.who)["items"], it["id"])))


def cmd_done(a, data):
    _mark(a, "done")


def cmd_undone(a, data):
    _mark(a, "todo")


def cmd_thought(a, data):
    apply_op(a.slug, {"op": "thought", "text": a.text, **({"parent": a.parent} if a.parent else {})}, a.who)
    print("thought added")


def cmd_thoughts(a, data):
    for t in data.get("thoughts", []):
        if t.get("done") and not a.all:
            continue
        mark = "x" if t.get("done") else " "
        print(f"[{mark}] {t['id']} {t['at'][:16]} {t['who']}: {t['text']}")


def cmd_inbox(a, data):
    """Per item: notes by the person (or --from) posted after my own last note on that item, plus their open thoughts."""
    me, found = a.who, False
    frm = None if a.frm == "all" else set(a.frm.split(","))
    tags = lambda n: me.lower() in (n.get("mentions") or core.mentions(n.get("text", "")))
    asks = lambda n: n["who"] != me and (frm is None or n["who"] in frm or tags(n))   # an @mention always counts
    for it in data["items"] + data.get("experiments", []) + data.get("nodes", []) + data.get("files", []) + data.get("drafts", []):
        notes = it.get("notes", [])
        mine = [k for k, n in enumerate(notes) if n["who"] == me]
        start = mine[-1] + 1 if mine else 0
        waiting = [n for n in notes[start:] if asks(n)]
        if not waiting:
            continue
        found = True
        print(line(it))
        for n in waiting:
            print(f"  [{n['at'][:16]} {n['who']}{'  → @' + me if tags(n) else ''}]\n" + wrap(n["text"]))
        print()
    th = [t for t in data.get("thoughts", []) if not t.get("done") and asks(t)]
    if th:
        found = True
        print("Open thoughts:")
        for t in th:
            print(f"  {t['id']} {t['at'][:16]} {t['who']}{' → @' + me if tags(t) else ''}: {t['text']}")
    if not found:
        print(f"nothing waiting for {me}")


def cmd_mentions(a):
    """Every project: notes that tag @<you> and that you haven't answered on that item yet, and open thoughts that tag you."""
    me, found = a.who.lower(), False
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.days)).timestamp()
    ts = lambda iso: dt.datetime.fromisoformat(iso).timestamp() if iso else 0
    for p in list_projects():
        if p.get("archived") and not a.archived:
            continue
        data = load(p["slug"])
        hits = []
        for it in data["items"] + data.get("experiments", []) + data.get("nodes", []) + data.get("files", []) + data.get("drafts", []):
            notes = it.get("notes", [])
            mine = [k for k, n in enumerate(notes) if n["who"].lower() == me]
            start = mine[-1] + 1 if mine else 0
            for n in notes[start:]:
                if me in (n.get("mentions") or core.mentions(n["text"])) and ts(n["at"]) >= since:
                    hits.append((it, n))
        th = [t for t in data.get("thoughts", []) if not t.get("done") and t["who"].lower() != me
              and me in (t.get("mentions") or core.mentions(t["text"])) and ts(t["at"]) >= since]
        if not hits and not th:
            continue
        found = True
        print(f"== {p['slug']}  ({p['title']})")
        for it, n in hits:
            print(f"{line(it)}\n  [{n['at'][:16]} {n['who']}]\n" + wrap(n["text"]))
        for t in th:
            print(f"  {t['id']} {t['at'][:16]} {t['who']}: {t['text']}")
        print()
    if not found:
        print(f"nobody is waiting on @{me}")


def _recap_print(v):
    facts, rec = v["facts"], v["recap"]
    names = {p["slug"]: p["title"] for p in facts["projects"]}
    ids = lambda x: f"  ({', '.join(x['ids'])})" if x["ids"] else ""
    changes = lambda evs: f"{len(evs)} change" + ("" if len(evs) == 1 else "s")
    print(f"# {dt.date.fromisoformat(v['day']):%A %d %B %Y}")
    if not rec:
        for p in facts["projects"]:
            if not p["events"]:
                continue
            print(f"\n## {p['title']}  ({changes(p['events'])})")
            for label, k in (("Done", "done"), ("Decided", "decided"), ("Raised for a decision", "raised"), ("Experiments", "experiments")):
                for x in p[k]:
                    print(f"- {label}: {x['id']} {x['title']}" + (f" ({' '.join(filter(None, (x['status'], x['outcome'])))})" if k == "experiments" else ""))
            if p["added"] or p["notes"]:
                print(f"- {p['added']} added, {p['notes']} notes and thoughts")
        if facts["library"]["events"]:
            print(f"\n## Library  ({changes(facts['library']['events'])})")
        print("\nNo recap written for this day yet" + (": recap --write writes one." if v["enabled"] else ", and no model is configured to write one."))
        return
    print(f"\n**{rec['headline']}**\n\n{rec['overview']}")
    for p in rec["projects"]:
        print(f"\n## {names.get(p['slug'], p['slug'])}\n{p['summary']}")
        for k in recap.SECTIONS:
            if p[k]:
                print(f"\n{k.capitalize()}")
                for x in p[k]:
                    print(f"- {x['text']}{ids(x)}")
    if rec["library"]:
        print("\n## Library")
        for x in rec["library"]:
            print(f"- {x['text']}{ids(x)}")
    print(f"\n## Next: {dt.date.fromisoformat(rec['next_day']):%A %d %B}")
    for n in rec["next"]:
        print(f"{n['index'] + 1}. [{n['priority']}] {n['title']}  ({n['slug']}{' ' + n['id'] if n['id'] else ''})"
              + (f"  → on the calendar as {n['planned']}" if n["planned"] else "") + (f"\n   {n['why']}" if n["why"] else ""))
    print(f"\n(written {rec['at'][:16].replace('T', ' ')} by {rec['model']}" + ("; the day has changed since: recap --write updates it)" if v["stale"] else ")"))


def cmd_recap(a):
    import accounts
    d = day(a.day or "today")
    if URL:
        get = lambda: _http("/api/recap?day=" + d, timeout=60)
        post = lambda body: _http("/api/recap", dict(body, day=d, who=a.who), timeout=60)
    else:
        me = accounts.ADMIN["name"]
        get = lambda: recap.view(me, d, set(core.slugs()))
        post = lambda body: recap.write(me, d, set(core.slugs()), wait=True) if body["op"] == "write" else \
            recap.plan(me, d, body["index"], set(core.slugs()), a.who)
    if a.write:
        post({"op": "write"})
        v = get()
        while v["running"]:
            time.sleep(3)
            v = get()
        if v["error"]:
            raise RuntimeError(v["error"])
    for n in (a.plan or "").split(","):
        if n.strip():
            post({"op": "plan", "index": int(n) - 1})
    v = get()
    print(json.dumps(v, indent=1, ensure_ascii=False)) if a.json else _recap_print(v)


def cmd_search_all(a):
    """The whole board's search index: every project, note, file, draft, paper, idea, topic and chat you can see."""
    q = {"q": a.query, "limit": a.k}
    if a.kinds:
        q["kinds"] = a.kinds
    if a.project_only:
        q["project"] = a.project_only
    if URL:
        r = _http("/api/search?" + urllib.parse.urlencode(q))
        hits = r["hits"]
        for h in hits:
            h["snippet"] = re.sub(r"</?mark>", lambda m: "]" if m.group(0)[1] == "/" else "[", html.unescape(h["snippet_html"]))
    else:
        import search
        r = search.query(a.query, kinds=a.kinds.split(",") if a.kinds else None, project=a.project_only, limit=a.k)
        hits = r["hits"]
        for h in hits:
            h["snippet"] = search.to_text(h["snippet"])
            h["slug"] = "library" if h["scope"].startswith("@") else h["scope"]
    if a.json:
        return print(json.dumps(hits, indent=1, ensure_ascii=False))
    if not hits:
        return print(f"nothing matches {a.query!r}")
    for h in hits:
        where = {"note": f"note #{int(h['sub']) + 1}" if h["sub"].isdigit() else "note", "chat": "chat message"}.get(h["kind"], h["sub"])
        who = f" {h['who']}" if h["kind"] in ("note", "chat") and h.get("who") else ""
        more = f" (+{h['more']} more)" if h.get("more") else ""
        print(f"{h['slug']:<22} {h['id']:<5} {h['kind']:<10} {where or '':<16}{who} {h['title'][:60]}{more}")
        print(wrap(re.sub(r"\s+", " ", h["snippet"]).strip()))
    print(f"\n{r['total']} result(s); open one with  bb -p SLUG show ID  (library: bb show P12)")


def cmd_reindex(a):
    import search
    if URL:
        raise ValueError("reindex runs on the server host (without BRAINBOARD_URL); the server also keeps the index in step itself")
    t = time.time()
    n, gone = (search.rebuild if a.full else search.sync_all)(print)
    print(f"index: {n} unit(s) updated, {gone} removed in {time.time() - t:.1f}s; {search.stats()['docs']} passages indexed")


def _local_db(what):
    if URL:
        raise ValueError(f"{what} runs on the server host, against its data directory (without BRAINBOARD_URL)")
    core.ensure_home()
    return core.db


def cmd_export(a):
    n = _local_db("export").export(a.dir)
    print(f"exported {n} project(s), the library, chats and accounts as JSON into {a.dir}")


def cmd_backup(a):
    _local_db("backup").backup(a.file)
    print(f"backed up the database to {a.file} ({os.path.getsize(a.file) >> 10} KiB)")


def cmd_db_info(a):
    d = _local_db("db-info")
    import search
    c = d.conn()
    count = lambda t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
    print(f"database   {d.FILE} ({os.path.getsize(d.FILE) >> 10} KiB)")
    print(f"migrated   {d.kv_get('migrated')}")
    print(f"projects {count('projects')} · records {count('records')} · notes {count('notes')} · activity {count('activity')} · "
          f"chats {count('chats')} · accounts {count('accounts')}")
    st = search.stats()
    print(f"search     {st['docs']} passages in {st['units']} units: " + ", ".join(f"{k} {v}" for k, v in sorted(st["by_kind"].items())))


def cmd_import_project(a):
    """A project from a JSON file (an export, or one from trash/), under its own slug or --slug."""
    with open(a.file, encoding="utf-8") as fh:
        data = json.load(fh)
    slug = a.slug or os.path.basename(a.file).split(".")[0]
    _local_db("import-project")
    if core.exists(slug):
        raise ValueError(f"project {slug!r} already exists; pass --slug NEW")
    data["meta"].pop("slug", None)
    core.save(slug, data)
    print(f"imported {slug}: {len(data.get('items', []))} items, "
          f"{sum(len(r.get('notes') or []) for k in core.db.PROJECT_COLLS for r in data.get(k) or [])} notes")


def cmd_exp(a, data):
    exps = data.get("experiments", [])
    if a.status:
        exps = [x for x in exps if x["status"] in a.status.split(",")]
    if a.json:
        return print(json.dumps(exps, indent=1, ensure_ascii=False))
    order = {s: k for k, s in enumerate(["running", "planned", "done", "failed", "dropped"])}
    for x in sorted(exps, key=lambda x: (order[x["status"]], x["id"])):
        print(line(x))
    if not exps:
        print("no experiments" + (" with that status" if a.status else " yet; add one with exp-add"))


def cmd_exp_add(a, data):
    f = {"title": a.title, "status": a.status}
    for k, v in (("problem", a.problem), ("setup", a.setup), ("location", a.where),
                 ("related", a.related), ("owner", a.owner), ("parent", a.parent)):
        if v:
            f[k] = v
    new = apply_op(a.slug, {"op": "add", "coll": "experiments", "fields": f}, a.who)
    print(line(new["experiments"][-1]))


def cmd_map(a, data):
    """The research map as an indented tree: what's asked, tried, learned and opened up, with progress per branch."""
    kids = core.map_tree(data)
    m = data["meta"]
    root = core.map_progress(kids)
    print(f"{m.get('icon') or ''} {m['title']}" + (f"  ({root}% of the mapped work done)" if root is not None else ""))
    if not kids:
        print("  (empty map: add a question with node-add, then hang experiments under it with set X.. parent=M..)")

    def tag(r):
        k = core.kind_of(r)
        if k == "experiment":
            return f"exp {r['status']}" + (f", {OUTCOME_LABEL[r['outcome']]}" if r.get("outcome") else "")
        if k == "item":
            return f"item {r['priority']} {r['status']} {r.get('progress', 0)}%"
        if k == "thought":
            return "thought" + (", handled" if r.get("done") else "")
        if k == "file":
            return r["kind"]
        return k + ("" if r["status"] == "open" or k in ("insight", "note") else f", {r['status']}")

    unsorted = [r for r in kids.get("", []) if r["id"][0] == "X"]
    kids[""] = [r for r in kids.get("", []) if r["id"][0] != "X"]

    def walk(pid, depth):
        for r in kids.get(pid, []):
            if a.open and not kids.get(r["id"]) and (r.get("done") or r.get("status") in ("done", "skip", "failed", "dropped")):
                continue
            title = r.get("title") or library._first_line(r.get("text", ""))
            pr = core.map_progress(kids, r["id"])
            print(f"{'  ' * depth}- {r['id']} [{tag(r)}] {title}" + (f"  ({pr}% below)" if pr is not None else ""))
            if a.full and r.get("body"):
                print(textwrap.indent(r["body"].strip(), "  " * depth + "    "))
            walk(r["id"], depth + 1)
    walk("", 1)
    if a.open:
        unsorted = [r for r in unsorted if r["status"] in ("planned", "running")]
    if unsorted:
        print(f"\n  Experiments not on a branch yet (`set X.. parent=M..`):")
        kids["_u"] = unsorted
        walk("_u", 2)
    loose = [r for r in data["items"] if not r.get("parent") and r["status"] not in ("done", "skip")]
    if loose and not a.open:
        print(f"\n{len(loose)} open items aren't on the map (`set N.. parent=M..` places one).")


def cmd_node_add(a, data):
    f = {"title": a.title, "kind": a.kind}
    for k, v in (("body", a.body), ("parent", a.parent), ("related", a.related), ("status", a.status),
                 ("owner", a.owner), ("tags", a.tags)):
        if v:
            f[k] = v.replace("\\n", "\n") if k == "body" else v
    new = apply_op(a.slug, {"op": "add", "coll": "nodes", "fields": f}, a.who)
    print(line(new["nodes"][-1]) + (f"  (under {new['nodes'][-1]['parent']})" if new["nodes"][-1].get("parent") else ""))


def cmd_summary(a, data):
    s = core.stats(data)
    m = data["meta"]
    print(f"{m.get('icon', '')} {m['title']}  [{a.slug}]")
    print(f"Overall {s['percent']}% (priority-weighted)  ·  {s['total']} items  ·  {s['open_thoughts']} open thoughts")
    print("  " + "  ".join(f"{k}:{v}" for k, v in s["counts"].items()))
    if any(s["experiments"].values()):
        print("  experiments  " + "  ".join(f"{k}:{v}" for k, v in s["experiments"].items() if v))
    cats = {}
    for it in data["items"]:
        c = cats.setdefault(it["category"], [0, 0])
        c[0] += 1
        c[1] += it["status"] in ("done", "skip")
    for c, (n, d) in cats.items():
        print(f"  {c:<34} {d}/{n}")


def cmd_next(a, data):
    live = [i for i in data["items"] if i["status"] not in ("done", "skip")]
    live.sort(key=lambda i: (STATUS_ORDER[i["status"]], PRI_ORDER[i["priority"]], i["id"]))
    for it in live[: a.n]:
        print(line(it))


# ---------- project files and resources ----------

def _file_fields(a):
    f = {}
    for k in ("title", "desc", "tags", "related"):
        v = getattr(a, k, None)
        if v:
            f["description" if k == "desc" else k] = v.replace("\\n", "\n") if k == "desc" else v
    return f


def cmd_files(a, data):
    fs = data.get("files", [])
    if a.kind:
        fs = [f for f in fs if f["kind"] in a.kind.split(",")]
    if a.tag:
        fs = [f for f in fs if a.tag in f.get("tags", [])]
    if a.q:
        ql = a.q.lower()
        fs = [f for f in fs if ql in " ".join([f["title"], f.get("name", ""), f.get("url", ""), f.get("description", ""), " ".join(f.get("tags", []))]).lower()]
    if a.json:
        return print(json.dumps(fs, indent=1, ensure_ascii=False))
    for f in sorted(fs, key=lambda f: (not f.get("pinned"), f["id"])):
        print(line(f))
    if not fs:
        print("no files" + (" match" if a.kind or a.tag or a.q else " yet; add some with file-add"))


def cmd_file_add(a, data):
    f = _file_fields(a)
    if a.doc:
        if a.file:
            with open(os.path.expanduser(a.file), encoding="utf-8") as fh:
                text = fh.read()
        else:
            text = a.text.replace("\\n", "\n") if a.text is not None else sys.stdin.read()
        f.pop("title", None)
        print(f"added  {f_doc(a.slug, a.doc, text, a.who, f)}  doc “{a.doc}”")
    for url in a.url or []:
        fid, warn, existed = f_link(a.slug, url, a.who, f)
        print(f"{'exists' if existed else 'added '} {fid}  ← {url}" + (f"  (saved without its text: {warn})" if warn else ""))
    for path in a.paths:
        try:
            fid, existed = f_upload(a.slug, os.path.expanduser(path), a.who, f)
            print(f"{'exists' if existed else 'added '} {fid}  ← {os.path.basename(path)}")
        except (ValueError, OSError) as e:
            print(f"failed  {os.path.basename(path)}: {e}")
    if not (a.doc or a.url or a.paths):
        sys.exit("give files to upload, --url URL, or --doc TITLE (with --file, --text or stdin)")


def cmd_file_text(a, data):
    t = f_text(a.slug, a.id.upper(), a.pages, a.lines)
    print(t["text"])
    if not a.pages and t.get("pages", 0) > 3:
        print(f"\n[{t['pages']} pages; use --pages to read part of it]", file=sys.stderr)


def cmd_file_get(a, data):
    f = core._find(data.get("files", []), a.id.upper())
    raw = f_get(a.slug, f["id"])
    out = a.out or f.get("name") or f"{f['id']}.{f['blob'].split('.')[-1]}"
    with open(out, "wb") as fh:
        fh.write(raw)
    print(f"wrote {out} ({len(raw) // 1024} KB)")


def cmd_file_write(a, data):
    if a.file:
        with open(os.path.expanduser(a.file), encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = a.text.replace("\\n", "\n") if a.text is not None else sys.stdin.read()
    f_doc(a.slug, "", text, a.who, {}, a.id.upper())
    print(f"wrote {a.id.upper()} ({len(text)} characters; the old version is in trash/)")


def cmd_file_refetch(a, data):
    print(f"{a.id.upper()}: " + ("updated" if f_refetch(a.slug, a.id.upper(), a.who) else "unchanged"))


def cmd_file_delete(a, data):
    apply_op(a.slug, {"op": "delete", "id": a.id.upper()}, a.who)
    print(f"deleted {a.id.upper()} (its content is kept in trash/)")


# ---------- paper drafts ----------

def show_draft(slug, d):
    for k in ("path", "repo", "link", "tags", "related"):
        if d.get(k):
            print(f"  {k:<9} {', '.join(d[k]) if isinstance(d[k], list) else d[k]}")
    if d.get("description"):
        print("\n  DESCRIPTION\n" + wrap(d["description"]))
    if not d["versions"]:
        return
    v, m = d["versions"][-1], d_get(slug, d["id"])
    if v.get("commit"):
        print(f"  {'commit':<9} {v['commit']} on {v['branch']}, {v['commit_at'][:10]}: {v['subject']}")
    print(f"\n  OUTLINE (~{v['words']} words" + (f" + {v['appendix_words']} in the appendix" if v["appendix_words"] else "") + ")")
    for o in m["outline"]:
        print(f"    {'  ' * max(0, o['level'] - 1)}{'[app] ' if o['appendix'] else ''}{o['title']}  {o['words']}w  {o['file']}:{o['line']}")
    for label, rows in (("TO-DOS IN THE TEXT", [f"{t['file']}:{t['line']}  {t['text']}" for t in m["todos"]]),
                        ("UNDEFINED IN THE LAST BUILD", m["undefined"]), ("NOT SENT", m["warnings"])):
        if rows:
            print(f"\n  {label}\n" + "\n".join("    " + r for r in rows))
    print("\n  VERSIONS")
    for v in reversed(d["versions"][-8:]):
        print(f"    v{v['n']}  {v['at'][:16]} {v['who']}  {v['pages']}p ~{v['words']}w  {v['commit']}" + (f"  changed {', '.join(v['changed'])}" if v["changed"] else ""))


def cmd_drafts(a, data):
    ds = data.get("drafts", [])
    if a.json:
        return print(json.dumps(ds, indent=1, ensure_ascii=False))
    for d in sorted(ds, key=lambda d: (not d.get("pinned"), d["id"])):
        print(line(d))
        here = _links().get(d["uid"], {}).get("path")
        print(f"     ← {here or (d.get('path') or 'no folder') + ' (not linked on this computer)'}")
    if not ds:
        print("no drafts yet; add one with draft-add FOLDER")


def _home(path):
    h = os.path.expanduser("~")
    return "~" + path[len(h):] if path.startswith(h + os.sep) else path


def _report(d, outcome):
    v = d["versions"][-1]
    print(f"{ {'new': 'added', 'version': 'synced', 'updated': 'refreshed'}[outcome] } {line(d)}"
          + (f"\n     changed: {', '.join(v['changed'])}" if v["changed"] and outcome == "version" else ""))


def cmd_draft_add(a, data):
    root = os.path.realpath(os.path.expanduser(a.folder))
    if os.path.isfile(root) and root.endswith(".tex"):
        root, a.main = os.path.dirname(root), os.path.basename(root)
    links = _links()
    for d in data.get("drafts", []):
        ln = links.get(d["uid"], {})
        if ln.get("path") == root and (not a.main or drafts.find_main(root, a.main) == ln.get("main")):
            raise ValueError(f"that folder is already {d['id']}; use draft-sync {d['id']}")
    f = {k: getattr(a, k) for k in ("title", "venue", "status", "deadline", "link", "tags", "related") if getattr(a, k)}
    if a.desc:
        f["description"] = a.desc.replace("\\n", "\n")
    info, raw = drafts.pack(root, a.main or "", a.pdf or "")
    st, did, outcome = d_send(a.slug, raw, a.who, "", dict(f, path=_home(root)))
    d = core._find(st["drafts"], did)
    _link(d["uid"], {"path": root, "main": info["main"], "pdf": a.pdf or "", "board": URL or core.HOME, "project": a.slug, "id": did})
    _report(d, outcome)


def cmd_draft_sync(a, data=None):
    links, board, failed = _links(), URL or core.HOME, False
    if a.folder:
        if not a.id or a.all:
            raise ValueError("--folder links one draft: draft-sync D01 --folder PATH")
        d, root = core._find(data.get("drafts", []), a.id.upper()), os.path.realpath(os.path.expanduser(a.folder))
        links[d["uid"]] = {"path": root, "main": drafts.find_main(root, a.main or ""), "pdf": a.pdf or "", "board": board,
                           "project": a.slug, "id": d["id"]}
        _link(d["uid"], links[d["uid"]])
        data = apply_op(a.slug, {"op": "update", "id": d["id"], "fields": {"path": _home(root)}}, a.who)
    if not a.all:
        boards = [(a.slug, data)]
    else:
        known = {p["slug"] for p in list_projects()}
        boards = [(s, load(s)) for s in sorted({x["project"] for x in links.values() if x["board"] == board}) if s in known]
    n = 0
    for slug, st in boards:
        for d in st.get("drafts", []):
            if a.id and d["id"] != a.id.upper():
                continue
            n += 1
            ln = links.get(d["uid"])
            if not ln:
                print(f"skipped   {d['id']} {d['title']}: not linked on this computer (draft-sync {d['id']} --folder PATH)")
                failed = failed or bool(a.id)
                continue
            try:
                info, raw = drafts.pack(ln["path"], ln["main"], ln.get("pdf", ""))
                if drafts.same(d["versions"][-1] if d["versions"] else None, info):
                    print(f"unchanged {line(d)}")
                    continue
                new, did, outcome = d_send(slug, raw, a.who, d["id"])
                _report(core._find(new["drafts"], did), outcome)
            except (ValueError, OSError) as e:
                failed = True
                print(f"failed    {d['id']} {d['title']}: {e}", file=sys.stderr)
    if not n:
        print(f"no such draft: {a.id}" if a.id else "no drafts to sync; add one with draft-add FOLDER")
    if failed or (a.id and not n):
        sys.exit(1)


def cmd_draft_text(a, data):
    did = a.id.upper()
    if a.pages:
        return print(d_get(a.slug, did, "text", pages=a.pages, v=a.version)["text"])
    t = d_get(a.slug, did, "source", path=a.file, lines=a.lines, v=a.version)
    print(t["text"])
    print(f"\n[{did} v{t['version']} {t['path']}, {t['lines']} lines]", file=sys.stderr)


def cmd_draft_diff(a, data):
    t = d_get(a.slug, a.id.upper(), "diff", a=a.from_, b=a.to)
    print(t["text"] or "no difference")
    print(f"\n[{t['id']} v{t['from']} → v{t['to']}]", file=sys.stderr)


def cmd_draft_pdf(a, data):
    d = core._find(data.get("drafts", []), a.id.upper())
    raw, out = d_get(a.slug, d["id"], "pdf", v=a.version), a.out or f"{d['id']}.pdf"
    with open(out, "wb") as fh:
        fh.write(raw)
    print(f"wrote {out} ({len(raw) // 1024} KB)")


def cmd_draft_delete(a, data):
    d = core._find(data.get("drafts", []), a.id.upper())
    apply_op(a.slug, {"op": "delete", "id": d["id"]}, a.who)
    print(f"deleted {d['id']} from the board (its synced versions are in trash/; the paper's own folder is untouched)")


def cmd_search(a, data):
    r = f_search(a.slug, a.question, a.n, a.only, a.json)
    if a.json:
        return print(json.dumps(r, indent=1, ensure_ascii=False))
    sys.stdout.write(r)


def cmd_context(a, data):
    sys.stdout.write(f_context(a.slug, "brief" if a.brief else "full" if a.full else "normal"))


# ---------- paper library (no project needed) ----------

def pline(p):
    who = (p["authors"][0].split()[-1] + (" et al." if len(p["authors"]) > 1 else "")) if p.get("authors") else "?"
    short = f"{p['short']}: " if p.get("short") and not p["title"].startswith(p["short"]) else ""
    flags = ("" if p.get("pdf") else " [no pdf]") + (" [card]" if p.get("card", {}).get("tldr") else "")
    return f"{p['id']:<5} {p.get('reading', ''):<8} {who} {p.get('year') or ''} · {short}{p['title']}{flags}"


def _lib_fields(a):
    f = {}
    for k in ("tags", "projects", "reading"):
        v = getattr(a, k, None)
        if v:
            f[k] = v
    return f


def cmd_papers(a):
    lib = lib_load()
    ps = lib["papers"]
    if a.project:
        ps = [p for p in ps if a.project in p.get("projects", [])]
    if a.tag:
        ps = [p for p in ps if a.tag in p.get("tags", [])]
    if a.reading:
        ps = [p for p in ps if p.get("reading") in a.reading.split(",")]
    if a.topic:
        tree = set(library.subtree(lib, a.topic.upper()))
        ps = [p for p in ps if tree & set(p.get("topics", []))]
    if a.q:
        ql = a.q.lower()
        ps = [p for p in ps if ql in " ".join([p["title"], p.get("short", ""), " ".join(p.get("tags", [])),
                                                " ".join(p.get("authors", [])), p.get("venue", "")]).lower()]
    if a.json:
        return print(json.dumps(ps, indent=1, ensure_ascii=False))
    for p in ps:
        print(pline(p))
    if not ps:
        print("no papers" + (" match" if (a.q or a.project or a.tag or a.reading or a.topic) else " yet; add some with paper-add"))


def show_paper(p, as_json=False):
    if as_json:
        return print(json.dumps(p, indent=1, ensure_ascii=False))
    print(pline(p))
    for k in ("authors", "venue", "doi", "arxiv", "url", "bibkey", "tags", "projects", "topics"):
        if p.get(k):
            print(f"  {k:<9} {', '.join(p[k]) if isinstance(p[k], list) else p[k]}")
    if p.get("pdf"):
        print(f"  {'pdf':<9} {p.get('pages', 0)} pages  (paper-text {p['id']} --pages 1-3)")
    for k in ("abstract", "summary"):
        if p.get(k):
            print(f"\n  {k.upper()}\n" + wrap(p[k]))
    card = p.get("card") or {}
    if card:
        print(f"\n  CARD  (by {card.get('by', '?')}, {card.get('at', '')[:10]})")
        for k in library.CARD_TEXT + library.CARD_LISTS:
            if card.get(k):
                v = ", ".join(card[k]) if isinstance(card[k], list) else card[k]
                print(f"  · {k}\n" + wrap(v, "      "))
    for n in p.get("notes", []):
        print(f"\n  [{n['at'][:16]} {n['who']}]\n" + wrap(n["text"]))


def cmd_paper_add(a):
    f = _lib_fields(a)
    if a.bib:
        with open(os.path.expanduser(a.bib), encoding="utf-8") as fh:
            added, skipped = lib_import_bib(fh.read(), a.who, f)
        print(f"added {len(added)}: {' '.join(added) or '-'}; already there: {' '.join(skipped) or '-'}")
    for path in a.pdf or []:
        try:
            pid, existed = lib_add_pdf(os.path.expanduser(path), a.who, f)
            print(f"{'exists' if existed else 'added '} {pid}  ← {os.path.basename(path)}")
        except (ValueError, OSError) as e:
            print(f"failed  {os.path.basename(path)}: {e}")
    for ref in a.refs:
        try:
            pid, existed = lib_import(ref, a.who, f)
            print(f"{'exists' if existed else 'added '} {pid}  ← {ref}")
        except ValueError as e:
            print(f"failed  {ref}: {e}")
    if not (a.bib or a.pdf or a.refs):
        sys.exit("give arXiv ids / DOIs / links, --pdf FILE…, or --bib FILE")


def _paper_set_fields(pairs):
    fields = {}
    for kv in pairs:
        k, _, v = kv.partition("=")
        fields[k] = v
    return fields


def cmd_paper_set(a):
    st = lib_op({"op": "paper_update", "id": a.id, "fields": _paper_set_fields(a.pairs)}, a.who)
    print(pline(core._find(st["papers"], a.id)))


def cmd_paper_card(a):
    if a.file:
        with open(os.path.expanduser(a.file), encoding="utf-8") as fh:
            card = json.load(fh)
    else:
        card = _paper_set_fields(a.pairs)
    extra = {k: card.pop(k) for k in list(card) if k in library.PAPER_FIELDS}   # a card file may carry short/tags/…
    fields = dict(extra, card=card) if card else extra
    st = lib_op({"op": "paper_update", "id": a.id, "fields": fields}, a.who)
    print(pline(core._find(st["papers"], a.id)))


def cmd_paper_refresh(a):
    ps = lib_load()["papers"]
    ids = a.ids or [p["id"] for p in ps if not p.get("venue") or p.get("venue") == "arXiv" or not p.get("abstract")]
    for pid in ids:
        try:
            ch = lib_refresh(pid, a.who)
            print(f"{pid}: {'updated ' + ', '.join(ch) if ch else 'nothing new'}")
        except (ValueError, KeyError) as e:
            print(f"{pid}: failed: {e}")


def cmd_paper_text(a):
    t = lib_text(a.id, a.pages)
    print(t["text"])
    if not a.pages and t["pages"] > 3:
        print(f"\n[{t['pages']} pages; use --pages to read part of it]", file=sys.stderr)


def cmd_paper_pdf(a):
    raw = lib_pdf(a.id)
    out = a.out or f"{a.id}.pdf"
    with open(out, "wb") as fh:
        fh.write(raw)
    print(f"wrote {out} ({len(raw) // 1024} KB)")


def cmd_paper_attach(a):
    lib_attach(a.id, os.path.expanduser(a.file), a.who)
    print(f"attached {a.file} to {a.id}")


def cmd_paper_delete(a):
    lib_op({"op": "paper_delete", "id": a.id}, a.who)
    print(f"deleted {a.id} (files kept in library/trash)")


def cmd_grep(a):
    hits = lib_grep(a.query, a.project, a.n, a.topic)
    for h in hits:
        where = "meta" if h["page"] == "meta" else f"p.{h['page']}"
        print(f"{h['id']:<5} {where:<5} ×{h['count']:<3} {h['short'][:28]:<28}  …{h['snippet']}…")
    if not hits:
        print("no matches")


def cmd_bib(a):
    if URL:
        q = urllib.parse.urlencode({"ids": ",".join(a.ids), "project": a.project or ""})
        return sys.stdout.write(_http("/api/library/bib?" + q, parse=False).decode())
    ps = [p for p in library.load()["papers"] if (not a.ids or p["id"] in a.ids)
          and (not a.project or a.project in p.get("projects", []))]
    sys.stdout.write(library.bibtex(ps))


LIB_ID = lambda x: bool(x) and x[0] in "PIC" and x[1:].isdigit()


def iline(i):
    refs = f"  ← {', '.join(i['builds_on'])}" if i.get("builds_on") else ""
    prom = f"  → {', '.join(x['project'] + '/' + x['id'] for x in i.get('promoted', []))}" if i.get("promoted") else ""
    return f"{i['id']:<5} {i['status']:<9} {i['title']}{refs}{prom}"


def show_idea(i, as_json=False):
    if as_json:
        return print(json.dumps(i, indent=1, ensure_ascii=False))
    print(iline(i))
    for k in ("projects", "tags", "topics"):
        if i.get(k):
            print(f"  {k:<9} {', '.join(i[k])}")
    print(f"  {'by':<9} {i.get('by', '?')}, {i.get('added', '')[:10]}")
    for k in ("pitch", "questions"):
        if i.get(k):
            print(f"\n  {k.upper()}\n" + wrap(i[k]))
    for n in i.get("notes", []):
        print(f"\n  [{n['at'][:16]} {n['who']}]\n" + wrap(n["text"]))


def cmd_ideas(a):
    ideas = lib_load().get("ideas", [])
    if a.project:
        ideas = [i for i in ideas if a.project in i.get("projects", [])]
    if a.status:
        ideas = [i for i in ideas if i["status"] in a.status.split(",")]
    if a.json:
        return print(json.dumps(ideas, indent=1, ensure_ascii=False))
    order = {s: k for k, s in enumerate(library.IDEA_STATUSES)}
    for i in sorted(ideas, key=lambda i: (order[i["status"]], i["id"])):
        print(iline(i))
    if not ideas:
        print("no ideas" + (" match" if a.project or a.status else " yet; add one with idea-add"))


def cmd_idea_add(a):
    f = {"title": a.title}
    for k, v in (("pitch", a.pitch), ("questions", a.questions), ("builds_on", a.builds_on),
                 ("projects", a.projects or a.project), ("tags", a.tags), ("status", a.status), ("topics", a.topics)):
        if v:
            f[k] = v
    for k in ("pitch", "questions"):  # shells pass "\n" literally inside double quotes
        if k in f:
            f[k] = f[k].replace("\\n", "\n")
    st = lib_op({"op": "idea_add", "fields": f}, a.who)
    print(iline(core._find(st["ideas"], st["last"])))


def cmd_idea_promote(a):
    if not a.project:
        sys.exit("error: say which project: idea-promote -p SLUG I03 [--as experiment]")
    slug = _match(a.project, list_projects())
    st = lib_op({"op": "idea_promote", "id": a.id, "project": slug, "as": a.as_}, a.who)
    i = core._find(st["ideas"], a.id)
    print(f"{a.id} → {i['promoted'][-1]['project']}/{i['promoted'][-1]['id']}")


def tline(t, n):
    return f"{t['id']:<5} {t['title']}  ({n} paper{'' if n == 1 else 's'})"


def cmd_topics(a):
    data = lib_load()
    topics, ps = data.get("topics", []), data["papers"]
    if a.project:
        ps = [p for p in ps if a.project in p.get("projects", [])]
    if a.json:
        return print(json.dumps(topics, indent=1, ensure_ascii=False))

    def walk(parent, depth):
        for t in [t for t in topics if t.get("parent", "") == parent]:
            tree = set(library.subtree(data, t["id"]))
            mine = [p["id"] for p in ps if tree & set(p.get("topics", []))]
            print("  " * depth + tline(t, len(mine)))
            if a.papers:
                direct = [p for p in ps if t["id"] in p.get("topics", [])]
                for p in direct:
                    star = "*" if p["topics"][0] == t["id"] else " "
                    print("  " * depth + f"      {star}{p['id']} {p.get('short') or p['title'][:60]}")
            walk(t["id"], depth + 1)
    walk("", 0)
    loose = [p["id"] for p in ps if not p.get("topics")]
    if not topics:
        print("no topics yet; add one with topic-add")
    if loose:
        print(f"\nunsorted ({len(loose)}): {', '.join(loose)}")
    if a.papers:
        print("\n* = the paper's main topic")


def show_topic(data, t, as_json=False):
    if as_json:
        return print(json.dumps(t, indent=1, ensure_ascii=False))
    tree = set(library.subtree(data, t["id"]))
    ps = [p for p in data["papers"] if tree & set(p.get("topics", []))]
    print(tline(t, len(ps)))
    path = [core._find(data["topics"], x) for x in reversed(library._ancestors(data, t["id"]))]
    if path:
        print("  inside   " + " › ".join(f"{x['id']} {x['title']}" for x in path))
    kids = [x for x in data["topics"] if x.get("parent") == t["id"]]
    if kids:
        print("  subtopics " + ", ".join(f"{x['id']} {x['title']}" for x in kids))
    for k in ("position", "questions"):
        if t.get(k):
            print(f"\n  {k.upper()}\n" + wrap(t[k]))
    if ps:
        print("\n  PAPERS  (topic-context " + t["id"] + " for the full cards)")
        for p in ps:
            print("    " + pline(p))
    for n in t.get("notes", []):
        print(f"\n  [{n['at'][:16]} {n['who']}]\n" + wrap(n["text"]))


def cmd_topic_add(a):
    f = {"title": a.title}
    for k, v in (("parent", a.parent), ("position", a.position), ("questions", a.questions)):
        if v:
            f[k] = v.replace("\\n", "\n")
    st = lib_op({"op": "topic_add", "fields": f, "papers": a.papers or [], "main": a.main}, a.who)
    print(tline(core._find(st["topics"], st["last"]), len(core._as_list(a.papers or ""))))


def cmd_topic_papers(a):
    op = {"op": "topic_papers", "id": a.id.upper(), "main": a.main}
    op["remove" if a.remove else "add"] = a.ids
    lib_op(op, a.who)
    print(f"{'removed from' if a.remove else 'added to'} {a.id.upper()}: {', '.join(a.ids)}")


def cmd_topic_context(a):
    sys.stdout.write(lib_context(a.id, a.brief))


def cmd_find(a):
    r = lib_find(a.question, a.topic, a.project, a.n, a.full, a.json)
    if a.json:
        return print(json.dumps(r, indent=1, ensure_ascii=False))
    sys.stdout.write(r)


def cmd_topic_delete(a):
    lib_op({"op": "topic_delete", "id": a.id.upper()}, a.who)
    print(f"deleted {a.id.upper()} (subtopics moved up; papers keep their other topics)")


def lib_route(a):
    """show/set/note with a P, I or C id go to the library instead of a project."""
    if a.cmd == "show":
        data = lib_load()
        if a.id.startswith("C"):
            return show_topic(data, core._find(data.get("topics", []), a.id), a.json)
        if a.id.startswith("I"):
            return show_idea(core._find(data.get("ideas", []), a.id), a.json)
        return show_paper(core._find(data["papers"], a.id), a.json)
    if a.cmd == "set":
        if a.id.startswith("C"):
            st = lib_op({"op": "topic_update", "id": a.id, "fields": _paper_set_fields(a.pairs)}, a.who)
            return print(tline(core._find(st["topics"], a.id), "?"))
        if a.id.startswith("I"):
            st = lib_op({"op": "idea_update", "id": a.id, "fields": _paper_set_fields(a.pairs)}, a.who)
            return print(iline(core._find(st["ideas"], a.id)))
        return cmd_paper_set(a)
    lib_op({"op": "note", "id": a.id, "text": a.text}, a.who)
    print(f"noted on {a.id}")


GLOBAL_CMDS = {"projects", "project_add", "use", "config", "papers", "paper_add", "paper_set", "paper_card",
               "paper_text", "paper_refresh", "paper_pdf", "paper_attach", "paper_delete", "grep", "bib",
               "ideas", "idea_add", "idea_promote", "topics", "topic_add", "topic_papers", "topic_context",
               "topic_delete", "find", "accounts", "account_add", "account_passwd", "account_delete", "account_set", "mentions",
               "search_all", "reindex", "export", "backup", "db_info", "import_project", "recap"}


# ---------- accounts (local only: they are managed on the server host) ----------

def _accounts():
    if URL:
        raise ValueError("accounts are managed on the server host: run this there, without BRAINBOARD_URL")
    import accounts
    return accounts


def _new_password(name):
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    pw = getpass.getpass(f"Password for {name}: ")
    if pw != getpass.getpass("Again: "):
        raise ValueError("the passwords don't match")
    return pw


def cmd_accounts(a):
    rows = _http("/api/accounts")["accounts"] if URL else _accounts().listing()
    for u in rows:
        print(f"{u['name']:<20} {'admin (original workspace)' if u['admin'] else 'own workspace':<28} "
              f"{'DISABLED  ' if u.get('disabled') else ''}{u.get('display') or '':<20} since {u.get('created', '')[:10]}")
    if not rows:
        print("no accounts yet (the shared BRAINBOARD_PASSWORD signs in to the original workspace); add one with account-add")


def cmd_account_add(a):
    if URL:
        _http("/api/accounts", {"op": "create", "name": a.name, "password": _new_password(a.name), "admin": a.admin,
                                "display": a.display or ""})
    else:
        _accounts().add(a.name, _new_password(a.name), a.admin, a.display or "")
    print(f"added {a.name.lower()}: " + ("admin, sees the original workspace" if a.admin else
          "a separate workspace; share a project with  project-set members=" + a.name.lower())
          + "\nThe running server picks it up on the next request.")


def cmd_account_passwd(a):
    if URL:
        _http("/api/accounts", {"op": "password", "name": a.name.lower(), "password": _new_password(a.name)})
    else:
        _accounts().set_password(a.name.lower(), _new_password(a.name))
    print(f"password changed for {a.name.lower()}")


def cmd_account_delete(a):
    if URL:
        moved = _http("/api/accounts", {"op": "delete", "name": a.name.lower(), "transfer": a.transfer})["moved"]
    else:
        acc = _accounts()
        acc.delete(a.name.lower())
        moved = acc.forget(a.name.lower(), transfer=a.transfer)
    print(f"removed {a.name.lower()}; " + (f"{moved} project(s) and its papers moved to the admin workspace" if a.transfer
          else f"what it made stays on disk (owner {a.name.lower()!r}); --transfer hands it to the admin workspace"))


def cmd_account_set(a):
    f = {}
    for kv in a.pairs:
        k, _, v = kv.partition("=")
        if k not in ("display", "admin", "disabled"):
            raise ValueError("account-set takes display=…, admin=yes|no, disabled=yes|no")
        f[k] = v if k == "display" else v.lower() in ("1", "yes", "true", "on")
    if URL:
        _http("/api/accounts", {"op": "update", "name": a.name.lower(), "fields": f})
    else:
        _accounts().update(a.name.lower(), **f)
    print(f"updated {a.name.lower()}: " + ", ".join(f"{k}={v}" for k, v in f.items()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--who", default=WHO, help="sign changes as (default: %(default)s)")
    ap.add_argument("-p", "--project", help="project slug or title")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("projects", help="list projects (* = the one commands use)")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("project-add", help="create a project")
    p.add_argument("title"); p.add_argument("--slug"); p.add_argument("--desc"); p.add_argument("--icon")
    p.add_argument("--color", help="#rrggbb"); p.add_argument("--cats", help="comma-separated categories")
    p.add_argument("--people", help="comma-separated people/agents")
    p = sub.add_parser("project-set", help="edit project fields: title description icon color categories people archived members")
    p.add_argument("pairs", nargs="+", metavar="field=value")
    p = sub.add_parser("use", help="set the default project in your config")
    p.add_argument("slug")
    p = sub.add_parser("config", help="show or set url/password/who in your config")
    p.add_argument("--url"); p.add_argument("--who", dest="set_who")
    p.add_argument("--user", help="your account on the server ('' to sign in with the shared password)")
    p = sub.add_parser("accounts", help="list accounts (on the server host, or as an admin against the server)")
    p = sub.add_parser("account-add", help="create an account: a separate workspace (asks for a password)")
    p.add_argument("name"); p.add_argument("--admin", action="store_true", help="shares the original workspace")
    p.add_argument("--display", help="the name shown in the app")
    p = sub.add_parser("account-passwd", help="set an account's password"); p.add_argument("name")
    p = sub.add_parser("account-set", help="change an account: display=…  admin=yes|no  disabled=yes|no")
    p.add_argument("name"); p.add_argument("pairs", nargs="+", metavar="field=value")
    p = sub.add_parser("account-delete", help="remove an account; its projects and papers stay on disk unless --transfer")
    p.add_argument("name"); p.add_argument("--transfer", action="store_true", help="hand its projects and papers to the admin workspace")
    p = sub.add_parser("search-all", help="search the whole board: items, notes, files, drafts, papers, ideas, topics, chats")
    p.add_argument("query"); p.add_argument("-k", type=int, default=15, help="how many results (default %(default)s)")
    p.add_argument("--kinds", help="only these, comma-separated: " + ",".join(("item", "experiment", "node", "thought", "file", "draft", "note", "paper", "idea", "topic", "chat")))
    p.add_argument("--in", dest="project_only", metavar="SLUG", help="only this project (or 'library')")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("recap", help="a day's recap across every project: done, decided, discussed, and next steps")
    p.add_argument("day", nargs="?", help="default today (yesterday, 2027-01-31, -2, …)")
    p.add_argument("--write", action="store_true", help="have the configured model write it, or bring it up to date")
    p.add_argument("--plan", metavar="N,N", help="make these suggested steps to-dos for the next day")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("reindex", help="bring the search index up to date (server host; --full rebuilds it)")
    p.add_argument("--full", action="store_true")
    p = sub.add_parser("export", help="write every project, the library, chats and accounts out as JSON (server host)")
    p.add_argument("dir")
    p = sub.add_parser("backup", help="a consistent copy of the database file (server host)"); p.add_argument("file")
    p = sub.add_parser("db-info", help="what's in the database and the search index (server host)")
    p = sub.add_parser("import-project", help="add a project from a JSON file (an export, or trash/) (server host)")
    p.add_argument("file"); p.add_argument("--slug")
    p = sub.add_parser("mentions", help="notes and thoughts in every project that tag @you and wait for an answer")
    p.add_argument("--days", type=int, default=30, help="how far back (default %(default)s)")
    p.add_argument("--archived", action="store_true", help="include archived projects")
    p = sub.add_parser("summary")
    p = sub.add_parser("inbox", help="notes and thoughts waiting for you")
    p.add_argument("--from", dest="frm", default=CFG.get("human", "me"),
                   help="whose notes count, comma-separated, or 'all' (default: %(default)s)")
    p = sub.add_parser("next"); p.add_argument("-n", type=int, default=8)
    p = sub.add_parser("list"); p.add_argument("--status"); p.add_argument("--priority")
    p.add_argument("--owner"); p.add_argument("--cat"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("show"); p.add_argument("id"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("set"); p.add_argument("id"); p.add_argument("pairs", nargs="+", metavar="field=value")
    p = sub.add_parser("note"); p.add_argument("id"); p.add_argument("text")
    p = sub.add_parser("add"); p.add_argument("title"); p.add_argument("--cat")
    p.add_argument("--priority", default="P2"); p.add_argument("--issue"); p.add_argument("--fix")
    p.add_argument("--location"); p.add_argument("--owner"); p.add_argument("--parent", help="put it on the map under this id (M..)")
    p.add_argument("--due", help="the day it's planned for: YYYY-MM-DD, today, tomorrow, +3, fri (puts it on the calendar)")
    p = sub.add_parser("todo", help="a day's to-dos from the calendar (default today, with the overdue ones)")
    p.add_argument("day", nargs="?", help="YYYY-MM-DD, today, tomorrow, +3, fri, …"); p.add_argument("--week", action="store_true", help="7 days from DAY")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("todo-add", help="add a to-do for a day (an item with a due day)")
    p.add_argument("title"); p.add_argument("--day", help="default today; YYYY-MM-DD, tomorrow, +3, fri, …")
    p.add_argument("--priority", default="P2", choices=core.PRIORITIES); p.add_argument("--cat"); p.add_argument("--issue")
    p.add_argument("--owner"); p.add_argument("--parent")
    p = sub.add_parser("done", help="mark items done"); p.add_argument("ids", nargs="+")
    p = sub.add_parser("undone", help="mark items not done (back to todo)"); p.add_argument("ids", nargs="+")
    p = sub.add_parser("map", help="the project's research map: questions, hypotheses, experiments, insights, directions")
    p.add_argument("--open", action="store_true", help="hide finished leaves"); p.add_argument("--full", action="store_true", help="with node bodies")
    p = sub.add_parser("node-add", help="add a map node (question, hypothesis, insight, direction, goal, note)")
    p.add_argument("title"); p.add_argument("--kind", default="question", choices=core.NODE_KINDS)
    p.add_argument("--parent", help="the record it hangs under (M.., X.., N.., …); default the project itself")
    p.add_argument("--body", help="Markdown: the detail (what exactly is asked, what was found and how sure)")
    p.add_argument("--status", choices=core.NODE_STATUSES); p.add_argument("--related", help="other ids, comma-separated")
    p.add_argument("--owner"); p.add_argument("--tags")
    p = sub.add_parser("exp", help="list experiments (show/set/note take X ids too)")
    p.add_argument("--status", help="planned,running,done,failed,dropped"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("exp-add", help="add an experiment")
    p.add_argument("title"); p.add_argument("--status", default="planned", choices=core.EXP_STATUSES)
    p.add_argument("--problem", help="question / why"); p.add_argument("--setup", help="what is run, config, command")
    p.add_argument("--where", help="host, path, job id"); p.add_argument("--related", help="item ids, comma-separated")
    p.add_argument("--owner"); p.add_argument("--parent", help="the map node it answers (M..), e.g. a question or hypothesis")
    p = sub.add_parser("files", help="list the project's files and resources (show/set/note take F ids too)")
    p.add_argument("--kind", help="file,link,doc"); p.add_argument("--tag"); p.add_argument("-q", help="filter titles, names, descriptions")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("file-add", help="add files (paths), --url links, or a --doc (Markdown) to the project")
    p.add_argument("paths", nargs="*"); p.add_argument("--url", nargs="+", help="web pages or PDFs; their text is fetched")
    p.add_argument("--doc", metavar="TITLE", help="a new Markdown doc, from --file, --text or stdin")
    p.add_argument("--file", help="with --doc: read the content from this file"); p.add_argument("--text", help="with --doc: the content")
    p.add_argument("--title"); p.add_argument("--desc", help="what it is and why it matters (Markdown)")
    p.add_argument("--tags"); p.add_argument("--related", help="item/experiment ids, comma-separated")
    p = sub.add_parser("file-text", help="a file's extracted text (pages for PDFs/slides, --lines numbers lines)")
    p.add_argument("id"); p.add_argument("--pages", help="e.g. 1-3,7"); p.add_argument("--lines", help="e.g. 100-160 (or 1- for all, numbered)")
    p = sub.add_parser("file-get", help="download a file"); p.add_argument("id"); p.add_argument("-o", "--out")
    p = sub.add_parser("file-write", help="replace a doc's content (--file, --text or stdin)")
    p.add_argument("id"); p.add_argument("--file"); p.add_argument("--text")
    p = sub.add_parser("file-refetch", help="fetch a link again"); p.add_argument("id")
    p = sub.add_parser("file-delete"); p.add_argument("id")
    p = sub.add_parser("drafts", help="list the project's paper drafts (show/set/note take D ids too)"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("draft-add", help="add a LaTeX paper from a folder on this computer, and link it for draft-sync")
    p.add_argument("folder"); p.add_argument("--main", help="the main .tex file (default: main.tex, or the only one with \\documentclass)")
    p.add_argument("--pdf", help="the built PDF, if it isn't next to the main file"); p.add_argument("--title", help="default: the paper's \\title")
    p.add_argument("--venue"); p.add_argument("--status", choices=core.DRAFT_STATUSES); p.add_argument("--deadline", help="YYYY-MM-DD")
    p.add_argument("--desc"); p.add_argument("--link", help="Overleaf, submission site, …"); p.add_argument("--tags"); p.add_argument("--related")
    p = sub.add_parser("draft-sync", help="send the linked folders' current state (changed drafts only)")
    p.add_argument("id", nargs="?"); p.add_argument("--all", action="store_true", help="every project's drafts linked on this computer")
    p.add_argument("--folder", help="link this draft to a folder on this computer (again)"); p.add_argument("--main"); p.add_argument("--pdf")
    p = sub.add_parser("draft-text", help="a draft's source file (default: the main one), or --pages of its PDF")
    p.add_argument("id"); p.add_argument("file", nargs="?"); p.add_argument("--lines", help="e.g. 100-160 (numbered)")
    p.add_argument("--pages", help="e.g. 2-4"); p.add_argument("--version", type=int)
    p = sub.add_parser("draft-diff", help="what changed between two synced versions (default: the last two)")
    p.add_argument("id"); p.add_argument("--from", dest="from_", type=int); p.add_argument("--to", type=int)
    p = sub.add_parser("draft-pdf", help="download a draft's PDF"); p.add_argument("id"); p.add_argument("-o", "--out"); p.add_argument("--version", type=int)
    p = sub.add_parser("draft-delete", help="take a draft off the board (its folder is untouched)"); p.add_argument("id")
    p = sub.add_parser("search", help="search the whole project: files, drafts, items, experiments, thoughts, its papers and ideas")
    p.add_argument("question"); p.add_argument("-n", type=int, default=10, help="how many results (default 10)")
    p.add_argument("--only", help="files,drafts,items,experiments,thoughts,papers,ideas"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("context", help="the whole project as Markdown, to start from (--brief: one line each; --full: docs and cards too)")
    p.add_argument("--brief", action="store_true"); p.add_argument("--full", action="store_true")
    p = sub.add_parser("papers", help="list the paper library")
    p.add_argument("-q", help="filter titles, authors, tags, venue"); p.add_argument("--tag")
    p.add_argument("--reading", help="to-read,skimmed,read,key"); p.add_argument("--json", action="store_true")
    p.add_argument("--topic", help="a topic id (C03); includes its subtopics")
    p = sub.add_parser("paper-add", help="add papers: arXiv ids/DOIs/links, --pdf files, or --bib file")
    p.add_argument("refs", nargs="*"); p.add_argument("--pdf", nargs="+"); p.add_argument("--bib")
    p.add_argument("--tags"); p.add_argument("--projects", help="project slugs, comma-separated")
    p.add_argument("--reading", choices=library.READING)
    p = sub.add_parser("paper-set", help="edit paper fields (title short authors year venue doi arxiv url abstract "
                                         "tags projects reading summary)")
    p.add_argument("id"); p.add_argument("pairs", nargs="+", metavar="field=value")
    p = sub.add_parser("paper-card", help="write a paper's card: --file card.json or key=value "
                                          f"({', '.join(library.CARD_TEXT + library.CARD_LISTS)})")
    p.add_argument("id"); p.add_argument("pairs", nargs="*", metavar="key=value"); p.add_argument("--file")
    p = sub.add_parser("paper-text", help="full text with page markers"); p.add_argument("id")
    p.add_argument("--pages", help="e.g. 1-3,7")
    p = sub.add_parser("paper-refresh", help="look metadata up again (default: papers still on arXiv or missing details)")
    p.add_argument("ids", nargs="*")
    p = sub.add_parser("paper-pdf", help="download the PDF"); p.add_argument("id"); p.add_argument("-o", "--out")
    p = sub.add_parser("paper-attach", help="attach a PDF to an existing paper"); p.add_argument("id"); p.add_argument("file")
    p = sub.add_parser("paper-delete"); p.add_argument("id")
    p = sub.add_parser("grep", help="full-text search across the library"); p.add_argument("query")
    p.add_argument("-n", type=int, default=30); p.add_argument("--topic", help="only papers in this topic (C03)")
    p = sub.add_parser("bib", help="BibTeX for papers (ids, --project, or all)"); p.add_argument("ids", nargs="*")
    p = sub.add_parser("ideas", help="list research ideas (-p filters by project)")
    p.add_argument("--status", help=",".join(library.IDEA_STATUSES)); p.add_argument("--json", action="store_true")
    p = sub.add_parser("idea-add", help="add a research idea (status raw unless --status)")
    p.add_argument("title"); p.add_argument("--pitch", help="Markdown: the idea and why it matters")
    p.add_argument("--questions", help="Markdown: open questions / first experiment")
    p.add_argument("--builds-on", dest="builds_on", help="paper ids, comma-separated, e.g. P17,P18")
    p.add_argument("--projects", help="project slugs (default: -p)"); p.add_argument("--tags")
    p.add_argument("--topics", help="topic ids the idea belongs to, e.g. C05")
    p.add_argument("--status", choices=library.IDEA_STATUSES)
    p = sub.add_parser("idea-promote", help="turn an idea into an item (or --as experiment) in project -p")
    p.add_argument("id"); p.add_argument("--as", dest="as_", choices=["item", "experiment"], default="item")
    p = sub.add_parser("topics", help="the topic tree with paper counts (-p counts one project's papers)")
    p.add_argument("--papers", action="store_true", help="list each topic's papers"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("topic-add", help="add a topic (a research direction); --parent nests it")
    p.add_argument("title"); p.add_argument("--parent", help="parent topic id, e.g. C03")
    p.add_argument("--position", help="Markdown: what this direction assumes and asks, its lineage, how it differs from neighbours")
    p.add_argument("--questions", help="Markdown: open problems in this direction")
    p.add_argument("--papers", help="paper ids to put in it, comma-separated"); p.add_argument("--main", action="store_true", help="make it their main topic")
    p = sub.add_parser("topic-papers", help="put papers in a topic (or --remove them)")
    p.add_argument("id"); p.add_argument("ids", nargs="+"); p.add_argument("--remove", action="store_true")
    p.add_argument("--main", action="store_true", help="make it the papers' main topic")
    p = sub.add_parser("topic-context", help="context pack for a deep dive: position, neighbours, full cards, ideas")
    p.add_argument("id"); p.add_argument("--brief", action="store_true", help="tl;drs only")
    p = sub.add_parser("topic-delete"); p.add_argument("id")
    p = sub.add_parser("find", help="papers relevant to a question: ranked, with page-cited passages and their topics")
    p.add_argument("question"); p.add_argument("--topic", help="only this topic and its subtopics (C03)")
    p.add_argument("-n", type=int, default=8, help="how many papers (default 8)")
    p.add_argument("--full", action="store_true", help="include each paper's whole card"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("thought"); p.add_argument("text"); p.add_argument("--parent", help="also put it on the map under this id")
    p = sub.add_parser("thoughts"); p.add_argument("--all", action="store_true", help="include handled ones")
    a = ap.parse_args()
    name = a.cmd.replace("-", "_")
    try:
        if name in ("show", "set", "note") and LIB_ID(a.id):
            return lib_route(a)
        if name in GLOBAL_CMDS or name == "project_set":
            return globals()["cmd_" + name](a)
        if name == "draft_sync" and a.all:
            return cmd_draft_sync(a)
        a.slug = resolve(a)
        globals()["cmd_" + name](a, load(a.slug))
    except (KeyError, ValueError, OSError, RuntimeError) as e:
        sys.exit(f"error: {str(e).strip(chr(39))}")


if __name__ == "__main__":
    main()
