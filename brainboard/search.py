"""Search across the whole board: one full-text index (SQLite FTS5, in brainboard.db) over every project record,
every note (the conversations), the text of every file and document page by page, the sources of paper drafts, the
library's papers (with their full text), ideas and topics, and the library chats.

The index is kept in step by itself: after every write transaction the changed scopes (a project, the library, the
chats) are re-synced. A scope is split into *units* (one record, one record's notes, one chat), each with a hash of
what it indexes; only units whose hash changed are rebuilt, so editing a note doesn't re-read a 300-page PDF.
`sync_all()` (run in the background when the server starts, or `cli.py reindex`) checks everything and removes
what no longer exists; `rebuild()` starts over.

Ranking is BM25 with the title weighted over the body; the words of a query must all appear (the last one may be a
prefix), and if nothing has them all, any of them will do. "Quoted words" are a phrase.
"""
import hashlib
import html
import json
import re
import threading

import core
import db

LIB = "@lib"                     # = db.LIB
CHAT_PREFIX = "@chat:"           # + owner workspace ("" = the original one)
KINDS = ("item", "experiment", "node", "thought", "file", "draft", "note", "paper", "idea", "topic", "chat")
COLL_KIND = {"items": "item", "experiments": "experiment", "nodes": "node", "thoughts": "thought", "files": "file",
             "drafts": "draft", "papers": "paper", "ideas": "idea", "topics": "topic"}
_sync_lock = threading.Lock()
MARK_A, MARK_B = "\x02", "\x03"


