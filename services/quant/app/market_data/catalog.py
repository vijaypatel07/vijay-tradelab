"""NSE/BSE equity catalog, sector classification, Indian indices, and symbol normalization."""

from __future__ import annotations

import re
import threading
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
    """Resolve effective exchange from explicit ticker suffix (.NS/.BO) or argument."""
    clean_symbol, hinted = _strip_symbol_affixes(symbol)
    if clean_symbol in _INDEX_BY_SYMBOL:
        return _INDEX_BY_SYMBOL[clean_symbol].exchange
    if hinted is not None:
        return hinted
    if exchange == Exchange.BSE:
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


_SEARCH_STOP_WORDS = frozenset(
    {"ltd", "limited", "the", "and", "of", "co", "company", "corp", "corporation", "inc"}
)

_SEARCH_ABBREVIATIONS = {
    "ltd": "limited",
    "co": "company",
    "corp": "corporation",
}

_INDEX_ALIASES: dict[str, str] = {
    "nifty": "^NSEI",
    "nifty 50": "^NSEI",
    "nifty50": "^NSEI",
    "nsei": "^NSEI",
    "nifty bank": "^NSEBANK",
    "bank nifty": "^NSEBANK",
    "banknifty": "^NSEBANK",
    "nsebank": "^NSEBANK",
    "sensex": "^BSESN",
    "bse sensex": "^BSESN",
    "s and p bse sensex": "^BSESN",
    "sp bse sensex": "^BSESN",
    "bsesn": "^BSESN",
    "nifty it": "^CNXIT",
    "niftyit": "^CNXIT",
    "cnxit": "^CNXIT",
    "fin nifty": "NIFTY_FIN_SERVICE",
    "finnifty": "NIFTY_FIN_SERVICE",
    "nifty financial services": "NIFTY_FIN_SERVICE",
    "nifty fin service": "NIFTY_FIN_SERVICE",
}

_SYMBOL_ALIASES: dict[str, str] = {
    "hul": "HINDUNILVR",
    "l and t": "LT",
    "l t": "LT",
    "airtel": "BHARTIARTL",
    "sbi": "SBIN",
}


def _normalize_search_text(value: str) -> str:
    text = value.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    words = [_SEARCH_ABBREVIATIONS.get(word, word) for word in text.split()]
    return " ".join(words)


