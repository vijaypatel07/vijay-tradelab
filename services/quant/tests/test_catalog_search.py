"""Unit tests for Kite-style catalog search ranking and Yahoo fallback parsing."""

from __future__ import annotations

from app.market_data.catalog import search_catalog
from app.market_data.remote_search import parse_yahoo_search_payload
from app.schemas.common import Exchange


def symbols(query: str, limit: int = 5) -> list[str]:
    return [item.symbol for item in search_catalog(query, limit=limit)]


def test_exact_and_prefix_symbol_matches_rank_first() -> None:
    assert symbols("reliance")[0] == "RELIANCE"
    assert symbols("tcs")[0] == "TCS"
    assert symbols("hdf")[:2] == ["HDFCBANK", "HDFCLIFE"]
    assert symbols("sbi")[:3] == ["SBIN", "SBILIFE", "SBICARD"]


def test_full_nse_equity_master_is_searchable() -> None:
    assert symbols("cupid")[0] == "CUPID"
    assert search_catalog("cupid", limit=1)[0].company_name == "Cupid Limited"
    assert symbols("Cupid Limited")[0] == "CUPID"
    assert symbols("cupid ltd")[0] == "CUPID"
    assert symbols("anandrathi")[0] == "ANANDRATHI"
    assert symbols("bajaj finserv")[0] == "BAJAJFINSV"


def test_keyword_and_company_name_searches() -> None:
    assert "RENUKA" in symbols("sugar")
    assert symbols("tata power")[0] == "TATAPOWER"
    assert symbols("tata steel")[0] == "TATASTEEL"
    assert symbols("power grid")[0] == "POWERGRID"
    assert symbols("dr reddy")[0] == "DRREDDY"


def test_multi_word_and_reordered_company_queries() -> None:
    assert symbols("hdfc bank")[0] == "HDFCBANK"
    assert symbols("bank hdfc")[0] == "HDFCBANK"
    assert symbols("sbi bank")[0] == "SBIN"


def test_punctuation_and_ampersand_symbols() -> None:
    assert symbols("m&m")[0] == "M&M"
    assert symbols("bajaj auto")[0] == "BAJAJ-AUTO"
    assert symbols("l&t")[:3] == ["LT", "LTIM", "LTTS"]


def test_typo_tolerant_matches() -> None:
    assert symbols("relaince")[0] == "RELIANCE"
    assert symbols("muthot")[0] == "MUTHOOTFIN"
    assert symbols("hdfcbk")[:2] == ["HDFCBANK", "HDFCLIFE"]
    assert symbols("infosy")[0] == "INFY"


def test_index_aliases() -> None:
    assert symbols("nifty")[0] == "^NSEI"
    assert symbols("bank nifty")[0] == "^NSEBANK"
    assert symbols("banknifty")[0] == "^NSEBANK"
    assert symbols("sensex")[0] == "^BSESN"
    assert symbols("nifty it")[0] == "^CNXIT"


def test_stock_aliases() -> None:
    assert symbols("hul") == ["HINDUNILVR"]
    assert symbols("airtel") == ["BHARTIARTL"]


def test_exchange_hint_and_suffix_are_respected() -> None:
    assert search_catalog("TCS.NS", exchange=Exchange.BSE)[0].exchange == Exchange.NSE
    assert search_catalog("TCS", exchange=Exchange.BSE)[0].exchange == Exchange.BSE
    assert search_catalog("NSE:TCS", exchange=Exchange.BSE)[0].exchange == Exchange.NSE


def test_unknown_query_returns_empty() -> None:
    assert symbols("xyzzy") == []


def test_yahoo_payload_parsing_prefers_requested_exchange() -> None:
    payload = {
        "quotes": [
            {
                "symbol": "CUPID.NS",
                "quoteType": "EQUITY",
                "longname": "Cupid Limited",
                "exchange": "NSI",
                "sectorDisp": "Consumer Defensive",
                "industryDisp": "Household & Personal Products",
            },
            {
                "symbol": "CUPID.BO",
                "quoteType": "EQUITY",
                "shortname": "CUPID LTD.",
                "exchange": "BSE",
                "sector": "Consumer Defensive",
            },
            {
                "symbol": "CUPIDALBV.BO",
                "quoteType": "EQUITY",
                "longname": "Cupid Breweries and Distilleries Limited",
                "exchange": "BSE",
            },
            {"symbol": "BTC-USD", "quoteType": "CRYPTOCURRENCY"},
            {"symbol": "RELIANCE.NS", "quoteType": "MUTUALFUND"},
        ]
    }
    nse_items = parse_yahoo_search_payload(payload, exchange=Exchange.NSE, limit=5)
    assert nse_items[0].symbol == "CUPID"
    assert nse_items[0].exchange == Exchange.NSE
    assert nse_items[0].company_name == "Cupid Limited"
    assert nse_items[0].sector == "Household & Personal Products"
    assert [item.symbol for item in nse_items] == ["CUPID", "CUPIDALBV"]

    bse_items = parse_yahoo_search_payload(payload, exchange=Exchange.BSE, limit=5)
    assert bse_items[0].symbol == "CUPID"
    assert bse_items[0].exchange == Exchange.BSE
    assert bse_items[1].symbol == "CUPIDALBV"
