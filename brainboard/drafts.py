"""Paper drafts: the LaTeX papers a project is writing, each living in its own folder (usually a git repo) on
someone's computer. The board never reads those folders itself: `cli.py draft-sync`, run where the folder is, sends a
snapshot (the main .tex, every file it \\input's, its .bib files, the built PDF and the git state) and the board keeps
it, so the PDF can be opened anywhere and agents can read, search and compare the text.

Metadata lives in the project's board, in `drafts` (D01, …), and goes through core.apply_op (ops draft_add,
draft_sync, update, note, delete). A version is recorded each time the sources change; a rebuilt PDF updates the last
one. Bytes live in BRAINBOARD_HOME/drafts/<slug>/<D id>/: <sha16>.src (a source file), .pdf, .text (the PDF's text,
pages separated by form feeds) and .json (a version's manifest: files, outline, to-dos, warnings).

Which folder a draft syncs from is remembered on that computer only (the CLI's drafts.json), never taken from the
board: otherwise anyone who can edit a shared project could make a sync upload another folder.
"""
import difflib
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile

import core
import library

MAX_UPLOAD = 50 << 20     # the compressed snapshot
MAX_UNPACKED = 150 << 20
MAX_FILES = 400
META = "draft.json"
SKIP_PDF_DIRS = ("", "build", "out", "output", "_build")


# ---------- packing a folder (runs where the paper is) ----------

def _decomment(line):
    return re.sub(r"(?<!\\)((?:\\\\)*)%.*", r"\1", line)


def find_main(root, main=""):
    """The main .tex file, relative to root."""
    if main:
        main = os.path.relpath(os.path.join(root, main), root)
        if main.startswith("..") or not os.path.isfile(os.path.join(root, main)):
            raise ValueError(f"no {main} in {root}")
        return main
    tops = []
    for n in sorted(os.listdir(root)):
        if n.endswith(".tex") and os.path.isfile(os.path.join(root, n)):
            with open(os.path.join(root, n), encoding="utf-8", errors="replace") as fh:
                if any(re.search(r"\\documentclass\b", _decomment(x)) for x in fh):
                    tops.append(n)
    if "main.tex" in tops:
        return "main.tex"
    if len(tops) == 1:
        return tops[0]
    raise ValueError(f"which file is the paper? pass --main ({', '.join(tops)})" if tops
                     else f"no .tex file with \\documentclass in {root} (pass --main if it's in a subfolder)")


def _collect(root, main):
    """([(relative path, bytes, mtime)], [warnings]): the main file, then what it pulls in, in document order."""
    real, base = os.path.realpath(root), os.path.dirname(main)
    out, seen, warn = [], set(), []

    def visit(name, exts):
        for rel in [os.path.normpath(os.path.join(b, name + e)) for b in dict.fromkeys((base, "")) for e in exts]:
            p = os.path.join(root, rel)
            if not os.path.isfile(p):
                continue
            if not os.path.realpath(p).startswith(real + os.sep):
                warn.append(f"{name} is outside the folder, not sent")
                return
            if rel in seen:
                return
            seen.add(rel)
            if len(seen) > MAX_FILES:
                raise ValueError(f"more than {MAX_FILES} source files")
            with open(p, "rb") as fh:
                raw = fh.read()
            out.append((rel.replace(os.sep, "/"), raw, os.path.getmtime(p)))
            if rel.endswith(".bib"):
                return
            text = "\n".join(_decomment(x) for x in raw.decode("utf-8", "replace").split("\n"))
            for m in re.finditer(r"\\(input|include|subfile|bibliography|addbibresource)\s*(?:\[[^\]]*\])?\{([^}]*)\}", text):
                bib = m.group(1) in ("bibliography", "addbibresource")
                for n in (m.group(2).split(",") if bib else [m.group(2)]):
                    n = n.strip().strip('"')
                    if n and "#" not in n and "\\" not in n:
                        visit(n, (".bib", "") if bib else (".tex", ""))
            return
        warn.append(f"{name} not found")
    visit(main, ("",))
    return out, list(dict.fromkeys(warn))


