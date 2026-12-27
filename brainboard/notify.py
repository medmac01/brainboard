"""Notifications: new notes and replies, and @mentions, for the signed-in person.

Nothing is written when a note is posted: an account's notifications are worked out from the notes and thoughts in
the projects it can see (cached per project file), and only what it has read is stored, in
BRAINBOARD_HOME/notify/<account>.json: {"since": ISO time, "read": [keys], "level": "all" | "involved" | "mentions"}.
Everything at or before "since" is read; "read" holds the newer ones opened one by one.

Why a note is shown (its "reason"): it tags you ("mention"), it answers a thread you wrote in ("reply"), it is on
something you own or made ("yours"), or it is simply new in one of your projects ("new"). The level decides which of
those count: all of them, the first three, or only mentions.
"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

import core

DIR = os.path.join(core.HOME, "notify")
LEVELS = ("all", "involved", "mentions")
DAYS = 30            # how far back notifications go
KEEP = 200           # at most this many are listed
EVERYONE = {"all", "everyone"}
_CACHE = {}          # slug -> (mtime, events)


def _now():   # finer than core.now(): a note posted in the same second as a first look still counts as new
    return datetime.now(timezone.utc).isoformat()


def _ts(iso):
    """Seconds since the epoch (times carry their own UTC offset, so strings don't sort)."""
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _events(slug):
    """Every note and thought of a project as a flat list (cached until the file changes)."""
    try:
        mt = os.path.getmtime(core.path(slug))
    except OSError:
        return []
    hit = _CACHE.get(slug)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        data = core.load(slug)
    except (OSError, ValueError):
        return []
    m, out = data["meta"], []
    proj = {"slug": slug, "project": m.get("title", slug), "icon": m.get("icon", ""), "color": m.get("color", "")}
    for coll in ("items", "experiments", "nodes", "files", "drafts"):
        for r in data.get(coll, []):
            before = []
            for n in r.get("notes", []):
                out.append(dict(proj, id=r["id"], title=r.get("title", ""), who=n.get("who", ""), at=n.get("at", ""),
                                text=n.get("text", ""), mentions=n.get("mentions") or core.mentions(n.get("text", "")),
                                thread=set(before), owner=r.get("owner", ""), by=r.get("by", ""), kind="note",
                                ts=_ts(n.get("at", ""))))
                before.append(n.get("who", ""))
    for t in data.get("thoughts", []):
        out.append(dict(proj, id=t["id"], title="", who=t.get("who", ""), at=t.get("at", ""), text=t.get("text", ""),
                        mentions=t.get("mentions") or core.mentions(t.get("text", "")), thread=set(), owner="", by="",
                        kind="thought", ts=_ts(t.get("at", ""))))
    _CACHE[slug] = (mt, out)
    return out


def _lib_events(scope):
    """Notes on the library's papers, ideas and topics that this account can see (slug "library")."""
    import library
    try:
        mt = os.path.getmtime(library.FILE)
    except OSError:
        return []
    hit = _CACHE.get("\0lib")
    if not hit or hit[0] != mt:
        data = library.load()
        out = []
        for coll in ("papers", "ideas", "topics"):
            for r in data.get(coll, []):
                before = []
                for n in r.get("notes", []):
                    out.append({"slug": "library", "project": "Library", "icon": "📚", "color": "", "id": r["id"],
                                "title": r.get("short") or r.get("title", ""), "who": n.get("who", ""),
                                "at": n.get("at", ""), "text": n.get("text", ""),
                                "mentions": n.get("mentions") or core.mentions(n.get("text", "")),
                                "thread": set(before), "owner": "", "by": r.get("by", ""), "kind": "note",
                                "ts": _ts(n.get("at", ""))})
                    before.append(n.get("who", ""))
        hit = _CACHE["\0lib"] = (mt, out, data)
    if not scope:
        return hit[1]
    seen = scope["filter"](hit[2])
    ids = {x["id"] for k in ("papers", "ideas", "topics") for x in seen.get(k, [])}
    return [e for e in hit[1] if e["id"] in ids]


def handles(acct):
    """The names that mean this person: what their notes are signed with, and their account name."""
    import accounts
    return {accounts.signer(acct), acct["name"]}


def reason(e, mine):
    if mine & set(e["mentions"]) or EVERYONE & set(e["mentions"]):
        return "mention"
    if mine & e["thread"]:
        return "reply"
    if e["owner"] in mine or e["by"] in mine:
        return "yours"
    return "new"


COUNTS = {"all": {"mention", "reply", "yours", "new"}, "involved": {"mention", "reply", "yours"}, "mentions": {"mention"}}


def key(e):
    return f"{e['slug']}/{e['id']}/{e['at']}/{e['who']}"


# ---------- what has been read ----------

def _file(acct):
    return os.path.join(DIR, acct["name"].replace("/", "_") + ".json")


def state(acct):
    try:
        with open(_file(acct), encoding="utf-8") as fh:
            st = json.load(fh)
    except (FileNotFoundError, ValueError):
        st = {}
    if not st.get("since"):   # the first look: what is already there counts as read
        st = {"since": _now(), "read": [], "level": st.get("level", "all")}
        _save(acct, st)
    st.setdefault("read", [])
    if st.get("level") not in LEVELS:
        st["level"] = "all"
    return st


def _save(acct, st):
    os.makedirs(DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DIR, prefix=".tmp.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False)
    os.replace(tmp, _file(acct))


def _mtime(acct):
    try:
        return os.path.getmtime(_file(acct))
    except OSError:
        return 0


def token(acct, slugs):
    """Changes whenever the list or what has been read could have changed."""
    import library
    try:
        lm = os.path.getmtime(library.FILE)
    except OSError:
        lm = 0
    h = hashlib.sha1(f"{_mtime(acct)}:{lm}".encode())
    for s in sorted(slugs):
        try:
            h.update(f"{s}:{os.path.getmtime(core.path(s)):.3f};".encode())
        except OSError:
            pass
    return h.hexdigest()[:16]


def listing(acct, slugs, limit=50, scope=None):
    """{"items": newest first, "unread": n, "level", "version"} for this account. scope: its library view
    (accounts.library_view), None = the whole library."""
    st, mine = state(acct), handles(acct)
    horizon, since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).timestamp(), _ts(st["since"])
    want, read = COUNTS[st["level"]], set(st["read"])
    out = []
    for evs in [_events(s) for s in slugs] + [_lib_events(scope)]:
        for e in evs:
            if e["ts"] < horizon or e["who"] in mine:
                continue
            r = reason(e, mine)
            if r not in want:
                continue
            k = key(e)
            out.append({"key": k, "slug": e["slug"], "project": e["project"], "icon": e["icon"], "color": e["color"],
                        "id": e["id"], "title": e["title"], "who": e["who"], "at": e["at"], "kind": e["kind"],
                        "text": e["text"][:400], "reason": r, "unread": e["ts"] > since and k not in read, "ts": e["ts"]})
    out.sort(key=lambda x: x["ts"], reverse=True)
    del out[KEEP:]
    return {"items": out[:max(1, min(int(limit) if str(limit).isdigit() else 50, KEEP))], "unread": sum(1 for x in out if x["unread"]),
            "level": st["level"], "version": token(acct, slugs)}


def mark(acct, keys=None, all_=False, level=None):
    st = state(acct)
    if level is not None:
        if level not in LEVELS:
            raise ValueError(f"level must be one of {', '.join(LEVELS)}")
        st["level"] = level
    if all_:
        st["since"], st["read"] = _now(), []
    elif keys:
        st["read"] = sorted(set(st["read"]) | {str(k) for k in keys})
    since = _ts(st["since"])
    st["read"] = [k for k in st["read"] if _ts((k.split("/") + ["", "", ""])[2]) > since]
    _save(acct, st)
