from pathlib import Path

from tools.gap import classify
from tools.unicode_ranges import load_ranges


class StubFace:
    """Minimal stand-in for fontlib.Face; classify only needs these three."""

    def __init__(self, name, covered=(), variants=None):
        self.name = name
        self.path = Path(name)
        self._covered = set(covered)
        self._variants = variants or {}

    def covers(self, codepoint):
        return codepoint in self._covered

    def variants(self, codepoint):
        return set(self._variants.get(codepoint, set()))


def test_classification_covers_a1_a2_c_and_ivd():
    blocks = load_ranges()
    base = StubFace("base", covered=[0x4E00], variants={0x4E00: {0xE0100}})
    coverage = StubFace("fallback", covered=[0x4E00, 0x3400])
    ivd = {0x4E00: {0xE0100}}
    chars = ["一", "㐀", "𠀀", "\uE000"]

    result = classify(chars, [base], [coverage], ivd, blocks, list_limit=0)

    counts = result["counts"]
    assert counts["total"] == 4
    assert counts["covered"] == 1
    assert counts["A1"] == 1
    assert counts["A2"] == 1
    assert counts["C"] == 1
    assert result["byBlock"]["URO"]["covered"] == 1
    assert result["byBlock"]["ExtA"]["A1"] == 1
    assert result["byBlock"]["ExtB"]["A2"] == 1
    assert result["byBlock"]["other"]["C"] == 1

    assert result["variantStats"]["needsVariant"] == 1
    assert result["variantStats"]["variantInBase"] == 1
    assert result["variantStats"]["variantInAny"] == 1
    assert result["variants"][0]["cp"] == "U+4E00"
    assert result["variants"][0]["selectors"] == ["U+E0100"]


def test_base_variant_unsupported_but_fallback_supports_it():
    blocks = load_ranges()
    base = StubFace("base", covered=[0x4E00])
    coverage = StubFace("fallback", covered=[0x4E00], variants={0x4E00: {0xE0100}})
    ivd = {0x4E00: {0xE0100}}

    result = classify(["一"], [base], [coverage], ivd, blocks, list_limit=10)

    assert result["variantStats"]["variantInBase"] == 0
    assert result["variantStats"]["variantInAny"] == 1


def test_list_limit_truncates_but_counts_stay_complete():
    blocks = load_ranges()
    coverage = StubFace("fallback", covered=[0x3400, 0x3401, 0x3402])
    chars = ["㐀", "㐁", "㐂"]

    result = classify(chars, [], [coverage], {}, blocks, list_limit=2)

    assert result["counts"]["A1"] == 3
    assert len(result["classes"]["A1"]) == 2
