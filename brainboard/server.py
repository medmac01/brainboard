#!/usr/bin/env python3
"""brainboard web server (stdlib only).

    python3 brainboard/server.py                      # http://127.0.0.1:8765, no password
    BRAINBOARD_PASSWORD=… python3 brainboard/server.py --host 0.0.0.0 --port 2001

Environment
  BRAINBOARD_HOME      data directory (default ./data); one file per project in projects/<slug>.json
  BRAINBOARD_DATA      legacy single-board file; its directory becomes the home and the board is
                       migrated into the first project
  BRAINBOARD_PASSWORD  requires signing in (any username): the original, admin workspace. Browsers get a login page
                       and a session cookie; the CLI and scripts send HTTP Basic auth.
                       Accounts (accounts.py; `cli.py account-add NAME` on this host) sign in with their own
                       username and password and each get a separate workspace. One of the two is required off localhost.
  BRAINBOARD_TLS_PORT  also serve HTTPS on this port (browsers only allow the microphone on HTTPS or
                       localhost); needs BRAINBOARD_TLS_CERT and BRAINBOARD_TLS_KEY (PEM files)
  BRAINBOARD_ASR_URL   speech-to-text endpoint for voice input, OpenAI transcription API shape, e.g.
                       http://127.0.0.1:8010/v1/audio/transcriptions (asr/server.py, Qwen3-ASR) or
                       https://api.openai.com/v1/audio/transcriptions. Unset = voice input off.
  BRAINBOARD_ASR_KEY   bearer token for the ASR endpoint (optional)
  BRAINBOARD_ASR_MODEL model name sent to the endpoint (default Qwen/Qwen3-ASR-1.7B)
  BRAINBOARD_ASR_LANGUAGE  force a language, e.g. English (default: auto-detect)

API
  POST /api/login                    {"name","password"} → session cookie; POST /api/logout clears it
  GET  /api/projects                 project summaries + index version
  POST /api/projects                 {"op":"create","fields":{…}} | {"op":"delete","slug":…}
  GET  /api/version                  index version (changes when any project changes)
  GET  /api/p/<slug>/state|version   one project
  POST /api/p/<slug>/op              one operation (see core.apply_op; F ids: update, note, delete;
                                     map nodes: {"op":"add","coll":"nodes","fields":{title,kind,parent…}}, M ids)
  POST /api/p/<slug>/upload          raw file body (X-Filename header; ?title=&description=&tags=&related=) → a project file
  POST /api/p/<slug>/link            {"url", "fields"} a web resource; its page or PDF is fetched and its text kept
  POST /api/p/<slug>/doc             {"title", "text", "fields"} a new Markdown doc, or {"id": "F03", "text"} to replace one
  POST /api/p/<slug>/refetch         {"id": "F03"} fetch a link again
  GET  /api/p/<slug>/files/<F id>    the file (?download=1 as an attachment) · …/<F id>/text?pages=2-4&lines=1-80
  POST /api/p/<slug>/draft           a paper draft's snapshot, as drafts.pack makes it (?id=D01 for the next version of one;
                                     ?title=&venue=&status=&deadline=&path=… for a new one)
  GET  /api/p/<slug>/drafts/<D id>   what's in a version: files, outline, to-dos, warnings (?v=3; default the last)
       …/pdf · …/source?path=sections/04.tex&lines=1-80 · …/text?pages=2-4 (the PDF's) · …/diff?a=2&b=3
  GET  /api/p/<slug>/search?q=…&k=10&only=files,items[&format=md]   everything in the project ranked for a question
  GET  /api/p/<slug>/context?level=brief|normal|full   the whole project as Markdown, for an agent
  GET  /api/library                  the paper library (papers, ideas, activity) + version
  GET  /api/library/version
  POST /api/library/op               one operation (see library.apply_op)
  POST /api/library/upload           raw PDF body (X-Filename header; ?id=P03 attaches to that paper)
  POST /api/library/import           {"ref": "arxiv:2401.12345" | DOI | arXiv/DOI link}
  POST /api/library/bib              {"bib": "@article{…}"} adds entries not already there
  POST /api/library/refresh          {"id": "P03"} looks metadata up again, fills what's missing
  GET  /api/library/pdf/<id>         the PDF
  GET  /api/library/text/<id>?pages=3-5   extracted text with page markers
  GET  /api/library/grep?q=…&project=…&topic=C03&limit=…
  GET  /api/library/context/<C id>?brief=1   a topic's context pack (Markdown) for deep dives
  GET  /api/library/find?q=…&topic=C03&project=…&k=8[&format=md&full=1]   papers relevant to a question
  GET  /api/chats · GET /api/chats/K01 · POST /api/chats {scope:{topic|paper}, title}   library chat (BRAINBOARD_LLM_URL)
  POST /api/chats/K01/send {text, model}   → text/event-stream of the agent's steps and answer
  POST /api/chats/K01 {op: "update", fields} | {op: "delete"}
  GET  /api/library/bib?ids=P01,P02  (or ?project=slug, or nothing for all) → BibTeX
  GET  /api/config                   {"voice": bool, "asr_model": …, "user", "signer", "admin", "accounts": [names], "people": […]}
  GET  /api/accounts                 every account (name, display, admin, disabled, created; admins also see projects owned)
  POST /api/accounts                 admins: {"op":"create","name","password","admin","display"} | {"op":"update","name",
                                     "fields":{display,admin,disabled}} | {"op":"password","name","password"} |
                                     {"op":"delete","name","transfer":bool}
  POST /api/me                       {"op":"password","current","password"} | {"op":"profile","display"}
  GET  /api/search?q=…&kinds=note,paper&project=slug|library&limit=30&offset=0   everything ranked (search.py):
                                     items, notes, files and documents page by page, drafts, papers with full text,
                                     ideas, topics, chats; only what the account can see · GET /api/search/stats
  GET  /api/notifications?v=…&limit=50   new notes, replies and @mentions for the signed-in person ({"same":true} if v matches)
  POST /api/notifications            {"op":"read","keys":[…]} | {"op":"read_all"} | {"op":"level","level":"all|involved|mentions"}
Every route only sees the signed-in account's workspace: its projects (plus those it is a member of), and its
papers, ideas, topics and chats (plus papers and ideas tagged with a project it can see).
  GET  /api/recap?day=2027-01-31     the day's facts, its written recap if any, and whether one is being written (recap.py)
  POST /api/recap                    {"op":"write","day"} starts writing it in the background (poll the GET) |
                                     {"op":"plan","day","index"} makes a suggested next step a to-do for the next day
  POST /api/transcribe               raw audio body (Content-Type: audio/…) → {"text": …}
"""
import argparse
import base64
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import drafts  # noqa: E402
import files  # noqa: E402
import library  # noqa: E402
import chat  # noqa: E402
import accounts  # noqa: E402
import notify  # noqa: E402
import recap  # noqa: E402
import search  # noqa: E402

