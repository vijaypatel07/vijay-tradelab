"""NSE/BSE equity catalog, sector classification, Indian indices, and symbol normalization."""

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


@dataclass(frozen=True, slots=True)
class IndexMeta:
    """Canonical Indian benchmark index mapping."""

    symbol: str
    name: str
    exchange: Exchange
    yahoo_symbol: str


INDIAN_INDICES: tuple[IndexMeta, ...] = (
    IndexMeta("^NSEI", "NIFTY 50", Exchange.NSE, "^NSEI"),
    IndexMeta("^NSEBANK", "NIFTY BANK", Exchange.NSE, "^NSEBANK"),
    IndexMeta("^BSESN", "SENSEX", Exchange.BSE, "^BSESN"),
    IndexMeta("^CNXIT", "NIFTY IT", Exchange.NSE, "^CNXIT"),
    IndexMeta("NIFTY_FIN_SERVICE", "NIFTY FINANCIAL SERVICES", Exchange.NSE, "NIFTY_FIN_SERVICE.NS"),
)

_INDEX_BY_SYMBOL: dict[str, IndexMeta] = {idx.symbol: idx for idx in INDIAN_INDICES}


_CATALOG_ITEMS: tuple[CatalogEntry, ...] = (
    # --- NIFTY 50 ---
    CatalogEntry("RELIANCE", "Reliance Industries Ltd.", "Energy", "NIFTY 50"),
    CatalogEntry("TCS", "Tata Consultancy Services Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("HDFCBANK", "HDFC Bank Ltd.", "Banking", "NIFTY 50"),
    CatalogEntry("ICICIBANK", "ICICI Bank Ltd.", "Banking", "NIFTY 50"),
    CatalogEntry("INFY", "Infosys Ltd.", "IT", "NIFTY 50"),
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
    CatalogEntry("ADANIPORTS", "Adani Ports and Special Economic Zone Ltd.", "Infrastructure", "NIFTY 50"),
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
    CatalogEntry("TRENT", "Trent Ltd.", "Retail", "NIFTY 50"),
    CatalogEntry("ZOMATO", "Zomato Ltd. (Eternal)", "Consumer Tech", "NIFTY 50"),
    CatalogEntry("ETERNAL", "Eternal Ltd. (formerly Zomato)", "Consumer Tech", "NIFTY 50"),
    CatalogEntry("M&M", "Mahindra & Mahindra Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("TECHM", "Tech Mahindra Ltd.", "IT", "NIFTY 50"),
    CatalogEntry("NESTLEIND", "Nestle India Ltd.", "FMCG", "NIFTY 50"),
    CatalogEntry("JIOFIN", "Jio Financial Services Ltd.", "Financial Services", "NIFTY 50"),
    CatalogEntry("HINDALCO", "Hindalco Industries Ltd.", "Metals", "NIFTY 50"),
    CatalogEntry("GRASIM", "Grasim Industries Ltd.", "Materials", "NIFTY 50"),
    CatalogEntry("TATACONSUM", "Tata Consumer Products Ltd.", "FMCG", "NIFTY 50"),
    CatalogEntry("BAJAJ-AUTO", "Bajaj Auto Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("EICHERMOT", "Eicher Motors Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("HEROMOTOCO", "Hero MotoCorp Ltd.", "Automobile", "NIFTY 50"),
    CatalogEntry("APOLLOHOSP", "Apollo Hospitals Enterprise Ltd.", "Healthcare", "NIFTY 50"),
    CatalogEntry("SBILIFE", "SBI Life Insurance Company Ltd.", "Insurance", "NIFTY 50"),
    CatalogEntry("HDFCLIFE", "HDFC Life Insurance Company Ltd.", "Insurance", "NIFTY 50"),
    CatalogEntry("SHRIRAMFIN", "Shriram Finance Ltd.", "Financial Services", "NIFTY 50"),

    # --- NIFTY NEXT 50 ---
    CatalogEntry("HAL", "Hindustan Aeronautics Ltd.", "Defence", "NIFTY NEXT 50"),
    CatalogEntry("INDUSINDBK", "IndusInd Bank Ltd.", "Banking", "NIFTY NEXT 50"),
    CatalogEntry("INDIGO", "InterGlobe Aviation Ltd.", "Aviation", "NIFTY NEXT 50"),
    CatalogEntry("DLF", "DLF Ltd.", "Real Estate", "NIFTY NEXT 50"),
    CatalogEntry("BANKBARODA", "Bank of Baroda", "Banking", "NIFTY NEXT 50"),
    CatalogEntry("PNB", "Punjab National Bank", "Banking", "NIFTY NEXT 50"),
    CatalogEntry("CANBK", "Canara Bank", "Banking", "NIFTY NEXT 50"),
    CatalogEntry("PFC", "Power Finance Corporation Ltd.", "Financial Services", "NIFTY NEXT 50"),
    CatalogEntry("RECLTD", "REC Ltd.", "Financial Services", "NIFTY NEXT 50"),
    CatalogEntry("CHOLAFIN", "Cholamandalam Investment & Finance", "Financial Services", "NIFTY NEXT 50"),
    CatalogEntry("PIDILITIND", "Pidilite Industries Ltd.", "Chemicals", "NIFTY NEXT 50"),
    CatalogEntry("SIEMENS", "Siemens Ltd.", "Capital Goods", "NIFTY NEXT 50"),
    CatalogEntry("ABB", "ABB India Ltd.", "Capital Goods", "NIFTY NEXT 50"),
    CatalogEntry("HAVELLS", "Havells India Ltd.", "Consumer Durables", "NIFTY NEXT 50"),
    CatalogEntry("VBL", "Varun Beverages Ltd.", "FMCG", "NIFTY NEXT 50"),
    CatalogEntry("GODREJCP", "Godrej Consumer Products Ltd.", "FMCG", "NIFTY NEXT 50"),
    CatalogEntry("DABUR", "Dabur India Ltd.", "FMCG", "NIFTY NEXT 50"),
    CatalogEntry("MARICO", "Marico Ltd.", "FMCG", "NIFTY NEXT 50"),
    CatalogEntry("COLPAL", "Colgate-Palmolive (India) Ltd.", "FMCG", "NIFTY NEXT 50"),
    CatalogEntry("BRITANNIA", "Britannia Industries Ltd.", "FMCG", "NIFTY NEXT 50"),
    CatalogEntry("DIVISLAB", "Divi's Laboratories Ltd.", "Pharma", "NIFTY NEXT 50"),
    CatalogEntry("TORNTPHARM", "Torrent Pharmaceuticals Ltd.", "Pharma", "NIFTY NEXT 50"),
    CatalogEntry("ZYDUSLIFE", "Zydus Lifesciences Ltd.", "Pharma", "NIFTY NEXT 50"),
    CatalogEntry("LUPIN", "Lupin Ltd.", "Pharma", "NIFTY NEXT 50"),
    CatalogEntry("AUROPHARMA", "Aurobindo Pharma Ltd.", "Pharma", "NIFTY NEXT 50"),
    CatalogEntry("DMART", "Avenue Supermarts Ltd.", "Retail", "NIFTY NEXT 50"),
    CatalogEntry("NAUKRI", "Info Edge (India) Ltd.", "Consumer Tech", "NIFTY NEXT 50"),
    CatalogEntry("IRCTC", "Indian Railway Catering & Tourism Corp.", "Travel & Tech", "NIFTY NEXT 50"),
    CatalogEntry("IRFC", "Indian Railway Finance Corporation Ltd.", "Financial Services", "NIFTY NEXT 50"),
    CatalogEntry("BHEL", "Bharat Heavy Electricals Ltd.", "Capital Goods", "NIFTY NEXT 50"),
    CatalogEntry("TATAPOWER", "Tata Power Company Ltd.", "Power & Utilities", "NIFTY NEXT 50"),
    CatalogEntry("GAIL", "GAIL (India) Ltd.", "Energy", "NIFTY NEXT 50"),
    CatalogEntry("IOC", "Indian Oil Corporation Ltd.", "Energy", "NIFTY NEXT 50"),
    CatalogEntry("BPCL", "Bharat Petroleum Corporation Ltd.", "Energy", "NIFTY NEXT 50"),
    CatalogEntry("VEDL", "Vedanta Ltd.", "Metals", "NIFTY NEXT 50"),
    CatalogEntry("JINDALSTEL", "Jindal Steel & Power Ltd.", "Metals", "NIFTY NEXT 50"),
    CatalogEntry("AMBUJACEM", "Ambuja Cements Ltd.", "Materials", "NIFTY NEXT 50"),
    CatalogEntry("SHREECEM", "Shree Cement Ltd.", "Materials", "NIFTY NEXT 50"),
    CatalogEntry("ADANIGREEN", "Adani Green Energy Ltd.", "Power & Utilities", "NIFTY NEXT 50"),
    CatalogEntry("ADANIENSOL", "Adani Energy Solutions Ltd.", "Power & Utilities", "NIFTY NEXT 50"),
    CatalogEntry("TVSMOTOR", "TVS Motor Company Ltd.", "Automobile", "NIFTY NEXT 50"),
    CatalogEntry("MOTHERSON", "Samvardhana Motherson International", "Automobile", "NIFTY NEXT 50"),
    CatalogEntry("BOSCHLTD", "Bosch Ltd.", "Automobile", "NIFTY NEXT 50"),
    CatalogEntry("ICICIGI", "ICICI Lombard General Insurance", "Insurance", "NIFTY NEXT 50"),
    CatalogEntry("ICICIPRULI", "ICICI Prudential Life Insurance", "Insurance", "NIFTY NEXT 50"),
    CatalogEntry("LTIM", "LTIMindtree Ltd.", "IT", "NIFTY NEXT 50"),
    CatalogEntry("PERSISTENT", "Persistent Systems Ltd.", "IT", "NIFTY NEXT 50"),
    CatalogEntry("COFORGE", "Coforge Ltd.", "IT", "NIFTY NEXT 50"),
    CatalogEntry("POLYCAB", "Polycab India Ltd.", "Capital Goods", "NIFTY NEXT 50"),
    CatalogEntry("CGPOWER", "CG Power and Industrial Solutions", "Capital Goods", "NIFTY NEXT 50"),

    # --- NIFTY 500 POPULAR SWING & POSITIONAL LEADERS ---
    CatalogEntry("MAZDOCK", "Mazagon Dock Shipbuilders Ltd.", "Defence", "NIFTY 500"),
    CatalogEntry("COCHINSHIP", "Cochin Shipyard Ltd.", "Defence", "NIFTY 500"),
    CatalogEntry("BDL", "Bharat Dynamics Ltd.", "Defence", "NIFTY 500"),
    CatalogEntry("SOLARINDS", "Solar Industries India Ltd.", "Defence", "NIFTY 500"),
    CatalogEntry("RVNL", "Rail Vikas Nigam Ltd.", "Infrastructure", "NIFTY 500"),
    CatalogEntry("SUZLON", "Suzlon Energy Ltd.", "Power & Utilities", "NIFTY 500"),
    CatalogEntry("NHPC", "NHPC Ltd.", "Power & Utilities", "NIFTY 500"),
    CatalogEntry("SJVN", "SJVN Ltd.", "Power & Utilities", "NIFTY 500"),
    CatalogEntry("IREDA", "Indian Renewable Energy Dev Agency", "Financial Services", "NIFTY 500"),
    CatalogEntry("HUDCO", "Housing & Urban Development Corp.", "Financial Services", "NIFTY 500"),
    CatalogEntry("CDSL", "Central Depository Services (India) Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("BSE", "BSE Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("MCX", "Multi Commodity Exchange of India Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("ANGELONE", "Angel One Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("MUTHOOTFIN", "Muthoot Finance Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("BAJAJHFL", "Bajaj Housing Finance Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("SBICARD", "SBI Cards and Payment Services Ltd.", "Financial Services", "NIFTY 500"),
    CatalogEntry("IDFCFIRSTB", "IDFC First Bank Ltd.", "Banking", "NIFTY 500"),
    CatalogEntry("FEDERALBNK", "The Federal Bank Ltd.", "Banking", "NIFTY 500"),
    CatalogEntry("AUBANK", "AU Small Finance Bank Ltd.", "Banking", "NIFTY 500"),
    CatalogEntry("YESBANK", "Yes Bank Ltd.", "Banking", "NIFTY 500"),
    CatalogEntry("UNIONBANK", "Union Bank of India", "Banking", "NIFTY 500"),
    CatalogEntry("INDIANB", "Indian Bank", "Banking", "NIFTY 500"),
    CatalogEntry("MPHASIS", "Mphasis Ltd.", "IT", "NIFTY 500"),
    CatalogEntry("LTTS", "L&T Technology Services Ltd.", "IT", "NIFTY 500"),
    CatalogEntry("TATAELXSI", "Tata Elxsi Ltd.", "IT", "NIFTY 500"),
    CatalogEntry("KPITTECH", "KPIT Technologies Ltd.", "IT", "NIFTY 500"),
    CatalogEntry("DIXON", "Dixon Technologies (India) Ltd.", "Consumer Durables", "NIFTY 500"),
    CatalogEntry("VOLTAS", "Voltas Ltd.", "Consumer Durables", "NIFTY 500"),
    CatalogEntry("BLUESTARCO", "Blue Star Ltd.", "Consumer Durables", "NIFTY 500"),
    CatalogEntry("CROMPTON", "Crompton Greaves Consumer Electricals", "Consumer Durables", "NIFTY 500"),
    CatalogEntry("CUMMINSIND", "Cummins India Ltd.", "Capital Goods", "NIFTY 500"),
    CatalogEntry("THERMAX", "Thermax Ltd.", "Capital Goods", "NIFTY 500"),
    CatalogEntry("KEI", "KEI Industries Ltd.", "Capital Goods", "NIFTY 500"),
    CatalogEntry("SUZLON", "Suzlon Energy Ltd.", "Power & Utilities", "NIFTY 500"),
    CatalogEntry("APLAPOLLO", "APL Apollo Tubes Ltd.", "Metals", "NIFTY 500"),
    CatalogEntry("SAIL", "Steel Authority of India Ltd.", "Metals", "NIFTY 500"),
    CatalogEntry("NMDC", "NMDC Ltd.", "Metals", "NIFTY 500"),
    CatalogEntry("NATIONALUM", "National Aluminium Company Ltd.", "Metals", "NIFTY 500"),
    CatalogEntry("SRF", "SRF Ltd.", "Chemicals", "NIFTY 500"),
    CatalogEntry("DEEPAKNTR", "Deepak Nitrite Ltd.", "Chemicals", "NIFTY 500"),
    CatalogEntry("PIIND", "PI Industries Ltd.", "Chemicals", "NIFTY 500"),
    CatalogEntry("TATACHEM", "Tata Chemicals Ltd.", "Chemicals", "NIFTY 500"),
    CatalogEntry("GODREJPROP", "Godrej Properties Ltd.", "Real Estate", "NIFTY 500"),
    CatalogEntry("MACROTECH", "Macrotech Developers Ltd. (Lodha)", "Real Estate", "NIFTY 500"),
    CatalogEntry("OBEROIRLTY", "Oberoi Realty Ltd.", "Real Estate", "NIFTY 500"),
    CatalogEntry("PRESTIGE", "Prestige Estates Projects Ltd.", "Real Estate", "NIFTY 500"),
    CatalogEntry("MAXHEALTH", "Max Healthcare Institute Ltd.", "Healthcare", "NIFTY 500"),
    CatalogEntry("FORTIS", "Fortis Healthcare Ltd.", "Healthcare", "NIFTY 500"),
    CatalogEntry("LALPATHLAB", "Dr. Lal PathLabs Ltd.", "Healthcare", "NIFTY 500"),
    CatalogEntry("ALKEM", "Alkem Laboratories Ltd.", "Pharma", "NIFTY 500"),
    CatalogEntry("BIOCON", "Biocon Ltd.", "Pharma", "NIFTY 500"),
    CatalogEntry("LAURUSLABS", "Laurus Labs Ltd.", "Pharma", "NIFTY 500"),
    CatalogEntry("ASHOKLEY", "Ashok Leyland Ltd.", "Automobile", "NIFTY 500"),
    CatalogEntry("BHARATFORG", "Bharat Forge Ltd.", "Automobile", "NIFTY 500"),
    CatalogEntry("EXIDEIND", "Exide Industries Ltd.", "Automobile", "NIFTY 500"),
    CatalogEntry("MRF", "MRF Ltd.", "Automobile", "NIFTY 500"),
    CatalogEntry("PAGEIND", "Page Industries Ltd.", "Retail", "NIFTY 500"),
    CatalogEntry("KALYANKJIL", "Kalyan Jewellers India Ltd.", "Retail", "NIFTY 500"),
    CatalogEntry("JUBLFOOD", "Jubilant FoodWorks Ltd.", "Retail", "NIFTY 500"),
    CatalogEntry("INDHOTEL", "The Indian Hotels Company Ltd.", "Hospitality", "NIFTY 500"),
    CatalogEntry("PAYTM", "One 97 Communications Ltd. (Paytm)", "Consumer Tech", "NIFTY 500"),
    CatalogEntry("POLICYBZR", "PB Fintech Ltd. (Policybazaar)", "Consumer Tech", "NIFTY 500"),
    CatalogEntry("NYKAA", "FSN E-Commerce Ventures Ltd. (Nykaa)", "Consumer Tech", "NIFTY 500"),
    CatalogEntry("DELHIVERY", "Delhivery Ltd.", "Logistics", "NIFTY 500"),
    CatalogEntry("CONCOR", "Container Corporation of India Ltd.", "Logistics", "NIFTY 500"),
    CatalogEntry("IDEA", "Vodafone Idea Ltd.", "Telecom", "NIFTY 500"),
    CatalogEntry("INDUSTOWER", "Indus Towers Ltd.", "Telecom", "NIFTY 500"),
    CatalogEntry("ACC", "ACC Ltd.", "Materials", "NIFTY 500"),
    CatalogEntry("DALBHARAT", "Dalmia Bharat Ltd.", "Materials", "NIFTY 500"),
    CatalogEntry("UBL", "United Breweries Ltd.", "FMCG", "NIFTY 500"),
    CatalogEntry("UNITDSPR", "United Spirits Ltd.", "FMCG", "NIFTY 500"),
    CatalogEntry("PGHH", "Procter & Gamble Hygiene & Health Care", "FMCG", "NIFTY 500"),
    CatalogEntry("PETRONET", "Petronet LNG Ltd.", "Energy", "NIFTY 500"),
    CatalogEntry("IGL", "Indraprastha Gas Ltd.", "Energy", "NIFTY 500"),
    CatalogEntry("ATGL", "Adani Total Gas Ltd.", "Energy", "NIFTY 500"),
    CatalogEntry("JSWENERGY", "JSW Energy Ltd.", "Power & Utilities", "NIFTY 500"),
    CatalogEntry("TORNTPOWER", "Torrent Power Ltd.", "Power & Utilities", "NIFTY 500"),
)

# Deduplicate while preserving order
_DEDUP_CATALOG: dict[str, CatalogEntry] = {}
for _entry in _CATALOG_ITEMS:
    if _entry.symbol not in _DEDUP_CATALOG:
        _DEDUP_CATALOG[_entry.symbol] = _entry

NSE_STOCK_CATALOG: dict[str, CatalogEntry] = _DEDUP_CATALOG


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
    clean_symbol, hinted = _strip_symbol_affixes(symbol)
    if clean_symbol in _INDEX_BY_SYMBOL:
        return _INDEX_BY_SYMBOL[clean_symbol].exchange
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

    idx_meta = _INDEX_BY_SYMBOL.get(clean_symbol)
    if idx_meta is not None:
        return clean_symbol, idx_meta.yahoo_symbol, idx_meta.name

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
    clean_symbol, _ = _strip_symbol_affixes(symbol)
    if clean_symbol in _INDEX_BY_SYMBOL:
        return "Index"
    entry = NSE_STOCK_CATALOG.get(clean_symbol)
    return entry.sector if entry is not None else "Other"


def search_catalog(
    query: str,
    exchange: Exchange = Exchange.NSE,
    limit: int = 25,
) -> list[SymbolSearchItem]:
    """Search NSE_STOCK_CATALOG by ticker, company name, sector, or index universe."""
    raw = query.strip()
    if not raw:
        items = list(NSE_STOCK_CATALOG.values())[:limit]
        return [
            SymbolSearchItem(
                symbol=entry.symbol,
                exchange=exchange,
                company_name=entry.company_name,
                sector=entry.sector,
                index_universe=entry.index_universe,
            )
            for entry in items
        ]

    try:
        needle_upper, hinted = _strip_symbol_affixes(raw)
    except ValueError:
        return []
    effective_exchange = exchange if exchange == Exchange.BSE else (hinted or exchange)
    needle_lower = needle_upper.lower()

    scored: list[tuple[int, SymbolSearchItem]] = []
    for idx_meta in INDIAN_INDICES:
        idx_sym = idx_meta.symbol.upper()
        idx_name_lower = idx_meta.name.lower()
        if idx_sym == needle_upper:
            rank = 0
        elif idx_sym.startswith(needle_upper) or idx_name_lower.startswith(needle_lower):
            rank = 0
        elif needle_upper in idx_sym or needle_lower in idx_name_lower or needle_lower in "index benchmark":
            rank = 1
        else:
            continue
        scored.append(
            (
                rank,
                SymbolSearchItem(
                    symbol=idx_meta.symbol,
                    exchange=idx_meta.exchange,
                    company_name=idx_meta.name,
                    sector="Index",
                    index_universe="Index",
                ),
            )
        )

    for entry in NSE_STOCK_CATALOG.values():
        sym = entry.symbol.upper()
        name_lower = entry.company_name.lower()
        sector_lower = entry.sector.lower()
        univ_lower = entry.index_universe.lower()

        if sym == needle_upper:
            rank = 0
        elif sym.startswith(needle_upper):
            rank = 1
        elif needle_upper in sym:
            rank = 2
        elif needle_lower in name_lower:
            rank = 3
        elif needle_lower in sector_lower or needle_lower in univ_lower:
            rank = 4
        else:
            continue
        scored.append(
            (
                rank,
                SymbolSearchItem(
                    symbol=entry.symbol,
                    exchange=effective_exchange,
                    company_name=entry.company_name,
                    sector=entry.sector,
                    index_universe=entry.index_universe,
                ),
            )
        )

    scored.sort(key=lambda pair: (pair[0], pair[1].symbol))
    return [item for _, item in scored[:limit]]
