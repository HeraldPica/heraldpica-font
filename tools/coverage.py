#!/usr/bin/env python3
"""Report which characters are covered by which font faces.

Coverage is asked per face. A character counts as covered when the face maps it
to a glyph other than ``.notdef``; a mapping to ``.notdef`` renders as a blank
box and is treated as a gap. With ``--uvs`` the report also records ideographic
variation sequences (``cmap`` format 14): which variation selectors each face
maps for a character.

Examples:
    python tools/coverage.py --font C:/Windows/Fonts/NotoSerifSC-VF.ttf \
        --codepoints 20000,2A6A5,31000

    python tools/coverage.py --font data/fonts/jigmo \
        --chars-file data/charset/lists/corpus-shisuoxinyu.txt \
        --uvs --json out/coverage-jigmo.json
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

try:  # imported as part of the tools package
    from .fontlib import Face, close_faces, font_files, load_faces
except ImportError:  # run as a plain script
    from fontlib import Face, close_faces, font_files, load_faces

SCHEMA_VERSION = "baisong-coverage-v2"

# Characters that are never useful in a font coverage report.
_SKIP_CATEGORIES = {"Cc", "Cs"}


def parse_codepoints(spec: str) -> list[int]:
    """Parse ``20000,2A6A5`` or ``4E00-4E0F`` or ``U+4E00`` into integers."""

    codepoints: list[int] = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        if "-" in item:
            left, right = item.split("-", 1)
            start = int(left.strip().removeprefix("U+").removeprefix("u+"), 16)
            end = int(right.strip().removeprefix("U+").removeprefix("u+"), 16)
            if end < start:
                raise ValueError(f"bad range {item!r}: end < start")
            codepoints.extend(range(start, end + 1))
        else:
            codepoints.append(int(item.removeprefix("U+").removeprefix("u+"), 16))
    return codepoints


def read_charset_file(path: Path) -> list[str]:
    """Read characters from a UTF-8 file.

    Blank lines and lines starting with ``#`` are comments; everything else is
    taken literally, one character per line being the normal convention.
    """

    chars: list[str] = []
    text = path.read_text(encoding="utf-8-sig")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        chars.extend(ch for ch in stripped if not ch.isspace())
    return chars


def collect_chars(args: argparse.Namespace) -> list[str]:
    chars: list[str] = []
    if args.text:
        chars.extend(args.text)
    for path in args.chars_file:
        chars.extend(read_charset_file(Path(path)))
    for spec in args.codepoints:
        chars.extend(chr(cp) for cp in parse_codepoints(spec))

    result: list[str] = []
    seen: set[str] = set()
    for char in chars:
        category = unicodedata.category(char)
        if category in _SKIP_CATEGORIES:
            continue
        if char.isspace() and not args.keep_space:
            continue
        if char in seen:
            continue
        seen.add(char)
        result.append(char)
    return result


def _codepoint(char: str) -> str:
    return f"U+{ord(char):04X}"


def build_report(faces: list[Face], chars: list[str], with_uvs: bool) -> dict:
    covered_by_any: set[str] = set()
    fonts: list[dict] = []
    for face in faces:
        covered = [char for char in chars if face.covers(ord(char))]
        missing = [char for char in chars if not face.covers(ord(char))]
        covered_by_any.update(covered)
        fonts.append(
            {
                "name": face.name,
                "path": str(face.path),
                "glyphs": face.glyphs,
                "cmapSize": len(face.cmap),
                "uvsSelectors": len({s for selectors in face.uvs.values() for s in selectors}),
                "uvsBases": len(face.uvs),
                "coveredCount": len(covered),
                "missingCount": len(missing),
                "missing": [_codepoint(char) for char in missing],
            }
        )

    characters: dict[str, dict] = {}
    for char in chars:
        codepoint = ord(char)
        coverers = [face.name for face in faces if face.covers(codepoint)]
        entry: dict = {"char": char, "coveredBy": coverers}
        if with_uvs:
            variants: dict[str, list[str]] = {}
            for face in faces:
                for selector in sorted(face.variants(codepoint)):
                    variants.setdefault(f"U+{selector:04X}", []).append(face.name)
            if variants:
                entry["variants"] = variants
        characters[_codepoint(char)] = entry

    covered_codes = {ord(char) for char in covered_by_any}
    uncovered = [_codepoint(char) for char in chars if ord(char) not in covered_codes]
    return {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "characterCount": len(chars),
        "fonts": fonts,
        "characters": characters,
        "uncovered": uncovered,
        "summary": {
            "coveredByAny": len(covered_by_any),
            "uncovered": len(uncovered),
        },
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Report which characters are covered by which font faces.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--font",
        action="append",
        default=[],
        metavar="PATH",
        help="font file or directory (repeatable; directories are expanded)",
    )
    parser.add_argument("--text", help="characters to check, given literally")
    parser.add_argument(
        "--chars-file",
        action="append",
        default=[],
        metavar="PATH",
        help="UTF-8 file whose non-space characters are checked (repeatable)",
    )
    parser.add_argument(
        "--codepoints",
        action="append",
        default=[],
        metavar="SPEC",
        help="comma-separated hex code points and ranges, e.g. 20000,2A6A5,4E00-4E0F",
    )
    parser.add_argument("--json", metavar="PATH", help="write the full report here")
    parser.add_argument("--uvs", action="store_true", help="include IVS (cmap format 14) support")
    parser.add_argument("--show-missing", action="store_true", help="also list missing characters")
    parser.add_argument(
        "--keep-space",
        action="store_true",
        help="keep whitespace characters (U+3000 etc.) instead of dropping them",
    )
    parser.add_argument("--quiet", action="store_true", help="suppress the per-face summary")
    parser.add_argument(
        "--fail-uncovered",
        action="store_true",
        help="exit with status 4 when at least one character is uncovered by every face",
    )
    args = parser.parse_args(argv)

    if not args.font:
        parser.error("at least one --font is required")
    try:
        chars = collect_chars(args)
    except ValueError as exc:
        parser.error(str(exc))
    if not chars:
        parser.error("no characters given; use --text, --chars-file or --codepoints")

    try:
        files = font_files(args.font)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not files:
        print("error: no font files found", file=sys.stderr)
        return 2

    faces = load_faces(files)
    if not faces:
        print("error: no readable font faces", file=sys.stderr)
        return 3

    try:
        report = build_report(faces, chars, args.uvs)
        if not args.quiet:
            for entry in report["fonts"]:
                print(
                    f"{entry['name']}: glyphs={entry['glyphs']} cmap={entry['cmapSize']} "
                    f"uvs={entry['uvsBases']} bases/{entry['uvsSelectors']} selectors "
                    f"covered={entry['coveredCount']}/{report['characterCount']}"
                )
                if args.show_missing and entry["missingCount"]:
                    print("  missing: " + " ".join(entry["missing"]))
            summary = report["summary"]
            print(
                f"distinct={report['characterCount']} "
                f"coveredByAny={summary['coveredByAny']} uncovered={summary['uncovered']}"
            )
            if args.show_missing and report["uncovered"]:
                lookup = {_codepoint(ch): ch for ch in chars}
                print(
                    "uncovered: "
                    + " ".join(f"{lookup[cp]}({cp})" for cp in report["uncovered"])
                )
    finally:
        close_faces(faces)

    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if not args.quiet:
            print(f"wrote {target}")

    if args.fail_uncovered and report["summary"]["uncovered"]:
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
