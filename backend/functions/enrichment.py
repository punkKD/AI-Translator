"""External lookups that enrich a structured image-translate result:
currency conversion, a representative dish photo, and matching a scanned
restaurant/landmark to a real place.

Every function here degrades gracefully (returns None) on any network or
API error rather than raising -- a failed enrichment lookup should never
break the actual translation the user came here for. The core menu/place
extraction from imageTextGrabber.py works completely fine with every
function in this file returning None every time.
"""

import json
import os
import re
import time
import urllib.parse
import urllib.request

GOOGLE_PLACES_API_KEY = os.getenv("GOOGLE_PLACES_API_KEY", "")

_HTTP_TIMEOUT = 5  # seconds -- an enrichment lookup should never make the
                    # user wait long; better to skip it than stall the response


def _get_json(url: str) -> dict | None:
    """Fetches and parses JSON from a URL, returning None on any failure
    (network error, timeout, non-200, invalid JSON) rather than raising."""
    try:
        with urllib.request.urlopen(url, timeout=_HTTP_TIMEOUT) as response:
            if response.status != 200:
                return None
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------- currency --

# Menus print symbols or local words, not ISO codes -- and frankfurter only
# understands ISO codes, so "¥"/"원"/"$" used to fail every conversion.
# Unambiguous markers map directly; "¥" and bare "$" depend on the menu's
# language (¥ is JPY in Japan, CNY in China; a bare "$" is too ambiguous
# to guess outside a known language, so it maps only where the source
# language makes the currency clear).
_CURRENCY_MARKERS = {
    "₩": "KRW", "원": "KRW", "won": "KRW",
    "円": "JPY", "yen": "JPY",
    "元": "CNY", "rmb": "CNY", "人民币": "CNY", "块": "CNY",
    "€": "EUR", "£": "GBP", "₫": "VND", "đ": "VND", "฿": "THB", "₹": "INR",
    "₱": "PHP", "₺": "TRY", "₽": "RUB", "₪": "ILS", "rp": "IDR", "zł": "PLN",
    "us$": "USD", "nt$": "TWD", "hk$": "HKD", "s$": "SGD", "a$": "AUD", "c$": "CAD", "nz$": "NZD",
}
_YEN_BY_LANG = {"ja": "JPY", "zh": "CNY"}
_DOLLAR_BY_LANG = {"en": "USD", "zh": "TWD", "vi": "USD"}


def normalize_currency(raw: str, source_lang: str = "") -> str | None:
    """Turns whatever the menu printed ("¥", "원", "usd", "NT$") into an
    ISO 4217 code, or None if it can't be determined with confidence."""
    value = (raw or "").strip()
    if not value:
        return None
    if len(value) == 3 and value.isascii() and value.isalpha():
        return value.upper()
    lowered = value.lower()
    if lowered in _CURRENCY_MARKERS:
        return _CURRENCY_MARKERS[lowered]
    if value in ("¥", "￥"):
        return _YEN_BY_LANG.get(source_lang)
    if value == "$":
        return _DOLLAR_BY_LANG.get(source_lang)
    return None


_PRICE_RE = re.compile(r"\d[\d,.\s]*")


def parse_price(raw: str) -> float | None:
    """"1,200" -> 1200.0, "12.50" -> 12.5, "₩8,000원" -> 8000.0. A comma
    followed by exactly two digits at the end is treated as a decimal
    comma ("12,50" -> 12.5); every other comma/space is a thousands
    separator."""
    match = _PRICE_RE.search(raw or "")
    if not match:
        return None
    number = match.group(0).strip().replace(" ", "")
    if re.fullmatch(r"\d+,\d{2}", number):
        number = number.replace(",", ".")
    else:
        number = number.replace(",", "")
    try:
        return float(number)
    except ValueError:
        return None


_RATE_TTL_SECONDS = 3600
_rate_cache: dict[tuple[str, str], tuple[float, float]] = {}  # (from, to) -> (rate, fetched_at)


def _get_rate(from_currency: str, to_currency: str) -> float | None:
    """One rate lookup per currency pair per hour, instead of one HTTP call
    per dish (a 104-dish menu used to make 104 sequential calls)."""
    key = (from_currency, to_currency)
    cached = _rate_cache.get(key)
    if cached and time.time() - cached[1] < _RATE_TTL_SECONDS:
        return cached[0]

    data = _get_json(f"https://api.frankfurter.app/latest?from={from_currency}&to={to_currency}")
    rate = (data or {}).get("rates", {}).get(to_currency)
    if rate is None:
        return None
    _rate_cache[key] = (float(rate), time.time())
    return float(rate)


def convert_currency(amount: float, from_currency: str, to_currency: str) -> float | None:
    """Converts an amount using frankfurter.app -- free, keyless, ECB-rate
    based. Both currencies must already be ISO codes (see
    normalize_currency()). Returns None if the currencies match (nothing to
    convert) or the lookup fails for any reason.
    """
    from_currency = (from_currency or "").upper().strip()
    to_currency = (to_currency or "").upper().strip()

    if not from_currency or not to_currency or from_currency == to_currency:
        return None

    rate = _get_rate(from_currency, to_currency)
    return round(amount * rate, 2) if rate is not None else None


# -------------------------------------------------------------- dish photo --

def find_dish_photo(dish_name: str) -> str | None:
    """Tries Wikimedia Commons first (free, no key, decent coverage for
    well-known dishes), and returns None if nothing is found -- callers
    should fall back to a generic category icon rather than show nothing
    or guess at a Google Custom Search call (which needs its own key/quota
    and isn't wired up here; see the module docstring for why this stays
    a clean single-tier lookup rather than chaining in a second provider
    by default).
    """
    query = urllib.parse.quote(dish_name)
    url = (
        "https://commons.wikimedia.org/w/api.php"
        f"?action=query&generator=search&gsrnamespace=6&gsrsearch={query}"
        "&gsrlimit=1&prop=imageinfo&iiprop=url&format=json"
    )
    data = _get_json(url)
    if data is None:
        return None

    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        imageinfo = page.get("imageinfo")
        if imageinfo:
            return imageinfo[0].get("url")

    return None


# ------------------------------------------------------------------ places --

def find_place(query: str, country: str = "", lat: float | None = None, lng: float | None = None) -> dict | None:
    """Google Places Text Search. Requires GOOGLE_PLACES_API_KEY to be
    set -- returns None immediately (no wasted call) if it isn't
    configured, so this feature degrades cleanly for anyone who hasn't
    set up billing for it.

    location_bias (lat/lng), when given, is passed as a bias toward
    nearby results rather than a hard filter -- a user's shared GPS
    position should make a genuinely nearby match more likely to win over
    a same-named place elsewhere, without ruling out real matches slightly
    outside an arbitrary radius.
    """
    if not GOOGLE_PLACES_API_KEY:
        return None

    search_text = f"{query} {country}".strip()
    params = {
        "query": search_text,
        "key": GOOGLE_PLACES_API_KEY,
    }
    if lat is not None and lng is not None:
        params["location"] = f"{lat},{lng}"
        params["radius"] = "5000"

    url = "https://maps.googleapis.com/maps/api/place/textsearch/json?" + urllib.parse.urlencode(params)
    data = _get_json(url)
    if data is None or data.get("status") != "OK":
        return None

    results = data.get("results", [])
    if not results:
        return None

    top = results[0]
    return {
        "matched_name": top.get("name", ""),
        "matched_address": top.get("formatted_address", ""),
        "place_id": top.get("place_id", ""),
        "place_type": (top.get("types") or [""])[0],
    }