def _git(root, *args):
    try:
        r = subprocess.run(["git", "--no-optional-locks", "-C", root, *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def git_state(root, paths):
    head = _git(root, "log", "-1", "--format=%h%x1f%cI%x1f%s")
    if not head:
        return {}
    commit, at, subject = head.split("\x1f", 2)
    remote = _git(root, "remote", "get-url", "origin")
    remote = re.sub(r"^git@([^:]+):", r"https://\1/", remote)
    m = re.match(r"^https?://(?:[^@/]*@)?([^?#]+?)(?:\.git)?/?$", remote)   # never send credentials kept in the URL
    return {"commit": commit, "commit_at": at, "subject": subject[:200], "branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": len(_git(root, "status", "--porcelain", "--", *paths).splitlines()), "remote": f"https://{m.group(1)}" if m else ""}


def _find_pdf(root, main, pdf=""):
    if pdf:
        p = os.path.join(root, os.path.expanduser(pdf))
        if not os.path.isfile(p):
            raise ValueError(f"no PDF at {p}")
        return p
    stem = os.path.splitext(main)[0]
    hits = [os.path.join(root, d, x) for d in SKIP_PDF_DIRS for x in (stem + ".pdf", os.path.basename(stem) + ".pdf")]
    hits = [p for p in hits if os.path.isfile(p)]
    return max(hits, key=os.path.getmtime) if hits else ""


def _undefined(log):
    """Citations and references LaTeX couldn't resolve in the last build (its log wraps lines at 79 characters)."""
    if not os.path.isfile(log):
        return []
    with open(log, encoding="utf-8", errors="replace") as fh:
        text = fh.read().replace("\n", "")
    return sorted({f"{k.lower()} {v}" for k, v in re.findall(r"(Citation|Reference) [`']([^']{1,120})' on page \d+ undefined", text)})[:100]


def pack(root, main="", pdf=""):
    """Read a paper folder (never writing to it). Returns (snapshot info, zip bytes) for receive()."""
    root = os.path.abspath(os.path.expanduser(root))
    if not os.path.isdir(root):
        raise ValueError(f"no such folder: {root}")
    main = find_main(root, main)
    src, warn = _collect(root, main)
    pdf_file, pdf_raw = _find_pdf(root, main, pdf), b""
    info = {"main": main, "sources": [s[0] for s in src], "warnings": warn, "git": git_state(root, [s[0] for s in src]),
            "stale": False, "undefined": []}
    if pdf_file:
        with open(pdf_file, "rb") as fh:
            pdf_raw = fh.read()
        if not pdf_raw.startswith(b"%PDF"):
            raise ValueError(f"{pdf_file} is not a PDF (is it being built right now?)")
        info["stale"] = max(s[2] for s in src) > os.path.getmtime(pdf_file) + 2
        info["undefined"] = _undefined(os.path.splitext(pdf_file)[0] + ".log")
    info["sha"] = sources_sha([(p, hashlib.sha256(raw).hexdigest()) for p, raw, _ in src])
    info["pdf_sha"] = hashlib.sha256(pdf_raw).hexdigest() if pdf_raw else ""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(META, json.dumps(info))
        for p, raw, _ in src:
            z.writestr("src/" + p, raw)
        if pdf_raw:
            z.writestr("paper.pdf", pdf_raw)
    if buf.tell() > MAX_UPLOAD:
        raise ValueError("the draft is larger than 50 MB")
    return info, buf.getvalue()


def sources_sha(pairs):
    return hashlib.sha256("\n".join(f"{p} {s}" for p, s in pairs).encode()).hexdigest()


def same(version, info):
    """Nothing to send: the board's last version already says what this snapshot says."""
    return bool(version) and all((version.get(k) or "") == (info.get(k) or "") for k in ("sha", "pdf_sha")) \
        and bool(version.get("stale")) == bool(info["stale"]) \
        and (version.get("commit", ""), version.get("dirty", 0)) == (info["git"].get("commit", ""), info["git"].get("dirty", 0))


# ---------- reading LaTeX ----------

_INPUT = re.compile(r"\\(?:input|include|subfile)\s*\{([^}]*)\}")
_HEAD = re.compile(r"\\(part|chapter|section|subsection|subsubsection)\*?\s*(?:\[[^\]]*\]\s*)?\{")
_LEVEL = {"part": 0, "chapter": 0, "section": 1, "subsection": 2, "subsubsection": 3}
_DROP_ENV = "equation|align|gather|multline|displaymath|math|eqnarray|tabular|tabularx|tabulary|longtable|tikzpicture|lstlisting|" \
            "verbatim|minted|algorithmic|algorithm|CCSXML|thebibliography|filecontents|comment"


def _flatten(texts, main):
    """Yield (file, line number, line without comments, raw line) in reading order, following \\input."""
    base = os.path.dirname(main)

    def walk(path, stack):
        for n, raw in enumerate(texts[path].split("\n"), 1):
            ln = _decomment(raw)
            at = 0
            for m in _INPUT.finditer(ln):
                name = m.group(1).strip()
                hit = next((q for q in (os.path.normpath(os.path.join(b, name + e)) for b in (base, "") for e in (".tex", "")) if q in texts), None)
                if hit and hit not in stack:
                    yield path, n, ln[at:m.start()], ""
                    yield from walk(hit, stack + [hit])
                    at = m.end()
            yield path, n, ln[at:], raw
    return walk(main, [main])


def _braced(text, i):
    """The content of the {group} whose opening brace is at i - 1."""
    depth, j = 1, i
    while j < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[j], 0) if text[j - 1] != "\\" else 0
        j += 1
    return text[i:j - 1] if not depth else text[i:]


def plain(tex):
    """LaTeX → roughly what the reader sees, for titles and word counts."""
    t = re.sub(r"\\begin\{(%s)(\*?)\}.*?\\end\{\1\2\}" % _DROP_ENV, " ", tex, flags=re.S)
    t = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]|(?<!\\)\$[^$]*\$|\\\(.*?\\\)", " ", t, flags=re.S)
    t = re.sub(r"\\(begin|end)\s*\{[^}]*\}(\[[^\]]*\])?", " ", t)
    t = re.sub(r"~?\\(\w*cite\w*|\w*ref|label|includegraphics|vspace|hspace|bibliography\w*|setlength|url|input|include|pagestyle|"
               r"thispagestyle|color|fontsize|setcounter|addtocounter)\*?\s*(\[[^\]]*\]\s*)*(\{[^{}]*\})+", " ", t)
    t = re.sub(r"\\\\(\[[^\]]*\])?", " ", t)
    t = re.sub(r"\\([&%$#_{}])", r"\1", t)
    t = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", t)
    return re.sub(r"\s+", " ", re.sub(r"[{}~]", lambda m: " " if m.group() == "~" else "", t)).strip()