INDEX = os.path.join(core.HERE, "index.html")
LOGIN = os.path.join(core.HERE, "login.html")
STATIC = os.path.join(core.HERE, "static")
# what "Add to Home Screen" fetches. Served without a login (browsers may request these without credentials), so
# it is a fixed list, not a directory: nothing here may ever be private
PUBLIC = {"/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/apple-touch-icon.png": ("icon-180.png", "image/png"),
          "/apple-touch-icon-precomposed.png": ("icon-180.png", "image/png"),
          "/static/icon-192.png": ("icon-192.png", "image/png"),
          "/static/icon-512.png": ("icon-512.png", "image/png"),
          # the version is in the name, so browsers may keep these for good
          "/static/bricolage-5.3.2-latin.woff2": ("bricolage-5.3.2-latin.woff2", "font/woff2"),
          "/static/bricolage-5.3.2-latin-ext.woff2": ("bricolage-5.3.2-latin-ext.woff2", "font/woff2")}
PASSWORD = os.environ.get("BRAINBOARD_PASSWORD", "")
MAX_BODY = 1 << 20
MAX_AUDIO = 25 << 20
ASR_URL = os.environ.get("BRAINBOARD_ASR_URL", "")
ASR_KEY = os.environ.get("BRAINBOARD_ASR_KEY", "")
ASR_MODEL = os.environ.get("BRAINBOARD_ASR_MODEL", "Qwen/Qwen3-ASR-1.7B")
ASR_LANGUAGE = os.environ.get("BRAINBOARD_ASR_LANGUAGE", "")
AUDIO_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3",
             "audio/wav": "wav", "audio/x-wav": "wav", "audio/aac": "aac", "audio/flac": "flac"}
LIB_FILE_RE = re.compile(r"^/api/library/(pdf|text)/([PI]\d{2,5})$")
CHAT_RE = re.compile(r"^/api/chats/(K\d{2,5})(/send)?$")
LIB_CTX_RE = re.compile(r"^/api/library/context/(C\d{2,5})$")
ANY_PROJECT_RE = re.compile(r"^/api/p/([^/]+)/")
PROJECT_RE = re.compile(r"^/api/p/([a-z0-9][a-z0-9-]{0,47})/(state|version|op)$")
PFILES_RE = re.compile(r"^/api/p/([a-z0-9][a-z0-9-]{0,47})/(upload|link|doc|refetch|search|context)$")
PFILE_RE = re.compile(r"^/api/p/([a-z0-9][a-z0-9-]{0,47})/files/(F\d{2,5})(/text)?$")
DRAFT_RE = re.compile(r"^/api/p/([a-z0-9][a-z0-9-]{0,47})/(?:draft|drafts/(D\d{2,5})(?:/(pdf|source|text|diff))?)$")
# served inline; anything else (HTML, SVG, scripts, Office files…) downloads, so an uploaded page can't run here
# SVG can hold scripts: shown as an image, but opened by itself it is sandboxed and can load nothing
SVG_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"
INLINE = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "text/plain", "text/markdown", "text/csv"}


