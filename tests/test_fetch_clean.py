from tools.fetch import clean_wikitext


def test_unwraps_nested_templates_after_conversion_markers():
    # -{云}- puts braces inside {{*|...}}; conversion markers must go first.
    raw = "#{{ProperNoun|陳仲舉}}言爲士則，{{*|《傳》曰：「{{ProperNoun|徐穉}}字孺子，-{云}-。」}}"
    assert clean_wikitext(raw) == "陳仲舉言爲士則，《傳》曰：「徐穉字孺子，云。」"


def test_drops_metadata_templates_and_links():
    raw = "{{Novel|[[../|世説新語]]|德行第一}}__TOC__<onlyinclude>正文[[世說新語|世説]]</onlyinclude>{{PD-old}}"
    assert clean_wikitext(raw) == "正文世説"


def test_removes_category_links_and_stray_markup():
    raw = "正文[[Category:筆記小說]]{{ProperNoun|殷}]王"
    cleaned = clean_wikitext(raw)
    assert "Category" not in cleaned
    assert "{" not in cleaned and "}" not in cleaned
    assert "[" not in cleaned and "]" not in cleaned
    assert "殷" in cleaned
