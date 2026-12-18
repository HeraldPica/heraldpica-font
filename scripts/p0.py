#!/usr/bin/env python3
"""Rebuild every P0 artifact from scratch and run the test suite.

    python scripts/p0.py

Requires Python 3.11+ with fontTools and pytest installed
(``python -m pip install -r requirements.txt -r requirements-dev.txt``).

Font paths default to the Windows system fonts used for the P0 report; pass
``--base-font`` / ``--reference-font`` to point at a different machine.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

DEFAULT_BASE_FONT = "C:/Windows/Fonts/NotoSerifSC-VF.ttf"
DEFAULT_REFERENCE_FONTS = [
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/SimsunExtG.ttf",
]


def run(label: str, command: list[str]) -> None:
    print(f"== {label} ==", flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild all P0 artifacts.")
    parser.add_argument("--base-font", default=DEFAULT_BASE_FONT, help="structure/base font file")
    parser.add_argument(
        "--reference-font",
        action="append",
        default=None,
        help="coverage-report reference font (repeatable; missing files are skipped)",
    )
    args = parser.parse_args(argv)

    base_font = Path(args.base_font)
    if not base_font.is_file():
        print(f"error: base font not found: {base_font}", file=sys.stderr)
        print("pass --base-font with a path to a CJK font (Noto Serif SC recommended)")
        return 2

    reference_fonts = args.reference_font or DEFAULT_REFERENCE_FONTS
    reference_fonts = [path for path in reference_fonts if Path(path).is_file()]

    coverage_fonts: list[str] = ["--font", "data/fonts/jigmo", "--font", str(base_font)]
    for path in reference_fonts:
        coverage_fonts.extend(["--font", path])

    run("1/6 fetch Jigmo, IVD and the corpus", [PY, "tools/fetch.py", "all"])
    run(
        "2/6 build charset lists",
        [
            PY, "tools/charset.py", "build",
            "--input", "data/corpus/shisuoxinyu/text.txt",
            "--out", "data/charset/lists/corpus-shisuoxinyu.txt",
            "--name", "世說新語 正文+注文",
        ],
    )
    run(
        "2/6 build charset lists (Han only)",
        [
            PY, "tools/charset.py", "build",
            "--input", "data/corpus/shisuoxinyu/text.txt",
            "--out", "data/charset/lists/corpus-shisuoxinyu-han.txt",
            "--han-only", "--name", "世說新語 Han only",
        ],
    )
    run(
        "2/6 build charset lists (Unicode)",
        [
            PY, "tools/charset.py", "ranges",
            "--ranges", "URO,ExtA,ExtB,ExtC,ExtD,ExtE,ExtF,ExtG,ExtH,ExtI,ExtJ",
            "--out", "data/charset/lists/unicode-han.txt",
        ],
    )
    run(
        "2/6 build charset lists (compat)",
        [
            PY, "tools/charset.py", "ranges",
            "--ranges", "Compat,CompatB,CompatSupp",
            "--out", "data/charset/lists/unicode-compat.txt",
        ],
    )
    run(
        "3/6 coverage of the corpus",
        [
            PY, "tools/coverage.py",
            *coverage_fonts,
            "--chars-file", "data/charset/lists/corpus-shisuoxinyu.txt",
            "--uvs",
            "--json", "reports/coverage-corpus.json",
        ],
    )
    run(
        "4/6 gap analysis (corpus)",
        [
            PY, "tools/gap.py",
            "--charset", "data/charset/lists/corpus-shisuoxinyu.txt",
            "--base-font", str(base_font),
            "--coverage-font", "data/fonts/jigmo",
            "--ivd", "data/ivd/IVD_Sequences-2025-07-14.txt",
            "--json", "reports/gap-corpus.json",
            "--markdown", "reports/gap-corpus.md",
        ],
    )
    run(
        "4/6 gap analysis (full Unicode)",
        [
            PY, "tools/gap.py",
            "--charset", "data/charset/lists/unicode-han.txt",
            "--charset", "data/charset/lists/unicode-compat.txt",
            "--base-font", str(base_font),
            "--coverage-font", "data/fonts/jigmo",
            "--ivd", "data/ivd/IVD_Sequences-2025-07-14.txt",
            "--json", "reports/gap-unicode.json",
            "--markdown", "reports/gap-unicode.md",
            "--list-limit", "200",
        ],
    )
    run("5/6 volume budgets", [PY, "tools/volumes.py", "--json", "reports/volumes.json"])
    run("6/6 tests", [PY, "-m", "pytest", "-q"])
    print("P0 artifacts rebuilt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