def count_words(tex):
    return len(re.findall(r"[^\W_]+(?:['’\-.][^\W_]+)*", plain(tex)))


def _macros(texts):
    """The paper's own shorthands without arguments: \\sys → HuntDx."""
    out = {}
    for t in texts.values():
        for m in re.finditer(r"\\(?:(?:re)?newcommand|providecommand|DeclareRobustCommand)\*?\s*\{?\\([a-zA-Z]+)\}?\s*\{|\\def\s*\\([a-zA-Z]+)\s*\{", t):
            body = _braced(t, m.end())
            if len(body) < 80 and "#" not in body and re.search(r"[A-Za-z]{2}", plain(body)):
                out[m.group(1) or m.group(2)] = plain(body)
    return out


def _heading(tex, macros):
    """A title as read: the paper's shorthands expanded, inline maths kept as bare letters."""
    t = re.sub(r"\\([a-zA-Z]+)(?![a-zA-Z])", lambda m: macros[m.group(1)] + " " if m.group(1) in macros else m.group(), tex)
    t = re.sub(r"(?<!\\)\$([^$]*)\$", lambda m: re.sub(r"\\(?:math|text)\w*|[{}$\\]", "", m.group(1)), t)
    return re.sub(r" ([:;,.)])", r"\1", re.sub(r"\(\s*\)", "", plain(t))).strip()