def transcribe(audio, ctype):
    """Forward audio to the configured OpenAI-compatible transcription endpoint; returns the text."""
    base = ctype.split(";")[0].strip().lower()
    ext = AUDIO_EXT.get(base, "webm")
    fields = {"model": ASR_MODEL, "response_format": "json"}
    if ASR_LANGUAGE:
        fields["language"] = ASR_LANGUAGE
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="voice.{ext}"\r\n'
                 f'Content-Type: {base or "application/octet-stream"}\r\n\r\n'.encode() + audio + b"\r\n")
    body = b"".join(parts) + f"--{b}--\r\n".encode()
    req = urllib.request.Request(ASR_URL, data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    if ASR_KEY:
        req.add_header("Authorization", "Bearer " + ASR_KEY)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r).get("text", "").strip()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"speech service said {e.code}: {e.read().decode(errors='replace')[:200]}")
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"speech service unreachable: {getattr(e, 'reason', e)}")


class Handler(BaseHTTPRequestHandler):
    server_version = "brainboard"

    def _send(self, code, body, ctype="application/json", extra=(), cache="no-store"):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/json")) else ""))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in extra:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authed(self):
        """Sign the request in (self.acct), and check the project in the path is one the account can see."""
        self.acct, self.session = None, 0
        if not PASSWORD and not accounts.enabled():
            self.acct = dict(accounts.ADMIN)   # localhost, no auth configured: the original workspace
        else:
            self.acct, self.session = accounts.session_check(self._cookie(), PASSWORD)
            if self.acct and self.command == "POST" and not self._same_origin():
                self._send(403, {"error": "cross-site request refused"})
                return False
            h = self.headers.get("Authorization", "")
            # opening a page takes a session: a browser that still remembers the old password prompt sees the login page
            if not self.acct and h.startswith("Basic ") and not self._wants_page():
                try:
                    name, _, pw = base64.b64decode(h[6:]).decode().partition(":")
                except (ValueError, UnicodeDecodeError):
                    name, pw = "", ""
                self.acct = accounts.authenticate(name, pw, PASSWORD)
        if not self.acct:
            if self._wants_page():
                self._login_page()
            else:   # no WWW-Authenticate: it would bring back the browser's own password prompt
                self._send(401, {"error": "auth required"})
            return False
        m = ANY_PROJECT_RE.match(self.path)
        if m and not self._sees(m.group(1)):
            self._send(404, {"error": f"no such project: {m.group(1)}"})
            return False
        return True

    def _wants_page(self):
        return self.command == "GET" and "text/html" in self.headers.get("Accept", "")

    def _https(self):
        return isinstance(self.connection, ssl.SSLSocket) or self.headers.get("X-Forwarded-Proto", "") == "https"

    def _cookie_name(self):
        # cookies are shared by every port of a host: keep the HTTP and HTTPS ports (and other boards) apart
        return ("__Host-" if self._https() else "") + f"bb_session_{self.server.server_address[1]}"

    def _cookie(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", "")).get(self._cookie_name())
        except CookieError:
            return ""
        return c.value if c else ""

    def _set_cookie(self, value, days):
        return ("Set-Cookie", f"{self._cookie_name()}={value}; Path=/; Max-Age={days * 86400}; HttpOnly; SameSite=Lax"
                + ("; Secure" if self._https() else ""))

    def _same_origin(self):
        """Cookies travel by themselves, so a signed-in browser's POST must come from this site's own pages."""
        site = self.headers.get("Sec-Fetch-Site")
        if site:
            return site in ("same-origin", "none")
        origin = self.headers.get("Origin")
        return not origin or urllib.parse.urlsplit(origin).netloc == self.headers.get("Host", "")

    def _login_page(self):
        with open(LOGIN, encoding="utf-8") as fh:
            page = fh.read()
        if accounts.enabled():   # otherwise there is only the shared password, and no username to ask for
            page = page.replace('<html lang="en">', '<html lang="en" data-accounts>', 1)
        self._send(200, page.encode(), "text/html")

    def _login(self):
        if not self._same_origin():
            return self._send(403, {"error": "cross-site request refused"})
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 4096:
                raise ValueError
            body = json.loads(self.rfile.read(n))
            name, pw = str(body.get("name") or ""), str(body.get("password") or "")
        except (ValueError, AttributeError):
            return self._send(400, {"error": "Enter your password."})
        acct = accounts.authenticate(name, pw, PASSWORD)
        if not acct:
            return self._send(401, {"error": "Wrong username or password." if accounts.enabled() else "Wrong password."})
        self._send(200, {"user": acct["name"]},
                   extra=[self._set_cookie(accounts.session_new(acct, PASSWORD), accounts.SESSION_DAYS)])

    def _sees(self, slug):
        if not accounts.enabled():   # no accounts (any more): one workspace, everything in it
            return True
        try:
            return accounts.can_see(self.acct, core.load(slug)["meta"])
        except (OSError, ValueError, KeyError):
            return False

    def _projects(self):
        on = accounts.enabled()
        return [p for p in core.list_projects() if not on or accounts.can_see(self.acct, p)]

    def _who(self, who):
        """Who an edit is signed by. A person's own edits ("me" from the browser) carry their account name."""
        who = str(who or "me")[:32]
        return accounts.signer(self.acct) if who == "me" else who

    def _scope(self):
        """Library visibility for this request (None = everything: no accounts configured)."""
        return accounts.library_view(self.acct) if accounts.enabled() else None

    def _lib(self, st):
        sp = self._scope()
        return sp["filter"](st) if sp else st

    def _state(self, data):
        data["stats"] = core.stats(data)
        data["version"] = core.version(data["meta"]["slug"])
        return data

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        if n > MAX_BODY:
            raise OverflowError
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in PUBLIC:
            name, ctype = PUBLIC[path]
            with open(os.path.join(STATIC, name), "rb") as fh:
                return self._send(200, fh.read(), ctype,
                                  cache="public, max-age=31536000, immutable" if ctype == "font/woff2" else "no-store")
        if not self._authed():
            return
        if path.startswith(("/api/library", "/api/chats")):
            with library.scoped(self._scope()):
                return self._get(path)
        return self._get(path)

    def _get(self, path):
        if path in ("/", "/index.html"):
            extra = []
            if self.session and self.session - time.time() < (accounts.SESSION_DAYS - 1) * 86400:   # in use: extend it
                extra = [self._set_cookie(accounts.session_new(self.acct, PASSWORD), accounts.SESSION_DAYS)]
            with open(INDEX, "rb") as fh:
                return self._send(200, fh.read(), "text/html", extra)
        if path == "/api/projects":
            return self._send(200, {"projects": self._projects(), "version": core.index_version()})
        if path == "/api/version":
            return self._send(200, {"version": core.index_version()})
        if path == "/api/config":
            return self._send(200, {"voice": bool(ASR_URL), "asr_model": ASR_MODEL if ASR_URL else "", "chat": chat.enabled(),
                                    "https_port": int(os.environ.get("BRAINBOARD_TLS_PORT", 0) or 0),
                                    "user": self.acct["name"], "signer": accounts.signer(self.acct),
                                    "admin": bool(self.acct.get("admin")), "session": bool(self.session),
                                    "accounts": [u["name"] for u in accounts.listing()],
                                    "display": accounts.display_name(self.acct["name"]),
                                    "people": [{k: u[k] for k in ("name", "display", "admin", "disabled")}
                                               for u in accounts.listing()]})
        if path == "/api/accounts":
            rows = accounts.listing()
            if self.acct.get("admin"):
                owned = {}
                for p in core.list_projects():
                    owned[p["owner"]] = owned.get(p["owner"], 0) + 1
                for u in rows:
                    u["projects"] = owned.get("" if u["admin"] else u["name"], 0)
            else:
                rows = [{k: u[k] for k in ("name", "display", "admin")} for u in rows if not u["disabled"]]
            return self._send(200, {"accounts": rows, "me": self.acct["name"], "admin": bool(self.acct.get("admin")),
                                    "auth": bool(PASSWORD or accounts.enabled())})
        if path == "/api/search":
            return self._search()
        if path == "/api/search/stats":
            return self._send(200, search.stats())
        if path == "/api/notifications":
            q = self._query()
            slugs = sorted(accounts.visible_slugs(self.acct) if accounts.enabled() else core.slugs())
            if q.get("v") and q["v"] == notify.token(self.acct, slugs):
                return self._send(200, {"same": True})
            return self._send(200, notify.listing(self.acct, slugs, q.get("limit", 50), self._scope()))
        if path == "/api/recap":
            try:
                return self._send(200, self._recap_view(self._query().get("day", "")))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if path.startswith("/api/library"):
            return self._library_get(path)
        if PFILE_RE.match(path) or PFILES_RE.match(path):
            return self._files_get(path)
        if DRAFT_RE.match(path):
            return self._drafts_get(path)
        if path == "/api/chats":
            if not chat.enabled():
                return self._send(200, {"enabled": False, "chats": [], "models": []})
            return self._send(200, {"enabled": True, "chats": chat.list_chats(), "models": chat.models(),
                                    "default": chat.default_model()})
        m = CHAT_RE.match(path)
        if m and not m.group(2):
            try:
                return self._send(200, chat.load(m.group(1)))
            except KeyError as e:
                return self._send(404, {"error": str(e).strip("'\"")})
        m = PROJECT_RE.match(path)
        if m and m.group(2) != "op":
            slug = m.group(1)
            if not core.exists(slug):
                return self._send(404, {"error": f"no such project: {slug}"})
            if m.group(2) == "version":
                return self._send(200, {"version": core.version(slug)})
            return self._send(200, self._state(core.load(slug)))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/api/login":
            return self._login()
        if not self._authed():
            return
        if path == "/api/logout":
            return self._send(200, {"ok": True}, extra=[self._set_cookie("", 0)])
        if path.startswith(("/api/library/", "/api/chats")):
            with library.scoped(self._scope()):
                return self._post(path)
        return self._post(path)

    def _post(self, path):
        if path == "/api/transcribe":
            return self._transcribe()
        if path in ("/api/accounts", "/api/me", "/api/notifications", "/api/recap"):
            try:
                return (self._recap_post if path == "/api/recap" else self._people_post)(self._body())
            except PermissionError as e:
                return self._send(403, {"error": str(e)})
            except OverflowError:
                return self._send(413, {"error": "body too large"})
            except KeyError as e:
                return self._send(404, {"error": str(e).strip("'\"")})
            except (ValueError, TypeError, AttributeError) as e:
                return self._send(400, {"error": str(e)})
        if path.startswith("/api/library/"):
            return self._library_post(path)
        if path == "/api/chats" or CHAT_RE.match(path):
            return self._chat_post(path)
        if PFILES_RE.match(path):
            return self._files_post(path)
        if DRAFT_RE.match(path) and path.endswith("/draft"):
            return self._draft_post(path)
        m = PROJECT_RE.match(path)
        if path != "/api/projects" and not (m and m.group(2) == "op"):
            return self._send(404, {"error": "not found"})
        try:
            body = self._body()
            who = self._who(body.get("who"))
            if m:
                if body.get("op") == "meta":
                    self._check_members(m.group(1), body.get("fields") or {})
                return self._send(200, self._state(core.apply_op(m.group(1), body, who=who)))
            if body.get("op") == "create":
                fields = body.get("fields") or {}
                self._check_members(None, fields)
                slug = core.create_project(fields, who=who, owner=accounts.workspace(self.acct))
                return self._send(200, {"slug": slug, "projects": self._projects(), "version": core.index_version()})
            if body.get("op") == "delete":
                slug = str(body.get("slug", ""))
                if not self._sees(slug):
                    raise KeyError(f"no such project: {slug}")
                if accounts.enabled() and not accounts.is_owner(self.acct, core.load(slug)["meta"]):
                    raise PermissionError("only the project's owner can delete it")
                core.delete_project(slug)
                return self._send(200, {"projects": self._projects(), "version": core.index_version()})
            return self._send(400, {"error": "op must be create or delete"})
        except PermissionError as e:
            return self._send(403, {"error": str(e)})
        except OverflowError:
            return self._send(413, {"error": "body too large"})
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})

    def _search(self):
        q = self._query()
        on = accounts.enabled()
        slugs, lib_ids, chat_scope = None, None, None
        if on:
            slugs = accounts.visible_slugs(self.acct)
            seen = self._scope()["filter"](library.load())
            lib_ids = {x["id"] for k in ("papers", "ideas", "topics") for x in seen.get(k, [])}
            chat_scope = search.CHAT_PREFIX + accounts.workspace(self.acct)
        kinds = [k for k in q.get("kinds", "").split(",") if k in search.KINDS] or None
        num = lambda k, d, hi: max(0, min(hi, int(q[k]))) if str(q.get(k, "")).isdigit() else d
        project = q.get("project") or None
        if project and project != "library" and slugs is not None and project not in slugs:
            return self._send(404, {"error": f"no such project: {project}"})
        r = search.query(q.get("q", ""), slugs, lib_ids, chat_scope, kinds, project, num("limit", 30, 200), num("offset", 0, 5000))
        heads = core.db.project_heads()
        for h in r["hits"]:
            s = h["scope"]
            p = {"title": "Library", "icon": "📚"} if s == search.LIB else {"title": "Library chat", "icon": "💬"} \
                if s.startswith(search.CHAT_PREFIX) else heads.get(s, {"title": s, "icon": ""})
            h["project"], h["icon"] = p["title"], p.get("icon", "")
            h["slug"] = "library" if s == search.LIB or s.startswith(search.CHAT_PREFIX) else s
            h["snippet_html"], h["title_html"] = search.to_html(h.pop("snippet")), search.to_html(h.pop("title_hl"))
        return self._send(200, r)

    def _slugs(self):
        return accounts.visible_slugs(self.acct) if accounts.enabled() else set(core.slugs())

    def _recap_view(self, day):
        with library.scoped(self._scope()):
            return recap.view(self.acct["name"], day, self._slugs())

    def _recap_post(self, body):
        if not self._same_origin():
            raise PermissionError("cross-site request refused")
        op, day, out = body.get("op"), body.get("day", ""), {}
        if op == "write":
            with library.scoped(self._scope()):
                recap.write(self.acct["name"], day, self._slugs(), accounts.signer(self.acct))
        elif op == "plan":
            out["id"] = recap.plan(self.acct["name"], day, body.get("index"), self._slugs(), self._who(body.get("who")))
        else:
            raise ValueError("op must be write or plan")
        return self._send(200, dict(self._recap_view(day), **out))

    def _people_post(self, body):
        path = self.path.split("?")[0]
        if not self._same_origin():   # also without sign-in: another site must not make the first admin
            raise PermissionError("cross-site request refused")
        op = body.get("op")
        if path == "/api/notifications":
            if op == "read":
                notify.mark(self.acct, keys=[str(k) for k in body.get("keys") or []][:500])
            elif op == "read_all":
                notify.mark(self.acct, all_=True)
            elif op == "level":
                notify.mark(self.acct, level=str(body.get("level", "")))
            else:
                raise ValueError("op must be read, read_all or level")
            return self._send(200, {"ok": True})
        if path == "/api/me":
            u = accounts.find(self.acct["name"])
            if not u:
                raise ValueError("you are signed in with the server's shared password, which has no account to change;"
                                 " an admin can make you one under Accounts")
            if op == "profile":
                accounts.update(u["name"], display=body.get("display", ""))
                return self._send(200, {"ok": True})
            if op == "password":
                if not accounts.authenticate(u["name"], str(body.get("current") or "")):
                    raise PermissionError("your current password is wrong")
                accounts.set_password(u["name"], str(body.get("password") or ""))
                acct = accounts.find(u["name"])   # the old cookie no longer verifies: give this browser a new one
                return self._send(200, {"ok": True}, extra=[self._set_cookie(
                    accounts.session_new({"name": acct["name"]}, PASSWORD), accounts.SESSION_DAYS)])
            raise ValueError("op must be profile or password")
        # /api/accounts: admins only
        if not self.acct.get("admin"):
            raise PermissionError("only an admin manages accounts")
        name = str(body.get("name") or "").strip().lower()
        first = not accounts.enabled()
        if op == "create":
            if first and not PASSWORD and not body.get("admin"):
                raise ValueError("the first account must be an admin: once it exists, everyone signs in")
            name = accounts.add(name, str(body.get("password") or ""), bool(body.get("admin")), body.get("display", ""))
            extra = []
            if first and not PASSWORD:   # sign-in just turned on: keep this browser signed in, as the new admin
                extra = [self._set_cookie(accounts.session_new({"name": name}), accounts.SESSION_DAYS)]
            return self._send(200, {"ok": True, "name": name, "signed_in": bool(extra)}, extra=extra)
        if not accounts.find(name):
            raise KeyError(f"no such account: {name}")
        if op == "update":
            f = body.get("fields") or {}
            if name == self.acct["name"] and (f.get("disabled") or f.get("admin") is False):
                raise ValueError("you can't lock yourself out: ask another admin")
            accounts.update(name, display=f.get("display"), admin=f.get("admin"), disabled=f.get("disabled"))
        elif op == "password":
            accounts.set_password(name, str(body.get("password") or ""))
        elif op == "delete":
            if name == self.acct["name"]:
                raise ValueError("you can't delete your own account: ask another admin")
            accounts.delete(name)
            moved = accounts.forget(name, transfer=bool(body.get("transfer")))
            return self._send(200, {"ok": True, "moved": moved})
        else:
            raise ValueError("op must be create, update, password or delete")
        return self._send(200, {"ok": True})

    def _check_members(self, slug, fields):
        """Only a project's owner changes who else can open it, and only to existing accounts."""
        if "members" not in fields:
            return
        if slug and not accounts.is_owner(self.acct, core.load(slug)["meta"]):
            raise PermissionError("only the project's owner can change its members")
        names = {u["name"] for u in accounts.listing()}
        bad = [x for x in core._as_list(fields["members"]) if x.lower() not in names]
        if bad:
            raise ValueError(f"no such account: {bad[0]}")

    def _query(self):
        return {k: v[-1] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}

    def _files_get(self, path):
        q = self._query()
        try:
            m = PFILE_RE.match(path)
            if m and m.group(3):
                return self._send(200, files.text(m.group(1), m.group(2), q.get("pages", ""), q.get("lines", "")))
            if m:
                f, raw = files.read(m.group(1), m.group(2))
                mime = f.get("mime") or "application/octet-stream"
                svg = mime == "image/svg+xml"
                inline = (mime in INLINE or svg) and not q.get("download")
                # ?v=<hash> names these exact bytes (the images in texts), so the browser can keep them
                keep = inline and mime.startswith("image/") and bool(q.get("v")) and f.get("sha256", "").startswith(q["v"])
                name = re.sub(r"[^\w\-. ]+", "", (f.get("name") or f["title"]).encode("ascii", "ignore").decode()).strip() or f["id"]
                return self._send(200, raw, mime if inline else "application/octet-stream",
                                  [("Content-Disposition", f'{"inline" if inline else "attachment"}; filename="{name}"; '
                                    f"filename*=UTF-8''{urllib.parse.quote(f.get('name') or name)}")]
                                  + ([("Content-Security-Policy", SVG_CSP)] if svg else [] if inline else [("Content-Security-Policy", "sandbox")]),
                                  cache="private, max-age=2592000, immutable" if keep else "no-store")
            slug, what = PFILES_RE.match(path).groups()
            if what == "search":
                args = (slug, q.get("q", ""), int(q.get("k", 10)), q.get("only", ""))
                if q.get("format") == "md":
                    return self._send(200, files.search_md(*args).encode(), "text/plain")
                return self._send(200, files.search(*args))
            if what == "context":
                return self._send(200, files.context(slug, q.get("level", "normal")).encode(), "text/plain")
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        self._send(404, {"error": "not found"})

    def _files_post(self, path):
        slug, what = PFILES_RE.match(path).groups()
        try:
            if what == "upload":
                n = int(self.headers.get("Content-Length", 0))
                if n > files.MAX_FILE:
                    return self._send(413, {"error": "file too large (50 MB max)"})
                raw = self.rfile.read(n)
                q = self._query()
                fields = {k: q[k] for k in ("title", "description", "tags", "related") if q.get(k)}
                name = urllib.parse.unquote(self.headers.get("X-Filename", "")) or "upload"
                st, fid, existed = files.add_file(slug, raw, name, self._who(q.get("who")), fields)
                return self._send(200, dict(self._state(st), id=fid, existed=existed))
            body = self._body()
            who = self._who(body.get("who"))
            fields = body.get("fields") or {}
            if what == "link":
                st, fid, warn, existed = files.add_link(slug, str(body.get("url", "")), who, fields)
                return self._send(200, dict(self._state(st), id=fid, warning=warn, existed=existed))
            if what == "doc" and body.get("id"):
                st = files.write_doc(slug, str(body["id"]).upper(), str(body.get("text", "")), who)
                return self._send(200, dict(self._state(st), id=str(body["id"]).upper()))
            if what == "doc":
                st, fid = files.add_doc(slug, str(body.get("title", "")), str(body.get("text", "")), who, fields)
                return self._send(200, dict(self._state(st), id=fid))
            if what == "refetch":
                st, changed = files.refetch(slug, str(body.get("id", "")).upper(), who)
                return self._send(200, dict(self._state(st), changed=changed))
            return self._send(404, {"error": "not found"})
        except OverflowError:
            return self._send(413, {"error": "body too large"})
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})
        except RuntimeError as e:
            return self._send(502, {"error": str(e)})

    def _drafts_get(self, path):
        (slug, did, what), q = DRAFT_RE.match(path).groups(), self._query()
        try:
            if not did:
                return self._send(404, {"error": "not found"})
            if what == "pdf":
                d, v, raw = drafts.pdf(slug, did, q.get("v"))
                name = re.sub(r"[^\w\- ]+", "", d["title"].encode("ascii", "ignore").decode())[:60].strip() or "draft"
                return self._send(200, raw, "application/pdf", [("Content-Disposition",
                                  f'{"attachment" if q.get("download") else "inline"}; filename="{did} v{v["n"]} {name}.pdf"')])
            if what == "source":
                return self._send(200, drafts.source(slug, did, q.get("path", ""), q.get("lines", ""), q.get("v")))
            if what == "text":
                return self._send(200, drafts.pages(slug, did, q.get("pages", ""), q.get("v")))
            if what == "diff":
                return self._send(200, drafts.diff(slug, did, q.get("a"), q.get("b")))
            return self._send(200, drafts.manifest(slug, did, q.get("v")))
        except (KeyError, FileNotFoundError) as e:
            return self._send(404, {"error": str(e).strip("'\"") if isinstance(e, KeyError) else "that version's files are gone"})
        except ValueError as e:
            return self._send(400, {"error": str(e)})

    def _draft_post(self, path):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > drafts.MAX_UPLOAD:
                return self._send(413, {"error": "draft too large (50 MB max)"})
            raw, q = self.rfile.read(n), self._query()
            st, did, outcome = drafts.receive(DRAFT_RE.match(path).group(1), raw, self._who(q.get("who")), q.get("id", ""),
                                              {k: q[k] for k in core.DRAFT_FIELDS if q.get(k)})
            return self._send(200, dict(self._state(st), id=did, outcome=outcome))
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})

    def _library_get(self, path):
        q = self._query()
        try:
            if path == "/api/library":
                data = library.view()
                data["version"] = library.version()
                return self._send(200, data)
            if path == "/api/library/version":
                return self._send(200, {"version": library.version()})
            if path == "/api/library/grep":
                hits = library.grep(q.get("q", ""), project=q.get("project", ""), limit=int(q.get("limit", 40)),
                                    topic=q.get("topic", ""))
                return self._send(200, {"hits": hits})
            if path == "/api/library/find":
                args = (q.get("q", ""), q.get("topic", ""), q.get("project", ""), int(q.get("k", 8)))
                if q.get("format") == "md":
                    return self._send(200, library.find_md(*args, full=bool(q.get("full"))).encode(), "text/plain")
                return self._send(200, library.find(*args))
            if path == "/api/library/bib":
                ps = library.view()["papers"]
                ids = [x for x in q.get("ids", "").split(",") if x]
                ps = [p for p in ps if (not ids or p["id"] in ids)
                      and (not q.get("project") or q["project"] in p.get("projects", []))]
                return self._send(200, library.bibtex(ps).encode(), "text/plain")
            m = LIB_CTX_RE.match(path)
            if m:
                return self._send(200, library.topic_context(m.group(1), bool(q.get("brief"))).encode(), "text/plain")
            m = LIB_FILE_RE.match(path)
            if m and m.group(1) == "text":
                return self._send(200, library.text(m.group(2), q.get("pages", "")))
            if m:
                p = library.get(m.group(2))
                fn = library.pdf_path(m.group(2))
                if not os.path.exists(fn):
                    return self._send(404, {"error": f"{m.group(2)} has no PDF"})
                name = re.sub(r"[^\w\- ]+", "", f"{p.get('short') or p['title'][:60]}").strip() or p["id"]
                with open(fn, "rb") as fh:
                    return self._send(200, fh.read(), "application/pdf",
                                      [("Content-Disposition", f'inline; filename="{p["id"]} {name}.pdf"')])
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        self._send(404, {"error": "not found"})

    def _library_post(self, path):
        try:
            if path == "/api/library/upload":
                n = int(self.headers.get("Content-Length", 0))
                if n > library.MAX_PDF:
                    return self._send(413, {"error": "PDF too large (50 MB max)"})
                raw = self.rfile.read(n)
                q = self._query()
                who = self._who(q.get("who"))
                fields = {k: q[k] for k in ("tags", "projects", "reading") if q.get(k)}
                self._check_lib_projects(fields)
                if q.get("id"):
                    st, pid, existed = library.attach_pdf(q["id"], raw, who), q["id"], True
                else:
                    name = urllib.parse.unquote(self.headers.get("X-Filename", ""))
                    st, pid, existed = library.add_pdf(raw, name, who, library._clean_paper(fields))
                return self._send(200, dict(self._lib(st), id=pid, existed=existed, version=library.version()))
            body = self._body()
            who = self._who(body.get("who"))
            self._check_lib_projects(body)
            if path == "/api/library/op":
                st = library.apply_op(body, who)
            elif path == "/api/library/import":
                fields = library._clean_paper({k: body[k] for k in ("tags", "projects", "reading") if body.get(k)})
                st, pid, existed = library.import_ref(str(body.get("ref", "")), who, fields)
                st = dict(st, id=pid, existed=existed)
            elif path == "/api/library/refresh":
                st, changed = library.refresh(str(body.get("id", "")), who)
                st = dict(st, changed=changed)
            elif path == "/api/library/bib":
                st, added, skipped = library.import_bib(str(body.get("bib", "")), who,
                                                        body.get("tags"), body.get("projects"))
                st = dict(st, added=added, skipped=skipped)
            else:
                return self._send(404, {"error": "not found"})
            return self._send(200, dict(self._lib(st), version=library.version()))
        except OverflowError:
            return self._send(413, {"error": "body too large"})
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})
        except RuntimeError as e:
            return self._send(502, {"error": str(e)})

    def _check_lib_projects(self, fields):
        """Papers added by upload/import/BibTeX can only be tagged with projects the account can see.
        (Library ops check this themselves, in library._guard.)"""
        sp = self._scope()
        bad = [s for s in core._as_list(fields.get("projects") or []) if sp and s not in sp["slugs"]]
        if bad:
            raise KeyError(f"no such project: {bad[0]}")

    def _chat_post(self, path):
        try:
            body = self._body()
            who = self._who(body.get("who"))
            if path == "/api/chats":
                return self._send(200, chat.create(body.get("scope"), body.get("title", ""), who))
            m = CHAT_RE.match(path)
            if not m.group(2):
                if body.get("op") == "delete":
                    chat.delete(m.group(1))
                    return self._send(200, {"deleted": m.group(1)})
                return self._send(200, chat.update(m.group(1), body.get("fields") or {}))
            chat.load(m.group(1))
        except OverflowError:
            return self._send(413, {"error": "body too large"})
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})
        # streamed answer: one "event: kind / data: json" block per step; the connection closes at the end
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True

        def emit(kind, data):
            try:
                self.wfile.write(f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass   # the tab went away; the agent still finishes and saves the chat
        try:
            chat.send(m.group(1), body.get("text", ""), str(body.get("model") or ""), who, emit)
        except (KeyError, ValueError, RuntimeError, OSError) as e:
            emit("error", str(e).strip("'\""))
        emit("end", "")

    def _transcribe(self):
        if not ASR_URL:
            return self._send(404, {"error": "voice input is not configured (BRAINBOARD_ASR_URL)"})
        n = int(self.headers.get("Content-Length", 0))
        if n > MAX_AUDIO:
            return self._send(413, {"error": "recording too large (25 MB max)"})
        if n == 0:
            return self._send(400, {"error": "empty recording"})
        audio = self.rfile.read(n)
        try:
            text = transcribe(audio, self.headers.get("Content-Type", ""))
        except RuntimeError as e:
            return self._send(502, {"error": str(e)})
        self._send(200, {"text": text})

    def log_message(self, fmt, *args):
        if "/version " not in (args[0] if args else ""):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("BRAINBOARD_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("BRAINBOARD_PORT", 8765)))
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()
    if a.host not in ("127.0.0.1", "localhost", "::1") and not PASSWORD and not accounts.enabled():
        sys.exit("Refusing to listen on a public interface without BRAINBOARD_PASSWORD or accounts (cli.py account-add).")
    core.ensure_home()

    def index():   # catch the search index up with the data (all of it the first time), without holding up start
        try:
            t = time.time()
            n, gone = search.sync_all()
            print(f"brainboard: search index ready ({n} updated, {gone} removed, {time.time() - t:.1f}s)", flush=True)
        except Exception as e:
            print(f"brainboard: search index sync failed: {e!r}", flush=True)
    threading.Thread(target=index, daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{'127.0.0.1' if a.host == '0.0.0.0' else a.host}:{a.port}/"
    auth = "+".join(x for x in ("password" if PASSWORD else "", f"{len(accounts.listing())} accounts" if accounts.enabled() else "") if x)
    print(f"brainboard: {url}  home={core.HOME}  auth={auth or 'off'}  "
          f"voice={'on → ' + ASR_URL if ASR_URL else 'off'}", flush=True)
    tls_port = int(os.environ.get("BRAINBOARD_TLS_PORT", 0) or 0)
    if tls_port:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.path.expanduser(os.environ["BRAINBOARD_TLS_CERT"]),
                            os.path.expanduser(os.environ["BRAINBOARD_TLS_KEY"]))
        tls = ThreadingHTTPServer((a.host, tls_port), Handler)
        tls.socket = ctx.wrap_socket(tls.socket, server_side=True)
        threading.Thread(target=tls.serve_forever, daemon=True).start()
        print(f"brainboard: https on port {tls_port}", flush=True)
    if not a.no_open and a.host in ("127.0.0.1", "localhost"):
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
