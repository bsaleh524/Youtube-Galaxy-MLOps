import hashlib
from pathlib import Path

import pytest

from pipeline.wikidump import (
    channels,
    description,
    is_creator_page,
    iter_pages,
    thumbnail_url,
    to_record,
    unknown_fields,
    youtube_url,
)

MINI = Path(__file__).parent / "fixtures" / "wikidump" / "mini.xml"


@pytest.fixture(scope="module")
def pages():
    return {p.title: p for p in iter_pages(MINI)}


def test_iter_pages_streams_all_namespaces(pages):
    got = [(p.id, p.ns, p.redirect, p.title) for p in pages.values()]
    assert got == [
        (557475, 0, False, "PaperPlane"),
        (125281, 0, False, "Anything4views"),
        (424934, 0, False, "PinkPunkPro"),
        (4351, 0, True, "MATTHEWGU4"),
        (1681, 2, False, "User:Jimbo Wales"),
        (543004, 0, False, "Rocky (disambiguation)"),
        (900001, 0, False, "Odd Markup Test"),
    ]
    assert pages["PaperPlane"].timestamp == "2026-07-17T20:52:57Z"
    assert pages["PaperPlane"].text.startswith("{{Icons|")


def test_is_creator_page(pages):
    assert is_creator_page(pages["PaperPlane"])
    assert is_creator_page(pages["Anything4views"])
    assert not is_creator_page(pages["MATTHEWGU4"])
    assert not is_creator_page(pages["User:Jimbo Wales"])
    assert not is_creator_page(pages["Rocky (disambiguation)"])


def test_description_matches_seed_style(pages):
    d = description(pages["PaperPlane"].text)
    assert d.startswith(
        "PaperPlane, also known online as PaperPlaneTF, is a British YouTuber who uploads animations"
    )
    assert "<ref" not in d and "{{" not in d and "==" not in d and "[[" not in d
    assert "Transformers series" in d  # {{w|Transformers}} -> Transformers
    assert "Channel banner" not in d and "Semi-active" not in d  # gallery and infobox gone
    assert "  " not in d


def test_description_links_and_render_set():
    text = (
        "A [[Foo|bar]] and [[Baz]] [https://x.example label] {{c|second channel}} "
        "x{{!}}y {{lc|Lower}} {{Stub}}<!-- hidden --> [[File:A.png|thumb|cap]] "
        "[[Category:X YouTubers]]\n==Heading==\n{|\n| cell\n|}\nend"
    )
    assert description(text) == "A bar and Baz label second channel x|y Lower end"


def test_channels_anything4views(pages):
    ch = channels(pages["Anything4views"].text, "Anything4views")
    assert [c["name"] for c in ch] == [
        "anything4views",
        "Cold Ones",
        "Cold Ones Clips",
        "pokemon4views",
    ]
    assert ch[0]["url"] == "https://www.youtube.com/channel/UC0kYGyq4kzEAoolkOA6JhAA"
    assert ch[1]["url"] == "https://www.youtube.com/user/MrMonkRage"
    assert ch[0]["status"] == "Inactive (moved channels)"
    assert set(ch[0]) == {"name", "url", "thumbnail", "status"}
    assert ch[1]["thumbnail"] == thumbnail_url("Cold Ones.jpeg")


def test_channel_name_falls_back_to_title_then_page_title():
    box = "{{YouTuber2\n|title = Shown\n}}{{infobox_youTuber\n|display name = Shown 2\n}}"
    assert [c["name"] for c in channels(box, "Page")] == ["Shown", "Shown 2"]
    assert channels("{{YouTuber1\n|title = \n}}", "Page Title")[0]["name"] == "Page Title"


YT = "https://www.youtube.com/"
UC = "UCpxkuCSJw5oF3ZuInb1TkRQ"


