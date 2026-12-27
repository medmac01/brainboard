"""Shared storage + operations for brainboard.

Boards live under BRAINBOARD_HOME (default ./data), one JSON file per project:
projects/<slug>.json. Each project file is a complete board (meta, items,
thoughts, activity). Every writer (web server, CLI, any agent) goes through
apply_op(), which takes that project's file lock, re-reads the file, applies
one operation, bumps `rev`, logs activity and writes atomically.

Map nodes (M01, …: questions, hypotheses, insights, directions, goals, notes) live in `nodes`. Every record
(item, experiment, file, thought, node) may have a `parent`: that tree is the project's research map, with the
project itself as the root ("" = top level).

Project files and resources (F01, …) keep their metadata in the board's `files` list; the bytes and their
extracted text live in files/<slug>/<sha256 prefix>.<ext> and .text (see files.py).

Items with a `due` day (YYYY-MM-DD) are that day's to-dos on the Calendar tab; otherwise they're ordinary items.

Paper drafts (D01, …) keep their metadata and versions in `drafts`; the synced sources and PDFs live in
drafts/<slug>/<D id>/ (see drafts.py).

Older single-board installs (BRAINBOARD_DATA=…/board.json) are migrated on
first start: the board becomes the first project and the old file is renamed
to board.json.migrated.
"""
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
_LEGACY_ENV = os.path.expanduser(os.environ.get("BRAINBOARD_DATA", ""))
HOME = os.path.abspath(os.path.expanduser(
    os.environ.get("BRAINBOARD_HOME")
    or (os.path.dirname(_LEGACY_ENV) if _LEGACY_ENV else os.path.join(HERE, "..", "data"))))
PROJECTS = os.path.join(HOME, "projects")
TRASH = os.path.join(HOME, "trash")
FILES = os.path.join(HOME, "files")
DRAFTS = os.path.join(HOME, "drafts")
LEGACY = os.path.abspath(_LEGACY_ENV) if _LEGACY_ENV else os.path.join(HOME, "board.json")

DEFAULT_CATEGORIES = ["Inbox", "Build", "Research", "Writing", "Admin"]
DEFAULT_PEOPLE = ["me", "claude", "codex"]
COLORS = ["#5b5bd6", "#2f6fde", "#0e8f87", "#2f8a57", "#b7791f", "#d0602b", "#d1456a", "#8b4fd6"]

STATUSES = ["todo", "doing", "decide", "blocked", "done", "skip"]
PRIORITIES = ["P1", "P2", "P3"]
ITEM_FIELDS = {
    "title", "category", "priority", "kind", "status", "progress", "owner",
    "location", "anchor", "issue", "fix", "sources", "tex", "tags", "pinned", "parent", "due",
}
EXP_STATUSES = ["planned", "running", "done", "failed", "dropped"]
OUTCOMES = ["", "worked", "inconclusive", "didnt"]
EXP_FIELDS = {"title", "status", "outcome", "owner", "problem", "setup", "location", "results", "related", "tags", "parent"}
NODE_KINDS = ["question", "hypothesis", "insight", "direction", "goal", "note"]
NODE_STATUSES = ["open", "active", "done", "dropped"]
NODE_FIELDS = {"title", "kind", "status", "body", "owner", "related", "tags", "parent"}
FILE_KINDS = ["file", "link", "doc"]
FILE_FIELDS = {"title", "description", "tags", "related", "pinned", "parent"}
DRAFT_STATUSES = ["drafting", "review", "submitted", "revision", "accepted", "published", "parked"]
DRAFT_FIELDS = {"title", "venue", "status", "deadline", "description", "link", "path", "tags", "related", "pinned"}
DRAFT_VERSIONS = 40      # how many versions of a draft are kept
META_FIELDS = {"title", "description", "icon", "color", "categories", "people", "archived", "members"}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
ACTIVITY_CAP = 500
# @handle in a note or thought tags a person or an agent (not inside an email address or a path)
MENTION_RE = re.compile(r"(?<![\w@./`])@([A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*)")


