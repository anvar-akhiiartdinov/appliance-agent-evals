"""Tools against the loaded synthetic database. Skipped when NEON_CONNECT isn't set."""
import os

import pytest

from auth import connect_neon  # also loads .env
from doc_tools import lookup_error_code, search_manual, search_repair_guides
from postgres_tools import find_model, part_details

pytestmark = [
    pytest.mark.smoke,
    pytest.mark.skipif(not os.environ.get("NEON_CONNECT"), reason="NEON_CONNECT is not set"),
]


@pytest.fixture(scope="module")
def conn():
    with connect_neon() as connection:
        yield connection


def test_find_model(conn):
    result = find_model(conn, "nvw-4510sw0", "Norvik")
    assert result["status"] == "found"
    assert result["matches"][0]["model_number"] == "NVW4510SW0"


def test_replacement_chain(conn):
    result = part_details(conn, "N89647926")
    assert [p["part_number"] for p in result["replacement_chain"]] == ["N89647926", "N83344304", "N41166577"]


@pytest.mark.parametrize("model, typed, code, meaning", [
    ("NED5200GR0", "a04c01", "A4 C1", "safety cutoff"),
    ("CWF219ANB/XAA", "DR", "dr", "did not empty"),
    ("CWF219ANB/XAA", "5u", "Su", "foam"),              # look-alike spelling of Su
    ("NDW3300WH0", "H20", "H2O", "No water"),           # zero typed for the letter O
    ("CDV40K3000V", "tS1", "tS1", "temperature sensor"),
])
def test_known_error_code(conn, model, typed, code, meaning):
    result = lookup_error_code(conn, model, typed)
    assert result["status"] == "found"
    assert result["matches"][0]["code"] == code
    assert meaning in result["matches"][0]["meaning"]


def test_unknown_error_code_lists_known_ones(conn):
    result = lookup_error_code(conn, "NDW3300WH0", "A5 C4")
    assert result["status"] == "code_not_found"
    assert "A5 C1" in result["known_codes"]


def test_manual_without_code_table(conn):
    assert lookup_error_code(conn, "NVW4510SW0", "E3")["status"] == "no_codes_listed"


def test_sources_that_disagree_return_the_manual_first(conn):
    matches = lookup_error_code(conn, "CWF219ANB/XAA", "U3")["matches"]
    assert ["User Guide" in m["document"] for m in matches] == [True, False]
    assert "voltage" in matches[0]["meaning"] and "control board" in matches[1]["meaning"]


def test_code_only_on_the_retailer_page(conn):
    matches = lookup_error_code(conn, "CWF219ANB/XAA", "tH")["matches"]
    assert ["PartsHub" in m["document"] for m in matches] == [True]


@pytest.mark.parametrize("model, question, expected", [
    ("NVW4510SW0", "my washer won't drain", "will not empty"),
    ("NVW4510SW1", "clothes come out soaking wet", "dripping wet"),
    ("CWF219ANB/XAA", "how do I clean the drain filter", "Clean the pump filter"),
    ("NED5200GR0", "dryer runs but there's no heat", "the air stays cold"),
    ("CDV40K3000V", "dryer runs but there's no heat", "runs without heating"),
    ("NDW3300WH0", "water left in the bottom, not draining", "pool of water"),
])
def test_search_manual(conn, model, question, expected):
    result = search_manual(conn, model, question)
    assert result["status"] == "found"
    assert any(expected in c["text"] for c in result["chunks"])
    assert all(c["document"] and c["source_url"] and c["page"] for c in result["chunks"])


def test_unrelated_question_is_no_match(conn):
    assert search_manual(conn, "CDV40K3000V", "best pasta recipe")["status"] == "no_match"


def test_model_without_manual(conn):
    assert search_manual(conn, "NRF6800SS2", "won't cool")["status"] == "no_manual"


def test_repair_guide_is_returned_whole_and_in_order(conn):
    result = search_repair_guides(conn, "dishwasher", "replace the drain pump")
    sections = [s["section"] for s in result["guide"]["sections"]]
    assert sections[0] == "Overview"
    assert [s.split(":")[0] for s in sections[1:]] == [f"Step {i}" for i in range(1, 7)]


@pytest.mark.parametrize("appliance_type, task, expected", [
    ("washer", "replace the drain pump", "drain pump in a top-load washer"),
    ("washer", "install a new lid switch", "lid switch"),
    ("washer", "change the belt", "drive belt on a top-load washer"),
    ("dryer", "replace the thermistor", "dryer thermistor"),
    ("dryer", "thermal fuse replacement", "thermal fuse"),
    ("dishwasher", "replace the drain pump", "dishwasher drain pump"),
    ("dishwasher", "replace the circulation pump", "circulation pump"),
])
def test_picks_the_right_guide(conn, appliance_type, task, expected):
    assert expected in search_repair_guides(conn, appliance_type, task)["guide"]["document"]