@pytest.mark.parametrize(
    "template, fields, expected",
    [
        # username renders differently per infobox variant (measured against the seed)
        ("YouTuber1", {"username": "abc"}, YT + "channel/abc"),
        ("YouTuber2", {"username": "abc"}, YT + "@abc"),
        ("YouTuber", {"username": "abc"}, YT + "user/abc"),
        ("Infobox YouTuber", {"username": "abc"}, YT + "channel/abc"),
        # a channel id in username is always a channel link
        ("YouTuber2", {"username": UC}, YT + f"channel/{UC}"),
        ("YouTuber", {"username": UC}, YT + f"channel/{UC}"),
        # an @ value is always a handle
        ("YouTuber", {"username": "@abc"}, YT + "@abc"),
        # channel id, user id, handle (any variant)
        ("Infobox YouTuber", {"channel id": "UCabc", "username": "x"}, YT + "channel/UCabc"),
        ("Infobox YouTuber", {"user id": "fallofautumndistro"}, YT + "user/fallofautumndistro"),
        ("Infobox YouTuber", {"user id": UC}, YT + f"channel/{UC}"),
        ("Infobox YouTuber", {"handle": "@JeromeASF"}, YT + "@JeromeASF"),
        ("YouTuber2", {"handle": "Firelight"}, YT + "@Firelight"),
        # precedence: channel id > username > user id > handle
        ("Infobox YouTuber", {"channel id": "UCx", "handle": "h"}, YT + "channel/UCx"),
        ("YouTuber1", {"username": UC, "handle": "h"}, YT + f"channel/{UC}"),
        ("YouTuber1", {"username": " "}, None),
        ("YouTuber1", {}, None),
    ],
)
def test_youtube_url_rules(template, fields, expected):
    assert youtube_url(fields, template) == expected


def test_thumbnail_url_md5_rule():
    assert (
        thumbnail_url("PaperPlane.jpg")
        == "https://static.wikia.nocookie.net/youtube/images/f/f4/PaperPlane.jpg/revision/latest/scale-to-width-down/268"
    )
    h = hashlib.md5(b"Chequer_Chequer.jpg").hexdigest()  # first letter uppercased, spaces -> _
    assert (
        thumbnail_url("chequer Chequer.jpg")
        == f"https://static.wikia.nocookie.net/youtube/images/{h[0]}/{h[:2]}/Chequer_Chequer.jpg/revision/latest/scale-to-width-down/268"
    )


def test_gallery_prefers_youtube_icon(pages):
    (ch,) = channels(pages["PaperPlane"].text, "PaperPlane")
    assert ch["thumbnail"] == thumbnail_url("PaperPlane.jpg")
    assert ch["url"] == "https://www.youtube.com/channel/UCpxkuCSJw5oF3ZuInb1TkRQ"
    assert ch["name"] == "PaperPlane"


def test_to_record_shape(pages):
    p = pages["PaperPlane"]
    r = to_record(p)
    assert set(r) == {"id", "title", "description", "thumbnail", "youtube_url", "url", "channels"}
    assert r["url"] == "https://youtube.fandom.com/wiki/PaperPlane"
    assert r["id"] == "fandom_557475"
    assert r["title"] == "PaperPlane"
    assert r["youtube_url"] == r["channels"][0]["url"]
    assert r["thumbnail"] == r["channels"][0]["thumbnail"]
    assert (
        to_record(pages["Rocky (disambiguation)"])["url"]
        == "https://youtube.fandom.com/wiki/Rocky_(disambiguation)"
    )


def test_description_paragraphs_only(pages):
    d = description(pages["Anything4views"].text)
    assert d.startswith(
        "Chad Roberts (born: March 6, 1996), better known online as anything4views, "
        "(formerly known as MonkRage) is an Australian YouTuber and streamer."
    )
    assert "Gets Pewdiepie's logo" not in d  # list item
    assert "Chad currently co-hosts" in d
    assert "Rocky Rakoon" not in description(pages["Rocky (disambiguation)"].text)


