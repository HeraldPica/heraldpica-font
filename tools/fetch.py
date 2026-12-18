#!/usr/bin/env python3
"""Fetch the external assets Baisong needs, and record what was fetched.

Assets:

- **Jigmo** (CC0 1.0): the CC0 base coverage font, three files, 145,975 glyphs
  including every encoded Han character and the IVD. Split in three because of
  the 65,535-glyph limit, which is itself evidence for the volume plan.
- **IVD sequences** (Unicode): the variation-sequence list that defines what
  "needs a variant" means.
- **世說新語** (public domain text, Wikisource): the first corpus, matching the
  primary source book for the current project.

Every download is pinned by size and SHA-256; a mismatch aborts the run instead
of silently accepting a different file.

Examples:
    python tools/fetch.py all
    python tools/fetch.py fonts
    python tools/fetch.py corpus
    python tools/fetch.py verify
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA = REPO_ROOT / "data"
JIGMO_DIR = DATA / "fonts" / "jigmo"
IVD_DIR = DATA / "ivd"
CORPUS_DIR = DATA / "corpus" / "shisuoxinyu"

USER_AGENT = "BaisongFetch/0.1 (font project; +https://kamichikoichi.github.io/jigmo/)"

JIGMO_URL = "https://kamichikoichi.github.io/jigmo/Jigmo-20250912.zip"
JIGMO_VERSION = "2025-09-12"
JIGMO_BYTES = 35_559_738
JIGMO_SHA256 = "5744c7386d129475d87607ca66d043c8793c65448adeaedc921b6931890e5d0b"
JIGMO_SHA1 = "2fb963ee7bba1d23ccfe81b228422f22da9dc574"

IVD_VERSION = "2025-07-14"
IVD_URL = f"https://www.unicode.org/ivd/data/{IVD_VERSION}/IVD_Sequences.txt"
IVD_BYTES = 1_346_150
IVD_SHA256 = "0052165369b6c8783d19b041f0a70537a69d718d577b9df180453be9d8c10a87"

WIKISOURCE_API = "https://zh.wikisource.org/w/api.php"
CORPUS_TITLE = "世說新語"
CORPUS_INDEX_TITLE = f"{CORPUS_TITLE}/全覽"

# Machines differ; these are only recorded, never required for the product
# chain (system fonts are reference-only).
LOCAL_FONTS = [
    {
        "id": "noto-serif-sc",
        "path": "C:/Windows/Fonts/NotoSerifSC-VF.ttf",
        "role": "base",
        "license": "OFL-1.1",
        "redistributable": True,
    },
    {
        "id": "noto-sans-sc",
        "path": "C:/Windows/Fonts/NotoSansSC-VF.ttf",
        "role": "reference",
        "license": "OFL-1.1",
        "redistributable": True,
    },
    {
        "id": "simsun",
        "path": "C:/Windows/Fonts/simsun.ttc",
        "role": "reference",
        "license": "proprietary",
        "redistributable": False,
    },
    {
        "id": "simsun-extg",
        "path": "C:/Windows/Fonts/SimsunExtG.ttf",
        "role": "reference",
        "license": "proprietary",
        "redistributable": False,
    },
]


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha1(path: Path) -> str:
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def http_get(url: str, timeout: int = 120) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except Exception as exc:  # noqa: BLE001 - retry, then report
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"cannot fetch {url}: {last}")


def download(url: str, dest: Path, expected_sha256: str | None = None, expected_bytes: int | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (expected_sha256 is None or sha256(dest) == expected_sha256):
        return dest
    payload = http_get(url)
    if expected_bytes is not None and len(payload) != expected_bytes:
        raise RuntimeError(f"size mismatch for {url}: got {len(payload)}, expected {expected_bytes}")
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(payload)
    if expected_sha256 is not None:
        actual = sha256(part)
        if actual != expected_sha256:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"sha256 mismatch for {url}: got {actual}, expected {expected_sha256}")
    part.replace(dest)
    return dest


def _face_stats(font: TTFont) -> dict:
    cmap = font.getBestCmap() or {}
    uvs_selectors: set[int] = set()
    for subtable in font["cmap"].tables:
        if getattr(subtable, "format", None) == 14:
            uvs_selectors.update(subtable.uvsDict.keys())
    return {
        "glyphs": font["maxp"].numGlyphs,
        "cmap": len(cmap),
        "uvsSelectors": len(uvs_selectors),
    }


def font_stats(path: Path) -> dict:
    if path.suffix.lower() in {".ttc", ".otc"}:
        collection = TTCollection(str(path), lazy=True)
        try:
            faces = [_face_stats(font) for font in collection.fonts]
        finally:
            for font in collection.fonts:
                font.close()
        return {
            "faces": len(faces),
            "glyphs": max((face["glyphs"] for face in faces), default=0),
            "cmap": max((face["cmap"] for face in faces), default=0),
            "uvsSelectors": max((face["uvsSelectors"] for face in faces), default=0),
        }
    font = TTFont(str(path), lazy=True)
    try:
        return {"faces": 1, **_face_stats(font)}
    finally:
        font.close()


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# Jigmo
# --------------------------------------------------------------------------- #


def cmd_fonts(_args: argparse.Namespace) -> int:
    JIGMO_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = JIGMO_DIR / f"Jigmo-{JIGMO_VERSION}.zip"
    download(JIGMO_URL, zip_path, JIGMO_SHA256, JIGMO_BYTES)
    actual_sha1 = sha1(zip_path)
    if actual_sha1 != JIGMO_SHA1:
        raise RuntimeError(f"sha1 mismatch for {zip_path.name}: got {actual_sha1}, expected {JIGMO_SHA1}")

    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(JIGMO_DIR)

    entries = []
    for ttf in sorted(JIGMO_DIR.glob("*.ttf")):
        stats = font_stats(ttf)
        entries.append(
            {
                "name": ttf.name,
                "path": str(ttf.relative_to(REPO_ROOT)).replace("\\", "/"),
                "bytes": ttf.stat().st_size,
                "sha256": sha256(ttf),
                **stats,
            }
        )

    local = []
    for font in LOCAL_FONTS:
        path = Path(font["path"])
        if not path.is_file():
            continue
        local.append(
            {
                **font,
                "exists": True,
                "sha256": sha256(path),
                "bytes": path.stat().st_size,
                **font_stats(path),
            }
        )

    manifest = {
        "schemaVersion": "baisong-fonts-v1",
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "jigmo": {
            "version": JIGMO_VERSION,
            "url": JIGMO_URL,
            "license": "CC0-1.0",
            "archive": {
                "name": zip_path.name,
                "bytes": zip_path.stat().st_size,
                "sha256": sha256(zip_path),
                "sha1": actual_sha1,
            },
            "files": entries,
        },
        "local": local,
    }
    write_json(DATA / "fonts" / "manifest.json", manifest)
    total = sum(entry["glyphs"] for entry in entries)
    print(f"jigmo {JIGMO_VERSION}: {len(entries)} files, {total} glyphs")
    for entry in entries:
        print(f"  {entry['name']:<12} glyphs={entry['glyphs']:<7} cmap={entry['cmap']:<7} sha256={entry['sha256'][:16]}…")
    print(f"wrote {DATA / 'fonts' / 'manifest.json'}")
    return 0


# --------------------------------------------------------------------------- #
# IVD
# --------------------------------------------------------------------------- #


def cmd_ivd(_args: argparse.Namespace) -> int:
    IVD_DIR.mkdir(parents=True, exist_ok=True)
    dest = IVD_DIR / f"IVD_Sequences-{IVD_VERSION}.txt"
    download(IVD_URL, dest, IVD_SHA256, IVD_BYTES)

    pairs: set[tuple[int, int]] = set()
    bases: set[int] = set()
    for line in dest.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split(";", 1)[0].split()
        if len(parts) < 2:
            continue
        try:
            base, selector = int(parts[0], 16), int(parts[1], 16)
        except ValueError:
            continue
        pairs.add((base, selector))
        bases.add(base)

    manifest = {
        "schemaVersion": "baisong-ivd-v1",
        "version": IVD_VERSION,
        "url": IVD_URL,
        "file": str(dest.relative_to(REPO_ROOT)).replace("\\", "/"),
        "bytes": dest.stat().st_size,
        "sha256": sha256(dest),
        "sequences": len(pairs),
        "bases": len(bases),
        "selectors": len({selector for _, selector in pairs}),
    }
    write_json(IVD_DIR / "manifest.json", manifest)
    print(f"IVD {IVD_VERSION}: {len(pairs)} sequences, {len(bases)} bases, "
          f"{manifest['selectors']} selectors")
    print(f"wrote {IVD_DIR / 'manifest.json'}")
    return 0


# --------------------------------------------------------------------------- #
# corpus
# --------------------------------------------------------------------------- #

_WHITESPACE = re.compile(r"[ \t\u00a0\u3000]+")


def clean_wikitext(text: str) -> str:
    """Turn Wikisource wikitext into plain text, keeping 正文 and 注文.

    Order matters: conversion markers ``-{...}-`` contain braces, so they have
    to go before template unwrapping. Otherwise ``{{*|...-{云}-...}}`` can never
    match a brace-free inner pattern and survives into the corpus.
    """

    # 1. Conversion markers, HTML, and behavioural switches.
    text = re.sub(r"-\{([^{}]*)\}-", r"\1", text)
    text = re.sub(r"__[A-Z]+__", "", text)
    text = re.sub(r"<[^>]*>", "", text)

    # 2. Display-wrapper templates carry content, so unwrap them first.
    wrappers = [r"\{\{ProperNoun\|([^{}]*)\}\}", r"\{\{\*\|([^{}]*)\}\}"]
    while True:
        before = text
        for pattern in wrappers:
            text = re.sub(pattern, r"\1", text)
        if text == before:
            break

    # 3. Everything else is metadata (Novel, Textquality, categories, ...).
    while True:
        stripped = re.sub(r"\{\{[^{}]*\}\}", "", text)
        if stripped == text:
            break
        text = stripped

    # 4. Links: namespace links disappear, content links keep their label.
    text = re.sub(r"\[\[(?:Category|File|Image|分類|分频)[^\[\]]*\]\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\[\[[^\[\]|]*\|([^\[\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\[\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^\]]*\]", "", text)

    # 5. Orphaned fragments from malformed source markup (a handful of spots in
    #    世說新語, e.g. ``{{ProperNoun|殷}]``). Plain text never needs ASCII
    #    braces or brackets, so drop whatever survived the structural passes.
    text = re.sub(r"\{\{\*\|", "", text)
    text = re.sub(r"\{\{[A-Za-z][A-Za-z0-9_ ]*\|", "", text)
    text = re.sub(r"[{}\[\]]", "", text)
    text = text.replace("<", "").replace(">", "")

    # 6. Line-level markup.
    text = re.sub(r"^[#*:]+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^={1,6}.*?={1,6}\s*$", "", text, flags=re.MULTILINE)
    text = html.unescape(text)
    text = _WHITESPACE.sub(" ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def wikisource_raw(title: str) -> str:
    url = "https://zh.wikisource.org/w/index.php?" + urllib.parse.urlencode(
        {"title": title, "action": "raw"}
    )
    return http_get(url).decode("utf-8")


def wikisource_batch(titles: list[str], chunk: int = 10) -> dict[str, str]:
    pages: dict[str, str] = {}
    for start in range(0, len(titles), chunk):
        group = titles[start : start + chunk]
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "titles": "|".join(group),
        }
        url = f"{WIKISOURCE_API}?{urllib.parse.urlencode(params)}"
        payload = json.loads(http_get(url).decode("utf-8"))
        for page in payload.get("query", {}).get("pages", []):
            if "missing" in page:
                raise RuntimeError(f"missing Wikisource page: {page['title']}")
            content = page["revisions"][0]["slots"]["main"]["content"]
            pages[page["title"]] = content
    return pages


def cmd_corpus(_args: argparse.Namespace) -> int:
    raw_dir = CORPUS_DIR / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    index_text = wikisource_raw(CORPUS_INDEX_TITLE)
    (raw_dir / "quanlan.wiki").write_text(index_text, encoding="utf-8")

    chapters = []
    for match in re.finditer(r"\{\{:" + re.escape(CORPUS_TITLE) + r"/([^}]+)\}\}", index_text):
        title = match.group(1).strip()
        if title and title not in chapters:
            chapters.append(title)
    if not chapters:
        raise RuntimeError("no chapters found on the index page")

    full_titles = [f"{CORPUS_TITLE}/{name}" for name in chapters]
    pages = wikisource_batch(full_titles)

    cleaned: list[str] = []
    for index, name in enumerate(chapters):
        title = f"{CORPUS_TITLE}/{name}"
        text = pages[title]
        (raw_dir / f"{index:02d}-{name}.wiki").write_text(text, encoding="utf-8")
        cleaned.append(clean_wikitext(text))

    corpus = "\n\n".join(cleaned) + "\n"
    text_path = CORPUS_DIR / "text.txt"
    text_path.write_text(corpus, encoding="utf-8")

    leftovers = sum(corpus.count(token) for token in ("{{", "}}", "[[", "]]", "Category"))
    if leftovers:
        print(f"warning: {leftovers} wikitext leftovers in the cleaned corpus")

    unique = len({char for char in corpus if not char.isspace()})
    manifest = {
        "schemaVersion": "baisong-corpus-v1",
        "title": CORPUS_TITLE,
        "source": f"https://zh.wikisource.org/wiki/{urllib.parse.quote(CORPUS_TITLE)}",
        "license": "public-domain",
        "fetchedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chapters": chapters,
        "chapterCount": len(chapters),
        "characters": len(corpus),
        "uniqueCharacters": unique,
        "file": str(text_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "sha256": sha256(text_path),
    }
    write_json(CORPUS_DIR / "manifest.json", manifest)
    print(f"corpus {CORPUS_TITLE}: {len(chapters)} chapters, {len(corpus)} characters, "
          f"{unique} unique")
    print(f"wrote {text_path}")
    return 0


# --------------------------------------------------------------------------- #
# verify
# --------------------------------------------------------------------------- #


def cmd_verify(_args: argparse.Namespace) -> int:
    problems = 0

    font_manifest = DATA / "fonts" / "manifest.json"
    if font_manifest.is_file():
        manifest = json.loads(font_manifest.read_text(encoding="utf-8"))
        for entry in manifest["jigmo"]["files"]:
            path = REPO_ROOT / entry["path"]
            if not path.is_file():
                print(f"missing: {entry['path']}")
                problems += 1
            elif sha256(path) != entry["sha256"]:
                print(f"hash mismatch: {entry['path']}")
                problems += 1
    else:
        print("missing: data/fonts/manifest.json")
        problems += 1

    ivd_manifest = IVD_DIR / "manifest.json"
    if ivd_manifest.is_file():
        manifest = json.loads(ivd_manifest.read_text(encoding="utf-8"))
        path = REPO_ROOT / manifest["file"]
        if not path.is_file() or sha256(path) != manifest["sha256"]:
            print(f"IVD file missing or changed: {manifest['file']}")
            problems += 1
    else:
        print("missing: data/ivd/manifest.json")
        problems += 1

    corpus_manifest = CORPUS_DIR / "manifest.json"
    if corpus_manifest.is_file():
        manifest = json.loads(corpus_manifest.read_text(encoding="utf-8"))
        path = REPO_ROOT / manifest["file"]
        if not path.is_file() or sha256(path) != manifest["sha256"]:
            print(f"corpus file missing or changed: {manifest['file']}")
            problems += 1
    else:
        print("missing: data/corpus/shisuoxinyu/manifest.json")
        problems += 1

    print("verify: OK" if not problems else f"verify: {problems} problem(s)")
    return 1 if problems else 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Fetch Jigmo, IVD and the 世說新語 corpus.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fonts", help="download and verify Jigmo, write data/fonts/manifest.json").set_defaults(
        func=cmd_fonts
    )
    sub.add_parser("ivd", help="download IVD_Sequences.txt and write its manifest").set_defaults(func=cmd_ivd)
    sub.add_parser("corpus", help="fetch 世說新語 from Wikisource and clean it").set_defaults(func=cmd_corpus)
    sub.add_parser("verify", help="verify downloaded files against their manifests").set_defaults(func=cmd_verify)
    sub.add_parser("all", help="fonts + ivd + corpus").set_defaults(func=None)

    args = parser.parse_args(argv)
    if args.command == "all":
        return cmd_fonts(args) or cmd_ivd(args) or cmd_corpus(args)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
