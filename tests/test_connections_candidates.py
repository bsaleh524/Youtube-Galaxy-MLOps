from pipeline.connections_candidates import (
    Mention,
    collect,
    load_config,
    normalize_title,
    page_links,
    title_index,
)
from pipeline.wikidump import Page

CFG = load_config()


def links(txt):
    return page_links(txt, CFG)


def page(pid, title, text, redirect=False, ns=0):
    return Page(id=pid, ns=ns, title=title, redirect=redirect, timestamp="", text=text)


def test_drama_and_not_content_sections_skipped():
    txt = (
        "Intro with [[Bob]].\n== Controversies ==\n=== Feud with Carl ===\n[[Carl]] dissed.\n"
        "== Favorite YouTubers ==\n* [[Dan]]\n== Content ==\nHe collabed with [[Eve]]."
    )
    assert [t for t, _, _ in links(txt)] == ["Bob", "Eve"]


def test_nested_heading_inherits_parent():
    txt = (
        "== Feud with X ==\n=== Round 2 ===\n[[A]] again.\n== Career ==\n=== Early ===\n[[B]] here."
    )
    got = links(txt)
    assert [(t, s) for t, s, _ in got] == [("B", "Career / Early")]


def test_templates_tables_refs_galleries_stripped():
    txt = (
        "{{Infobox|friends=[[A]]}}\n{| class=x\n| [[B]]\n|}\n"
        "Text<ref>[[C]]</ref> <gallery>\nFile:x.png|[[D]]\n</gallery> <!-- [[E]] -->"
    )
    assert links(txt) == []


def test_list_item_is_its_own_sentence():
    got = links("* Played with [[A]] and [[B]]\n* Later [[C]]")
    assert got == [
        ("A", "", "Played with A and B"),
        ("B", "", "Played with A and B"),
        ("C", "", "Later C"),
    ]


def test_sentence_split_and_cut():
    txt = "He met [[A|the A]] once. Then [[B]] came! " + "x" * 400 + " [[C]] end."
    got = links(txt)
    assert got[0] == ("A", "", "He met the A once.")
    assert got[1] == ("B", "", "Then B came!")
    long = "word " * 120 + "[[Z|Zed]] " + "word " * 120
    ((_, _, sent),) = links(long)
    assert len(sent) <= 300 and "Zed" in sent
    assert got[2][0] == "C" and len(got[2][2]) <= 300 and "C" in got[2][2]


def test_non_main_namespace_links_ignored():
    txt = "[[File:x.png]] [[Category:YouTubers]] [[User:Z]] [[es:Foo]] [[Real]]"
    assert [t for t, _, _ in links(txt)] == ["Real"]


def test_resolves_redirects_and_title_variants():
    idx = title_index({"Mini Ladd": "fandom_1"}, {"MiniLadd": "Mini Ladd", "Minilad": "MiniLadd"})
    assert idx("Mini_Ladd#Career") == "fandom_1"
    assert idx("mini_Ladd") == "fandom_1"
    assert idx("mini_ladd") is None
    assert idx("minilad") == "fandom_1"
    assert idx("Nobody") is None


def test_normalize_title():
    assert normalize_title("  foo_bar#x ") == "Foo bar"


LIVE = {"Alpha": "fandom_1", "Beta": "fandom_2", "Hub": "fandom_3"}


def test_self_links_ignored_repeats_kept():
    pages = [page(1, "Alpha", "[[Alpha]] and [[Beta]]. Again [[Alpha]] and [[Beta]].")]
    got = collect(pages, LIVE, CFG)
    assert [(m.src, m.dst) for m in got] == [("fandom_1", "fandom_2")] * 2
    assert got[0].src_title == "Alpha" and got[0].dst_title == "Beta"


def test_hubs_and_non_live_dropped():
    from dataclasses import replace

    cfg = replace(CFG, hubs=frozenset({"fandom_3"}))
    pages = [page(1, "Alpha", "[[Hub]] [[Beta]] [[Ghost]]"), page(9, "Ghost", "[[Beta]]")]
    got = collect(pages, LIVE, cfg)
    assert [m.dst for m in got] == ["fandom_2"]  # Ghost (id 9) is not live, so not a source


def test_hub_page_is_not_a_source():
    from dataclasses import replace

    cfg = replace(CFG, hubs=frozenset({"fandom_1"}))
    got = collect([page(1, "Alpha", "[[Beta]]"), page(2, "Beta", "[[Alpha]]")], LIVE, cfg)
    assert got == []  # Alpha is a hub: not a source, and Beta's link to it is dropped


def test_redirect_and_namespace_rules():
    pages = [
        page(5, "Bee", "#REDIRECT [[Beta]]", redirect=True),
        page(1, "Alpha", "See [[Bee]]."),
        page(2, "Beta", "[[Alpha]]", redirect=True),
        page(2, "Beta", "[[Alpha]]", ns=1),
    ]
    got = collect(pages, LIVE, CFG)
    assert got == [Mention("fandom_1", "fandom_2", "Alpha", "Beta", "", "See Bee.")]


def test_collect_is_sorted_and_deterministic():
    pages = [
        page(2, "Beta", "[[Alpha]] x."),
        page(1, "Alpha", "[[Beta]] y. [[Hub]] z."),
        page(3, "Hub", "[[Alpha]]"),
    ]
    a = collect(pages, LIVE, CFG)
    assert a == collect(list(reversed(pages)), LIVE, CFG)
    assert a == sorted(a, key=lambda m: (m.src, m.dst, m.section, m.sentence))


def test_links_inside_html_tags_are_kept_and_markup_removed():
    txt = (
        "He met <span>[[A]]</span> and <small>[[B]]{{c|x}}</small> and <center>[[D]]</center>"
        "<br/>[[:C]]."
    )
    got = links(txt)
    assert [t for t, _, _ in got] == ["A", "B", "D", ":C"]
    assert all("<" not in s and ">" not in s and "[[" not in s for _, _, s in got)
    assert got[0][2] == "He met A and B and D C."


def test_leading_colon_link_resolves():
    assert normalize_title(":Foo_bar") == "Foo bar"
    assert title_index({"Foo": "fandom_1"}, {})(":foo") == "fandom_1"
