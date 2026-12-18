#!/usr/bin/env python3
"""Check the per-volume glyph budget against the hard 65,535 glyph limit.

``maxp.numGlyphs`` is a uint16 field, so a font file cannot hold more than
65,535 glyphs no matter what. The volume plan in ``configs/volumes.json`` assigns
Unicode blocks and a fixed overhead (ASCII, punctuation, vertical forms) to each
volume; this tool sums the budget and reports the headroom.

Examples:
    python tools/volumes.py
    python tools/volumes.py --json reports/volumes.json
    python tools/volumes.py --font out/Baisong-v2.otf --volume v2
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:  # imported as part of the tools package
    from .fontlib import close_faces, load_faces
    from .unicode_ranges import DEFAULT_RANGES_PATH, REPO_ROOT, load_payload, load_ranges
except ImportError:  # run as a plain script
    from fontlib import close_faces, load_faces
    from unicode_ranges import DEFAULT_RANGES_PATH, REPO_ROOT, load_payload, load_ranges

DEFAULT_VOLUMES_PATH = REPO_ROOT / "configs" / "volumes.json"


def load_volumes(path: str | Path | None = None) -> dict:
    source = Path(path) if path is not None else DEFAULT_VOLUMES_PATH
    return json.loads(source.read_text(encoding="utf-8"))


def compute(volumes_config: dict, blocks, ivd_sequences: int) -> list[dict]:
    max_glyphs = volumes_config["maxGlyphsPerFont"]
    rows: list[dict] = []
    for volume in volumes_config["volumes"]:
        range_count = 0
        missing = [name for name in volume["ranges"] if name not in blocks]
        if missing:
            raise KeyError(f"volume {volume['id']} refers to unknown ranges: {', '.join(missing)}")
        for name in volume["ranges"]:
            range_count += blocks[name].count
        overhead = sum(volume.get("overhead", {}).values())
        ivd_count = ivd_sequences if volume.get("ivd") else 0
        total = range_count + overhead + ivd_count
        headroom = max_glyphs - total
        rows.append(
            {
                "id": volume["id"],
                "title": volume["title"],
                "family": volume.get("family", ""),
                "ranges": volume["ranges"],
                "rangeCount": range_count,
                "overhead": overhead,
                "ivd": ivd_count,
                "total": total,
                "maxGlyphs": max_glyphs,
                "headroom": headroom,
                "usedPercent": round(total / max_glyphs * 100, 1),
                "ok": total <= max_glyphs,
            }
        )
    return rows


def render_table(rows: list[dict]) -> str:
    lines = [
        f"{'卷':<6}{'名称':<24}{'码位':>7}{'附加':>6}{'IVD':>7}{'合计':>8}{'余量':>8}{'占用':>7}  状态",
        "-" * 96,
    ]
    for row in rows:
        lines.append(
            f"{row['id']:<6}{row['title']:<24}{row['rangeCount']:>7}{row['overhead']:>6}"
            f"{row['ivd']:>7}{row['total']:>8}{row['headroom']:>8}{row['usedPercent']:>6}%  "
            f"{'OK' if row['ok'] else 'OVERFLOW'}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Check per-volume glyph budgets.")
    parser.add_argument("--config", default=str(DEFAULT_VOLUMES_PATH), help="volume plan JSON")
    parser.add_argument("--ranges-file", default=str(DEFAULT_RANGES_PATH), help=argparse.SUPPRESS)
    parser.add_argument("--json", help="write the computed table here")
    parser.add_argument("--font", help="optional font file to compare against one volume")
    parser.add_argument("--volume", help="volume id to compare --font with, e.g. v2")
    args = parser.parse_args(argv)

    blocks = load_ranges(args.ranges_file)
    payload = load_payload(args.ranges_file)
    ivd_sequences = int(payload.get("ivd", {}).get("sequenceCount", 0))
    config = load_volumes(args.config)
    try:
        rows = compute(config, blocks, ivd_sequences)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(render_table(rows))
    failures = [row for row in rows if not row["ok"]]
    if failures:
        print(f"FAIL: {len(failures)} volume(s) exceed {config['maxGlyphsPerFont']} glyphs")

    exit_code = 1 if failures else 0

    if args.font:
        faces = load_faces([args.font])
        try:
            if not faces:
                print(f"error: cannot read {args.font}", file=sys.stderr)
                return 2
            face = faces[0]
            target = next((row for row in rows if args.volume is None or row["id"] == args.volume), None)
            print(f"\nfont: {face.name} glyphs={face.glyphs}")
            if target:
                print(f"  volume {target['id']} planned={target['total']} actual={face.glyphs} "
                      f"delta={face.glyphs - target['total']}")
        finally:
            close_faces(faces)

    if args.json:
        target_path = Path(args.json)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(
            json.dumps({"schemaVersion": "baisong-volumes-report-v1", "volumes": rows},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"wrote {target_path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