def mentions(text):
    """The handles a text tags, lowercased, in order, without repeats."""
    out = []
    for h in MENTION_RE.findall(text or ""):
        h = h.lower()[:32]
        if h not in out:
            out.append(h)
    return out


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-") or "project"


def path(slug):
    if not SLUG_RE.match(slug or ""):
        raise ValueError(f"bad project slug: {slug!r}")
    return os.path.join(PROJECTS, slug + ".json")


def exists(slug):
    return os.path.exists(path(slug))


def slugs():
    if not os.path.isdir(PROJECTS):
        return []
    return sorted(f[:-5] for f in os.listdir(PROJECTS) if f.endswith(".json") and SLUG_RE.match(f[:-5]))


def empty_board(title="My project", **meta):
    m = {"title": title, "description": "", "icon": "📌", "color": COLORS[0], "rev": 0,
         "created": now(), "updated": now(), "updated_by": "brainboard", "archived": False,
         "sources": {}, "categories": list(DEFAULT_CATEGORIES), "people": list(DEFAULT_PEOPLE)}
    m.update(meta)
    return {"meta": m, "items": [], "experiments": [], "nodes": [], "files": [], "drafts": [], "thoughts": [], "activity": []}


def ensure_home():
    os.makedirs(PROJECTS, exist_ok=True)
    if os.path.isfile(LEGACY) and not slugs():
        _migrate_legacy()


def _migrate_legacy():
    with open(LEGACY, encoding="utf-8") as fh:
        data = json.load(fh)
    meta = data.setdefault("meta", {})
    defaults = empty_board(meta.get("title") or "My board")["meta"]
    for k, v in defaults.items():
        meta.setdefault(k, v)
    slug = slugify(meta["title"])
    _log(data, "brainboard", "board migrated into project “%s”" % meta["title"])
    save(slug, data)
    os.replace(LEGACY, LEGACY + ".migrated")