def _h(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _txt(*vals):
    out = []
    for v in vals:
        if isinstance(v, (list, tuple)):
            out.append(" ".join(str(x) for x in v))
        elif isinstance(v, dict):
            out.append(" ".join(" ".join(x) if isinstance(x, list) else str(x) for k, x in v.items() if k not in ("by", "at")))
        elif v:
            out.append(str(v))
    return "\n".join(x for x in out if x)


# ---------- what a scope contains: {unit: (hash, builder)} ----------

def _record_main(scope, coll, r):
    kind = COLL_KIND[coll]
    if coll == "items":
        body = _txt(r.get("issue"), r.get("fix"), r.get("anchor"), r.get("location"), r.get("category"), r.get("tags"), r.get("kind"))
    elif coll == "experiments":
        body = _txt(r.get("problem"), r.get("setup"), r.get("results"), r.get("location"), r.get("tags"), r.get("outcome"))
    elif coll == "nodes":
        body = _txt(r.get("kind"), r.get("body"), r.get("tags"))
    elif coll == "thoughts":
        body = r.get("text", "")
    elif coll == "files":
        body = _txt(r.get("description"), r.get("name"), r.get("url"), r.get("tags"))
    elif coll == "drafts":
        body = _txt(r.get("venue"), r.get("description"), r.get("tags"), r.get("path"))
    elif coll == "papers":
        body = _txt(r.get("short"), ", ".join(r.get("authors") or []), r.get("venue"), r.get("year"), r.get("abstract"),
                    r.get("summary"), r.get("card"), r.get("tags"), r.get("bibkey"))
    elif coll == "ideas":
        body = _txt(r.get("pitch"), r.get("questions"), r.get("tags"), r.get("status"))
    else:   # topics
        body = _txt(r.get("position"), r.get("questions"))
    title = r.get("title") or (r.get("text", "")[:120] if coll == "thoughts" else "")
    return [(title, body, kind, r["id"], "", r.get("updated") or r.get("at") or "", r.get("by") or r.get("who") or "")]


def _chunks_of(scope, coll, r):
    """The long text of a record: a file's or paper's pages, a draft's sources."""
    out = []
    title = r.get("title", "")
    try:
        if coll == "files":
            import files
            for where, body in files._file_chunks(scope, r):
                if where != "meta":
                    out.append((title, body, "file", r["id"], files._at(where), r.get("updated", ""), ""))
        elif coll == "drafts":
            import drafts
            for (path, a, b), body in drafts.chunks(scope, r, 40, 30):
                out.append((title, body, "draft", r["id"], f"{path[2:]} L{a}-{b}", r.get("updated", ""), ""))
        elif coll == "papers" and r.get("pdf"):
            import library
            for where, body in library._chunks(r):
                if where != "card":
                    out.append((r.get("short") or title, body, "paper", r["id"], f"p.{where[0]}", r.get("updated", ""), ""))
    except (OSError, KeyError, ValueError) as e:   # missing bytes: index what there is
        print(f"brainboard: search could not read {scope}/{r.get('id')}: {e}", flush=True)
    return out


def _notes_docs(r, kind_title):
    return [(kind_title, n.get("text", ""), "note", r["id"], str(k), n.get("at", ""), n.get("who", ""))
            for k, n in enumerate(r.get("notes") or [])]


def _units(scope):
    units = {}
    if scope == "@chats":
        for chat in db.all_chats():
            sc = CHAT_PREFIX + (chat.get("owner") or "")
            msgs = [m for m in chat.get("messages", []) if m.get("role") in ("user", "assistant") and m.get("content")]
            units[f"c:{chat['id']}"] = (sc, _h(chat.get("title"), msgs), lambda chat=chat, msgs=msgs:
                [(chat.get("title", ""), str(m.get("content", "")), "chat", chat["id"], str(k), m.get("at", chat.get("updated", "")),
                  m.get("role", "")) for k, m in enumerate(msgs)])
        return units
    if scope == LIB:
        data = db.load_library()
        colls = db.LIB_COLLS
    else:
        if not db.project_exists(scope):
            return {}
        data = db.load_project(scope)
        colls = db.PROJECT_COLLS
    if data is None:
        return {}
    for coll in colls:
        for r in data.get(coll) or []:
            base = {k: v for k, v in r.items() if k != "notes"}
            units[f"r:{scope}:{r['id']}"] = (scope, _h(base), lambda c=coll, r=r: _record_main(scope, c, r))
            if coll in ("files", "drafts", "papers"):
                key = (r.get("sha256"), r.get("blob"), r.get("pages")) if coll == "files" else \
                      ((r.get("versions") or [{}])[-1].get("sha"), len(r.get("versions") or [])) if coll == "drafts" else \
                      (r.get("pdf"), r.get("sha256"), r.get("pages"))
                if any(key):
                    units[f"t:{scope}:{r['id']}"] = (scope, _h(key, r.get("title"), r.get("short")), lambda c=coll, r=r: _chunks_of(scope, c, r))
            if r.get("notes"):
                units[f"n:{scope}:{r['id']}"] = (scope, _h(r["notes"], r.get("title")),
                                                 lambda r=r: _notes_docs(r, r.get("title") or r.get("text", "")[:120]))
    return units


# ---------- keeping the index in step ----------

def sync(scope):
    """Bring one scope's index up to date. Returns (units rebuilt, units removed)."""
    with _sync_lock:
        want = _units(scope)
        c = db.conn()
        like = CHAT_PREFIX + "%" if scope == "@chats" else scope
        have = {r[0]: r[1] for r in c.execute(
            "SELECT unit, hash FROM units WHERE scope LIKE ?" if scope == "@chats" else "SELECT unit, hash FROM units WHERE scope = ?", (like,))}
        gone = [u for u in have if u not in want]
        todo = [(u, sc, h, build) for u, (sc, h, build) in want.items() if have.get(u) != h]
        if gone:
            with db.tx() as t:
                t.executemany("DELETE FROM fts WHERE unit = ?", [(u,) for u in gone])
                t.executemany("DELETE FROM units WHERE unit = ?", [(u,) for u in gone])
        for i in range(0, len(todo), 50):   # small transactions: writers never wait long on the index
            batch = [(u, sc, h, build()) for u, sc, h, build in todo[i:i + 50]]
            with db.tx() as t:
                for u, sc, h, docs in batch:
                    t.execute("DELETE FROM fts WHERE unit = ?", (u,))
                    t.executemany("INSERT INTO fts(title, body, unit, scope, kind, rec, sub, at, who) VALUES(?,?,?,?,?,?,?,?,?)",
                                  [(d[0], d[1], u, sc, d[2], d[3], d[4], d[5], d[6]) for d in docs if (d[1] or d[0])])
                    t.execute("INSERT INTO units VALUES(?, ?, ?) ON CONFLICT(unit) DO UPDATE SET scope = excluded.scope, hash = excluded.hash",
                              (u, sc, h))
        return len(todo), len(gone)


def _scope_of(dirty):
    return "@chats" if dirty.startswith("@chat") else dirty


def on_commit(dirty):
    for s in sorted({_scope_of(d) for d in dirty}):
        sync(s)


def sync_all(log=None):
    """Check every scope; drop the index of scopes that no longer exist."""
    scopes = core.slugs() + [LIB, "@chats"]
    total = [0, 0]
    for s in scopes:
        a, b = sync(s)
        total[0] += a
        total[1] += b
        if log and (a or b):
            log(f"{s}: {a} indexed, {b} removed")
    c = db.conn()
    stale = [r[0] for r in c.execute("SELECT DISTINCT scope FROM units")
             if r[0] not in scopes and not r[0].startswith(CHAT_PREFIX)]
    with db.tx() as t:
        for s in stale:
            t.execute("DELETE FROM fts WHERE scope = ?", (s,))
            t.execute("DELETE FROM units WHERE scope = ?", (s,))
    return total[0], total[1] + len(stale)


def rebuild(log=None):
    with db.tx() as t:
        t.execute("DELETE FROM fts")
        t.execute("DELETE FROM units")
    return sync_all(log)


def stats():
    c = db.conn()
    rows = c.execute("SELECT kind, count(*) FROM fts GROUP BY kind").fetchall()
    return {"docs": sum(r[1] for r in rows), "by_kind": {r[0]: r[1] for r in rows},
            "units": c.execute("SELECT count(*) FROM units").fetchone()[0]}


def register():
    if on_commit not in db._after_commit:
        db._after_commit.append(on_commit)


# ---------- asking ----------

def _match(q, any_=False, prefix=True):
    phrases = re.findall(r'"([^"]+)"', q)
    rest = re.sub(r'"[^"]*"', " ", q)
    words = [w for w in re.findall(r"[\w][\w'.-]*", rest.lower()) if w.strip("'.-")]
    words = [w.strip("'.-") for w in words]
    terms = ['"' + p.replace('"', "") + '"' for p in phrases if p.strip()]
    for k, w in enumerate(words):
        terms.append(f'"{w}"' + ("*" if prefix and k == len(words) - 1 and not q.endswith((" ", '"')) and len(w) >= 2 else ""))
    return (" OR " if any_ else " AND ").join(terms)


def query(q, scopes=None, lib_ids=None, chat_scope=None, kinds=None, project=None, limit=30, offset=0):
    """Ranked hits. scopes: project slugs that may be shown (None = all); lib_ids: library records that may be shown
    (None = all); chat_scope: the chats' scope that may be shown (None = all); kinds: only these; project: only this
    slug (or "library")."""
    q = (q or "").strip()
    if not q:
        return {"hits": [], "total": 0, "query": q}
    c = db.conn()
    where, args = ["fts MATCH ?"], []
    if kinds:
        where.append("kind IN (%s)" % ",".join("?" * len(kinds)))
        args += list(kinds)
    if project:
        where.append("scope = ?")
        args.append(LIB if project == "library" else project)
    sql = (f"SELECT title, unit, scope, kind, rec, sub, at, who, bm25(fts, 5.0, 1.0) AS score, "
           f"snippet(fts, 1, '{MARK_A}', '{MARK_B}', '…', 16) AS snip, highlight(fts, 0, '{MARK_A}', '{MARK_B}') AS htitle "
           f"FROM fts WHERE {' AND '.join(where)} ORDER BY score LIMIT ?")

    def ok(r):
        s = r["scope"]
        if s == LIB:
            return lib_ids is None or r["rec"] in lib_ids
        if s.startswith(CHAT_PREFIX):
            return chat_scope is None or s == chat_scope
        return scopes is None or s in scopes

    # all the words as typed; then the last one as a prefix too (still typing); then any of the words
    rows, got = [], set()
    for any_, prefix in ((False, False), (False, True), (True, False)):
        if any_ and (rows or " " not in q):
            break
        m = _match(q, any_, prefix)
        if not m or (prefix and m == _match(q, any_, False)):
            continue
        try:
            found = list(c.execute(sql, [m] + args + [600]))
        except Exception:   # a query FTS can't parse: search for the words alone
            found = list(c.execute(sql, [_match(re.sub(r"[^\w\s]", " ", q), any_, prefix)] + args + [600]))
        for r in found:
            k = (r["unit"], r["sub"], r["kind"])
            if k not in got and ok(r):
                got.add(k)
                rows.append(r)
        if len(rows) >= 40:
            break
    # one hit per record and kind of text: the best passage, with a count of the others
    seen, hits = {}, []
    for r in rows:
        key = (r["scope"], r["rec"], r["kind"], r["sub"] if r["kind"] in ("note", "chat") else "")
        if key in seen:
            seen[key]["more"] += 1
            continue
        h = {"kind": r["kind"], "scope": r["scope"], "id": r["rec"], "title": r["title"], "sub": r["sub"], "at": r["at"],
             "who": r["who"], "score": round(-r["score"], 3), "snippet": r["snip"], "title_hl": r["htitle"], "more": 0}
        seen[key] = h
        hits.append(h)
    total = len(hits)
    return {"hits": hits[offset:offset + limit], "total": total, "query": q}


def to_html(s):
    """A snippet with its match markers as <mark>, everything else escaped."""
    return html.escape(s or "").replace(MARK_A, "<mark>").replace(MARK_B, "</mark>")


def to_text(s):
    return (s or "").replace(MARK_A, "[").replace(MARK_B, "]")
