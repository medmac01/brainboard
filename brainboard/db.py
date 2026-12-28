"""The database: one SQLite file, BRAINBOARD_HOME/brainboard.db, holding everything except the bytes of uploads.

Tables
  projects   one row per project: its meta (title, owner, members, …) and a change counter (`version`)
  records    every item, experiment, map node, file, draft and thought of a project, and every paper, idea and topic
             of the library (scope "@lib"): id, collection, position, the common columns (title, status, owner,
             parent, created, updated) and the rest of the record as JSON
  notes      every note of every record, the conversations: who, when, text, @mentions
  activity   who changed what, per project and for the library
  chats      library chats (their messages as JSON)
  accounts   sign-in accounts (password hashes)
  notify     what each account has read
  recaps     day recaps, per account and day (recap.py)
  kv         small settings: the library's meta, change counters, the migration stamp
  fts, units the search index (see search.py)
The bytes of uploaded files, PDFs and draft snapshots stay on disk (files/, library/pdf, drafts/), named by their
hash and referenced from the records; their extracted text is also in the search index.

Writers take a write transaction (`tx()`, re-entrant per thread: BEGIN IMMEDIATE), so the read-modify-write of an
operation is atomic across the server, the CLI and agents. Readers never wait (WAL mode).
core.load()/save() and library.load()/save() turn a project or the library into the same dict as before and back,
so the rest of the code doesn't care where things live. `python3 brainboard/cli.py export DIR` writes it all out as
JSON again; `backup FILE` makes a consistent copy of the database.

First start on a home that still has JSON files: they're imported in one transaction, checked to read back equal,
and moved into json-archive-<time>/ (nothing is deleted).
"""
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager

import core

