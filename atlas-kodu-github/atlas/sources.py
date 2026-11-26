"""Read source snapshots without importing or executing repository code."""
import ast
import hashlib
import io
import os
import posixpath
import re
import stat
import tokenize
import zipfile
from collections import Counter
from fnmatch import fnmatchcase
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

MAX_FILE = 768 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_FILES = 1200
MAX_ARCHIVE = 64 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", "__pycache__", "site-packages", "target", "dist", "build",
             "vendor", "coverage", "Pods", "DerivedData", "venv", "env", "bower_components"}
SKIP_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "uv.lock", "poetry.lock",
              "Cargo.lock", "composer.lock", "credentials.json", "id_rsa", "id_ed25519"}
BINARY = set("png jpg jpeg gif webp ico mov mp4 mp3 wav svgz zip gz tar pdf pyc mo woff woff2 ttf sqlite sqlite3 db p12 pfx pem key crt jar exe dll so wasm".split())
GROUPS = {
    "Python": {"py", "pyi", "pyw"},
    "Web": set("js jsx mjs cjs ts tsx mts cts html htm css scss vue svelte astro".split()),
    "Dane": set("json jsonl csv tsv geojson xml".split()),
    "Konfiguracja": set("yaml yml toml ini cfg properties gradle conf".split()),
    "Dokumentacja": set("md rst txt adoc".split()),
}
MARKER = '<meta name="generator" content="Atlas kodu v1">'

def category(path):
    p = PurePosixPath(path)
    if p.name.lower().startswith(("readme", "license", "licence", "changelog")):
        return "Dokumentacja"
    return next((g for g, exts in GROUPS.items() if p.suffix[1:].lower() in exts), "Inne")

def ignored(path, patterns):
    parts = path.split("/")
    name = parts[-1]
    return (any((p.startswith(".") and p != ".github") or p in SKIP_DIRS for p in parts)
            or name in SKIP_NAMES or name.endswith((".min.js", ".min.css", ".map"))
            or PurePosixPath(name).suffix[1:].lower() in BINARY
            or any(fnmatchcase(path, pattern) for pattern in patterns))

