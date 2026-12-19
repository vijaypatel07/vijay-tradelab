"""Unit tests for Kite-style catalog search ranking."""

from __future__ import annotations

from app.market_data.catalog import search_catalog
from app.schemas.common import Exchange


def symbols(query: str, limit: int = 5) -> list[str]:
    return [item.symbol for item in search_catalog(query, limit=limit)]


def test_exact_and_prefix_symbol_matches_rank_first() -> None:
    assert symbols("reliance")[0] == "RELIANCE"
    assert symbols("tcs") == ["TCS"]
    assert symbols("hdf") == ["HDFCBANK", "HDFCLIFE"]
    assert symbols("sbi")[:3] == ["SBIN", "SBILIFE", "SBICARD"]


def test_multi_word_and_reordered_company_queries() -> None:
    assert symbols("hdfc bank")[0] == "HDFCBANK"
    assert symbols("bank hdfc")[0] == "HDFCBANK"
    assert symbols("sbi bank")[0] == "SBIN"
    assert symbols("tata power")[0] == "TATAPOWER"
    assert symbols("tata steel")[0] == "TATASTEEL"
    assert symbols("power grid")[0] == "POWERGRID"
    assert symbols("dr reddy")[0] == "DRREDDY"


def test_punctuation_and_ampersand_symbols() -> None:
    assert symbols("m&m")[0] == "M&M"
    assert symbols("bajaj auto")[0] == "BAJAJ-AUTO"
    assert symbols("l&t")[:3] == ["LT", "LTIM", "LTTS"]


def test_typo_tolerant_matches() -> None:
    assert symbols("relaince") == ["RELIANCE"]
    assert symbols("muthot")[0] == "MUTHOOTFIN"
    assert symbols("hdfcbk") == ["HDFCBANK", "HDFCLIFE"]
    assert symbols("infosy") == ["INFY"]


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