def _compact_search_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _edit_distance(a: str, b: str, max_dist: int = 2) -> int:
    """Bounded Levenshtein distance; returns max_dist + 1 when clearly too far."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    if len(a) > len(b):
        a, b = b, a
    previous = list(range(len(a) + 1))
    for i, ca in enumerate(b, start=1):
        current = [i]
        row_min = i
        for j, cb in enumerate(a, start=1):
            cost = 0 if ca == cb else 1
            value = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            current.append(value)
            row_min = min(row_min, value)
        if row_min > max_dist:
            return max_dist + 1
        previous = current
    return previous[-1]


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle:
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _fuzzy_token_match(token: str, word: str) -> bool:
    if not token or not word:
        return False
    if word.startswith(token):
        return True
    threshold = 1 if len(token) <= 4 else 2
    if abs(len(word) - len(token)) <= threshold:
        if _edit_distance(token, word, threshold) <= threshold:
            return True
    if len(token) >= 4 and len(word) > len(token):
        prefix = word[: len(token) + 1]
        if _edit_distance(token, prefix, threshold) <= threshold:
            return True
    return False


def _tokens_match_fields(
    tokens: list[str],
    name_words: tuple[str, ...] | list[str],
    symbol_words: tuple[str, ...] | list[str],
    symbol_compact: str,
    fuzzy: bool = False,
) -> bool:
    if not tokens:
        return False
    for token in tokens:
        if fuzzy:
            matched = (
                any(_fuzzy_token_match(token, word) for word in name_words)
                or any(_fuzzy_token_match(token, word) for word in symbol_words)
                or _fuzzy_token_match(token, symbol_compact)
            )
        else:
            matched = (
                any(word.startswith(token) for word in name_words)
                or any(word.startswith(token) for word in symbol_words)
                or symbol_compact.startswith(token)
            )
        if not matched:
            return False
    return True


def _score_normalized(
    q_norm: str,
    q_compact: str,
    q_tokens: list[str],
    *,
    symbol_upper: str,
    symbol_norm: str,
    symbol_compact: str,
    symbol_words: tuple[str, ...],
    name_norm: str,
    name_compact: str,
    name_words: tuple[str, ...],
    sector_norm: str,
    universe_norm: str,
    include_fuzzy: bool = True,
) -> Optional[tuple[int, int]]:
    """Return (tier, secondary) where lower is better, or None for no match."""
    if (
        symbol_upper == q_norm.upper()
        or symbol_norm == q_norm
        or symbol_compact == q_compact
    ):
        return (0, 0)

    if symbol_norm.startswith(q_norm) or symbol_compact.startswith(q_compact):
        return (1, 0)

    if name_norm == q_norm or name_compact == q_compact:
        return (2, 0)
    if name_norm.startswith(q_norm):
        return (2, 1)

    active_tokens = [
        token for token in q_tokens if token not in _SEARCH_STOP_WORDS
    ] or q_tokens

    if _tokens_match_fields(active_tokens, name_words, symbol_words, symbol_compact):
        # Prefer when query tokens also cover symbol words (e.g. "tata power").
        covered = sum(
            1
            for token in active_tokens
            if symbol_compact.startswith(token)
            or any(word.startswith(token) for word in symbol_words)
        )
        return (3, -covered)

    if len(q_compact) >= 3 and (
        q_norm in name_norm or q_compact in symbol_compact
    ):
        return (4, 0)

    def field_matches(field_norm: str) -> bool:
        if not field_norm:
            return False
        if field_norm == q_norm:
            return True
        words = field_norm.split()
        return bool(active_tokens) and all(
            any(word.startswith(token) for word in words) for token in active_tokens
        )

    if field_matches(sector_norm) or field_matches(universe_norm):
        return (5, 0)

    if not include_fuzzy:
        return None

    if _tokens_match_fields(
        active_tokens, name_words, symbol_words, symbol_compact, fuzzy=True
    ):
        return (6, 0)

    if len(q_compact) >= 3 and _is_subsequence(q_compact, symbol_compact):
        return (7, 0)

    return None


def _score_search_match(
    q_norm: str,
    q_compact: str,
    q_tokens: list[str],
    *,
    symbol: str,
    company_name: str,
    sector: str = "",
    index_universe: str = "",
) -> Optional[tuple[int, int]]:
    symbol_norm = _normalize_search_text(symbol)
    name_norm = _normalize_search_text(company_name)
    return _score_normalized(
        q_norm,
        q_compact,
        q_tokens,
        symbol_upper=symbol.upper(),
        symbol_norm=symbol_norm,
        symbol_compact=_compact_search_text(symbol),
        symbol_words=tuple(symbol_norm.split()) or (symbol_norm,),
        name_norm=name_norm,
        name_compact=_compact_search_text(company_name),
        name_words=tuple(w for w in name_norm.split() if w not in _SEARCH_STOP_WORDS),
        sector_norm=_normalize_search_text(sector),
        universe_norm=_normalize_search_text(index_universe),
    )


def _universe_priority(index_universe: str) -> int:
    value = index_universe.upper()
    if value == "INDEX":
        return 0
    if value == "NIFTY 50":
        return 1
    if value == "NIFTY NEXT 50":
        return 2
    if value == "NIFTY 500":
        return 3
    return 4


@dataclass(frozen=True, slots=True)
class _SearchRecord:
    symbol: str
    symbol_upper: str
    company_name: str
    sector: str
    index_universe: str
    symbol_norm: str
    symbol_compact: str
    symbol_words: tuple[str, ...]
    name_norm: str
    name_compact: str
    name_words: tuple[str, ...]
    sector_norm: str
    universe_norm: str
    universe_priority: int
    matchable: bool = True


def _make_search_record(
    symbol: str,
    company_name: str,
    sector: str,
    index_universe: str,
    *,
    matchable: bool = True,
) -> _SearchRecord:
    symbol_norm = _normalize_search_text(symbol)
    name_norm = _normalize_search_text(company_name)
    return _SearchRecord(
        symbol=symbol,
        symbol_upper=symbol.upper(),
        company_name=company_name,
        sector=sector,
        index_universe=index_universe,
        symbol_norm=symbol_norm,
        symbol_compact=_compact_search_text(symbol),
        symbol_words=tuple(symbol_norm.split()) or (symbol_norm,),
        name_norm=name_norm,
        name_compact=_compact_search_text(company_name),
        name_words=tuple(w for w in name_norm.split() if w not in _SEARCH_STOP_WORDS),
        sector_norm=_normalize_search_text(sector),
        universe_norm=_normalize_search_text(index_universe),
        universe_priority=_universe_priority(index_universe),
        matchable=matchable,
    )


_records_lock = threading.RLock()
_records_cache: Optional[tuple[_SearchRecord, ...]] = None
_records_master_ref: Optional[object] = None


def _get_search_records() -> tuple[_SearchRecord, ...]:
    """Curated catalog records merged with the full NSE equity master list."""
    global _records_cache, _records_master_ref
    from app.market_data.equity_master import get_equity_master

    master = get_equity_master()
    with _records_lock:
        if _records_cache is not None and _records_master_ref is master:
            return _records_cache

        records: list[_SearchRecord] = []
        curated_symbols: set[str] = set()
        for entry in NSE_STOCK_CATALOG.values():
            curated_symbols.add(entry.symbol.upper())
            records.append(
                _make_search_record(
                    entry.symbol,
                    entry.company_name,
                    entry.sector,
                    entry.index_universe,
                )
            )
        for master_entry in master:
            if master_entry.symbol.upper() in curated_symbols:
                continue
            records.append(
                _make_search_record(
                    master_entry.symbol,
                    master_entry.company_name,
                    "Equity",
                    "",
                )
            )
        _records_cache = tuple(records)
        _records_master_ref = master
        return _records_cache


def _search_catalog_scored(
    query: str,
    exchange: Exchange = Exchange.NSE,
    limit: int = 25,
) -> tuple[list[SymbolSearchItem], int]:
    raw = query.strip()
    if not raw:
        items = list(NSE_STOCK_CATALOG.values())[:limit]
        result = [
            SymbolSearchItem(
                symbol=entry.symbol,
                exchange=exchange,
                company_name=entry.company_name,
                sector=entry.sector,
                index_universe=entry.index_universe,
            )
            for entry in items
        ]
        return result, 0

    try:
        cleaned_query, hinted = _strip_symbol_affixes(raw)
    except ValueError:
        return [], 99
    effective_exchange = hinted or exchange
    q_norm = _normalize_search_text(cleaned_query)
    q_compact = _compact_search_text(cleaned_query)
    q_tokens = [token for token in q_norm.split() if token]
    if not q_compact:
        return [], 99

    scored: list[tuple[int, int, int, int, str, SymbolSearchItem]] = []

    for idx_meta in INDIAN_INDICES:
        alias_symbol = _INDEX_ALIASES.get(q_norm)
        if alias_symbol == idx_meta.symbol:
            tier, secondary = 0, 0
        else:
            match = _score_search_match(
                q_norm,
                q_compact,
                q_tokens,
                symbol=idx_meta.symbol,
                company_name=idx_meta.name,
                sector="Index",
                index_universe="Index",
            )
            if match is None:
                continue
            tier, secondary = match
        item = SymbolSearchItem(
            symbol=idx_meta.symbol,
            exchange=idx_meta.exchange,
            company_name=idx_meta.name,
            sector="Index",
            index_universe="Index",
        )
        scored.append((tier, secondary, 0, len(item.symbol), item.symbol, item))

    stock_alias = _SYMBOL_ALIASES.get(q_norm)
    records = _get_search_records()
    fuzzy_candidates: list[_SearchRecord] = []

    def add_record_match(rec: _SearchRecord, tier: int, secondary: int) -> None:
        item = SymbolSearchItem(
            symbol=rec.symbol,
            exchange=effective_exchange,
            company_name=rec.company_name,
            sector=rec.sector,
            index_universe=rec.index_universe,
        )
        scored.append(
            (
                tier,
                secondary,
                rec.universe_priority,
                len(rec.symbol),
                rec.symbol,
                item,
            )
        )

    for rec in records:
        if not rec.matchable:
            continue
        if stock_alias == rec.symbol_upper:
            add_record_match(rec, 0, 0)
            continue
        match = _score_normalized(
            q_norm,
            q_compact,
            q_tokens,
            symbol_upper=rec.symbol_upper,
            symbol_norm=rec.symbol_norm,
            symbol_compact=rec.symbol_compact,
            symbol_words=rec.symbol_words,
            name_norm=rec.name_norm,
            name_compact=rec.name_compact,
            name_words=rec.name_words,
            sector_norm=rec.sector_norm,
            universe_norm=rec.universe_norm,
            include_fuzzy=False,
        )
        if match is None:
            fuzzy_candidates.append(rec)
            continue
        add_record_match(rec, match[0], match[1])

    # Typo-tolerant / subsequence pass only when no direct matches were found.
    if not scored and fuzzy_candidates:
        for rec in fuzzy_candidates:
            match = _score_normalized(
                q_norm,
                q_compact,
                q_tokens,
                symbol_upper=rec.symbol_upper,
                symbol_norm=rec.symbol_norm,
                symbol_compact=rec.symbol_compact,
                symbol_words=rec.symbol_words,
                name_norm=rec.name_norm,
                name_compact=rec.name_compact,
                name_words=rec.name_words,
                sector_norm=rec.sector_norm,
                universe_norm=rec.universe_norm,
                include_fuzzy=True,
            )
            if match is not None:
                add_record_match(rec, match[0], match[1])

    scored.sort(key=lambda row: (row[0], row[1], row[2], row[3], row[4]))
    if any(row[0] <= 3 for row in scored):
        scored = [row for row in scored if row[0] < 6]
    best_tier = scored[0][0] if scored else 99
    return [row[5] for row in scored[:limit]], best_tier


def search_catalog(
    query: str,
    exchange: Exchange = Exchange.NSE,
    limit: int = 25,
) -> list[SymbolSearchItem]:
    """Search all NSE-listed stocks + indices using prefix, token, typo and alias matching."""
    items, _ = _search_catalog_scored(query, exchange, limit)
    return items


def search_symbols(
    query: str,
    exchange: Exchange = Exchange.NSE,
    limit: int = 25,
) -> list[SymbolSearchItem]:
    """Full stock search: local NSE master first, Yahoo Finance fallback for gaps/BSE."""
    raw = query.strip()
    local_items, best_tier = _search_catalog_scored(raw, exchange, limit)
    if not raw:
        return local_items
    if best_tier <= 3 and local_items:
        return local_items

    from app.market_data.remote_search import search_yahoo_symbols

    remote_items = search_yahoo_symbols(raw, exchange, limit=min(limit * 2, 30))
    if not remote_items:
        return local_items

    seen: set[tuple[str, str]] = set()
    merged: list[SymbolSearchItem] = []
    remote_first = best_tier >= 5 or not local_items
    groups = (remote_items, local_items) if remote_first else (local_items, remote_items)
    for group in groups:
        for item in group:
            key = (item.symbol.upper(), item.exchange.value)
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
            if len(merged) >= limit:
                return merged
    return merged
