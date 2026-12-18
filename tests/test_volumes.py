from tools.unicode_ranges import load_payload, load_ranges
from tools.volumes import compute, load_volumes


def _rows():
    payload = load_payload()
    return {
        row["id"]: row
        for row in compute(load_volumes(), load_ranges(), payload["ivd"]["sequenceCount"])
    }


def test_volume_sizes_match_the_unicode_ranges():
    rows = _rows()
    assert rows["v1"]["rangeCount"] == 27_584  # URO + ExtA
    assert rows["v2"]["rangeCount"] == 60_349  # ExtB..ExtF
    assert rows["v3"]["rangeCount"] == 14_051  # ExtG..ExtJ


def test_volume_two_is_the_tight_one():
    rows = _rows()
    assert rows["v2"]["total"] == 60_349
    assert rows["v2"]["headroom"] == 65_535 - 60_349
    assert rows["v2"]["headroom"] < 6_000


def test_all_volumes_fit_for_now():
    rows = _rows()
    assert all(row["ok"] for row in rows.values())
    assert rows["v3"]["total"] == 14_051 + 95 + 29_635
