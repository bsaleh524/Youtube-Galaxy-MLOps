import json

import py7zr
import pytest

from pipeline.dump_fetch import dump_name, extract_xml, fetch, latest

LM = "Tue, 24 Nov 2026 06:10:18 GMT"
ETAG = '"cc194de3fccbf9e8781fd0521936c823"'
NAME = "20261124-cc194de3.xml.7z"
NOW = lambda: "2026-12-27T00:00:00+00:00"


def _head(etag=ETAG, length=None, lm=LM):
    h = {"ETag": etag, "Last-Modified": lm}
    if length is not None:
        h["Content-Length"] = str(length)
    return lambda url: h


def _get(data: bytes, calls=None):
    def get(url, dest):
        if calls is not None:
            calls.append(url)
        dest.write_bytes(data)

    return get


def test_dump_name_from_headers():
    assert dump_name(LM, ETAG) == NAME


def test_same_etag_is_no_new_dump(tmp_path):
    fetch(tmp_path, head=_head(length=3), get=_get(b"abc"), now=NOW)
    calls = []
    assert fetch(tmp_path, head=_head(length=3), get=_get(b"zzz", calls), now=NOW) is None
    assert calls == []


def test_new_etag_downloads_and_records(tmp_path):
    info = fetch(tmp_path, head=_head(length=3), get=_get(b"abc"), now=NOW)
    assert info.path == tmp_path / NAME
    assert info.path.read_bytes() == b"abc"
    assert info.size == 3 and info.etag == ETAG
    entries = json.loads((tmp_path / "index.json").read_text())
    assert len(entries) == 1 and entries[0]["sha256"] == info.sha256
    assert latest(tmp_path).etag == ETAG
    assert not list(tmp_path.glob("*.part"))


def test_size_mismatch_raises_and_leaves_nothing(tmp_path):
    with pytest.raises(ValueError):
        fetch(tmp_path, head=_head(length=99), get=_get(b"abc"), now=NOW)
    assert not list(tmp_path.glob("*.7z")) and not list(tmp_path.glob("*.part"))
    assert latest(tmp_path) is None


def test_duplicate_content_is_not_kept_twice(tmp_path):
    fetch(tmp_path, head=_head(length=3), get=_get(b"abc"), now=NOW)
    e2, lm2 = '"deadbeef00000000"', "Wed, 25 Nov 2026 06:00:00 GMT"
    assert fetch(tmp_path, head=_head(e2, 3, lm2), get=_get(b"abc"), now=NOW) is None
    assert not (tmp_path / dump_name(lm2, e2)).exists()
    assert len(json.loads((tmp_path / "index.json").read_text())) == 1


def test_extract_xml_roundtrip(tmp_path):
    src = tmp_path / "pages.xml"
    src.write_text("<mediawiki>hi</mediawiki>")
    arc = tmp_path / "a.xml.7z"
    with py7zr.SevenZipFile(arc, "w") as z:
        z.write(src, "pages.xml")
    out = extract_xml(arc, tmp_path / "out")
    assert out.suffix == ".xml" and out.read_text() == "<mediawiki>hi</mediawiki>"


def test_duplicate_etag_is_remembered(tmp_path):
    fetch(tmp_path, head=_head(length=3), get=_get(b"abc"), now=NOW)
    e2, lm2 = '"deadbeef00000000"', "Wed, 25 Nov 2026 06:00:00 GMT"
    assert fetch(tmp_path, head=_head(e2, 3, lm2), get=_get(b"abc"), now=NOW) is None
    calls = []
    assert fetch(tmp_path, head=_head(e2, 3, lm2), get=_get(b"abc", calls), now=NOW) is None
    assert calls == []
