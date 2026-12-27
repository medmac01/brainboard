"""Accounts: who is signed in, and what they may see.

Lives in BRAINBOARD_HOME/accounts.json (chmod 600): {"users": [{"name", "pw", "admin", "created"}]}.
Passwords are stored as PBKDF2-SHA256 hashes. Manage them on the server host with the CLI (local mode):
    python3 brainboard/cli.py account-add alice            # asks for the password
    python3 brainboard/cli.py account-add medmac --admin   # an admin shares the original workspace
    python3 brainboard/cli.py accounts | account-passwd alice | account-delete alice

Workspaces are separate. Every project, paper, idea, topic and chat has an `owner`: the workspace that made it.
Admin accounts (and the legacy BRAINBOARD_PASSWORD, any username) all share the original workspace, whose owner
key is "" (so everything made before accounts existed stays theirs). Any other account owns the workspace named
after it. A project's owner can add other accounts as `members` (editors); members also see the papers and ideas
tagged with that project.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time

import core

FILE = os.path.join(core.HOME, "accounts.json")
NAME_RE = re.compile(r"^[a-z][a-z0-9_.-]{1,31}$")
ITER = 200_000
ADMIN = {"name": "me", "admin": True}   # the legacy password, or no auth at all on localhost


def load():
    try:
        with open(FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {"users": []}


def save(data):
    os.makedirs(core.HOME, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=core.HOME, prefix=".tmp.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, FILE)


def enabled():
    return bool(load()["users"])


def _hash(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), ITER).hex()
    return f"pbkdf2_sha256${ITER}${salt}${h}"


def _check(pw, stored):
    try:
        _, it, salt, h = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it)).hex()
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(got, h)


def find(name):
    for u in load()["users"]:
        if u["name"] == name:
            return u
    return None


_OK = {}   # (name, sha256 of password, accounts.json mtime) -> account; PBKDF2 is slow and the UI polls


def _mtime():
    try:
        return os.path.getmtime(FILE)
    except OSError:
        return 0


def authenticate(name, pw, legacy=""):
    """The account for these credentials, or None. A username that is an account must use its own password;
    any other username with the legacy password signs in as the original admin."""
    name = (name or "").strip().lower()
    key = (name, hashlib.sha256((pw or "").encode()).hexdigest(), _mtime())
    if key in _OK:
        return dict(_OK[key])
    u = find(name)
    if u:
        if u.get("disabled") or not _check(pw, u["pw"]):
            return None
        if len(_OK) > 256:
            _OK.clear()
        _OK[key] = {"name": u["name"], "admin": bool(u.get("admin"))}
        return dict(_OK[key])
    if legacy and hmac.compare_digest(pw.encode(), legacy.encode()):
        return dict(ADMIN)
    return None


# ---------- browser sessions ----------
# A session is a signed cookie, "name|expiry|signature"; nothing is stored per session. The signature also covers the
# stored password (hash), so changing a password or deleting an account signs its browsers out.

SESSION_DAYS = 90
KEY_FILE = os.path.join(core.HOME, "session.key")


def _session_key():
    """The signing key, made on first use (chmod 600). Delete the file to sign every browser out."""
    try:
        with open(KEY_FILE, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        pass
    os.makedirs(core.HOME, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=core.HOME, prefix=".tmp.")   # mkstemp files are 0600
    with os.fdopen(fd, "wb") as fh:
        fh.write(secrets.token_hex(32).encode())
    try:
        os.link(tmp, KEY_FILE)   # atomic, and never replaces a key another request just made
    except FileExistsError:
        pass
    finally:
        os.unlink(tmp)
    with open(KEY_FILE, "rb") as fh:
        return fh.read()


def _sign(name, exp, secret):
    return hmac.new(_session_key(), json.dumps([name, exp, secret]).encode(), hashlib.sha256).hexdigest()


def session_new(acct, legacy=""):
    u = find(acct["name"])
    name, exp = (u["name"] if u else ""), int(time.time()) + SESSION_DAYS * 86400
    return f"{name}|{exp}|{_sign(name, exp, u['pw'] if u else legacy)}"


def session_check(token, legacy=""):
    """(account, expiry) for a valid session cookie, else (None, 0)."""
    try:
        name, exp, sig = token.split("|")
        exp = int(exp)
    except (ValueError, AttributeError):
        return None, 0
    u = find(name) if name else None
    if u and u.get("disabled"):
        return None, 0
    secret = u["pw"] if u else ("" if name else legacy)
    if not secret or exp < time.time() or not hmac.compare_digest(sig.encode(), _sign(name, exp, secret).encode()):
        return None, 0
    return ({"name": u["name"], "admin": bool(u.get("admin"))} if u else dict(ADMIN)), exp


RESERVED = ("me", "claude", "codex", "brainboard", "agent", "all", "everyone")


def add(name, pw, admin=False, display=""):
    name = (name or "").strip().lower()
    if not NAME_RE.match(name):
        raise ValueError("account names are 2-32 characters: lowercase letters, digits, . _ -, starting with a letter")
    if name in RESERVED:
        raise ValueError(f"{name!r} is reserved (it is used to sign notes)")
    if len(pw or "") < 8:
        raise ValueError("passwords need at least 8 characters")
    data = load()
    if any(u["name"] == name for u in data["users"]):
        raise ValueError(f"account {name!r} already exists")
    data["users"].append({"name": name, "pw": _hash(pw), "admin": bool(admin), "display": _display(display),
                          "disabled": False, "created": core.now()})
    save(data)
    return name


def _display(v):
    return " ".join(str(v or "").split())[:60]


def update(name, display=None, admin=None, disabled=None):
    """Change an account's display name, role or whether it may sign in. There is always one admin who can."""
    data = load()
    u = next((x for x in data["users"] if x["name"] == name), None)
    if not u:
        raise KeyError(f"no such account: {name}")
    if display is not None:
        u["display"] = _display(display)
    if admin is not None:
        u["admin"] = bool(admin)
    if disabled is not None:
        u["disabled"] = bool(disabled)
    if not any(x.get("admin") and not x.get("disabled") for x in data["users"]):
        raise ValueError("there must stay at least one admin who can sign in")
    save(data)


