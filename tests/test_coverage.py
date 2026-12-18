from pathlib import Path

from tools.coverage import parse_codepoints, read_charset_file
from tools.fontlib import font_files


def test_parse_codepoints_supports_ranges_and_u_prefix():
    assert parse_codepoints("4E00-4E02,U+20000") == [0x4E00, 0x4E01, 0x4E02, 0x20000]


def test_parse_codepoints_rejects_reversed_range():
    import pytest

    with pytest.raises(ValueError):
        parse_codepoints("4E02-4E00")


def test_read_charset_file_skips_comments_and_blank_lines(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("# comment\n\n一\n二 三\r\n", encoding="utf-8")
    assert read_charset_file(path) == ["一", "二", "三"]


def test_font_files_expands_directories_and_deduplicates(tmp_path):
    (tmp_path / "a.ttf").write_bytes(b"")
    (tmp_path / "b.otf").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")

    files = font_files([tmp_path, tmp_path / "a.ttf"])

    assert [path.name for path in files] == ["a.ttf", "b.otf"]


def test_font_files_reports_missing_path():
    import pytest

    with pytest.raises(FileNotFoundError):
        font_files([Path("does-not-exist.ttf")])
