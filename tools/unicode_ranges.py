"""Unicode block metadata shared by the Baisong tools.

``configs/unicode-ranges.json`` is the single source of truth for "how many
assigned code points does block X have". The volume plan and the gap report
both read it, so the numbers can never drift from each other.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "configs"
DEFAULT_RANGES_PATH = CONFIG_DIR / "unicode-ranges.json"


@dataclass(frozen=True)
class RangeBlock:
    """One fully-assigned Han block."""

    name: str
    label: str
    start: int
    end: int
    count: int

    def __contains__(self, codepoint: int) -> bool:
        return self.start <= codepoint <= self.end

    def __len__(self) -> int:  # range length, not assigned count
        return self.end - self.start + 1

    def __iter__(self):  # type: ignore[override]
        return iter(range(self.start, self.end + 1))


def load_ranges(path: str | Path | None = None) -> dict[str, RangeBlock]:
    """Load block metadata keyed by short name (``URO``, ``ExtB``, ...)."""

    payload = load_payload(path)
    blocks: dict[str, RangeBlock] = {}
    for name, entry in payload["ranges"].items():
        blocks[name] = RangeBlock(
            name=name,
            label=entry["label"],
            start=entry["start"],
            end=entry["end"],
            count=entry["count"],
        )
    return blocks


def load_payload(path: str | Path | None = None) -> dict:
    """Load the raw ``unicode-ranges.json`` payload (ranges + IVD metadata)."""

    source = Path(path) if path is not None else DEFAULT_RANGES_PATH
    return json.loads(source.read_text(encoding="utf-8"))


def block_of(codepoint: int, blocks: dict[str, RangeBlock]) -> RangeBlock | None:
    for block in blocks.values():
        if codepoint in block:
            return block
    return None


def is_han(codepoint: int, blocks: dict[str, RangeBlock]) -> bool:
    return block_of(codepoint, blocks) is not None


def han_total(blocks: dict[str, RangeBlock]) -> int:
    return sum(block.count for block in blocks.values())


def iter_codepoints(names: list[str], blocks: dict[str, RangeBlock]) -> list[int]:
    """Return every code point of the named blocks, in Unicode order."""

    unknown = [name for name in names if name not in blocks]
    if unknown:
        raise KeyError(f"unknown range(s): {', '.join(unknown)}")
    codepoints: list[int] = []
    for name in names:
        codepoints.extend(blocks[name])
    return codepoints