def decode(path, data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError:
            return None
    if b"\x00" in data:
        return None
    try:
        enc = tokenize.detect_encoding(io.BytesIO(data).readline)[0] if path.endswith(".py") else "utf-8-sig"
        value = data.decode(enc)
    except (UnicodeError, SyntaxError, LookupError):
        return None
    if any(ord(c) < 32 and c not in "\r\n\t\f" for c in value):
        return None
    return value.replace("\r\n", "\n").replace("\r", "\n")

def lines(text):
    # Exactly the same physical-line numbering as the offline reader.
    return text.removesuffix("\n").split("\n") if text else []

def source_hash(files):
    h = hashlib.sha256()
    for path in sorted(files):
        h.update(path.encode() + b"\0" + hashlib.sha256(files[path].encode()).digest())
    return h.hexdigest()

def local_entries(root, patterns, skip_paths, omitted):
    def fail(error):
        raise error
    for base, folders, names in os.walk(root, onerror=fail, followlinks=False):
        directory = Path(base)
        folders[:] = sorted(d for d in folders if not (directory / d).is_symlink()
                            and not ignored((directory / d).relative_to(root).as_posix(), patterns))
        for name in sorted(names):
            p = directory / name
            rel = p.relative_to(root).as_posix()
            if p in skip_paths or p.is_symlink() or ignored(rel, patterns):
                omitted["filtr"] += 1
                continue
            info = p.stat()
            if stat.S_ISREG(info.st_mode):
                yield rel, info.st_size, p.read_bytes

def zip_entries(archive, patterns, omitted):
    for member in sorted(archive.infolist(), key=lambda item: item.filename):
        parts = member.filename.split("/")
        if (member.is_dir() or len(parts) < 2 or any(p in ("", ".", "..") for p in parts)
                or "\\" in member.filename or stat.S_ISLNK(member.external_attr >> 16)):
            continue
        rel = "/".join(parts[1:])
        if ignored(rel, patterns):
            omitted["filtr"] += 1
            continue
        yield rel, member.file_size, lambda m=member: archive.read(m)

def github_id(source):
    url = urlsplit(source)
    match = re.fullmatch(r"/([\w.-]+)/([\w.-]+)/?", url.path, re.ASCII)
    if url.scheme != "https" or url.netloc.lower() != "github.com" or not match or url.query or url.fragment:
        raise ValueError("Podaj URL https://github.com/właściciel/repo lub lokalny katalog.")
    owner, repo = match.groups()
    repo = repo.removesuffix(".git")
    if any(part in {"", ".", ".."} for part in (owner, repo)):
        raise ValueError("Niepoprawna nazwa repozytorium.")
    return owner, repo

def download(owner, repo, ref):
    url = f"https://codeload.github.com/{owner}/{repo}/zip/{quote(ref, safe='')}"
    with urlopen(Request(url, headers={"User-Agent": "atlas-kodu/1"}), timeout=60) as response:
        data = response.read(MAX_ARCHIVE + 1)
    if len(data) > MAX_ARCHIVE:
        raise ValueError("Archiwum przekracza 64 MiB. Użyj lokalnego katalogu.")
    return io.BytesIO(data)

def collect(name, origin, entries, omitted):
    files, used = {}, 0
    for path, size, read in entries:
        if size > MAX_FILE:
            omitted["za duży plik"] += 1
            continue
        if len(files) >= MAX_FILES or used + size > MAX_TOTAL:
            omitted["limit mapy"] += 1
            continue
        data = read()
        text = decode(path, data)
        if text is None or (path.lower().endswith(".html") and MARKER in text[:1024]):
            omitted["binarny, kodowanie lub mapa"] += 1
            continue
        if path in files:
            raise ValueError(f"Powtórzona ścieżka: {path}")
        files[path] = text
        used += size
    if not files:
        raise ValueError("Brak plików tekstowych pasujących do zakresu.")
    return {"version": 1, "name": name, "origin": origin, "hash": source_hash(files),
            "files": files, "omitted": dict(omitted)}

def snapshot(source, ref=None, patterns=(), skip_paths=()):
    omitted = Counter()
    if "://" in source:
        owner, repo = github_id(source)
        with zipfile.ZipFile(download(owner, repo, ref or "HEAD")) as z:
            revision = z.comment.decode("ascii", errors="replace")
            origin = f"github.com/{owner}/{repo} · {revision or ref or 'HEAD'}"
            return collect(repo, origin, zip_entries(z, patterns, omitted), omitted)
    root = Path(source).expanduser().resolve(strict=True)
    if root.is_file() and root.suffix.lower() == ".zip" and not ref:
        if root.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Archiwum przekracza 64 MiB.")
        with zipfile.ZipFile(root) as archive:
            tops = {m.filename.split("/")[0] for m in archive.infolist()}
            if len(tops) != 1:
                raise ValueError("Oczekiwano jednego katalogu głównego w archiwum GitHuba.")
            name = tops.pop().removesuffix("-HEAD")
            revision = archive.comment.decode("ascii", errors="replace")[:80]
            return collect(name, "Archiwum ZIP · " + (revision or root.name),
                           zip_entries(archive, patterns, omitted), omitted)
    if not root.is_dir() or ref:
        raise ValueError("Źródło lokalne musi być katalogiem. --ref dotyczy GitHuba.")
    return collect(root.name, "Katalog lokalny", local_entries(root, patterns, skip_paths, omitted), omitted)

def python_imports(path, text, files):
    """Unambiguous repository-local module references in a flat or src layout."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return
    parent = PurePosixPath(path).parts[:-1]
    for item in ast.walk(tree):
        modules = []
        if isinstance(item, ast.Import):
            modules = [alias.name for alias in item.names]
        elif isinstance(item, ast.ImportFrom):
            if item.level > len(parent):
                continue
            prefix = parent[:len(parent) + 1 - item.level] if item.level else ()
            module = tuple(item.module.split(".")) if item.module else ()
            if module:
                modules = [".".join(prefix + module)]
            elif item.level:
                # 'from . import x' can resolve an attribute on the package.
                # Only the package itself is explicit.
                modules = [".".join(prefix)]
        for mod in modules:
            base = mod.replace(".", "/")
            roots = ("",) if isinstance(item, ast.ImportFrom) and item.level else ("", "src/")
            matches = {r + base + suffix for r in roots for suffix in (".py", "/__init__.py")
                       if r + base + suffix in files}
            if len(matches) == 1:
                yield matches.pop(), item.lineno, "import"

class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.has_base = False

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "base" and "href" in attr:
            self.has_base = True
        if tag == "script" and attr.get("src"):
            self.scripts.append((attr["src"], self.getpos()[0]))

# Deliberately recognize only an unambiguous static import header. Stop at the
# first other construct, so text inside functions, regexes and template strings
# can never be interpreted as an import statement.
JS_IDENT = r"[A-Za-z_$][A-Za-z_$0-9]*"
JS_NAMED = r"\{[A-Za-z0-9_$,\s]*\}"
JS_NAMESPACE = rf"\*\s+as\s+{JS_IDENT}"
JS_CLAUSE = rf"(?:{JS_IDENT}(?:\s*,\s*(?:{JS_NAMED}|{JS_NAMESPACE}))?|{JS_NAMED}|{JS_NAMESPACE})"
JS_IMPORT = re.compile(rf"""import\s*(?:{JS_CLAUSE}\s*from\s*)?(?P<q>['"])(?P<src>\.{{1,2}}/[\w./@-]+)(?P=q)[ \t]*(?:;|(?=\n|$))""")
JS_EXTERNAL = re.compile(rf"""import\s*(?:{JS_CLAUSE}\s*from\s*)?(?P<q>['"])[@\w./:-]+(?P=q)[ \t]*(?:;|(?=\n|$))""")
JS_TRIVIA = re.compile(r"""\s+|//[^\n]*|/\*[\s\S]*?\*/|(?:'use strict'|"use strict"|'use client'|"use client")[ \t]*;""")

def js_imports(path, text, files):
    offset = line = 0
    while offset < len(text):
        match = JS_TRIVIA.match(text, offset)
        if not match:
            match = JS_IMPORT.match(text, offset)
            if match:
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), match["src"]))
                if target in files:
                    yield target, line + 1, "import"
            else:
                match = JS_EXTERNAL.match(text, offset)
        if not match:
            break
        line += match.group().count("\n")
        offset = match.end()

def edges(snapshot):
    files = snapshot["files"]
    result = set()
    for path, text in files.items():
        if path.endswith(".py"):
            for target, line, kind in python_imports(path, text, files):
                result.add((path, target, line, kind))
        if path.endswith((".js", ".mjs", ".ts", ".jsx", ".tsx", ".mts")):
            for target, line, kind in js_imports(path, text, files):
                result.add((path, target, line, kind))
        if path.lower().endswith((".htm", ".html")):
            parser = Scripts()
            try:
                parser.feed(text)
                parser.close()
            except (ValueError, AssertionError):
                continue
            for src, line in parser.scripts:
                if parser.has_base or not re.fullmatch(r"[\w./-]+", src) or src.startswith("/"):
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), src))
                if target in files:
                    result.add((path, target, line, "script"))
    return [{"from": a, "to": b, "line": n, "kind": k} for a, b, n, k in sorted(result)]