def set_password(name, pw):
    if len(pw or "") < 8:
        raise ValueError("passwords need at least 8 characters")
    data = load()
    for u in data["users"]:
        if u["name"] == name:
            u["pw"] = _hash(pw)
            save(data)
            return
    raise KeyError(f"no such account: {name}")


def delete(name):
    data = load()
    keep = [u for u in data["users"] if u["name"] != name]
    if len(keep) == len(data["users"]):
        raise KeyError(f"no such account: {name}")
    if keep and not any(x.get("admin") and not x.get("disabled") for x in keep):
        raise ValueError("there must stay at least one admin who can sign in")
    data["users"] = keep
    save(data)


def listing():
    return [{"name": u["name"], "admin": bool(u.get("admin")), "display": u.get("display", ""),
             "disabled": bool(u.get("disabled")), "created": u.get("created", "")} for u in load()["users"]]


def display_name(name):
    u = find(name)
    return (u or {}).get("display") or name


def forget(name, transfer=False):
    """After deleting an account: take it off every project's members, and with transfer hand what its workspace
    owned (projects, papers, ideas, topics, chats) to the original workspace. Returns how many projects moved."""
    moved = 0
    for slug in core.slugs():
        with core.locked(slug):
            try:
                data = core.load(slug)
            except (OSError, ValueError):
                continue
            m, changed = data["meta"], False
            if name in (m.get("members") or []):
                m["members"] = [x for x in m["members"] if x != name]
                changed = True
            if transfer and (m.get("owner") or "") == name:
                m["owner"], changed, moved = "", True, moved + 1
                core._log(data, "brainboard", f"moved to the admin workspace (account {name} was removed)")
            if changed:
                m["rev"] = m.get("rev", 0) + 1
                core.save(slug, data)
    if transfer:
        import library
        import chat
        with library.locked():
            lib = library.load() if os.path.exists(library.FILE) else {}
            for coll in ("papers", "ideas", "topics"):
                for r in lib.get(coll, []):
                    if r.get("owner") == name:
                        r.pop("owner")
            if lib:
                library.save(lib)
        chat.disown(name)
    return moved


# ---------- what an account may see ----------

def workspace(acct):
    """The owner key of the account's workspace: "" for admins (the original one), else the account name."""
    return "" if acct.get("admin") else acct["name"]


def signer(acct):
    """The name a person's own notes are signed with ("me" in the original workspace)."""
    return "me" if acct.get("admin") else acct["name"]


def can_see(acct, meta):
    return is_owner(acct, meta) or acct["name"] in (meta.get("members") or [])


def is_owner(acct, meta):
    return (meta.get("owner") or "") == workspace(acct)


def visible_slugs(acct):
    out = set()
    for slug in core.slugs():
        try:
            if can_see(acct, core.load(slug)["meta"]):
                out.add(slug)
        except (OSError, ValueError, KeyError):
            continue
    return out


def library_view(acct):
    """A filter for library.view(): the account's own papers/ideas/topics plus papers and ideas tagged with a project
    it can see. Tags it can't see (other workspaces' projects and topics) are stripped from the copies."""
    ws, slugs = workspace(acct), visible_slugs(acct)

    def f(data):
        topics = [t for t in data.get("topics", []) if t.get("owner", "") == ws]
        tids = {t["id"] for t in topics}
        papers = [dict(p, projects=[s for s in p.get("projects", []) if s in slugs],
                       topics=[t for t in p.get("topics", []) if t in tids])
                  for p in data["papers"] if p.get("owner", "") == ws or slugs & set(p.get("projects", []))]
        pids = {p["id"] for p in papers}
        ideas = [dict(i, projects=[s for s in i.get("projects", []) if s in slugs],
                      topics=[t for t in i.get("topics", []) if t in tids],
                      builds_on=[x for x in i.get("builds_on", []) if x in pids],
                      promoted=[x for x in i.get("promoted", []) if x.get("project") in slugs])
                 for i in data.get("ideas", []) if i.get("owner", "") == ws or slugs & set(i.get("projects", []))]
        ids = pids | tids | {i["id"] for i in ideas}
        activity = [a for a in data.get("activity", []) if a.get("item") in ids]
        return dict(data, papers=papers, ideas=ideas, topics=topics, activity=activity)
    return {"filter": f, "owner": ws, "slugs": slugs}
