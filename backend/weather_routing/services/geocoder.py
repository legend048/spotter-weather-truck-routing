import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import requests
from django.conf import settings
from django.core.cache import cache

from weather_routing.services.exceptions import ExternalServiceError, InvalidLocationError

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
REQUEST_HEADERS = {"User-Agent": "SpotterWeatherTruckRouting/1.0"}
_COORD_PATTERN = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_US_COUNTRY_TOKENS = frozenset({"us", "usa", "united states", "united states of america"})

US_STATES: dict[str, str] = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}
STATE_NAME_TO_CODE = {v.lower(): k for k, v in US_STATES.items()}
STATE_NAME_TO_CODE["washington dc"] = "DC"
STATE_NAME_TO_CODE["d.c."] = "DC"

_CENSUS_SUFFIXES = (
    " city and borough",
    " unified government",
    " consolidated government",
    " metro government",
    " urban county",
    " municipality",
    " borough",
    " village",
    " town",
    " city",
    " cdp",
)
_ABBR_PATTERNS = (
    (re.compile(r"\bst\b"), "saint"),
    (re.compile(r"\bste\b"), "sainte"),
    (re.compile(r"\bft\b"), "fort"),
    (re.compile(r"\bmt\b"), "mount"),
    (re.compile(r"\bn\b"), "north"),
    (re.compile(r"\bs\b"), "south"),
    (re.compile(r"\be\b"), "east"),
    (re.compile(r"\bw\b"), "west"),
)

_session = requests.Session()
_session.headers.update(REQUEST_HEADERS)
_places_cache: dict[str, dict[str, list[float]]] | None = None
_places_list: list[tuple[float, float, str, str]] | None = None


@dataclass(frozen=True, slots=True)
class ResolvedLocation:
    query: str
    display_name: str
    latitude: float
    longitude: float


def normalize_city(name: str) -> str:
    value = name.strip().lower()
    value = re.sub(r"\s*\(.*?\)\s*", " ", value).strip()
    for suffix in _CENSUS_SUFFIXES:
        if value.endswith(suffix):
            value = value[: -len(suffix)].strip()
            break
    value = re.sub(r"[.,'\-/]", " ", value)
    for pat, repl in _ABBR_PATTERNS:
        value = pat.sub(repl, value)
    return re.sub(r"\s+", " ", value).strip()


def _parse_state_code(token: str) -> str | None:
    cleaned = token.strip()
    upper = cleaned.upper()
    if upper in US_STATES:
        return upper
    return STATE_NAME_TO_CODE.get(cleaned.lower())


def _load_places() -> tuple[dict[str, dict[str, list[float]]], list[tuple[float, float, str, str]]]:
    global _places_cache, _places_list
    if _places_cache is None or _places_list is None:
        places_path = Path(settings.DATA_DIR) / "us_places.json"
        if places_path.exists():
            _places_cache = json.loads(places_path.read_text(encoding="utf-8"))
        else:
            _places_cache = {"exact": {}, "compact": {}}
        entries: list[tuple[float, float, str, str]] = []
        for key, coords in _places_cache.get("exact", {}).items():
            state, _, city = key.partition("|")
            if state and city and len(coords) == 2:
                entries.append((float(coords[0]), float(coords[1]), city.title(), state))
        _places_list = entries
    return _places_cache, _places_list


def nearest_us_place(
    target_lat: float,
    target_lon: float,
    exclude_points: list[tuple[float, float]] | None = None,
    min_separation_miles: float = 0.0,
) -> tuple[float, float, str]:
    """Return nearest dry-land US place (lat, lon, 'City, ST') to target coordinates."""
    _, entries = _load_places()
    if not entries:
        return target_lat, target_lon, f"{target_lat:.2f}, {target_lon:.2f}"

    cos_l = max(0.2, math.cos(math.radians(target_lat)))
    min_sep_sq = min_separation_miles * min_separation_miles

    best_entry: tuple[float, float, str, str] | None = None
    best_dist_sq = float("inf")
    fallback_entry: tuple[float, float, str, str] | None = None
    fallback_dist_sq = float("inf")

    for lat, lon, city, state in entries:
        d_sq = ((lat - target_lat) * 69.055) ** 2 + ((lon - target_lon) * 69.172 * cos_l) ** 2
        if d_sq < fallback_dist_sq:
            fallback_dist_sq = d_sq
            fallback_entry = (lat, lon, city, state)
        if d_sq >= best_dist_sq:
            continue
        if exclude_points:
            city_lower = city.lower()
            if "island" in city_lower or "isle" in city_lower:
                continue
        if exclude_points and min_sep_sq > 0.0:
            too_close = False
            for elat, elon in exclude_points:
                ed_sq = ((lat - elat) * 69.055) ** 2 + ((lon - elon) * 69.172 * cos_l) ** 2
                if ed_sq < min_sep_sq:
                    too_close = True
                    break
            if too_close:
                continue
        best_dist_sq = d_sq
        best_entry = (lat, lon, city, state)

    chosen = best_entry or fallback_entry
    assert chosen is not None
    return chosen[0], chosen[1], f"{chosen[2]}, {chosen[3]}"