def test_interlanguage_links_hidden(pages):
    d = description(pages["PaperPlane"].text)
    assert "es:" not in d and "pt-br:" not in d and not d.endswith("PaperPlane")
    # a leading colon makes a visible link; titles with other prefixes stay visible
    assert description("See [[:es:Foo|bar]] and [[:de:Baz]].") == "See bar and de:Baz."
    assert description("[[es:Foo|x]] [[Raid: Shadow Legends]] [[w:c:utau:Ken|Ken]]") == (
        "Raid: Shadow Legends Ken"
    )


@pytest.mark.parametrize(
    "wikitext, expected",
    [
        ("A (born: {{Birthdate|1987|11|30}}) and B", "A (born: November 30, 1987) and B"),
        ("A {{BIRTHYEAR|1988}}, a Dutch", "A (born: 1988), a Dutch"),
        ("A (born: {{AgeBirthdate|13|2015|2|15}}) is", "A (born: 2001–2002) is"),
        ("A (Born: June 5, 1986 [Age: {{Age|birth_year=1986}}]) is", "A (Born: June 5, 1986) is"),
        ("A (born: {{Unknown}}), better", "A, better"),
        ("A ({{Unknown}}) is", "A is"),
        ("A (born: {{Birthdate|x}}) is", "A is"),
        ("Real (parenthetical) stays", "Real (parenthetical) stays"),
        ("*item\n#item\n;term\n: indented\nText", "Text"),
    ],
)
def test_description_dates_lists_and_leftovers(wikitext, expected):
    assert description(wikitext) == expected


@pytest.mark.parametrize(
    "wikitext, expected",
    [
        ("Ibrahim Akman (born: {{BIRTHYEAR|1985}}), owner of Izmo", "Ibrahim Akman (born: 1985), owner of Izmo"),
        ("Hugo (born {{BIRTHYEAR|1995}}) is a Canadian", "Hugo (born: 1995) is a Canadian"),
        ("Laura (Born: {{BIRTHYEAR|1990}}), better known", "Laura (Born: 1990), better known"),
        ("A {{BIRTHYEAR|1988}}, a Dutch", "A (born: 1988), a Dutch"),  # standalone still gets its brackets
    ],
)
def test_birthyear_inside_born_brackets_renders_once(wikitext, expected):
    assert description(wikitext) == expected


@pytest.mark.parametrize(
    "wikitext, expected",
    [
        # unclosed: dropped through the end of its paragraph, the next paragraph stays
        ("Intro text.<ref>x</ref> Uploaded in 2025.{{Cite web|url=https://e.com|title=T\n\nNext paragraph.",
         "Intro text. Uploaded in 2025. Next paragraph."),
        ("Last words {{Cite web|url=https://e.com|title=T", "Last words"),
        # closed but unparsed (a <nowiki> inside): only the template goes
        ("Before. {{DISPLAYTITLE:Reels <nowiki>|</nowiki> Ruins}} After.", "Before. After."),
    ],
)
def test_unparsed_templates_never_leak_as_text(wikitext, expected):
    out = description(wikitext)
    assert out == expected and "{{" not in out


def test_odd_pages_never_raise(pages):
    for p in pages.values():
        r = to_record(p)
        assert isinstance(r["description"], str)
    zero = to_record(pages["PinkPunkPro"])
    assert zero["channels"] == [] and zero["youtube_url"] is None and zero["thumbnail"] is None
    odd = to_record(pages["Odd Markup Test"])
    assert odd["channels"] == [
        {"name": "Odd Markup Test", "url": None, "thumbnail": None, "status": None}
    ]
    assert "Text after the table" in odd["description"]
    assert "hidden comment" not in odd["description"] and "Year" not in odd["description"]


def test_unknown_fields_reported():
    assert unknown_fields("{{YouTuber1\n|title = a\n|weird field = x\n|join date = y\n}}") == {
        "weird field"
    }
    assert unknown_fields("{{Other|weird field = x}}") == set()
