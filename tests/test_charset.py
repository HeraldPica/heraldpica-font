from tools.charset import main, read_charset, write_charset


def test_build_han_only_drops_punctuation_and_latin(tmp_path):
    source = tmp_path / "text.txt"
    source.write_text("一二三。ABC 一\n", encoding="utf-8")
    out = tmp_path / "list.txt"
    assert main(["build", "--input", str(source), "--out", str(out), "--han-only"]) == 0
    assert read_charset(out) == ["一", "三", "二"]


def test_build_deduplicates_and_sorts_by_codepoint(tmp_path):
    source = tmp_path / "text.txt"
    source.write_text("二一三一二", encoding="utf-8")
    out = tmp_path / "list.txt"
    assert main(["build", "--input", str(source), "--out", str(out)]) == 0
    # U+4E00 一 < U+4E09 三 < U+4E8C 二
    assert read_charset(out) == ["一", "三", "二"]


def test_by_frequency_order(tmp_path):
    source = tmp_path / "text.txt"
    source.write_text("二二二一", encoding="utf-8")
    out = tmp_path / "list.txt"
    assert main(["build", "--input", str(source), "--out", str(out), "--by-frequency"]) == 0
    assert read_charset(out) == ["二", "一"]


def test_write_and_read_roundtrip_skips_comments(tmp_path):
    out = tmp_path / "list.txt"
    write_charset(out, ["一", "二"], header="charset: test\ncharacters: 2")
    assert read_charset(out) == ["一", "二"]
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("#")
    assert "一" in lines


def test_ranges_writes_every_code_point(tmp_path):
    out = tmp_path / "exta.txt"
    assert main(["ranges", "--ranges", "ExtA", "--out", str(out)]) == 0
    assert len(read_charset(out)) == 6592


def test_check_detects_duplicates(tmp_path, capsys):
    source = tmp_path / "bad.txt"
    source.write_text("一一二\n", encoding="utf-8")
    assert main(["check", "--file", str(source)]) == 1
    assert "duplicate" in capsys.readouterr().out
