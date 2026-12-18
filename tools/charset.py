#!/usr/bin/env python3
"""Build and inspect Baisong character lists.

A *charset list* is a UTF-8 text file with one character per line. Blank lines
and lines starting with ``#`` are comments. Lists are the unit that every other
tool consumes: coverage, gap analysis and font builds all take lists.

Subcommands:
    build    text files -> unique characters (optionally Han-only)
    ranges   Unicode block names -> every code point in those blocks
    stats    count a list by Unicode block
    check    sanity checks: duplicates, unassigned code points, PUA, blanks

Examples:
    python tools/charset.py ranges --ranges URO,ExtA --out data/charset/lists/vol1.txt
    python tools/charset.py build --input data/corpus/shisuoxinyu/text.txt \
        --out data/charset/lists/corpus-shisuoxinyu.txt --han-only
    python tools/charset.py stats --file data/charset/lists/corpus-shisuoxinyu.txt
"""

from __future__ import annotations

import argparse
import sys
import unicodedata
from collections import Counter
from pathlib import Path

try:  # imported as part of the tools package
    from .unicode_ranges import DEFAULT_RANGES_PATH, RangeBlock, block_of, iter_codepoints, load_ranges
except ImportError:  # run as a plain script
    from unicode_ranges import DEFAULT_RANGES_PATH, RangeBlock, block_of, iter_codepoints, load_ranges

COMMENT_PREFIX = "#"


def read_charset(path: str | Path) -> list[str]:
    """Read a charset list; returns characters in file order, comments removed."""

    chars: list[str] = []
    text = Path(path).read_text(encoding="utf-8-sig")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(COMMENT_PREFIX):
            continue
        chars.extend(ch for ch in stripped if not ch.isspace())
    return chars


def write_charset(path: str | Path, chars: list[str], header: str | None = None) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if header:
        lines.extend(f"# {line}" if line else "#" for line in header.splitlines())
    lines.extend(chars)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def _cmd_build(args: argparse.Namespace) -> int:
    counts: Counter[str] = Counter()
    for raw in args.input:
        path = Path(raw)
        if not path.is_file():
            print(f"error: not a file: {raw}", file=sys.stderr)
            return 2
        counts.update(path.read_text(encoding="utf-8-sig"))

    chars = [
        char
        for char, _count in counts.items()
        if not char.isspace() and unicodedata.category(char) not in {"Cc", "Cs"}
    ]
    if args.han_only:
        blocks = load_ranges(args.ranges)
        chars = [char for char in chars if block_of(ord(char), blocks) is not None]
    if args.by_frequency:
        chars.sort(key=lambda char: (-counts[char], ord(char)))
    else:
        chars.sort(key=ord)

    header = (
        f"charset: {args.name or 'built'}\n"
        f"source: {', '.join(args.input)}\n"
        f"characters: {len(chars)}"
    )
    target = write_charset(args.out, chars, header)
    print(f"wrote {target} ({len(chars)} characters)")
    return 0


