"""NSE/BSE equity catalog, sector classification, and symbol normalization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from app.schemas.common import Exchange
from app.schemas.market import SymbolSearchItem


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """Metadata stub for an NSE/BSE equity including broker symbol conventions."""

    symbol: str
    company_name: str
    sector: str
    index_universe: str = "NIFTY 50"
    angel_token: Optional[str] = None
    upstox_instrument_key: Optional[str] = None
    isin: Optional[str] = None

    @property
    def angel_symbol(self) -> str:
        """Return standard Angel One SmartAPI NSE cash equity trading symbol."""
        return f"{self.symbol}-EQ"

    @property
    def yahoo_nse(self) -> str:
        """Return Yahoo Finance NSE ticker."""
        return f"{self.symbol}.NS"

    @property
    def yahoo_bse(self) -> str:
        """Return Yahoo Finance BSE ticker."""
        return f"{self.symbol}.BO"

    @property
    def twelvedata_nse(self) -> str:
        """Return Twelve Data NSE ticker."""
        return f"{self.symbol}:NSE"

    @property
    def twelvedata_bse(self) -> str:
        """Return Twelve Data BSE ticker."""
        return f"{self.symbol}:BSE"

    @property
    def upstox_segment(self) -> str:
        """Return Upstox v2 default NSE equity segment prefix."""
        return "NSE_EQ"

    def __getitem__(self, key: str) -> Any:
        try:
            return getattr(self, key)
        except AttributeError as exc:
            raise KeyError(key) from exc

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


_CATALOG_ITEMS: tuple[CatalogEntry, ...] = (
    CatalogEntry("RELIANCE", "Reliance Industries Ltd.", "Energy", "NIFTY 50"),
    CatalogEntry("TCS", "Tata Consultancy Services Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("INFY", "Infosys Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("HDFCBANK", "HDFC Bank Ltd.", "Banking", "NIFTY 50"),
    CatalogEntry("ICICIBANK", "ICICI Bank Ltd.", "Banking", "NIFTY 50"),
    CatalogEntry("SBIN", "State Bank of India", "Banking", "NIFTY 50"),
    CatalogEntry("BHARTIARTL", "Bharti Airtel Ltd.", "Telecom", "NIFTY 50"),
    CatalogEntry("ITC", "ITC Ltd.", "FMCG", "NIFTY 50"),
    CatalogEntry("LT", "Larsen & Toubro Ltd.", "Infrastructure", "NIFTY 50"),
    CatalogEntry("AXISBANK", "Axis Bank Ltd.", "Banking", "NIFTY 50"),
    CatalogEntry("KOTAKBANK", "Kotak Mahindra Bank Ltd.", "Banking", "NIFTY 50"),
    CatalogEntry("BAJFINANCE", "Bajaj Finance Ltd.", "Financial Services", "NIFTY 50"),
    CatalogEntry("MARUTI", "Maruti Suzuki India Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("TATAMOTORS", "Tata Motors Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("TMPV", "Tata Motors Passenger Vehicles Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("SUNPHARMA", "Sun Pharmaceutical Industries Ltd.", "Pharma", "NIFTY 50"),
    CatalogEntry("WIPRO", "Wipro Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("HCLTECH", "HCL Technologies Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("TITAN", "Titan Company Ltd.", "Consumer Durables", "NIFTY 50"),
    CatalogEntry("ASIANPAINT", "Asian Paints Ltd.", "Consumer Durables", "NIFTY 50"),
    CatalogEntry("ADANIENT", "Adani Enterprises Ltd.", "Conglomerate", "NIFTY 50"),
    CatalogEntry(
        "ADANIPORTS",
        "Adani Ports and Special Economic Zone Ltd.",
        "Infrastructure",
        "NIFTY 50",
    ),
    CatalogEntry("NTPC", "NTPC Ltd.", "Power & Utilities", "NIFTY 50"),
    CatalogEntry("POWERGRID", "Power Grid Corporation of India Ltd.", "Power & Utilities", "NIFTY 50"),
    CatalogEntry("ONGC", "Oil & Natural Gas Corporation Ltd.", "Energy", "NIFTY 50"),
    CatalogEntry("COALINDIA", "Coal India Ltd.", "Energy", "NIFTY 50"),
    CatalogEntry("JSWSTEEL", "JSW Steel Ltd.", "Metals", "NIFTY 50"),
    CatalogEntry("TATASTEEL", "Tata Steel Ltd.", "Metals", "NIFTY 50"),
    CatalogEntry("ULTRACEMCO", "UltraTech Cement Ltd.", "Materials", "NIFTY 50"),
    CatalogEntry("HINDUNILVR", "Hindustan Unilever Ltd.", "FMCG", "NIFTY 50"),
    CatalogEntry("BAJAJFINSV", "Bajaj Finserv Ltd.", "Financial Services", "NIFTY 50"),
    CatalogEntry("DRREDDY", "Dr. Reddy's Laboratories Ltd.", "Pharma", "NIFTY 50"),
    CatalogEntry("CIPLA", "Cipla Ltd.", "Pharma", "NIFTY 50"),
    CatalogEntry("BEL", "Bharat Electronics Ltd.", "Defence", "NIFTY 50"),
    CatalogEntry("HAL", "Hindustan Aeronautics Ltd.", "Defence", "NIFTY NEXT 50"),
    CatalogEntry("TRENT", "Trent Ltd.", "Retail", "NIFTY 50"),
    CatalogEntry("ZOMATO", "Zomato Ltd. (Eternal)", "Consumer Tech", "NIFTY 50"),
    CatalogEntry("ETERNAL", "Eternal Ltd. (formerly Zomato)", "Consumer Tech", "NIFTY 50"),
    CatalogEntry("M&M", "Mahindra & Mahindra Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("TECHM", "Tech Mahindra Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("INDUSINDBK", "IndusInd Bank Ltd.", "Banking", "NIFTY NEXT 50"),
    CatalogEntry("NESTLEIND", "Nestle India Ltd.", "FMCG", "NIFTY 50"),
    CatalogEntry("JIOFIN", "Jio Financial Services Ltd.", "Financial Services", "NIFTY 50"),
    CatalogEntry("INDIGO", "InterGlobe Aviation Ltd.", "Aviation", "NIFTY NEXT 50"),
    CatalogEntry("DLF", "DLF Ltd.", "Real Estate", "NIFTY NEXT 50"),
)

NSE_STOCK_CATALOG: dict[str, CatalogEntry] = {entry.symbol: entry for entry in _CATALOG_ITEMS}


def _strip_symbol_affixes(raw_symbol: str) -> tuple[str, Optional[Exchange]]:
    """Strip exchange prefixes/suffixes and detect explicit exchange hint."""
    cleaned = raw_symbol.strip().upper()
    if not cleaned:
        raise ValueError("Symbol must not be empty.")

    hinted_exchange: Optional[Exchange] = None
    for prefix, exch in (
        ("NSE:", Exchange.NSE),
        ("NSE_EQ:", Exchange.NSE),
        ("NSE_EQ|", Exchange.NSE),
        ("BSE:", Exchange.BSE),
        ("BSE_EQ:", Exchange.BSE),
        ("BSE_EQ|", Exchange.BSE),
    ):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
            hinted_exchange = exch
            break

    if cleaned.endswith(".NS"):
        cleaned = cleaned[:-3]
        hinted_exchange = Exchange.NSE
    elif cleaned.endswith(".BO"):
        cleaned = cleaned[:-3]
        hinted_exchange = Exchange.BSE
    elif cleaned.endswith("-EQ"):
        cleaned = cleaned[:-3]
        hinted_exchange = hinted_exchange or Exchange.NSE

    cleaned = cleaned.strip()
    if not cleaned:
        raise ValueError("Symbol must not be empty.")
    return cleaned, hinted_exchange


def resolve_exchange(symbol: str, exchange: Exchange = Exchange.NSE) -> Exchange:
    """Resolve effective exchange from explicit argument or ticker suffix (.NS/.BO)."""
    _, hinted = _strip_symbol_affixes(symbol)
    if exchange == Exchange.BSE:
        return Exchange.BSE
    if hinted == Exchange.BSE:
        return Exchange.BSE
    return Exchange.NSE


def normalize_symbol(
    symbol: str, exchange: Exchange = Exchange.NSE
) -> tuple[str, str, str]:
    """Normalize an Indian equity ticker to (clean_symbol, yahoo_symbol, company_name)."""
    clean_symbol, _ = _strip_symbol_affixes(symbol)
    effective_exchange = resolve_exchange(symbol, exchange)

    if clean_symbol.startswith("^"):
        yahoo_symbol = clean_symbol
    elif effective_exchange == Exchange.BSE:
        yahoo_symbol = f"{clean_symbol}.BO"
    else:
        yahoo_symbol = f"{clean_symbol}.NS"

    entry = NSE_STOCK_CATALOG.get(clean_symbol)
    company_name = entry.company_name if entry is not None else clean_symbol
    return clean_symbol, yahoo_symbol, company_name


def get_catalog_entry(symbol: str) -> Optional[CatalogEntry]:
    """Return catalog metadata entry for a ticker if present."""
    clean_symbol, _ = _strip_symbol_affixes(symbol)
    return NSE_STOCK_CATALOG.get(clean_symbol)


def get_sector(symbol: str) -> str:
    """Return canonical NSE sector tag for a symbol, or 'Other' if unlisted."""
    entry = get_catalog_entry(symbol)
    return entry.sector if entry is not None else "Other"


def search_catalog(
    query: str,
    exchange: Exchange = Exchange.NSE,
    limit: int = 25,
) -> list[SymbolSearchItem]:
    """Search NSE_STOCK_CATALOG by ticker, company name, or sector tag."""
    raw = query.strip()
    if not raw:
        items = list(NSE_STOCK_CATALOG.values())[:limit]
        return [
            SymbolSearchItem(
                symbol=entry.symbol,
                exchange=exchange,
                company_name=entry.company_name,
                sector=entry.sector,
            )
            for entry in items
        ]

    try:
        needle_upper, hinted = _strip_symbol_affixes(raw)
    except ValueError:
        return []
    effective_exchange = exchange if exchange == Exchange.BSE else (hinted or exchange)
    needle_lower = needle_upper.lower()

    scored: list[tuple[int, CatalogEntry]] = []
    for entry in NSE_STOCK_CATALOG.values():
        sym = entry.symbol.upper()
        name_lower = entry.company_name.lower()
        sector_lower = entry.sector.lower()

        if sym == needle_upper:
            rank = 0
        elif sym.startswith(needle_upper):
            rank = 1
        elif needle_upper in sym:
            rank = 2
        elif needle_lower in name_lower or needle_lower in sector_lower:
            rank = 3
        else:
            continue
        scored.append((rank, entry))

    scored.sort(key=lambda pair: (pair[0], pair[1].symbol))
    return [
        SymbolSearchItem(
            symbol=entry.symbol,
            exchange=effective_exchange,
            company_name=entry.company_name,
            sector=entry.sector,
        )
        for _, entry in scored[:limit]
    ]
