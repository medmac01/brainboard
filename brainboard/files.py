"""Project files and resources: what belongs to one project besides its board (specs, drafts, data notes,
slides, code, links, meeting notes), with their text extracted so agents can read and search them next to the
project's items, experiments, thoughts, papers and ideas.

Metadata lives in the project's board, in `files` (F01, …), and goes through core.apply_op like everything else
(ops file_add, file_content, update, note, delete). The bytes live in BRAINBOARD_HOME/files/<slug>/<sha16>.<ext>
and the extracted text next to them as <sha16>.text. PDF pages and slides are separated by form feeds (\\f), so
they are cited by page (F03 p.4); other text is cited by line (F05 L120-160).

Kinds
  file   an upload (any type up to 50 MB; text is extracted from PDF, Word, PowerPoint, notebooks, HTML and
         anything that is plain text: Markdown, LaTeX, code, CSV, JSON, logs, …)
  link   a URL; the page (or PDF) behind it is fetched and its text kept, so it can be searched too
  doc    Markdown written in the app or by an agent: meeting notes, a plan, a spec; editable

search() ranks everything in a project for a question (BM25, as library.find); context() is a Markdown pack of the
whole project for an agent to start from.
"""
import hashlib
import html
import io
import json
import mimetypes
import os
import re
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

import core
import drafts
import library

MAX_FILE = 50 << 20
TEXT_EXT = set("""txt md markdown rst tex bib sty cls csv tsv json jsonl yaml yml toml ini cfg conf log py ipynb r jl
m sh bash zsh js ts jsx tsx c h cpp hpp cc java kt go rs rb php pl lua sql html htm xml svg css scss org""".split())
LINE_WIN, LINE_STEP = 40, 30      # line windows for searching unpaged text
_IDX = {}


# ---------- storage ----------

def get(slug, fid):
    return core._find(core.load(slug).get("files", []), fid.upper())


def _ext(name, mime=""):
    ext = os.path.splitext(name or "")[1].lower().lstrip(".")
    if not re.match(r"^[a-z0-9]{1,10}$", ext):
        ext = (mimetypes.guess_extension(mime or "") or ".bin").lstrip(".")
    return ext


def _write(slug, name, raw):
    dest = core.blob_path(slug, name)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest), prefix=".tmp.")
    with os.fdopen(fd, "wb") as fh:
        fh.write(raw)
    os.replace(tmp, dest)


def _store(slug, raw, name, mime=""):
    """Write the bytes and their text; returns the content part of a file record."""
    if len(raw) > MAX_FILE:
        raise ValueError("file too large (50 MB max)")
    sha = hashlib.sha256(raw).hexdigest()
    ext = _ext(name, mime)
    text, pages = extract_text(raw, ext)
    _write(slug, f"{sha[:16]}.{ext}", raw)
    _write(slug, f"{sha[:16]}.text", text.encode("utf-8"))
    return {"name": os.path.basename(name or "")[:200], "mime": mime or mimetypes.guess_type("x." + ext)[0] or "application/octet-stream",
            "size": len(raw), "sha256": sha, "blob": f"{sha[:16]}.{ext}", "pages": pages,
            "lines": 0 if pages else text.count("\n") + 1 if text else 0, "chars": len(text)}


def read(slug, fid):
    f = get(slug, fid)
    if not f.get("blob"):
        raise KeyError(f"{f['id']} has no stored content")
    with open(core.blob_path(slug, f["blob"]), "rb") as fh:
        return f, fh.read()