FILE = os.path.join(core.HOME, "brainboard.db")
LIB = "@lib"                      # the library's scope in records / notes / activity
PROJECT_COLLS = ("items", "experiments", "nodes", "files", "drafts", "thoughts")
LIB_COLLS = ("papers", "ideas", "topics")
COLLS_KEY = "__lists__"           # in a scope's extra JSON: which lists the saved dict had
SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS projects(
  slug TEXT PRIMARY KEY, title TEXT, owner TEXT, archived INTEGER, rev INTEGER, created TEXT, updated TEXT,
  updated_by TEXT, meta TEXT NOT NULL, extra TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS records(
  scope TEXT NOT NULL, id TEXT NOT NULL, coll TEXT NOT NULL, pos INTEGER NOT NULL, title TEXT, status TEXT,
  owner TEXT, parent TEXT, created TEXT, updated TEXT, has_notes INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL,
  PRIMARY KEY(scope, id));
CREATE INDEX IF NOT EXISTS records_coll ON records(scope, coll, pos);
CREATE TABLE IF NOT EXISTS notes(
  scope TEXT NOT NULL, rec TEXT NOT NULL, seq INTEGER NOT NULL, who TEXT, at TEXT, text TEXT, mentions TEXT,
  extra TEXT, PRIMARY KEY(scope, rec, seq));
CREATE INDEX IF NOT EXISTS notes_at ON notes(at);
CREATE INDEX IF NOT EXISTS notes_who ON notes(who);
CREATE TABLE IF NOT EXISTS activity(
  scope TEXT NOT NULL, seq INTEGER NOT NULL, at TEXT, who TEXT, text TEXT, item TEXT, PRIMARY KEY(scope, seq));
CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, owner TEXT, title TEXT, created TEXT, updated TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts(
  pos INTEGER NOT NULL, name TEXT PRIMARY KEY, admin INTEGER, disabled INTEGER, display TEXT, created TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notify(name TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recaps(
  name TEXT NOT NULL, day TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(name, day));
CREATE TABLE IF NOT EXISTS units(unit TEXT PRIMARY KEY, scope TEXT NOT NULL, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS units_scope ON units(scope);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
  title, body, unit UNINDEXED, scope UNINDEXED, kind UNINDEXED, rec UNINDEXED, sub UNINDEXED, at UNINDEXED,
  who UNINDEXED, tokenize = 'porter unicode61 remove_diacritics 2');
"""

_local = threading.local()
_init_lock = threading.Lock()
_ready = set()                    # database files already set up by this process
_after_commit = []                # callbacks(set of dirty scopes), run after the outermost write transaction


def conn():
    """This thread's connection (autocommit; transactions are explicit)."""
    c = getattr(_local, "conn", None)
    if c is not None and getattr(_local, "file", None) == FILE:
        return c
    os.makedirs(core.HOME, exist_ok=True)
    c = sqlite3.connect(FILE, timeout=60, isolation_level=None, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout = 60000")
    c.execute("PRAGMA foreign_keys = ON")
    _local.conn, _local.file, _local.depth, _local.dirty = c, FILE, 0, set()
    with _init_lock:
        if FILE not in _ready:
            c.execute("PRAGMA journal_mode = WAL")
            c.execute("PRAGMA synchronous = NORMAL")
            c.executescript(SCHEMA)
            c.execute("INSERT OR IGNORE INTO kv VALUES('schema', ?)", (str(SCHEMA_VERSION),))
            try:
                os.chmod(FILE, 0o600)
            except OSError:
                pass
            _ready.add(FILE)
            _migrate_json()
    return c


@contextmanager
def tx():
    """A write transaction; nested calls join the outer one. Commit on success, roll back on an exception."""
    c = conn()
    if _local.depth == 0:
        c.execute("BEGIN IMMEDIATE")
    _local.depth += 1
    try:
        yield c
    except BaseException:
        _local.depth -= 1
        if _local.depth == 0:
            c.execute("ROLLBACK")
            _local.dirty = set()
        raise
    _local.depth -= 1
    if _local.depth == 0:
        c.execute("COMMIT")
        dirty, _local.dirty = _local.dirty, set()
        if dirty and not getattr(_local, "quiet", False):
            import search   # the index follows every write (imported here: search imports this module)
            search.register()
            for f in list(_after_commit):
                try:
                    f(dirty)
                except Exception as e:   # the index is rebuilt from the data; a failure there never loses a write
                    print(f"brainboard: after-commit hook failed: {e!r}", flush=True)


def touched(scope):
    """Mark a scope (a project slug, LIB, "@chats") as changed in the current transaction."""
    _local.dirty.add(scope)


def kv_get(k, default=None):
    r = conn().execute("SELECT v FROM kv WHERE k = ?", (k,)).fetchone()
    return r[0] if r else default


def kv_set(k, v):
    with tx() as c:
        c.execute("INSERT INTO kv VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (k, v))


def bump(k):
    """Increment a counter in kv (used as a cheap change token)."""
    with tx() as c:
        c.execute("INSERT INTO kv VALUES(?, '1') ON CONFLICT(k) DO UPDATE SET v = CAST(v AS INTEGER) + 1", (k,))
        return int(c.execute("SELECT v FROM kv WHERE k = ?", (k,)).fetchone()[0])


# ---------- records + notes + activity: shared by projects and the library ----------

def _dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def _write_scope(c, scope, colls, data):
    c.execute("DELETE FROM records WHERE scope = ?", (scope,))
    c.execute("DELETE FROM notes WHERE scope = ?", (scope,))
    c.execute("DELETE FROM activity WHERE scope = ?", (scope,))
    rows, notes = [], []
    for coll in colls:
        for pos, r in enumerate(data.get(coll) or []):
            r = dict(r)
            has = "notes" in r
            for seq, n in enumerate(r.pop("notes", None) or []):
                n = dict(n)
                notes.append((scope, r["id"], seq, n.pop("who", ""), n.pop("at", ""), n.pop("text", ""),
                              _dump(n.pop("mentions")) if "mentions" in n else None, _dump(n) if n else None))
            rows.append((scope, r["id"], coll, pos, r.get("title") or r.get("text", "")[:200], r.get("status"),
                         r.get("owner"), r.get("parent"), r.get("created") or r.get("added") or r.get("at"),
                         r.get("updated"), int(has), _dump(r)))
    c.executemany("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    c.executemany("INSERT INTO notes VALUES(?,?,?,?,?,?,?,?)", notes)
    c.executemany("INSERT INTO activity VALUES(?,?,?,?,?,?)",
                  [(scope, k, a.get("at"), a.get("who"), a.get("text"), a.get("item"))
                   for k, a in enumerate(data.get("activity") or [])])
    touched(scope)


def _read_scope(c, scope, colls, present=None):
    """present: the lists the dict had when saved (None: all of them)."""
    keep = set(colls) | {"activity"} if present is None else set(present)
    out = {k: [] for k in colls if k in keep}
    notes = {}
    for n in c.execute("SELECT rec, who, at, text, mentions, extra FROM notes WHERE scope = ? ORDER BY rec, seq", (scope,)):
        d = {"who": n["who"], "at": n["at"], "text": n["text"]}
        if n["mentions"] is not None:
            d["mentions"] = json.loads(n["mentions"])
        if n["extra"]:
            d.update(json.loads(n["extra"]))
        notes.setdefault(n["rec"], []).append(d)
    for r in c.execute("SELECT id, coll, has_notes, data FROM records WHERE scope = ? ORDER BY coll, pos", (scope,)):
        d = json.loads(r["data"])
        if r["has_notes"]:
            d["notes"] = notes.get(r["id"], [])
        out.setdefault(r["coll"], []).append(d)
    act = [{"at": a["at"], "who": a["who"], "text": a["text"], "item": a["item"]}
           for a in c.execute("SELECT at, who, text, item FROM activity WHERE scope = ? ORDER BY seq", (scope,))]
    if act or "activity" in keep:
        out["activity"] = act
    return out


# ---------- projects ----------

def project_slugs():
    return [r[0] for r in conn().execute("SELECT slug FROM projects ORDER BY slug")]


def project_exists(slug):
    return conn().execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone() is not None


def load_project(slug):
    c = conn()
    p = c.execute("SELECT meta, extra FROM projects WHERE slug = ?", (slug,)).fetchone()
    if not p:
        raise KeyError(f"no such project: {slug}")
    data = {"meta": json.loads(p["meta"])}
    extra = json.loads(p["extra"])
    data.update(_read_scope(c, slug, PROJECT_COLLS, extra.pop(COLLS_KEY, None)))
    data.update(extra)
    return data


def save_project(slug, data):
    meta = {k: v for k, v in data["meta"].items() if k != "slug"}
    extra = {k: v for k, v in data.items() if k not in ("meta", "activity", "last", "stats", "version") + PROJECT_COLLS}
    extra[COLLS_KEY] = [k for k in PROJECT_COLLS + ("activity",) if k in data]
    with tx() as c:
        c.execute("""INSERT INTO projects(slug, title, owner, archived, rev, created, updated, updated_by, meta, extra, version)
                     VALUES(?,?,?,?,?,?,?,?,?,?,1)
                     ON CONFLICT(slug) DO UPDATE SET title=excluded.title, owner=excluded.owner, archived=excluded.archived,
                       rev=excluded.rev, created=excluded.created, updated=excluded.updated, updated_by=excluded.updated_by,
                       meta=excluded.meta, extra=excluded.extra, version=projects.version + 1""",
                  (slug, meta.get("title"), meta.get("owner") or "", int(bool(meta.get("archived"))), meta.get("rev", 0),
                   meta.get("created"), meta.get("updated"), meta.get("updated_by"), _dump(meta), _dump(extra)))
        _write_scope(c, slug, PROJECT_COLLS, data)


def delete_project(slug):
    with tx() as c:
        for t in ("records", "notes", "activity"):
            c.execute(f"DELETE FROM {t} WHERE scope = ?", (slug,))
        c.execute("DELETE FROM projects WHERE slug = ?", (slug,))
        touched(slug)


def project_heads():
    """{slug: {"title", "icon", "color"}} without loading the projects."""
    out = {}
    for r in conn().execute("SELECT slug, meta FROM projects"):
        m = json.loads(r["meta"])
        out[r["slug"]] = {"title": m.get("title", r["slug"]), "icon": m.get("icon", ""), "color": m.get("color", "")}
    return out


def project_version(slug):
    r = conn().execute("SELECT rev, version FROM projects WHERE slug = ?", (slug,)).fetchone()
    return f"{r['rev']}:{r['version']}" if r else "gone"


def projects_version():
    """Changes whenever any project is created, deleted or edited."""
    rows = conn().execute("SELECT slug, version FROM projects ORDER BY slug").fetchall()
    return ";".join(f"{r[0]}:{r[1]}" for r in rows)


# ---------- library ----------

def load_library():
    c = conn()
    meta = kv_get("lib_meta")
    if meta is None:
        return None
    data = {"meta": json.loads(meta)}
    extra = json.loads(kv_get("lib_extra", "{}"))
    data.update(_read_scope(c, LIB, LIB_COLLS, extra.pop(COLLS_KEY, None)))
    data.update(extra)
    return data


def save_library(data):
    extra = {k: v for k, v in data.items() if k not in ("meta", "activity", "last", "version") + LIB_COLLS}
    extra[COLLS_KEY] = [k for k in LIB_COLLS + ("activity",) if k in data]
    with tx() as c:
        c.execute("INSERT INTO kv VALUES('lib_meta', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (_dump(data["meta"]),))
        c.execute("INSERT INTO kv VALUES('lib_extra', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (_dump(extra),))
        _write_scope(c, LIB, LIB_COLLS, data)
        bump("lib_version")


def library_version():
    return kv_get("lib_version", "0")


# ---------- chats ----------

def load_chat(cid):
    r = conn().execute("SELECT data FROM chats WHERE id = ?", (cid,)).fetchone()
    return json.loads(r[0]) if r else None


def save_chat(chat):
    with tx() as c:
        c.execute("""INSERT INTO chats VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET owner=excluded.owner,
                     title=excluded.title, created=excluded.created, updated=excluded.updated, data=excluded.data""",
                  (chat["id"], chat.get("owner", ""), chat.get("title", ""), chat.get("created"), chat.get("updated"), _dump(chat)))
        touched("@chats")


def delete_chat(cid):
    with tx() as c:
        c.execute("DELETE FROM chats WHERE id = ?", (cid,))
        touched("@chats")


def chat_ids():
    return [r[0] for r in conn().execute("SELECT id FROM chats")]


def all_chats():
    return [json.loads(r[0]) for r in conn().execute("SELECT data FROM chats ORDER BY updated DESC")]


# ---------- accounts and read state ----------

def load_accounts():
    return {"users": [json.loads(r[0]) for r in conn().execute("SELECT data FROM accounts ORDER BY pos")]}


def save_accounts(data):
    with tx() as c:
        c.execute("DELETE FROM accounts")
        c.executemany("INSERT INTO accounts VALUES(?,?,?,?,?,?,?)",
                      [(k, u["name"], int(bool(u.get("admin"))), int(bool(u.get("disabled"))), u.get("display", ""),
                        u.get("created", ""), _dump(u)) for k, u in enumerate(data["users"])])
        bump("accounts_version")


def load_notify(name):
    r = conn().execute("SELECT data FROM notify WHERE name = ?", (name,)).fetchone()
    return json.loads(r[0]) if r else {}


def save_notify(name, st):
    with tx() as c:
        c.execute("INSERT INTO notify VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET data = excluded.data", (name, _dump(st)))
        bump("notify_version:" + name)


# ---------- day recaps ----------

def load_recap(name, day):
    r = conn().execute("SELECT data FROM recaps WHERE name = ? AND day = ?", (name, day)).fetchone()
    return json.loads(r[0]) if r else None


def save_recap(name, day, rec):
    with tx() as c:
        c.execute("INSERT INTO recaps VALUES(?, ?, ?) ON CONFLICT(name, day) DO UPDATE SET data = excluded.data", (name, day, _dump(rec)))


def recap_days(name):
    return [r[0] for r in conn().execute("SELECT day FROM recaps WHERE name = ? ORDER BY day DESC", (name,))]


def delete_recaps(name):
    with tx() as c:
        c.execute("DELETE FROM recaps WHERE name = ?", (name,))


# ---------- the one-time move from JSON files ----------

def _read_json(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _same(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def _migrate_json():
    """Import projects/*.json, library/library.json, library/chats/*.json, accounts.json and notify/*.json, if this
    home has them and hasn't been migrated; check each reads back equal; then move them to json-archive-<time>/."""
    c = _local.conn
    if kv_get("migrated") is not None:
        return
    home = core.HOME
    pdir, lfile, cdir = os.path.join(home, "projects"), os.path.join(home, "library", "library.json"), os.path.join(home, "library", "chats")
    afile, ndir = os.path.join(home, "accounts.json"), os.path.join(home, "notify")
    pfiles = sorted(f for f in os.listdir(pdir) if f.endswith(".json") and core.SLUG_RE.match(f[:-5])) if os.path.isdir(pdir) else []
    cfiles = sorted(f for f in os.listdir(cdir) if f.endswith(".json")) if os.path.isdir(cdir) else []
    nfiles = sorted(f for f in os.listdir(ndir) if f.endswith(".json")) if os.path.isdir(ndir) else []
    moved = []
    _local.quiet = True   # the server indexes everything in the background afterwards
    try:
        _import_json(c, home, pdir, pfiles, lfile, cdir, cfiles, afile, ndir, nfiles, moved)
    finally:
        _local.quiet = False


def _import_json(c, home, pdir, pfiles, lfile, cdir, cfiles, afile, ndir, nfiles, moved):
    with tx():
        if kv_get("migrated") is not None:   # another process got here first
            return
        for f in pfiles:
            slug, data = f[:-5], _read_json(os.path.join(pdir, f))
            data["meta"].pop("slug", None)
            save_project(slug, data)
            back = load_project(slug)
            if not _same(back, data):
                raise RuntimeError(f"migration check failed for project {slug}: it doesn't read back the same")
            moved.append(os.path.join(pdir, f))
        if os.path.isfile(lfile):
            data = _read_json(lfile)
            save_library(data)
            if not _same(load_library(), data):
                raise RuntimeError("migration check failed for the library")
            moved.append(lfile)
        for f in cfiles:
            chat = _read_json(os.path.join(cdir, f))
            save_chat(chat)
            moved.append(os.path.join(cdir, f))
        if os.path.isfile(afile):
            data = _read_json(afile)
            save_accounts(data)
            if not _same(load_accounts(), data):
                raise RuntimeError("migration check failed for accounts")
            moved.append(afile)
        for f in nfiles:
            save_notify(f[:-5], _read_json(os.path.join(ndir, f)))
            moved.append(os.path.join(ndir, f))
        stamp = time.strftime("%Y%m%d-%H%M%S")
        c.execute("INSERT INTO kv VALUES('migrated', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                  (stamp + (f" ({len(moved)} files)" if moved else " (fresh)"),))
    if moved:   # only after the commit: the originals go to an archive folder, never deleted
        arch = os.path.join(home, f"json-archive-{stamp}")
        for p in moved:
            dest = os.path.join(arch, os.path.relpath(p, home))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(p, dest)
        print(f"brainboard: moved {len(moved)} JSON files into the database; originals kept in {arch}", flush=True)


# ---------- export / backup ----------

def backup(dest):
    """A consistent copy of the database while it's in use."""
    out = sqlite3.connect(dest)
    with out:
        conn().backup(out)
    out.close()
    os.chmod(dest, 0o600)


def export(dest):
    """Everything as JSON files, laid out as the old storage was (projects/, library/library.json, …)."""
    os.makedirs(os.path.join(dest, "projects"), exist_ok=True)
    n = 0
    for slug in project_slugs():
        with open(os.path.join(dest, "projects", slug + ".json"), "w", encoding="utf-8") as fh:
            json.dump(load_project(slug), fh, indent=1, ensure_ascii=False)
        n += 1
    lib = load_library()
    if lib is not None:
        os.makedirs(os.path.join(dest, "library", "chats"), exist_ok=True)
        with open(os.path.join(dest, "library", "library.json"), "w", encoding="utf-8") as fh:
            json.dump(lib, fh, indent=1, ensure_ascii=False)
        for chat in all_chats():
            with open(os.path.join(dest, "library", "chats", chat["id"] + ".json"), "w", encoding="utf-8") as fh:
                json.dump(chat, fh, indent=1, ensure_ascii=False)
    recaps = [{"account": r["name"], "day": r["day"], "recap": json.loads(r["data"])}
              for r in conn().execute("SELECT name, day, data FROM recaps ORDER BY name, day")]
    if recaps:
        with open(os.path.join(dest, "recaps.json"), "w", encoding="utf-8") as fh:
            json.dump(recaps, fh, indent=1, ensure_ascii=False)
    acc = load_accounts()
    if acc["users"]:
        p = os.path.join(dest, "accounts.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(acc, fh, indent=1, ensure_ascii=False)
        os.chmod(p, 0o600)
    return n
