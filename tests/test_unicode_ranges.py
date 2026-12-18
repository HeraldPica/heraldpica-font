from tools.unicode_ranges import block_of, han_total, iter_codepoints, load_payload, load_ranges


def test_every_block_length_matches_recorded_count():
    blocks = load_ranges()
    for name, block in blocks.items():
        assert len(block) == block.count, f"{name}: range {len(block)} != count {block.count}"


def test_han_total_matches_unicode_17_stats():
    # Unicode 17.0 subtotal Han = 102,998, including 1,014 compatibility
    # ideographs; the eleven unified-ideograph blocks alone are 101,984.
    blocks = load_ranges()
    assert han_total(blocks) == 102_998
    unified = sum(
        block.count for name, block in blocks.items() if not name.startswith("Compat")
    )
    assert unified == 101_984


def test_block_lookup_across_planes():
    blocks = load_ranges()
    assert block_of(0x4E00, blocks).name == "URO"
    assert block_of(0x3400, blocks).name == "ExtA"
    assert block_of(0x2A6A5, blocks).name == "ExtB"
    assert block_of(0x2B608, blocks).name == "ExtC"
    assert block_of(0x323B0, blocks).name == "ExtJ"
    assert block_of(0x20, blocks) is None


def test_compat_block_is_split_around_the_unassigned_hole():
    blocks = load_ranges()
    assert block_of(0xF900, blocks).name == "Compat"
    assert block_of(0xFA6D, blocks).name == "Compat"
    assert block_of(0xFA6E, blocks) is None  # U+FA6E..U+FA6F are unassigned
    assert block_of(0xFA70, blocks).name == "CompatB"
    assert block_of(0xFA6D, blocks).count + block_of(0xFA70, blocks).count == 472


def test_iter_codepoints_rejects_unknown_blocks():
    import pytest

    with pytest.raises(KeyError):
        iter_codepoints(["URO", "Nope"], load_ranges())


def test_ivd_metadata_is_present():
    payload = load_payload()
    assert payload["ivd"]["version"] == "2025-07-14"
    assert payload["ivd"]["sequenceCount"] == 29_635
