#!/usr/bin/env python3
"""P0 gap analysis: classify target characters by coverage and variant need.

Classes are defined relative to a
*base font* (the face that supplies structure, e.g. Noto Serif SC) and a set of
*coverage fonts* (CC0 fallbacks, i.e. Jigmo):

- ``covered``: the base font has a real glyph.
- ``A1``: encoded, the base font does not cover it, but a fallback does.
  The character can be displayed today; the product glyph still has to be
  drawn (re-drawn for style, or generated).
- ``A2``: encoded but no available font covers it. A true gap.
- ``C``: not encoded at all (PUA or unassigned). It needs a PUA slot or a
  Unicode proposal before it can be shipped.

IVD is an orthogonal axis: a character can be covered *and* have registered
variation sequences. The report therefore tracks ``needsVariant`` separately
from the primary class.

Examples:
    python tools/gap.py --charset data/charset/lists/corpus-shisuoxinyu.txt \
        --base-font C:/Windows/Fonts/NotoSerifSC-VF.ttf \
        --coverage-font data/fonts/jigmo \
        --ivd data/ivd/IVD_Sequences-2025-07-14.txt \
        --json reports/gap-corpus.json --markdown reports/gap-corpus.md
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:  # imported as part of the tools package
    from .charset import read_charset
    from .fontlib import Face, close_faces, load_faces
    from .unicode_ranges import DEFAULT_RANGES_PATH, block_of, load_ranges
except ImportError:  # run as a plain script
    from charset import read_charset
    from fontlib import Face, close_faces, load_faces
    from unicode_ranges import DEFAULT_RANGES_PATH, block_of, load_ranges

SCHEMA_VERSION = "baisong-gap-v1"

CLASS_LABELS = {
    "covered": "底字体已覆盖",
    "A1": "有编码无底字形（有回退）",
    "A2": "有编码无任何字形",
    "C": "无编码（PUA/未分配）",
}


def parse_ivd(path: str | Path) -> dict[int, set[int]]:
    """Parse ``IVD_Sequences.txt`` into ``{base_codepoint: {variation_selectors}}``."""

    sequences: dict[int, set[int]] = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        head = stripped.split(";", 1)[0].strip()
        parts = head.split()
        if len(parts) < 2:
            continue
        try:
            base = int(parts[0].removeprefix("U+"), 16)
            selector = int(parts[1].removeprefix("U+"), 16)
        except ValueError:
            continue
        sequences.setdefault(base, set()).add(selector)
    return sequences


def is_assigned(codepoint: int, blocks) -> bool:
    """True when Unicode itself encodes the code point.

    Private-use (``Co``) and surrogate (``Cs``) code points are *not* encoded
    characters for this analysis: a PUA glyph has to be invented, which is the
    C class, not a covered character.
    """

    if block_of(codepoint, blocks) is not None:
        return True
    try:
        return unicodedata.category(chr(codepoint)) not in {"Cn", "Co", "Cs"}
    except ValueError:
        return False


def _faces_cover(faces: list[Face], codepoint: int) -> list[str]:
    return [face.name for face in faces if face.covers(codepoint)]


def classify(
    chars: list[str],
    base_faces: list[Face],
    coverage_faces: list[Face],
    ivd: dict[int, set[int]],
    blocks,
    list_limit: int,
) -> dict:
    counts: Counter[str] = Counter()
    by_block: dict[str, Counter[str]] = {}
    classes: dict[str, list[dict]] = {"A1": [], "A2": [], "C": []}
    variants: list[dict] = []
    variant_stats: Counter[str] = Counter({"needsVariant": 0, "variantInBase": 0, "variantInAny": 0})

    for char in chars:
        codepoint = ord(char)
        block = block_of(codepoint, blocks)
        block_name = block.name if block else "other"
        assigned = is_assigned(codepoint, blocks)
        base_coverers = _faces_cover(base_faces, codepoint)
        fallback_coverers = _faces_cover(coverage_faces, codepoint)

        if not assigned:
            klass = "C"
        elif base_coverers:
            klass = "covered"
        elif fallback_coverers:
            klass = "A1"
        else:
            klass = "A2"

        counts[klass] += 1
        counts["total"] += 1
        by_block.setdefault(block_name, Counter())[klass] += 1

        if klass in classes and list_limit and len(classes[klass]) >= list_limit:
            counts[f"{klass}Truncated"] += 1
        elif klass in classes:
            classes[klass].append({"cp": f"U+{codepoint:04X}", "char": char})

        if codepoint in ivd:
            selectors = sorted(ivd[codepoint])
            base_variants = set().union(*(face.variants(codepoint) for face in base_faces)) if base_faces else set()
            all_faces = base_faces + coverage_faces
            any_variants = set().union(*(face.variants(codepoint) for face in all_faces)) if all_faces else set()
            variant_stats["needsVariant"] += 1
            if base_variants & set(selectors):
                variant_stats["variantInBase"] += 1
            if any_variants & set(selectors):
                variant_stats["variantInAny"] += 1
            if len(variants) < list_limit or not list_limit:
                variants.append(
                    {
                        "cp": f"U+{codepoint:04X}",
                        "char": char,
                        "selectors": [f"U+{selector:04X}" for selector in selectors],
                        "baseSupport": sorted(f"U+{selector:04X}" for selector in base_variants & set(selectors)),
                        "anySupport": sorted(f"U+{selector:04X}" for selector in any_variants & set(selectors)),
                    }
                )

    counts["variantSequences"] = sum(len(ivd[ord(char)]) for char in chars if ord(char) in ivd)
    return {
        "counts": dict(counts),
        "byBlock": {name: dict(counter) for name, counter in sorted(by_block.items())},
        "classes": classes,
        "variants": variants,
        "variantStats": dict(variant_stats),
    }


def render_markdown(result: dict, meta: dict) -> str:
    counts = result["counts"]
    total = counts.get("total", 0) or 1
    lines = [
        "# P0 缺口盘点（自动生成）",
        "",
        f"- 生成时间：{meta['generatedAt']}",
        f"- 字表：{', '.join(meta['charsets'])}",
        f"- 底字体：{', '.join(meta['baseFonts']) or '（未指定）'}",
        f"- 回退字体：{', '.join(meta['coverageFonts']) or '（未指定）'}",
        f"- IVD：{meta.get('ivd') or '（未加载）'}",
        "",
        "## 分类",
        "",
        "| 类 | 含义 | 字数 | 占比 |",
        "|---|---|---:|---:|",
    ]
    for key in ("covered", "A1", "A2", "C"):
        count = counts.get(key, 0)
        lines.append(f"| {key} | {CLASS_LABELS[key]} | {count} | {count / total:.1%} |")
    lines.extend(
        [
            "",
            "## 异体（IVD）",
            "",
            f"- 字表中存在 IVD 变体序列的字：{result['variantStats'].get('needsVariant', 0)}",
            f"- 其中底字体支持至少一个序列：{result['variantStats'].get('variantInBase', 0)}",
            f"- 其中任一字体支持至少一个序列：{result['variantStats'].get('variantInAny', 0)}",
            "",
            "## 按 Unicode 区",
            "",
            "| 区 | 合计 | 覆盖 | A1 | A2 | C |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for name, counter in result["byBlock"].items():
        lines.append(
            f"| {name} | {sum(counter.values())} | {counter.get('covered', 0)} | "
            f"{counter.get('A1', 0)} | {counter.get('A2', 0)} | {counter.get('C', 0)} |"
        )
    for key in ("A1", "A2", "C"):
        sample = result["classes"].get(key, [])
        if sample:
            chars = "".join(entry["char"] for entry in sample[:80])
            lines.extend(["", f"### {key} 示例（前 {min(80, len(sample))} 个）", "", chars])
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="P0 gap analysis for Baisong charsets.")
    parser.add_argument("--charset", action="append", required=True, help="charset list (repeatable)")
    parser.add_argument("--base-font", action="append", default=[], help="base font file or directory")
    parser.add_argument("--coverage-font", action="append", default=[], help="fallback font file or directory")
    parser.add_argument("--ivd", help="IVD_Sequences.txt")
    parser.add_argument("--json", help="write the machine-readable report here")
    parser.add_argument("--markdown", help="write the auto-generated summary here")
    parser.add_argument("--ranges-file", default=str(DEFAULT_RANGES_PATH), help=argparse.SUPPRESS)
    parser.add_argument(
        "--list-limit",
        type=int,
        default=1000,
        metavar="N",
        help="store at most N characters per class list (0 = unlimited)",
    )
    args = parser.parse_args(argv)

    blocks = load_ranges(args.ranges_file)
    chars: list[str] = []
    seen: set[str] = set()
    charset_stats: list[dict] = []
    for raw in args.charset:
        loaded = read_charset(raw)
        charset_stats.append({"path": raw, "count": len(loaded)})
        for char in loaded:
            if char not in seen:
                seen.add(char)
                chars.append(char)

    base_faces = load_faces(args.base_font) if args.base_font else []
    coverage_faces = load_faces(args.coverage_font) if args.coverage_font else []
    if not base_faces and not coverage_faces:
        print("error: give at least one --base-font or --coverage-font", file=sys.stderr)
        return 2

    try:
        if args.ivd:
            ivd = parse_ivd(args.ivd)
        else:
            ivd = {}
        result = classify(chars, base_faces, coverage_faces, ivd, blocks, args.list_limit)
    finally:
        close_faces(base_faces + coverage_faces)

    counts = result["counts"]
    total = counts.get("total", 0)
    ivd_desc = f"{args.ivd} ({len(ivd)} bases, {counts.get('variantSequences', 0)} sequences in set)" if args.ivd else None
    meta = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "charsets": [f"{entry['path']} ({entry['count']})" for entry in charset_stats],
        "baseFonts": [face.name for face in base_faces],
        "coverageFonts": [face.name for face in coverage_faces],
        "ivd": ivd_desc,
    }
    report = {
        "schemaVersion": SCHEMA_VERSION,
        **meta,
        "charsets": charset_stats,
        "fonts": {
            "base": [{"name": face.name, "path": str(face.path)} for face in base_faces],
            "coverage": [{"name": face.name, "path": str(face.path)} for face in coverage_faces],
        },
        "counts": counts,
        "variantStats": result["variantStats"],
        "byBlock": result["byBlock"],
        "classes": result["classes"],
        "variants": result["variants"],
    }

    print(f"characters={total}")
    for key in ("covered", "A1", "A2", "C"):
        print(f"  {key:<8} {counts.get(key, 0)}")
    print(f"  IVD      needsVariant={result['variantStats'].get('needsVariant', 0)} "
          f"baseSupports={result['variantStats'].get('variantInBase', 0)}")
    for name, counter in result["byBlock"].items():
        print(f"  {name:<8} total={sum(counter.values())} covered={counter.get('covered', 0)} "
              f"A1={counter.get('A1', 0)} A2={counter.get('A2', 0)} C={counter.get('C', 0)}")

    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {target}")
    if args.markdown:
        target = Path(args.markdown)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_markdown(result, meta), encoding="utf-8")
        print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