def analyse(texts, main):
    """Title, outline with approximate words per section, body/appendix words and to-dos, from the sources."""
    title, outline, todos, macros = "", [], [], _macros(texts)
    head = "\n".join(_decomment(x) for x in texts[main].split("\n"))
    m = re.search(r"\\title\s*(?:\[[^\]]*\]\s*)?\{", head)
    if m:
        title = _heading(_braced(head, m.end()), macros)
    lines = list(_flatten(texts, main))
    start = next((i + 1 for i, x in enumerate(lines) if "\\begin{document}" in x[2]), 0)
    cur, buf, appendix = None, [], False

    def close():
        if cur is not None:
            cur["words"] = count_words("\n".join(buf))
        buf.clear()
    for i in range(start, len(lines)):
        f, n, ln, raw = lines[i]
        if "\\end{document}" in ln:
            break
        c = raw[len(_decomment(raw)):] if raw else ""
        t = re.search(r"\\(?:todo|fixme)\w*\s*(?:\[[^\]]*\]\s*)?\{", ln, re.I)
        if t and not re.search(r"\\(re)?newcommand|\\def\b", ln):
            rest = ln[t.end():] + "\n" + "\n".join(x[2] for x in lines[i + 1:i + 12])
            todos.append({"file": f, "line": n, "text": plain(_braced(rest, 0))[:300]})
        elif re.search(r"\b(TODO|FIXME|XXX)\b", c):
            todos.append({"file": f, "line": n, "text": c.lstrip("% ").strip()[:300]})
        if re.search(r"\\appendix\b|\\appendices\b|\\begin\{appendices\}", ln):
            appendix = True
        if "\\begin{abstract}" in ln:
            close()
            cur = {"level": 1, "title": "Abstract", "file": f, "line": n, "appendix": False}
            outline.append(cur)
        h = _HEAD.search(ln)
        if h:
            buf.append(ln[:h.start()])
            close()
            t = _braced(ln[h.end():] + "\n" + "\n".join(x[2] for x in lines[i + 1:i + 5]), 0)
            cur = {"level": _LEVEL[h.group(1)], "title": _heading(t, macros)[:200] or "(untitled)", "file": f, "line": n, "appendix": appendix}
            outline.append(cur)
            ln = ln[h.end() + len(t) + 1:]
        buf.append(ln)
        if "\\end{abstract}" in ln:
            close()
            cur = None
    close()
    return {"title": title[:300], "outline": outline[:400], "todos": todos[:200],
            "words": sum(o["words"] for o in outline if not o["appendix"]),
            "appendix_words": sum(o["words"] for o in outline if o["appendix"])}


# ---------- receiving a snapshot (the board's side) ----------

def _unpack(raw):
    """Validate an uploaded snapshot → (info, {path: bytes} in document order, pdf bytes)."""
    if len(raw) > MAX_UPLOAD:
        raise ValueError("the draft is larger than 50 MB")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist()) > MAX_FILES + 2 or sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError("the snapshot is too large")
            info = json.loads(z.read(META))
            pdf = z.read("paper.pdf") if "paper.pdf" in z.namelist() else b""
            src = {}
            for p in info["sources"]:
                if not isinstance(p, str) or p.startswith("/") or ".." in p.split("/") or len(p) > 300:
                    raise ValueError("bad file name in the snapshot")
                src[p] = z.read("src/" + p)
            if info["main"] not in src or (pdf and not pdf.startswith(b"%PDF")):
                raise ValueError("not a draft snapshot")
    except (zipfile.BadZipFile, KeyError, TypeError, RuntimeError, NotImplementedError, json.JSONDecodeError) as e:
        raise ValueError(f"not a draft snapshot ({e})")
    return info, src, pdf


def _dir(slug, did):
    return os.path.dirname(core.draft_blob(slug, did, "0" * 16 + ".src"))


def _put(slug, did, raw, ext):
    name = hashlib.sha256(raw).hexdigest()[:16] + "." + ext
    dest = core.draft_blob(slug, did, name)
    if not os.path.exists(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest), prefix=".tmp.")
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, dest)
    return name