def _text_of(slug, f):
    if not f.get("blob"):
        return ""
    try:
        with open(core.blob_path(slug, f["blob"].split(".")[0] + ".text"), encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return ""


def _fields(fields):
    return core._clean_file({k: v for k, v in (fields or {}).items() if k in core.FILE_FIELDS and v not in (None, "", [])})


def add_file(slug, raw, name, who="me", fields=None):
    """Upload a file into a project. Returns (state, id, existed); the same bytes twice give the existing file."""
    sha = hashlib.sha256(raw).hexdigest()
    for f in core.load(slug).get("files", []):
        if f.get("sha256") == sha and f["kind"] == "file":
            return core.load(slug), f["id"], True
    rec = _store(slug, raw, name, mimetypes.guess_type(name or "")[0] or "")
    f = _fields(fields)
    f.setdefault("title", os.path.splitext(rec["name"])[0] or "untitled")
    st = core.apply_op(slug, {"op": "file_add", "record": dict(rec, kind="file", **f)}, who)
    return st, st["last"], False


def add_doc(slug, title, text, who="me", fields=None):
    """A Markdown doc written in the app or by an agent."""
    f = _fields(dict(fields or {}, title=title))
    rec = _store(slug, (text or "").encode("utf-8"), core.slugify(f["title"]) + ".md", "text/markdown")
    st = core.apply_op(slug, {"op": "file_add", "record": dict(rec, kind="doc", **f)}, who)
    return st, st["last"]


def write_doc(slug, fid, text, who="me"):
    """Replace a doc's content (the old version goes to trash/)."""
    f = get(slug, fid)
    if f["kind"] != "doc":
        raise ValueError(f"{f['id']} is a {f['kind']}, not a doc; only docs are edited in place")
    rec = _store(slug, (text or "").encode("utf-8"), f.get("name") or "doc.md", "text/markdown")
    if rec["sha256"] == f.get("sha256"):
        return core.load(slug)
    return core.apply_op(slug, {"op": "file_content", "id": f["id"], "record": rec}, who)


def add_link(slug, url, who="me", fields=None):
    """A web resource. The page or PDF is fetched and its text kept; if that fails the link is still saved.
    Returns (state, id, warning, existed)."""
    url = (url or "").strip()
    if not re.match(r"^https?://[^\s/]+", url):
        raise ValueError("give an http(s) URL")
    for f in core.load(slug).get("files", []):
        if f["kind"] == "link" and f.get("url") == url:
            return core.load(slug), f["id"], "", True
    f = _fields(fields)
    rec, warn = {}, ""
    try:
        rec, page_title = _fetch_record(slug, url)
        f.setdefault("title", page_title)
    except RuntimeError as e:
        warn = str(e)
    f.setdefault("title", urllib.parse.urlsplit(url).netloc + urllib.parse.urlsplit(url).path.rstrip("/"))
    st = core.apply_op(slug, {"op": "file_add", "record": dict(rec, kind="link", url=url, **f)}, who)
    return st, st["last"], warn, False


def refetch(slug, fid, who="me"):
    f = get(slug, fid)
    if f["kind"] != "link":
        raise ValueError(f"{f['id']} is not a link")
    rec, _ = _fetch_record(slug, f["url"])
    if rec["sha256"] == f.get("sha256"):
        return core.load(slug), False
    return core.apply_op(slug, {"op": "file_content", "id": f["id"], "record": rec}, who), True


def _fetch_record(slug, url):
    req = urllib.request.Request(url, headers={"User-Agent": library.UA, "Accept": "text/html,application/pdf,text/plain;q=0.9,*/*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read(MAX_FILE + 1)
            ctype = r.headers.get_content_type()
            final = r.geturl()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{urllib.parse.urlsplit(url).netloc} said {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise RuntimeError(f"can't fetch {url}: {getattr(e, 'reason', e)}")
    if len(raw) > MAX_FILE:
        raise RuntimeError("the page is larger than 50 MB")
    path_name = os.path.basename(urllib.parse.urlsplit(final).path) or "page"
    if raw.startswith(b"%PDF"):
        name, mime = (path_name if path_name.lower().endswith(".pdf") else path_name + ".pdf"), "application/pdf"
    elif ctype in ("text/html", "application/xhtml+xml"):
        name, mime = "page.html", "text/html"
    else:
        name, mime = (path_name if "." in path_name else path_name + (mimetypes.guess_extension(ctype) or ".bin")), ctype
    title = ""
    if mime == "text/html":
        m = re.search(rb"<title[^>]*>(.*?)</title>", raw[:200000], re.I | re.S)
        if m:
            title = re.sub(r"\s+", " ", html.unescape(m.group(1).decode("utf-8", "replace"))).strip()[:200]
    return _store(slug, raw, name, mime), title


# ---------- text extraction ----------

def extract_text(raw, ext):
    """(text, pages): pages > 0 when the text is split into pages/slides by form feeds."""
    try:
        if raw.startswith(b"%PDF"):
            with tempfile.NamedTemporaryFile(suffix=".pdf") as tf:
                tf.write(raw)
                tf.flush()
                text, pages, _ = library.extract(tf.name)
            return text, pages
        if ext in ("docx", "pptx", "xlsx", "odt", "odp") and raw.startswith(b"PK"):
            return _office(raw, ext)
        if ext == "ipynb":
            return _notebook(raw), 0
        if ext in ("html", "htm", "xhtml"):
            return _html_text(raw.decode("utf-8", "replace")), 0
        if ext in TEXT_EXT or _looks_text(raw):
            return _clean(raw.decode("utf-8", "replace")), 0
    except (RuntimeError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError, OSError):
        pass
    return "", 0


def _clean(text):
    return re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", " ", unicodedata.normalize("NFKC", text.replace("\r\n", "\n")))


def _looks_text(raw):
    head = raw[:8192]
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError as e:
        return e.start > len(head) - 4   # a character cut at the 8 KB boundary


def _office(raw, ext):
    z = zipfile.ZipFile(io.BytesIO(raw))
    num = lambda n: int(re.search(r"(\d+)\.xml$", n).group(1))
    if ext == "docx":
        return _xml_paras(z.read("word/document.xml"), "p", "t"), 0
    if ext == "pptx":
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=num)
        return "\f".join(_xml_paras(z.read(n), "p", "t") for n in slides), len(slides)
    if ext == "xlsx":
        shared = [_xml_paras(ET.tostring(si), "si", "t").replace("\n", " ")
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter() if si.tag.endswith("}si")] \
            if "xl/sharedStrings.xml" in z.namelist() else []
        sheets = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), key=num)
        out = []
        for n in sheets:
            rows = []
            for row in ET.fromstring(z.read(n)).iter():
                if not row.tag.endswith("}row"):
                    continue
                cells = []
                for c in row:
                    v = next((x.text for x in c.iter() if x.tag.endswith("}v") or x.tag.endswith("}t")), "") or ""
                    cells.append(shared[int(v)] if c.get("t") == "s" and v.isdigit() and int(v) < len(shared) else v)
                rows.append("\t".join(cells))
            out.append("\n".join(rows))
        return "\f".join(out), len(out)
    root = ET.fromstring(z.read("content.xml"))   # odt / odp: text:p with spans inside
    return _clean("\n".join("".join(p.itertext()) for p in root.iter() if p.tag.endswith("}p") or p.tag.endswith("}h"))).strip(), 0


def _xml_paras(xml, para, run):
    """Text of an Office XML part, one paragraph per line (w:p/w:t, a:p/a:t, text:p)."""
    lines = []
    for p in ET.fromstring(xml).iter():
        if p.tag.split("}")[-1] == para:
            lines.append("".join("\t" if x.tag.endswith("}tab") else x.text or "" for x in p.iter() if x.tag.split("}")[-1] in (run, "tab")))
    return _clean("\n".join(lines)).strip()


def _notebook(raw):
    nb = json.loads(raw)
    out = []
    for c in nb.get("cells", []):
        src = "".join(c.get("source") or [])
        out.append(src if c.get("cell_type") == "markdown" else f"```\n{src}\n```")
        for o in c.get("outputs") or []:
            t = "".join(o.get("text") or (o.get("data") or {}).get("text/plain") or [])
            if t.strip():
                out.append("output:\n" + t[:4000])
    return _clean("\n\n".join(out))


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "pre",
             "blockquote", "table", "ul", "ol", "header", "footer", "nav", "dt", "dd"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def _html_text(src):
    p = _Text()
    p.feed(src)
    text = re.sub(r"[ \t\xa0]+", " ", "".join(p.out))
    return _clean(re.sub(r"\n\s*\n+", "\n\n", text)).strip()


# ---------- reading ----------

def text(slug, fid, pages="", lines=""):
    """A file's text: '--- page N ---' markers for paged files; numbered lines when `lines` is given."""
    f = get(slug, fid)
    t = _text_of(slug, f)
    if not t.strip():
        raise KeyError(f"{f['id']} has no text" + (" (a link that couldn't be fetched)" if f["kind"] == "link" and not f.get("blob")
                                                     else f" ({f.get('mime') or 'binary'})"))
    if f.get("pages"):
        pg = t.split("\f")
        while pg and not pg[-1].strip():
            pg.pop()
        sel = library.parse_pages(pages, len(pg))
        return {"id": f["id"], "pages": len(pg), "text": "\n".join(f"--- page {k} ---\n{pg[k - 1].strip()}" for k in sel)}
    ls = t.split("\n")
    if not lines:
        return {"id": f["id"], "lines": len(ls), "text": t}
    sel = library.parse_pages(lines, len(ls))
    return {"id": f["id"], "lines": len(ls), "text": "\n".join(f"{k:>5}| {ls[k - 1]}" for k in sel)}


# ---------- searching a whole project ----------

TYPES = {"N": "item", "E": "item", "X": "experiment", "M": "map node", "T": "thought", "F": "file", "P": "paper", "I": "idea", "D": "draft"}
ONLY = {"items": "N", "experiments": "X", "map": "M", "thoughts": "T", "files": "F", "papers": "P", "ideas": "I", "drafts": "D"}


def _notes(r):
    return "\n".join(n["text"] for n in r.get("notes", []))


def _file_chunks(slug, f):
    meta = " ".join([f.get("description", ""), " ".join(f.get("tags", [])), _notes(f), f["title"], f.get("name", ""), f.get("url", "")])
    out = [("meta", meta)]
    t = _text_of(slug, f)
    if f.get("pages"):
        for k, pg in enumerate(t.split("\f")):
            words = re.sub(r"-\n(?=[a-z])", "", pg).split()
            for i in range(0, max(1, len(words) - 40), 120):
                w = " ".join(words[i:i + 180])
                if len(w) > 120 and not library._refs_like(w):
                    out.append(((k + 1, i), w))
    elif t.strip():
        ls = t.split("\n")
        for i in range(0, max(1, len(ls) - 10), LINE_STEP):
            w = "\n".join(ls[i:i + LINE_WIN])
            if len(w.strip()) > 40:
                out.append((("L", i + 1, min(len(ls), i + LINE_WIN)), w))
    return out


def _project_chunks(slug, data, lib):
    for it in data["items"]:
        # the title goes last so a snippet opens on the substance (the heading already shows the title)
        yield it["id"], "meta", " ".join([it.get("issue", ""), it.get("fix", ""), it.get("anchor", ""), it.get("location", ""),
                                          " ".join(it.get("tags", [])), _notes(it), it["title"]])
    for x in data.get("experiments", []):
        yield x["id"], "meta", " ".join([x.get("problem", ""), x.get("results", ""), x.get("setup", ""), x.get("location", ""),
                                         " ".join(x.get("tags", [])), _notes(x), x["title"]])
    for n in data.get("nodes", []):
        yield n["id"], "meta", " ".join([n.get("body", ""), " ".join(n.get("tags", [])), _notes(n), n["title"], n["kind"]])
    for t in data.get("thoughts", []):
        yield t["id"], "meta", t["text"]
    for f in data.get("files", []):
        for where, body in _file_chunks(slug, f):
            yield f["id"], where, body
    for d in data.get("drafts", []):
        yield d["id"], "meta", " ".join([d.get("description", ""), d.get("venue", ""), " ".join(d.get("tags", [])), _notes(d), d["title"]])
        for where, body in drafts.chunks(slug, d, LINE_WIN, LINE_STEP):
            yield d["id"], where, body
    for p in lib["papers"]:
        if slug in p.get("projects", []):
            for where, body in library._chunks(p):
                yield p["id"], "meta" if where == "card" else where, body
    for i in lib.get("ideas", []):
        if slug in i.get("projects", []):
            yield i["id"], "meta", " ".join([i.get("pitch", ""), i.get("questions", ""), " ".join(i.get("tags", [])), _notes(i), i["title"]])


def _index(slug, data, lib):
    key = core.version(slug) + "|" + library.version()
    if _IDX.get(slug, {}).get("key") != key:
        _IDX[slug] = library.bm25_index(_project_chunks(slug, data, lib), key)
    return _IDX[slug]


def _at(where):
    if where == "meta":
        return ""
    if where[0] == "L":
        return f"L{where[1]}-{where[2]}"
    if str(where[0]).startswith("S:"):   # a draft's source file
        return f"{where[0][2:]} L{where[1]}-{where[2]}"
    return f"p.{where[0]}"


def search(slug, q, k=10, only="", passages=2):
    """Everything in a project ranked for a question: items, experiments, thoughts, files (page- or line-cited
    passages), the papers tagged to the project and its ideas. only = comma-separated kinds (files,items,…)."""
    data, lib = core.load(slug), library.load()
    idx = _index(slug, data, lib)
    allowed = None
    if only:
        bad = [x for x in core._as_list(only) if x not in ONLY]
        if bad:
            raise ValueError(f"--only takes {', '.join(ONLY)} (got {', '.join(bad)})")
        pre = {ONLY[x] for x in core._as_list(only)}
        allowed = {d[0] for d in idx["docs"] if d[0][0] in pre}
    per, terms = library.bm25(idx, q, allowed)
    ranked = []
    for did, hits in per.items():
        meta = max([h[0] for h in hits if h[1] == "meta"] or [0])
        text_hits = sorted([h for h in hits if h[1] != "meta"], key=lambda h: -h[0])
        score = 1.5 * meta + sum(h[0] * w for h, w in zip(text_hits, (1, .5)))
        picked = []
        for h in text_hits:   # skip windows that overlap one already picked
            w = h[1]
            if not any(w[0] == v[0] and (abs(w[1] - v[1]) < (180 if isinstance(w[0], int) else LINE_WIN)) for v, _ in picked):
                picked.append((w, h[2]))
                if len(picked) == passages:
                    break
        if not picked and meta:
            body = max((h for h in hits if h[1] == "meta"), key=lambda h: h[0])[2]
            picked = [("meta", body)]
        ranked.append({"id": did, "type": TYPES.get(did[0], "?"), "score": round(score, 2),
                       "passages": [{"at": _at(w), "text": library._snippet(b, terms, 360)} for w, b in picked]})
    ranked.sort(key=lambda r: -r["score"])
    top = ranked[:k]
    if top:
        top = [r for r in top if r["score"] >= top[0]["score"] * .12]
    return {"q": q, "project": slug, "only": only, "results": top}


def _label(slug, data, lib, rid):
    """One line naming a record of any kind."""
    try:
        if rid[0] in "PI":
            r = core._find(lib["papers"] if rid[0] == "P" else lib.get("ideas", []), rid)
            if rid[0] == "P":
                short = f"{r['short']}: " if r.get("short") and not r["title"].startswith(r["short"]) else ""
                return f"paper · {short}{r['title']} ({library._authors_short(r)} {r.get('year') or ''})"
            return f"idea [{r['status']}] {r['title']}"
        if rid[0] == "T":
            t = core._find(data.get("thoughts", []), rid)
            return f"thought by {t['who']}{' (handled)' if t.get('done') else ''}: {library._first_line(t['text'])}"
        r, coll = core._locate(data, rid)
    except KeyError:
        return rid
    if coll == "files":
        return f"{r['kind']} · {r['title']}" + _size(r)
    if coll == "drafts":
        return f"draft [{r['status']}] {r['title']}" + (f" ({r['venue']})" if r.get("venue") else "")
    if coll == "nodes":
        return f"{r['kind']} [{r['status']}] {r['title']}" + (f" (under {r['parent']})" if r.get("parent") else "")
    if coll == "experiments":
        return f"experiment [{r['status']}{', ' + r['outcome'] if r.get('outcome') else ''}] {r['title']}"
    return f"item [{r['priority']} {r['status']} {r.get('progress', 0)}%] {r['title']}"


def _size(f):
    bits = [f.get("name") if f["kind"] == "file" and f.get("name") and f["name"] != f["title"] else "",
            f.get("url") if f["kind"] == "link" else "",
            f"{f['pages']} page{'s' * (f['pages'] != 1)}" if f.get("pages") else (f"{f['lines']} line{'s' * (f['lines'] != 1)}" if f.get("lines") else ""),
            "no text" if f.get("blob") and not f.get("chars") else ("not fetched" if f["kind"] == "link" and not f.get("blob") else "")]
    bits = [b for b in bits if b]
    return f" ({', '.join(bits)})" if bits else ""


def search_md(slug, q, k=10, only=""):
    data, lib = core.load(slug), library.load()
    r = search(slug, q, k, only)
    m = data["meta"]
    out = [f"# Project context for: {q}",
           f"Project {m['title']} ({slug}) · searched {only or 'files, drafts, items, experiments, thoughts, ideas and the papers tagged to it'} · "
           f"{len(r['results'])} result{'s' * (len(r['results']) != 1)}, best first. Cite as F03 p.4 / F05 L120-160 (files), N12 (items), P12 p.7 (papers)."]
    if not r["results"]:
        out.append("\nNothing matches. Try other words, or `bb find` to search the whole paper library.")
    for i, x in enumerate(r["results"], 1):
        out.append(f"\n## {i}. {x['id']} {_label(slug, data, lib, x['id'])}")
        f = next((f for f in data.get("files", []) if f["id"] == x["id"]), None)
        if f and f.get("description"):
            out.append(library._first_line(f["description"]))
        for ps in x["passages"]:
            out.append(f"> {ps['at'] + ': ' if ps['at'] else ''}{ps['text']}")
    if r["results"]:
        out.append(f"\nMore: `bb -p {slug} file-text F.. --pages N` or `--lines A-B` (read a file around a passage), "
                   f"`bb -p {slug} draft-text D.. FILE --lines A-B` (a draft's source), "
                   f"`bb -p {slug} show N..`, `bb show P..`, `bb -p {slug} context` (the whole project).")
    return "\n".join(out) + "\n"


# ---------- the whole project as context ----------

def context(slug, level="normal"):
    """The project as Markdown for an agent to start from. level: brief (one line per record), normal (open work
    in full, file descriptions, paper tl;drs), full (also docs' and small text files' content, and paper cards)."""
    data, lib = core.load(slug), library.load()
    m, st = data["meta"], core.stats(data)
    full, brief = level == "full", level == "brief"
    out = [f"# {m.get('icon') or ''} {m['title']} ({slug})".replace("#  ", "# ")]
    if m.get("description"):
        out.append(m["description"])
    c = st["counts"]
    out.append(f"{st['percent']}% done (priority-weighted) · {st['total']} items: " + ", ".join(f"{v} {k}" for k, v in c.items() if v)
               + f" · {len(data.get('experiments', []))} experiments · {len(data.get('files', []))} files · {st['open_thoughts']} open thoughts")
    th = [t for t in data.get("thoughts", []) if not t.get("done")]
    if th:
        out.append("\n## Open thoughts (project rules and loose ends often live here)")
        out += [f"- {t['id']} {t['who']}, {t['at'][:10]}: " + (library._first_line(t["text"]) if brief else t["text"].replace("\n", "\n  ")) for t in th]

    def item(it):
        line = f"- {it['id']} [{it['priority']} {it['status']} {it.get('progress', 0)}%] {it['title']}" + (f" @{it['owner']}" if it.get("owner") else "") \
            + (f" · {it['category']}" if it.get("category") else "") + (f" · planned for {it['due']}" if it.get("due") else "")
        if brief:
            return line
        body = [line]
        for k in ("issue", "fix"):
            if it.get(k):
                body.append(f"  {k}: " + _cap(it[k], 1200 if full else 500).replace("\n", "\n  "))
        if it.get("notes"):
            n = it["notes"][-1]
            body.append(f"  last note ({n['who']}, {n['at'][:10]}): " + _cap(n["text"], 600).replace("\n", "\n  "))
        return "\n".join(body)
    out += map_md(data, brief)
    order = {"decide": 0, "doing": 1, "blocked": 2, "todo": 3}
    live = sorted((i for i in data["items"] if i["status"] in order), key=lambda i: (order[i["status"]], i["priority"], i["id"]))
    for label, sts in (("Waiting on the user's decision", ("decide",)), ("In progress and blocked", ("doing", "blocked")), ("To do", ("todo",))):
        xs = [i for i in live if i["status"] in sts]
        if xs:
            out.append(f"\n## {label} ({len(xs)})")
            out += [item(i) if sts != ("todo",) or i["priority"] == "P1" or full else f"- {i['id']} [{i['priority']}] {i['title']}" + (f" · planned for {i['due']}" if i.get("due") else "") for i in xs]
    done = [i for i in data["items"] if i["status"] == "done"]
    if done:
        out.append(f"\n## Done ({len(done)})")
        out.append(", ".join(f"{i['id']} {i['title']}" for i in done[-30:]) + (" …" if len(done) > 30 else ""))
    xs = data.get("experiments", [])
    if xs:
        out.append(f"\n## Experiments ({len(xs)})")
        for x in sorted(xs, key=lambda x: (["running", "planned", "done", "failed", "dropped"].index(x["status"]), x["id"])):
            out.append(f"- {x['id']} [{x['status']}{', ' + x['outcome'] if x.get('outcome') else ''}] {x['title']}"
                       + (f" (for {', '.join(x['related'])})" if x.get("related") else ""))
            if not brief:
                for k in ("problem", "results"):
                    if x.get(k):
                        out.append(f"  {k}: " + _cap(x[k], 800 if full else 300).replace("\n", "\n  "))
    fs = data.get("files", [])
    if fs:
        out.append(f"\n## Files and resources ({len(fs)}; read with `bb -p {slug} file-text F..`)")
        for f in sorted(fs, key=lambda f: (not f.get("pinned"), f["id"])):
            out.append(f"- {f['id']} {'★ ' if f.get('pinned') else ''}{f['kind']} · {f['title']}{_size(f)}"
                       + (f" #{' #'.join(f['tags'])}" if f.get("tags") else "") + (f" (for {', '.join(f['related'])})" if f.get("related") else ""))
            if f.get("description") and not brief:
                out.append("  " + _cap(f["description"], 600).replace("\n", "\n  "))
            if full and (f["kind"] == "doc" or (f.get("chars") and f["chars"] <= 6000 and not f.get("pages"))):
                t = _text_of(slug, f).strip()
                if t:
                    out.append("  ```\n" + _cap(t, 12000) + "\n  ```")
    out += drafts_md(slug, data, level)
    ps = [p for p in lib["papers"] if slug in p.get("projects", [])]
    if ps:
        tby = {t["id"]: t["title"] for t in lib.get("topics", [])}
        out.append(f"\n## Papers tagged to this project ({len(ps)}; `bb show P..` for the card, `bb find` to search them)")
        for p in ps:
            short = f"{p['short']}: " if p.get("short") and not p["title"].startswith(p["short"]) else ""
            main = (p.get("topics") or [""])[0]
            out.append(f"- {p['id']} {short}{p['title']} ({library._authors_short(p)} {p.get('year') or ''}) [{p.get('reading')}]"
                       + (f" · {main} {tby.get(main, '')}" if main else ""))
            cd = p.get("card") or {}
            if not brief and cd.get("tldr"):
                out.append("  " + cd["tldr"].replace("\n", " "))
            if full:
                for k in library.CARD_TEXT[1:]:
                    if cd.get(k):
                        out.append(f"  **{k}:** " + cd[k].replace("\n", "\n  "))
    ideas = [i for i in lib.get("ideas", []) if slug in i.get("projects", [])]
    if ideas:
        out.append(f"\n## Research ideas for this project ({len(ideas)})")
        for i in ideas:
            out.append(f"- {i['id']} [{i['status']}] {i['title']}" + (f" (builds on {', '.join(i['builds_on'])})" if i.get("builds_on") else ""))
            if not brief and i.get("pitch"):
                out.append("  " + (_cap(i["pitch"], 1500) if full else library._first_line(i["pitch"])).replace("\n", "\n  "))
    act = data.get("activity", [])[:12]
    if act and not brief:
        out.append("\n## Recent activity")
        out += [f"- {a['at'][:16]} {a['who']}: {a['text']}" + (f" ({a['item']})" if a.get("item") else "") for a in act]
    out.append(f"\nSearch it all: `bb -p {slug} search \"…\"` · details: `bb -p {slug} show ID` · whole library: `bb find \"…\"`.")
    return "\n".join(out) + "\n"


def drafts_md(slug, data, level="normal"):
    """The project's paper drafts: where each stands, where its source lives, its outline."""
    ds = data.get("drafts", [])
    if not ds:
        return []
    out = [f"\n## Paper drafts ({len(ds)}; `bb -p {slug} show D..`, read the source with `draft-text D.. FILE --lines 1-80`)"]
    for d in sorted(ds, key=lambda d: (not d.get("pinned"), d["id"])):
        good, bad = drafts.facts(d)
        out.append(f"- {d['id']} [{d['status']}] {d['title']}" + (f" · {d['venue']}" if d.get("venue") else "")
                   + (f" · deadline {d['deadline']}" if d.get("deadline") else "") + f" · {', '.join(good + bad)}")
        if level == "brief":
            continue
        if d.get("path"):
            out.append(f"  source folder (on the machine that syncs it): {d['path']}")
        if d.get("description"):
            out.append("  " + _cap(d["description"], 600).replace("\n", "\n  "))
        if d.get("versions"):
            o = [x for x in drafts.manifest(slug, d["id"])["outline"] if x["level"] <= (2 if level == "full" else 1)]
            out.append("  outline: " + " · ".join(f"{x['title']} ({x['file']}:{x['line']}, {x['words']}w)" for x in o))
    return out


def map_md(data, brief=False):
    """The research map as a nested list (questions, hypotheses, experiments, insights, directions); [] when empty."""
    if not data.get("nodes") and not any(r.get("parent") for r in core._all_records(data)):
        return []
    kids = core.map_tree(data)
    pr = core.map_progress(kids)
    out = ["\n## Research map (what is asked, tried, learned and opened up; `bb map` · nodes are M ids)"
           + (f"\n{pr}% of the mapped work is done." if pr is not None else "")]

    def tag(r):
        k = core.kind_of(r)
        st = r.get("status", "")
        if k == "experiment":
            return f"experiment {st}" + (f", {r['outcome']}" if r.get("outcome") else "")
        if k == "item":
            return f"item {st} {r.get('progress', 0)}%"
        if k in ("thought", "file"):
            return k
        return k if st == "open" or k in ("insight", "note") else f"{k}, {st}"

    def walk(pid, depth):
        for r in kids.get(pid, []):
            title = r.get("title") or library._first_line(r.get("text", ""))
            out.append(f"{'  ' * depth}- {r['id']} [{tag(r)}] {title}")
            if not brief and r.get("body"):
                out.append(f"{'  ' * depth}  " + _cap(library._first_line(r["body"]), 300))
            walk(r["id"], depth + 1)
    walk("", 0)
    return out


def _cap(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " …"
