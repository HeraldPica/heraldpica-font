"""Shared font helpers for the Baisong toolchain.

A *face* is one font program: a plain TTF/OTF file, or one face of a TTC/OTC
collection. Coverage questions are always asked per face, because the faces of
a collection usually carry different character sets (``simsun.ttc#0`` and
``simsun.ttc#1`` do not have to agree).

IVS (ideographic variation sequences) live in ``cmap`` format 14. fontTools
exposes that subtable as ``uvsDict``::

    {variation_selector: [(base_codepoint, glyph_name), ...]}

The variation selectors used by the IVD are the supplementary ones
(U+E0100..U+E01EF), not the sixteen BMP ones.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from fontTools.ttLib import TTCollection, TTFont

FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc", ".otc"})

NOTDEF = ".notdef"


@dataclass
class Face:
    """One open font face.

    The underlying ``TTFont`` is kept open for the lifetime of the object: the
    faces of a TTC share a single reader, so closing one face would break its
    siblings.
    """

    name: str
    path: Path
    font: TTFont
    cmap: dict[int, str]
    uvs: dict[int, set[int]]
    glyphs: int

    def covers(self, codepoint: int) -> bool:
        """True when the face maps ``codepoint`` to a real glyph.

        A code point that is mapped to ``.notdef`` is *not* coverage: it
        renders as a blank box and must not be counted as a glyph.
        """

        glyph = self.cmap.get(codepoint)
        return glyph is not None and glyph != NOTDEF

    def variants(self, codepoint: int) -> set[int]:
        """Variation selectors this face maps for ``codepoint`` (IVS support)."""

        return self.uvs.get(codepoint, set())

    def close(self) -> None:
        try:
            self.font.close()
        except Exception:  # noqa: BLE001 - shared TTC readers may already be closed
            pass


def font_files(paths: Iterable[str | Path]) -> list[Path]:
    """Expand files and directories into a de-duplicated list of font files."""

    result: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            candidates = sorted(
                child
                for child in path.iterdir()
                if child.is_file() and child.suffix.lower() in FONT_SUFFIXES
            )
        elif path.is_file():
            candidates = [path]
        else:
            raise FileNotFoundError(f"font path does not exist: {raw}")
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                result.append(candidate)
    return result


def _uvs_index(font: TTFont) -> dict[int, set[int]]:
    index: dict[int, set[int]] = {}
    cmap_table = font.get("cmap")
    if cmap_table is None:
        return index
    for subtable in cmap_table.tables:
        if getattr(subtable, "format", None) != 14:
            continue
        for selector, records in subtable.uvsDict.items():
            for base, glyph_name in records:
                if glyph_name:  # a None glyph means "use the default glyph"
                    index.setdefault(base, set()).add(selector)
    return index


def _build_face(name: str, path: Path, font: TTFont) -> Face:
    cmap = font.getBestCmap() or {}
    return Face(
        name=name,
        path=path,
        font=font,
        cmap=dict(cmap),
        uvs=_uvs_index(font),
        glyphs=font["maxp"].numGlyphs,
    )


def iter_faces(path: Path) -> Iterator[Face]:
    """Yield every face in ``path`` (one for TTF/OTF, N for TTC/OTC)."""

    if path.suffix.lower() in {".ttc", ".otc"}:
        collection = TTCollection(str(path), lazy=True)
        for index, font in enumerate(collection.fonts):
            yield _build_face(f"{path.name}#{index}", path, font)
    else:
        yield _build_face(path.name, path, TTFont(str(path), lazy=True))


def load_faces(paths: Iterable[str | Path]) -> list[Face]:
    """Open every face under ``paths``; caller owns the returned list.

    Unreadable faces are skipped with a warning printed to stderr so that one
    broken file does not abort a batch run.
    """

    faces: list[Face] = []
    for path in font_files(paths):
        try:
            faces.extend(iter_faces(path))
        except Exception as exc:  # noqa: BLE001 - report, keep going
            print(f"warning: cannot open {path}: {exc}", file=__import__("sys").stderr)
    return faces


def close_faces(faces: Iterable[Face]) -> None:
    for face in faces:
        face.close()