def receive(slug, raw, who="me", did="", fields=None):
    """Store a snapshot as a new draft (no did) or as the next version of one. Returns (state, id, outcome) with
    outcome new | version | updated (same sources: the PDF, git state or warnings changed)."""
    info, src, pdf = _unpack(raw)
    texts = {p: b.decode("utf-8", "replace").replace("\r\n", "\n") for p, b in src.items()}
    tex = {p: t for p, t in texts.items() if not p.endswith(".bib")}
    a = analyse(tex, info["main"])
    fields, created = core._clean_draft(dict(fields or {})), not did
    if created:
        fields.setdefault("title", a["title"] or os.path.splitext(info["main"])[0])
        st = core.apply_op(slug, {"op": "draft_add", "fields": fields}, who)
        did = st["last"]
    did = did.upper()
    d = get(slug, did)
    last = d["versions"][-1] if d["versions"] else None
    text, pages = "", 0
    if pdf:
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf") as tf:
                tf.write(pdf)
                tf.flush()
                text, pages, _ = library.extract(tf.name)
        except (RuntimeError, ValueError, OSError):
            pass   # the PDF still opens; only its page count and page search are missing
    shas = {p: hashlib.sha256(b).hexdigest() for p, b in src.items()}
    man = {"main": info["main"], "outline": a["outline"], "todos": a["todos"], "paper_title": a["title"],
           "undefined": [str(x)[:140] for x in info.get("undefined") or []][:100],
           "warnings": [str(x)[:300] for x in info.get("warnings") or []][:50],
           "sources": [{"path": p, "blob": _put(slug, did, b, "src"), "lines": texts[p].count("\n") + (not texts[p].endswith("\n")),
                        "words": 0 if p.endswith(".bib") else count_words(texts[p])} for p, b in src.items()]}
    g = info.get("git") or {}
    v = {"sha": sources_sha(shas.items()), "pdf_sha": hashlib.sha256(pdf).hexdigest() if pdf else "",
         "pdf": _put(slug, did, pdf, "pdf") if pdf else "", "pdf_size": len(pdf), "pages": pages, "stale": bool(pdf and info.get("stale")),
         "words": a["words"], "appendix_words": a["appendix_words"], "todos": len(a["todos"]), "undefined": len(man["undefined"]),
         "warnings": len(man["warnings"]), "files": len(src), "main": info["main"],
         **{k: str(g.get(k) or "")[:200] for k in ("commit", "commit_at", "subject", "branch")}, "dirty": int(g.get("dirty") or 0)}
    v["text"] = _put(slug, did, text.encode(), "text") if text.strip() else ""
    old = {s["path"]: s["blob"] for s in manifest(slug, did)["sources"]} if last else {}
    new = {s["path"]: s["blob"] for s in man["sources"]}
    v["changed"] = [p for p in new if old.get(p) != new[p]] + [p for p in old if p not in new] if last else []
    v["manifest"] = _put(slug, did, json.dumps(man, ensure_ascii=False).encode(), "json")
    remote = str(g.get("remote") or "")
    st = core.apply_op(slug, {"op": "draft_sync", "id": did, "version": v,
                              "repo": remote if re.match(r"^https://[^\s\"'<>]+$", remote) else ""}, who)
    _prune(slug, did)
    return st, did, "new" if created else "updated" if last and last["sha"] == v["sha"] else "version"


def _prune(slug, did):
    """Move bytes no kept version uses to trash/."""
    with core.locked(slug):
        keep = set()
        for v in get(slug, did)["versions"]:
            keep |= {v["manifest"], v["pdf"], v["text"]} | {s["blob"] for s in manifest(slug, did, v["n"])["sources"]}
        for n in os.listdir(_dir(slug, did)):
            p = os.path.join(_dir(slug, did), n)
            # a snapshot being received right now has written files no version names yet
            if n not in keep and not n.startswith(".") and core.age(p) > 3600:
                core.to_trash(p, f"{slug}.{did}.{n}")


# ---------- reading ----------

def get(slug, did):
    return core._find(core.load(slug).get("drafts", []), did.upper())


def _version(d, n=None):
    if not d["versions"]:
        raise KeyError(f"{d['id']} has not been synced yet")
    if n in (None, ""):
        return d["versions"][-1]
    for v in d["versions"]:
        if v["n"] == int(n):
            return v
    raise KeyError(f"{d['id']} has no version {n} (kept: {d['versions'][0]['n']}-{d['versions'][-1]['n']})")


def _blob(slug, did, name):
    with open(core.draft_blob(slug, did, name), "rb") as fh:
        return fh.read()


def manifest(slug, did, n=None):
    v = _version(get(slug, did), n)
    return dict(json.loads(_blob(slug, did.upper(), v["manifest"])), n=v["n"])


def pdf(slug, did, n=None):
    d = get(slug, did)
    v = _version(d, n)
    if not v["pdf"]:
        raise KeyError(f"{d['id']} has no PDF (build the paper, then sync it)")
    return d, v, _blob(slug, d["id"], v["pdf"])