def _cmd_ranges(args: argparse.Namespace) -> int:
    blocks = load_ranges(args.ranges_file)
    names = [name.strip() for name in args.ranges.split(",") if name.strip()]
    try:
        codepoints = iter_codepoints(names, blocks)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    chars = [chr(cp) for cp in codepoints]
    total = sum(blocks[name].count for name in names)
    header = (
        f"charset: {'+'.join(names)}\n"
        f"unicode: {Path(args.ranges_file).name}\n"
        f"characters: {total}"
    )
    target = write_charset(args.out, chars, header)
    print(f"wrote {target} ({len(chars)} characters from {', '.join(names)})")
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    blocks = load_ranges(args.ranges_file)
    chars = read_charset(args.file)
    if not chars:
        print("error: empty charset", file=sys.stderr)
        return 2
    by_block: Counter[str] = Counter()
    unassigned: list[int] = []
    pua: list[int] = []
    non_han: Counter[str] = Counter()
    for char in chars:
        codepoint = ord(char)
        block = block_of(codepoint, blocks)
        if block is not None:
            by_block[block.name] += 1
            continue
        if unicodedata.category(char) == "Cn":
            unassigned.append(codepoint)
        elif 0xE000 <= codepoint <= 0xF8FF or 0xF0000 <= codepoint <= 0x10FFFD:
            pua.append(codepoint)
        else:
            non_han[unicodedata.category(char)] += 1

    print(f"file: {args.file}")
    print(f"characters: {len(chars)}")
    for name, count in sorted(by_block.items(), key=lambda item: blocks[item[0]].start):
        print(f"  {name:<10} {blocks[name].label:<44} {count}")
    if non_han:
        categories = ", ".join(f"{cat}:{count}" for cat, count in sorted(non_han.items()))
        print(f"  non-Han    {categories}")
    print(f"  unassigned {len(unassigned)}")
    print(f"  PUA        {len(pua)}")
    if unassigned and args.show:
        print("  unassigned code points: " + " ".join(f"U+{cp:04X}" for cp in unassigned[: args.show]))
    if pua and args.show:
        print("  PUA code points: " + " ".join(f"U+{cp:04X}" for cp in pua[: args.show]))
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    blocks = load_ranges(args.ranges_file)
    raw = Path(args.file).read_text(encoding="utf-8-sig")
    problems = 0
    seen: Counter[str] = Counter()
    for line_number, line in enumerate(raw.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(COMMENT_PREFIX):
            continue
        if len(stripped) != 1:
            print(f"{args.file}:{line_number}: expected one character, got {len(stripped)}")
            problems += 1
        for char in stripped:
            seen[char] += 1
            codepoint = ord(char)
            if block_of(codepoint, blocks) is None and unicodedata.category(char) == "Cn":
                print(f"{args.file}:{line_number}: unassigned code point U+{codepoint:04X}")
                problems += 1
    duplicates = [(char, count) for char, count in seen.items() if count > 1]
    if duplicates:
        print(f"{args.file}: {len(duplicates)} duplicate character(s)")
        problems += len(duplicates)
    print(f"{args.file}: {len(seen)} distinct characters, {problems} problem(s)")
    return 1 if problems else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build and inspect Baisong character lists.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="extract unique characters from text files")
    build.add_argument("--input", action="append", required=True, help="UTF-8 text file (repeatable)")
    build.add_argument("--out", required=True, help="output charset list")
    build.add_argument("--name", help="label written into the list header")
    build.add_argument("--han-only", action="store_true", help="keep only code points inside Han blocks")
    build.add_argument(
        "--by-frequency",
        action="store_true",
        help="sort by descending frequency instead of code point",
    )
    build.add_argument("--ranges", default=str(DEFAULT_RANGES_PATH), help=argparse.SUPPRESS)
    build.set_defaults(func=_cmd_build)

    ranges = sub.add_parser("ranges", help="write every code point of the given blocks")
    ranges.add_argument("--ranges", required=True, help="comma-separated block names, e.g. URO,ExtA")
    ranges.add_argument("--out", required=True, help="output charset list")
    ranges.add_argument("--ranges-file", default=str(DEFAULT_RANGES_PATH), help=argparse.SUPPRESS)
    ranges.set_defaults(func=_cmd_ranges)

    stats = sub.add_parser("stats", help="count a list by Unicode block")
    stats.add_argument("--file", required=True, help="charset list")
    stats.add_argument("--ranges-file", default=str(DEFAULT_RANGES_PATH), help=argparse.SUPPRESS)
    stats.add_argument("--show", type=int, default=0, metavar="N", help="print up to N problematic code points")
    stats.set_defaults(func=_cmd_stats)

    check = sub.add_parser("check", help="sanity-check a list")
    check.add_argument("--file", required=True, help="charset list")
    check.add_argument("--ranges-file", default=str(DEFAULT_RANGES_PATH), help=argparse.SUPPRESS)
    check.set_defaults(func=_cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