@contextmanager
def locked(slug=None):
    os.makedirs(PROJECTS, exist_ok=True)
    with open(os.path.join(PROJECTS, f".{slug or '_index'}.lock"), "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def load(slug):
    p = path(slug)
    if not os.path.exists(p):
        raise KeyError(f"no such project: {slug}")
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    data["meta"]["slug"] = slug
    return data


def save(slug, data):
    os.makedirs(PROJECTS, exist_ok=True)
    data["meta"].pop("slug", None)
    fd, tmp = tempfile.mkstemp(dir=PROJECTS, prefix=".tmp.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path(slug))
    data["meta"]["slug"] = slug


def _find(seq, id_):
    for x in seq:
        if x["id"] == id_:
            return x
    raise KeyError(f"no such id: {id_}")


def _next_id(seq, prefix):
    n = 0
    for x in seq:
        if x["id"].startswith(prefix) and x["id"][len(prefix):].isdigit():
            n = max(n, int(x["id"][len(prefix):]))
    return f"{prefix}{n + 1:02d}"


def _log(data, who, text, item=None):
    data.setdefault("activity", []).insert(0, {"at": now(), "who": who, "text": text, "item": item})
    del data["activity"][ACTIVITY_CAP:]


def _clean_fields(fields):
    bad = set(fields) - ITEM_FIELDS
    if bad:
        raise ValueError(f"unknown field(s): {', '.join(sorted(bad))}")
    if "status" in fields and fields["status"] not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    if "priority" in fields and fields["priority"] not in PRIORITIES:
        raise ValueError(f"priority must be one of {PRIORITIES}")
    if "progress" in fields:
        fields["progress"] = max(0, min(100, int(fields["progress"])))
    if "due" in fields:   # the day it's planned for (the Calendar tab); "" = not scheduled
        fields["due"] = str(fields["due"] or "").strip()
        if fields["due"]:
            try:
                fields["due"] = datetime.strptime(fields["due"], "%Y-%m-%d").date().isoformat()
            except ValueError:
                raise ValueError("due must look like 2027-01-31 (or be empty)")
    return fields


def _clean_exp(fields):
    bad = set(fields) - EXP_FIELDS
    if bad:
        raise ValueError(f"unknown experiment field(s): {', '.join(sorted(bad))}")
    if "status" in fields and fields["status"] not in EXP_STATUSES:
        raise ValueError(f"experiment status must be one of {EXP_STATUSES}")
    if "outcome" in fields and fields["outcome"] not in OUTCOMES:
        raise ValueError(f"outcome must be one of {OUTCOMES[1:]} (or empty)")
    for k in ("related", "tags"):
        if k in fields:
            fields[k] = _as_list(fields[k])
    return fields


def _exp_times(fields, ex):
    """Stamp started/ended when an experiment's status moves."""
    st = fields.get("status")
    if st == "running" and not ex.get("started"):
        fields["started"] = now()
    if st in ("done", "failed", "dropped") and ex.get("status") not in ("done", "failed", "dropped"):
        fields["ended"] = now()
    if st in ("planned", "running"):
        fields["ended"] = ""


def _clean_node(fields):
    bad = set(fields) - NODE_FIELDS
    if bad:
        raise ValueError(f"unknown map node field(s): {', '.join(sorted(bad))} (allowed: {', '.join(sorted(NODE_FIELDS))})")
    f = dict(fields)
    if "kind" in f and f["kind"] not in NODE_KINDS:
        raise ValueError(f"node kind must be one of {NODE_KINDS}")
    if "status" in f and f["status"] not in NODE_STATUSES:
        raise ValueError(f"node status must be one of {NODE_STATUSES}")
    for k in ("related", "tags"):
        if k in f:
            f[k] = _as_list(f[k])
    if "related" in f:
        f["related"] = [x.upper() for x in f["related"]]
    if "title" in f:
        f["title"] = str(f["title"] or "").strip()
        if not f["title"]:
            raise ValueError("a map node needs a title")
    return f


MAP_COLLS = ("nodes", "items", "experiments", "files", "thoughts")


def _all_records(data):
    for coll in MAP_COLLS:
        yield from data.get(coll, [])


def _check_parent(data, rid, parent):
    """A parent must exist and must not sit below the record itself (no cycles). Returns the cleaned id."""
    parent = str(parent or "").strip().upper()
    if parent in ("", "ROOT", "-"):
        return ""
    by = {r["id"]: r for r in _all_records(data)}
    if parent not in by:
        raise KeyError(f"no such parent: {parent}")
    p, seen = parent, set()
    while p and p not in seen:
        if p == rid:
            raise ValueError(f"{parent} sits under {rid}; can't put {rid} below it")
        seen.add(p)
        p = by[p].get("parent", "") if p in by else ""
    return parent


def _reparent_children(data, gone):
    """When a record is deleted, its children move up to its own parent."""
    up = gone.get("parent", "")
    for r in _all_records(data):
        if r.get("parent") == gone["id"]:
            r["parent"] = up


def _locate(data, id_):
    """Find an item, experiment, map node, file or draft by id. Returns (record, collection name)."""
    for coll in ("items", "experiments", "nodes", "files", "drafts"):
        for x in data.setdefault(coll, []):
            if x["id"] == id_:
                return x, coll
    raise KeyError(f"no such id: {id_}")


def _clean_file(fields):
    bad = set(fields) - FILE_FIELDS
    if bad:
        raise ValueError(f"unknown file field(s): {', '.join(sorted(bad))} (allowed: {', '.join(sorted(FILE_FIELDS))})")
    f = dict(fields)
    for k in ("tags", "related"):
        if k in f:
            f[k] = _as_list(f[k])
    if "related" in f:
        f["related"] = [x.upper() for x in f["related"]]
    for k in ("title", "description"):
        if k in f:
            f[k] = str(f[k] or "").strip()
    if "title" in f and not f["title"]:
        raise ValueError("a file needs a title")
    if "pinned" in f:
        f["pinned"] = f["pinned"] in (True, 1, "1", "true", "yes")
    return f


def blob_path(slug, name):
    """Where a project file's bytes (or, with a .txt name, its extracted text) live."""
    if not re.match(r"^[0-9a-f]{16}(\.[a-z0-9]{1,10})?$", name or ""):
        raise ValueError(f"bad blob name: {name!r}")
    path(slug)
    return os.path.join(FILES, slug, name)


def _trash_blob(slug, data, f):
    """Move a deleted file's bytes and text to trash/, unless another record still uses them."""
    if not f.get("blob") or any(x.get("blob") == f["blob"] for x in data.get("files", [])):
        return
    os.makedirs(TRASH, exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    for name in {f["blob"], f["blob"].split(".")[0] + ".text"}:
        src = blob_path(slug, name)
        if os.path.exists(src):
            os.replace(src, os.path.join(TRASH, f"{slug}.{stamp}.{f['id']}.{name}"))


def _clean_draft(fields):
    bad = set(fields) - DRAFT_FIELDS
    if bad:
        raise ValueError(f"unknown draft field(s): {', '.join(sorted(bad))} (allowed: {', '.join(sorted(DRAFT_FIELDS))})")
    f = dict(fields)
    for k in ("tags", "related"):
        if k in f:
            f[k] = _as_list(f[k])
    if "related" in f:
        f["related"] = [x.upper() for x in f["related"]]
    for k in ("title", "venue", "deadline", "description", "link", "path"):
        if k in f:
            f[k] = str(f[k] or "").strip()
    if "title" in f and not f["title"]:
        raise ValueError("a draft needs a title")
    if "status" in f and f["status"] not in DRAFT_STATUSES:
        raise ValueError(f"draft status must be one of {DRAFT_STATUSES}")
    if f.get("deadline"):
        try:
            f["deadline"] = datetime.strptime(f["deadline"], "%Y-%m-%d").date().isoformat()
        except ValueError:
            raise ValueError("deadline must look like 2027-01-31")
    if f.get("link") and not re.match(r"^https?://[^\s/]+", f["link"]):
        raise ValueError("link must be an http(s) URL")
    if "pinned" in f:
        f["pinned"] = f["pinned"] in (True, 1, "1", "true", "yes")
    return f


def draft_blob(slug, did, name):
    """Where one file of a synced draft lives."""
    if not re.match(r"^[0-9a-f]{16}\.(src|pdf|text|json)$", name or "") or not re.match(r"^D\d{2,5}$", did or ""):
        raise ValueError(f"bad draft file: {did!r} {name!r}")
    path(slug)
    return os.path.join(DRAFTS, slug, did, name)


def age(p):
    return time.time() - os.path.getmtime(p)


def to_trash(src, label):
    os.makedirs(TRASH, exist_ok=True)
    slug, _, rest = label.partition(".")
    os.replace(src, os.path.join(TRASH, f"{slug}.{datetime.now():%Y%m%d-%H%M%S}.{rest}"))


def _as_list(v):
    if isinstance(v, str):
        v = re.split(r"[,\n]", v)
    return [str(x).strip() for x in v if str(x).strip()]


def _clean_meta(fields):
    bad = set(fields) - META_FIELDS
    if bad:
        raise ValueError(f"unknown project field(s): {', '.join(sorted(bad))}")
    f = dict(fields)
    if "title" in f:
        f["title"] = str(f["title"]).strip()[:120]
        if not f["title"]:
            raise ValueError("title can't be empty")
    if "description" in f:
        f["description"] = str(f["description"]).strip()[:500]
    if "icon" in f:
        f["icon"] = str(f["icon"]).strip()[:8] or "📌"
    if "color" in f and not re.match(r"^#[0-9a-fA-F]{6}$", str(f["color"])):
        raise ValueError("color must look like #5b5bd6")
    for k in ("categories", "people"):
        if k in f:
            f[k] = _as_list(f[k])
            if not f[k]:
                raise ValueError(f"{k} can't be empty")
    if "archived" in f:
        f["archived"] = f["archived"] in (True, 1, "1", "true", "yes")
    if "members" in f:   # other accounts that can open and edit the project (see accounts.py)
        f["members"] = sorted({x.lower() for x in _as_list(f["members"])})
    return f


def _describe(fields):
    parts = []
    for k, v in fields.items():
        if k in ("issue", "fix", "anchor", "description") or isinstance(v, list) or (isinstance(v, str) and len(v) > 40):
            parts.append(f"edited {k}")
        else:
            parts.append(f"{k} → {v}")
    return ", ".join(parts)


def apply_op(slug, op, who="me"):
    """Apply one operation dict to a project. Returns the project's new full state."""
    kind, last = op.get("op"), None
    with locked(slug):
        data = load(slug)
        items, thoughts = data["items"], data.setdefault("thoughts", [])
        exps = data.setdefault("experiments", [])
        files = data.setdefault("files", [])
        nodes = data.setdefault("nodes", [])
        drafts = data.setdefault("drafts", [])
        if kind in ("update", "add") and "parent" in (op.get("fields") or {}):
            op = dict(op, fields=dict(op["fields"], parent=_check_parent(data, op.get("id", ""), op["fields"]["parent"])))
        if kind == "update" and _locate(data, op["id"])[1] == "nodes":
            nd = _find(nodes, op["id"])
            fields = _clean_node(dict(op["fields"]))
            changed = {k: v for k, v in fields.items() if nd.get(k) != v}
            if not changed:
                return data
            nd.update(changed)
            nd["updated"] = now()
            _log(data, who, _describe(changed), nd["id"])
        elif kind == "update" and _locate(data, op["id"])[1] == "drafts":
            dr = _find(drafts, op["id"])
            fields = _clean_draft(dict(op["fields"]))
            changed = {k: v for k, v in fields.items() if dr.get(k) != v}
            if not changed:
                return data
            dr.update(changed)
            dr["updated"] = now()
            _log(data, who, _describe(changed), dr["id"])
        elif kind == "update" and _locate(data, op["id"])[1] == "files":
            fl = _find(files, op["id"])
            fields = _clean_file(dict(op["fields"]))
            changed = {k: v for k, v in fields.items() if fl.get(k) != v}
            if not changed:
                return data
            fl.update(changed)
            fl["updated"] = now()
            _log(data, who, _describe(changed), fl["id"])
        elif kind == "update" and _locate(data, op["id"])[1] == "experiments":
            ex = _find(exps, op["id"])
            fields = _clean_exp(dict(op["fields"]))
            _exp_times(fields, ex)
            changed = {k: v for k, v in fields.items() if ex.get(k) != v}
            if not changed:
                return data
            ex.update(changed)
            ex["updated"] = now()
            _log(data, who, _describe({k: v for k, v in changed.items() if k not in ("started", "ended")}), ex["id"])
        elif kind == "update":
            it = _find(items, op["id"])
            fields = _clean_fields(dict(op["fields"]))
            if fields.get("status") == "done":
                fields.setdefault("progress", 100)
            if fields.get("status") == "todo" and it.get("status") == "done":
                fields.setdefault("progress", 0)
            if fields.get("progress") == 100 and "status" not in fields and it["status"] not in ("done", "skip"):
                fields["status"] = "done"
            changed = {k: v for k, v in fields.items() if it.get(k) != v}
            if not changed:
                return data
            it.update(changed)
            it["updated"] = now()
            _log(data, who, _describe(changed), it["id"])
        elif kind == "add" and op.get("coll") == "nodes":
            fields = _clean_node(dict(op["fields"]))
            if not fields.get("title"):
                raise ValueError("a map node needs a title")
            nd = {"id": _next_id(nodes, "M"), "kind": "question", "title": "", "status": "open", "body": "", "owner": "",
                  "parent": "", "related": [], "tags": [], "notes": [], "by": who, "created": now(), "updated": now()}
            nd.update(fields)
            nodes.append(nd)
            last = nd["id"]
            _log(data, who, f"added {nd['kind']} “{nd['title']}”", nd["id"])
        elif kind == "add" and op.get("coll") == "experiments":
            fields = _clean_exp(dict(op["fields"]))
            ex = {"id": _next_id(exps, "X"), "title": "", "status": "planned", "outcome": "", "owner": "",
                  "problem": "", "setup": "", "location": "", "results": "", "related": [], "tags": [],
                  "notes": [], "started": "", "ended": "", "created": now(), "updated": now()}
            _exp_times(fields, ex)
            ex.update(fields)
            exps.append(ex)
            last = ex["id"]
            _log(data, who, f"added experiment “{ex['title']}”", ex["id"])
        elif kind == "add":
            fields = _clean_fields(dict(op["fields"]))
            it = {
                "id": _next_id(items, "N"), "title": "", "category": (data["meta"].get("categories") or ["Inbox"])[0],
                "priority": "P2", "kind": "", "status": "todo", "progress": 0, "owner": "", "location": "",
                "anchor": "", "issue": "", "fix": "", "sources": [], "tex": [], "tags": [],
                "notes": [], "created": now(), "updated": now(),
            }
            it.update(fields)
            items.append(it)
            last = it["id"]
            _log(data, who, f"added “{it['title']}”", it["id"])
        elif kind == "file_add":  # files.py writes the bytes first, then records them here
            f = dict(op["record"])
            if f.get("kind") not in FILE_KINDS:
                raise ValueError(f"file kind must be one of {FILE_KINDS}")
            f.update(_clean_file({k: f[k] for k in FILE_FIELDS if k in f}))
            fl = {"id": _next_id(files, "F"), "kind": "file", "title": "", "name": "", "description": "", "url": "",
                  "mime": "", "size": 0, "sha256": "", "blob": "", "pages": 0, "lines": 0, "chars": 0, "tags": [], "related": [],
                  "pinned": False, "parent": "", "notes": [], "by": who, "added": now(), "updated": now()}
            if f.get("parent"):
                f["parent"] = _check_parent(data, "", f["parent"])
            fl.update({k: v for k, v in f.items() if k in fl and k not in ("id", "notes", "added", "updated")})
            files.append(fl)
            last = fl["id"]
            _log(data, who, f"added {fl['kind']} “{fl['title'][:90]}”", fl["id"])
        elif kind == "file_content":  # files.py: new bytes/text for an existing file (an edited doc, a refetched link)
            fl = _find(files, op["id"])
            old = dict(fl)
            fl.update({k: op["record"][k] for k in ("mime", "size", "sha256", "blob", "pages", "lines", "chars", "name", "url", "title") if k in op["record"]})
            fl["updated"] = now()
            _trash_blob(slug, data, old)
            _log(data, who, "updated the content" if fl["kind"] == "doc" else "refetched", fl["id"])
        elif kind == "draft_add":  # drafts.receive: the record first (it gives the id), then its first version
            fields = _clean_draft(dict(op["fields"]))
            if not fields.get("title"):
                raise ValueError("a draft needs a title")
            dr = {"id": _next_id(drafts, "D"), "uid": uuid.uuid4().hex, "title": "", "venue": "", "status": "drafting", "deadline": "",
                  "description": "", "link": "", "path": "", "repo": "", "tags": [], "related": [], "pinned": False,
                  "versions": [], "notes": [], "by": who, "added": now(), "updated": now()}
            dr.update(fields)
            drafts.append(dr)
            last = dr["id"]
            _log(data, who, f"added draft “{dr['title'][:90]}”", dr["id"])
        elif kind == "draft_sync":
            dr, v = _find(drafts, op["id"]), dict(op["version"])
            prev = dr["versions"][-1] if dr["versions"] else None
            rebuilt = bool(prev) and prev["sha"] == v["sha"]
            v.update(n=prev["n"] if rebuilt else (prev["n"] + 1 if prev else 1), at=now(), who=who)
            if rebuilt:   # same sources: the version keeps what it changed, its PDF and git state are refreshed
                v["changed"] = prev["changed"]
                dr["versions"].pop()
            dr["versions"].append(v)
            del dr["versions"][:-DRAFT_VERSIONS]
            dr["repo"] = op.get("repo") or dr.get("repo", "")
            dr["updated"] = now()
            _log(data, who, (f"refreshed version {v['n']}" if rebuilt else f"synced version {v['n']}")
                 + (f", {v['pages']} pages" if v.get("pages") else ""), dr["id"])
        elif kind == "delete":
            it, coll = _locate(data, op["id"])
            data[coll].remove(it)
            _reparent_children(data, it)
            if coll == "files":
                _trash_blob(slug, data, it)
            if coll == "drafts" and os.path.isdir(os.path.join(DRAFTS, slug, it["id"])):
                to_trash(os.path.join(DRAFTS, slug, it["id"]), f"{slug}.{it['id']}")
            _log(data, who, f"deleted “{it['title']}”", it["id"])
        elif kind == "note":
            it = _locate(data, op["id"])[0]
            text = op["text"].strip()
            if not text:
                raise ValueError("empty note")
            n = {"who": who, "at": now(), "text": text}
            if mentions(text):
                n["mentions"] = mentions(text)
            it.setdefault("notes", []).append(n)
            it["updated"] = now()
            _log(data, who, "commented: " + (text[:80] + "…" if len(text) > 80 else text), it["id"])
        elif kind == "thought":
            text = op["text"].strip()
            if not text:
                raise ValueError("empty thought")
            th = {"id": _next_id(thoughts, "T"), "who": who, "at": now(), "text": text, "done": False}
            if mentions(text):
                th["mentions"] = mentions(text)
            if op.get("parent"):
                th["parent"] = _check_parent(data, th["id"], op["parent"])
            thoughts.insert(0, th)
            last = th["id"]
            _log(data, who, "new thought: " + (text[:80] + "…" if len(text) > 80 else text))
        elif kind == "thought_update":
            th = _find(thoughts, op["id"])
            f = {k: v for k, v in op["fields"].items() if k in ("text", "done", "parent")}
            if "parent" in f:
                f["parent"] = _check_parent(data, th["id"], f["parent"])
            th.update(f)
            if "text" in f:
                th["mentions"] = mentions(th["text"])
        elif kind == "thought_delete":
            th = _find(thoughts, op["id"])
            thoughts.remove(th)
            _reparent_children(data, th)
        elif kind == "meta":
            fields = _clean_meta(op["fields"])
            changed = {k: v for k, v in fields.items() if data["meta"].get(k) != v}
            if not changed:
                return data
            data["meta"].update(changed)
            _log(data, who, "project: " + _describe(changed))
        else:
            raise ValueError(f"unknown op: {kind}")
        data["meta"]["rev"] = data["meta"].get("rev", 0) + 1
        data["meta"]["updated"] = now()
        data["meta"]["updated_by"] = who
        save(slug, data)
        if last:
            data["last"] = last
        return data


def create_project(fields, who="me", owner=""):
    """Create a project from meta fields (+ optional "slug"). owner = the workspace it belongs to ("" = the
    original one, see accounts.py). Returns its slug."""
    fields = dict(fields)
    want = slugify(str(fields.pop("slug", "") or fields.get("title", "")))
    meta = _clean_meta(fields)
    if "title" not in meta:
        raise ValueError("a project needs a title")
    with locked(None):
        slug, n = want, 2
        while exists(slug):
            slug, n = f"{want[:44]}-{n}", n + 1
        meta.setdefault("color", COLORS[len(slugs()) % len(COLORS)])
        data = empty_board(**meta)
        if owner:
            data["meta"]["owner"] = owner
        data["meta"]["updated_by"] = who
        _log(data, who, f"created project “{meta['title']}”")
        save(slug, data)
    return slug


def delete_project(slug):
    """Move a project file to trash/ (recoverable by moving it back)."""
    with locked(slug):
        p = path(slug)
        if not os.path.exists(p):
            raise KeyError(f"no such project: {slug}")
        os.makedirs(TRASH, exist_ok=True)
        os.replace(p, os.path.join(TRASH, f"{slug}.{datetime.now():%Y%m%d-%H%M%S}.json"))


def stats(data):
    w = {"P1": 3, "P2": 2, "P3": 1}
    live = [i for i in data["items"] if i["status"] != "skip"]
    tot = sum(w[i["priority"]] for i in live) or 1
    pct = sum(w[i["priority"]] * (100 if i["status"] == "done" else i.get("progress", 0)) for i in live) / tot
    by = {s: sum(1 for i in data["items"] if i["status"] == s) for s in STATUSES}
    ex = {s: sum(1 for x in data.get("experiments", []) if x["status"] == s) for s in EXP_STATUSES}
    nodes = data.get("nodes", [])
    nk = {k: sum(1 for n in nodes if n["kind"] == k and n["status"] in ("open", "active")) for k in NODE_KINDS}
    nk["insight"] = sum(1 for n in nodes if n["kind"] == "insight" and n["status"] != "dropped")
    return {"percent": round(pct, 1), "counts": by, "total": len(data["items"]), "experiments": ex,
            "map": nk, "files": len(data.get("files", [])), "drafts": len(data.get("drafts", [])), "open_thoughts": sum(1 for t in data.get("thoughts", []) if not t.get("done"))}


def summary(slug):
    data = load(slug)
    m = data["meta"]
    keep = ("slug", "title", "description", "icon", "color", "archived", "created", "updated", "updated_by", "rev",
            "owner", "members")
    s = {k: m.get(k) for k in keep}
    s["owner"], s["members"] = m.get("owner") or "", m.get("members") or []
    s["stats"] = stats(data)
    s["decide"] = [{"id": i["id"], "title": i["title"], "priority": i["priority"]}
                   for i in data["items"] if i["status"] == "decide"]
    return s


def list_projects():
    """Project summaries: active first, most recently updated first."""
    out = []
    for slug in slugs():
        try:
            out.append(summary(slug))
        except (OSError, ValueError, KeyError):
            continue
    out.sort(key=lambda p: p["updated"] or "", reverse=True)
    out.sort(key=lambda p: bool(p["archived"]))
    return out


def version(slug):
    """Cheap change token: rev plus mtime, so hand edits to the file also count."""
    try:
        rev = load(slug)["meta"].get("rev", 0)
        return f"{rev}:{os.path.getmtime(path(slug)):.3f}"
    except (json.JSONDecodeError, OSError, KeyError):
        return "gone"


def index_version():
    """Change token for the whole home (any project created, deleted or edited)."""
    h = hashlib.sha1()
    for slug in slugs():
        try:
            h.update(f"{slug}:{os.path.getmtime(path(slug)):.3f};".encode())
        except OSError:
            pass
    return h.hexdigest()[:16]


# ---------- the research map (a tree over every record, rooted at the project) ----------

def kind_of(r):
    """What a record is on the map: a node kind, or item/experiment/file/thought."""
    return r.get("kind") if r["id"][0] == "M" else {"N": "item", "E": "item", "X": "experiment", "F": "file", "T": "thought"}.get(r["id"][0], "item")


def _work(r):
    """How finished one record is (0-100), or None when it isn't work (insights, notes, files, thoughts)."""
    k = kind_of(r)
    if k == "item":
        return None if r["status"] == "skip" else (100 if r["status"] == "done" else r.get("progress", 0))
    if k == "experiment":
        return None if r["status"] == "dropped" else {"planned": 0, "running": 50}.get(r["status"], 100)
    if k in ("question", "hypothesis", "direction", "goal"):
        return None if r["status"] == "dropped" else {"open": 0, "active": 50, "done": 100}[r["status"]]
    return None


def map_tree(data):
    """Children by parent id ("" = the project), map members only: map nodes, plus every experiment, plus items,
    files and thoughts that were given a parent. A parent that no longer exists counts as the top level."""
    recs = [r for r in _all_records(data) if r["id"][0] in "MX" or r.get("parent")]
    ids = {r["id"] for r in recs}
    kids = {}
    for r in recs:
        p = r.get("parent", "")
        kids.setdefault(p if p in ids else "", []).append(r)
    order = {k: i for i, k in enumerate(["goal", "question", "hypothesis", "experiment", "item", "insight", "direction", "note", "file", "thought"])}
    for v in kids.values():
        v.sort(key=lambda r: (order.get(kind_of(r), 9), r.get("created") or r.get("at") or r.get("added") or "", r["id"]))
    return kids


def map_progress(kids, rid=""):
    """Mean completion of the work below a record (itself excluded), or None when there's none."""
    vals, stack = [], list(kids.get(rid, []))
    while stack:
        r = stack.pop()
        w = _work(r)
        if w is not None:
            vals.append(w)
        stack += kids.get(r["id"], [])
    return round(sum(vals) / len(vals)) if vals else None