def source(slug, did, path="", lines="", n=None):
    """One source file of a draft (default: the main one); numbered lines when `lines` is given."""
    man = manifest(slug, did, n)
    names = [s["path"] for s in man["sources"]]
    path = path or man["main"]
    hit = [s for s in man["sources"] if s["path"] == path] or \
          [s for s in man["sources"] if os.path.splitext(os.path.basename(s["path"]))[0] == os.path.splitext(os.path.basename(path))[0]]
    if len(hit) != 1:
        raise KeyError(f"{did.upper()} has no single file {path!r} (files: {', '.join(names)})")
    t = _blob(slug, did.upper(), hit[0]["blob"]).decode("utf-8", "replace").replace("\r\n", "\n")
    ls = t.split("\n")
    if lines:
        t = "\n".join(f"{k:>5}| {ls[k - 1]}" for k in library.parse_pages(lines, len(ls)))
    return {"id": did.upper(), "version": man["n"], "path": hit[0]["path"], "lines": len(ls), "text": t}


def pages(slug, did, sel="", n=None):
    """The PDF's text with '--- page N ---' markers."""
    d = get(slug, did)
    v = _version(d, n)
    if not v["text"]:
        raise KeyError(f"{d['id']} has no PDF text")
    pg = _blob(slug, d["id"], v["text"]).decode("utf-8", "replace").split("\f")
    while pg and not pg[-1].strip():
        pg.pop()
    return {"id": d["id"], "version": v["n"], "pages": len(pg),
            "text": "\n".join(f"--- page {k} ---\n{pg[k - 1].strip()}" for k in library.parse_pages(sel, len(pg)))}


def diff(slug, did, a=None, b=None):
    """Unified diff of the sources between two versions (default: the last two)."""
    d = get(slug, did)
    vb = _version(d, b)
    older = [v["n"] for v in d["versions"] if v["n"] < vb["n"]]
    if a in (None, "") and not older:
        raise KeyError(f"{d['id']} has no version before {vb['n']} to compare with")
    va = _version(d, a if a not in (None, "") else older[-1])
    A, B = ({s["path"]: s["blob"] for s in manifest(slug, did, v["n"])["sources"]} for v in (va, vb))
    out = []
    for p in list(dict.fromkeys([*B, *A])):
        if A.get(p) == B.get(p):
            continue
        x, y = (_blob(slug, d["id"], m[p]).decode("utf-8", "replace").splitlines() if p in m else [] for m in (A, B))
        out += difflib.unified_diff(x, y, f"v{va['n']}/{p}", f"v{vb['n']}/{p}", lineterm="", n=2)
    return {"id": d["id"], "from": va["n"], "to": vb["n"], "text": "\n".join(out)}


def chunks(slug, d, win=40, step=30):
    """Search windows over the .tex sources: (("S:<file>", first line, last line), text)."""
    if not d.get("versions"):
        return
    for s in manifest(slug, d["id"])["sources"]:
        if s["path"].endswith(".bib"):
            continue
        ls = [_decomment(x) for x in _blob(slug, d["id"], s["blob"]).decode("utf-8", "replace").split("\n")]
        for i in range(0, max(1, len(ls) - 10), step):
            w = "\n".join(ls[i:i + win])
            if len(w.strip()) > 40:
                yield ("S:" + s["path"], i + 1, min(len(ls), i + win)), w


def facts(d):
    """The short facts about a draft's last version: ['17 pages', '9812 words', …] and what needs attention."""
    if not d.get("versions"):
        return [], ["never synced"]
    v = d["versions"][-1]
    s = lambda n, w: f"{n} {w}{'s' * (n != 1)}"
    good = [s(v["pages"], "page") if v["pages"] else "", f"~{v['words']} words", f"v{v['n']}", f"synced {v['at'][:16].replace('T', ' ')}"]
    bad = ["no PDF" if not v["pdf"] else "PDF older than the source" if v["stale"] else "",
           s(v["undefined"], "undefined reference") if v["undefined"] else "", s(v["todos"], "to-do") + " in the text" if v["todos"] else "",
           s(v["dirty"], "uncommitted file") if v["dirty"] else "", s(v["warnings"], "missing file") if v["warnings"] else ""]
    return [x for x in good if x], [x for x in bad if x]
