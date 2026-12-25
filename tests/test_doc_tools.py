import pytest

from doc_tools import _keywords, code_key, merge_rankings, search_repair_guides


@pytest.mark.parametrize("typed, key", [
    ("A5 C1", "A5C1"), ("a5c1", "A5C1"), ("A05 C01", "A5C1"), ("A-5/C-1", "A5C1"),
    ("H2O", "H2O"), ("H20", "H20"),   # letter O and zero stay different; the loader stores both
    ("L0", "L0"), ("0E", "0E"),       # a lone or leading zero is part of the code
    ("F10", "F10"), ("dr", "DR"), (" -- ", ""),
])
def test_code_key(typed, key):
    assert code_key(typed) == key


def _row(chunk_id, vector_rank, keyword_rank):
    return {"chunk_id": chunk_id, "vector_rank": vector_rank, "keyword_rank": keyword_rank}


def test_chunk_found_both_ways_beats_chunk_found_one_way():
    rows = [_row("vector only", 1, None), _row("both", 2, 1)]
    assert [r["chunk_id"] for r in merge_rankings(rows)] == ["both", "vector only"]


def test_merge_keeps_top_k():
    rows = [_row(i, i, None) for i in range(1, 9)]
    assert [r["chunk_id"] for r in merge_rankings(rows, top_k=3)] == [1, 2, 3]


def test_keywords_are_ored_and_safe_for_tsquery():
    assert _keywords("Won't drain & won't spin!") == "won | t | drain | spin"
    assert _keywords("?!") is None


def test_no_guides_for_appliance_type():
    class EmptyConn:
        def execute(self, sql, params):
            return self

        def fetchall(self):
            return []

    assert search_repair_guides(EmptyConn(), "dryer", "replace the drum belt") == {
        "status": "no_guides", "appliance_type": "dryer"}
