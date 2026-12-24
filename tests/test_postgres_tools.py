"""Paths that the synthetic catalog has no example of, tested with canned rows."""
from doc_tools import search_manual
from postgres_tools import find_model, part_details, search_parts

TWO_BRANDS = [
    {"model_id": 1, "brand": "Norvik", "model_number": "XY100"},
    {"model_id": 2, "brand": "Calden", "model_number": "XY100"},
]


class CannedConn:
    """Returns one prepared result per query, in order."""

    def __init__(self, *results):
        self.results = list(results)

    def execute(self, sql, params):
        self.rows = self.results.pop(0)
        return self

    def fetchall(self):
        return self.rows


def _chain_row(depth, part_id, number, price=None):
    listed = price is not None
    return {
        "depth": depth, "part_id": part_id, "part_number": number, "description": "Drum belt",
        "listing_id": part_id if listed else None, "retailer": "partshub" if listed else None,
        "price": price, "availability_status": "discontinued" if listed else None,
        "listing_url": None, "scraped_at": None,
    }


def test_model_number_shared_by_two_brands_is_ambiguous():
    assert find_model(CannedConn(TWO_BRANDS), "xy-100") == {"status": "ambiguous", "matches": TWO_BRANDS}
    assert search_parts(CannedConn(TWO_BRANDS), "XY100", "drum belt")["status"] == "ambiguous"
    assert search_manual(CannedConn(TWO_BRANDS), "XY100", "no heat")["status"] == "ambiguous"


def test_replacement_without_a_listing_has_no_price():
    result = part_details(CannedConn([_chain_row(0, 1, "OLD-10001", 19.99), _chain_row(1, 2, "NEW-10002")], []), "OLD-10001")
    assert result["superseded"] and result["current_part_number"] == "NEW-10002"
    assert result["replacement_chain"][-1]["listings"] == []