_MAJOR_FREIGHT_HUBS: frozenset[str] = frozenset(
    {
        "new york, ny",
        "los angeles, ca",
        "chicago, il",
        "houston, tx",
        "phoenix, az",
        "philadelphia, pa",
        "san antonio, tx",
        "san diego, ca",
        "dallas, tx",
        "austin, tx",
        "jacksonville, fl",
        "fort worth, tx",
        "columbus, oh",
        "charlotte, nc",
        "indianapolis, in",
        "san francisco, ca",
        "seattle, wa",
        "denver, co",
        "boston, ma",
        "el paso, tx",
        "detroit, mi",
        "nashville, tn",
        "memphis, tn",
        "portland, or",
        "oklahoma city, ok",
        "las vegas, nv",
        "louisville, ky",
        "baltimore, md",
        "milwaukee, wi",
        "albuquerque, nm",
        "tucson, az",
        "fresno, ca",
        "sacramento, ca",
        "kansas city, mo",
        "atlanta, ga",
        "omaha, ne",
        "miami, fl",
        "minneapolis, mn",
        "salt lake city, ut",
        "buffalo, ny",
        "boise, id",
        "st. louis, mo",
        "saint louis, mo",
    }
)


def suggest_places(query: str, limit: int = 6) -> list[dict]:
    """Return fast offline US place suggestions from the in-memory gazetteer."""
    q = (query or "").strip().lower()
    if len(q) < 2:
        return []

    city_q, has_comma, state_q = q.partition(",")
    city_q = city_q.strip()
    state_q = state_q.strip()
    if not city_q:
        return []

    _, entries = _load_places()
    matches: list[tuple[int, int, int, str, float, float]] = []
    seen: set[str] = set()
    for lat, lon, city_title, state_code in entries:
        city_lower = city_title.lower()
        if not city_lower.startswith(city_q):
            continue
        if has_comma and state_q and not state_code.lower().startswith(state_q):
            continue
        label = f"{city_title}, {state_code}"
        if label in seen:
            continue
        seen.add(label)
        exact_rank = 0 if city_lower == city_q else 1
        hub_rank = 0 if label.lower() in _MAJOR_FREIGHT_HUBS else 1
        matches.append((exact_rank, hub_rank, len(city_title), label, lat, lon))

    matches.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    return [
        {"label": label, "lat": round(lat, 4), "lon": round(lon, 4)}
        for _, _, _, label, lat, lon in matches[:limit]
    ]


def resolve_location(raw_query: str) -> ResolvedLocation:
    raw = (raw_query or "").strip()
    if not raw:
        raise InvalidLocationError("Location cannot be empty.")

    coord_match = _COORD_PATTERN.match(raw)
    if coord_match:
        lat = float(coord_match.group(1))
        lon = float(coord_match.group(2))
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise InvalidLocationError(f"Coordinates out of range: '{raw}'.")
        return ResolvedLocation(raw, f"{lat:.4f}, {lon:.4f}", lat, lon)

    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) >= 2 and parts[-1].lower() in _US_COUNTRY_TOKENS:
        parts = parts[:-1]

    if len(parts) == 2:
        state_code = _parse_state_code(parts[1])
        if state_code is not None:
            places, _ = _load_places()
            norm = normalize_city(parts[0])
            coords = places["exact"].get(f"{state_code}|{norm}")
            if coords is None:
                coords = places["compact"].get(f"{state_code}|{norm.replace(' ', '')}")
            if coords is not None:
                return ResolvedLocation(
                    raw, f"{parts[0].title()}, {state_code}", float(coords[0]), float(coords[1])
                )

    digest = hashlib.sha256(raw.lower().encode("utf-8")).hexdigest()[:24]
    cache_key = f"geocode:v1:{digest}"
    cached = cache.get(cache_key)
    if cached is not None:
        if cached.get("not_found"):
            raise InvalidLocationError(f"Could not find location: '{raw}'.")
        return ResolvedLocation(raw, cached["display_name"], cached["lat"], cached["lon"])

    try:
        resp = _session.get(
            NOMINATIM_SEARCH_URL,
            params={"q": raw, "format": "jsonv2", "addressdetails": 1, "limit": 1},
            timeout=10,
        )
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as exc:
        raise ExternalServiceError(f"Geocoding service failed for '{raw}': {exc}") from exc

    if not results:
        cache.set(cache_key, {"not_found": True})
        raise InvalidLocationError(f"Could not find location: '{raw}'.")

    top = results[0]
    lat = float(top["lat"])
    lon = float(top["lon"])
    display = str(top.get("display_name", raw))
    cache.set(cache_key, {"display_name": display, "lat": lat, "lon": lon})
    return ResolvedLocation(raw, display, lat, lon)
