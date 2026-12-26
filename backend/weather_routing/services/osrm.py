import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests
from django.core.cache import cache

from weather_routing.services.exceptions import ExternalServiceError, InvalidLocationError
from weather_routing.services.geocoder import nearest_us_place

OSRM_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
METERS_PER_MILE = 1609.344
EARTH_RADIUS_MILES = 3958.7613
MILES_PER_DEG_LAT = 69.055
MILES_PER_DEG_LON_EQ = 69.172
TRUCK_MAX_AVG_MPH = 65.0
REQUEST_HEADERS = {"User-Agent": "SpotterWeatherTruckRouting/1.0"}

_session = requests.Session()
_session.headers.update(REQUEST_HEADERS)


@dataclass(frozen=True, slots=True)
class RawRoute:
    distance_miles: float
    duration_hours: float
    coordinates: list[tuple[float, float]]  # (lat, lon)
    via_label: str | None = None


@dataclass(frozen=True, slots=True)
class SampledCheckpoint:
    index: int
    mile_marker: float
    segment_miles: float
    lat: float
    lon: float
    coord_index: int


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1 = math.radians(lat1)
    rlat2 = math.radians(lat2)
    dlat = rlat2 - rlat1
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2.0) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    coords: list[tuple[float, float]] = []
    index = 0
    lat = 0
    lon = 0
    length = len(encoded)
    while index < length:
        shift = 0
        result = 0
        while True:
            byte = ord(encoded[index]) - 63
            index += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
        lat += ~(result >> 1) if (result & 1) else (result >> 1)
        shift = 0
        result = 0
        while True:
            byte = ord(encoded[index]) - 63
            index += 1
            result |= (byte & 0x1F) << shift
            shift += 5
            if byte < 0x20:
                break
        lon += ~(result >> 1) if (result & 1) else (result >> 1)
        coords.append((lat / 1e5, lon / 1e5))
    return coords


def cumulative_route_miles(
    coords: list[tuple[float, float]], total_distance_miles: float
) -> list[float]:
    if not coords:
        return []
    cum = [0.0]
    for i in range(1, len(coords)):
        cum.append(cum[-1] + haversine_miles(*coords[i - 1], *coords[i]))
    raw_total = cum[-1]
    if raw_total <= 0.0:
        return [0.0] * len(coords)
    scale = total_distance_miles / raw_total if total_distance_miles > 0 else 1.0
    return [m * scale for m in cum]


def downsample_geojson_coords(
    coords: list[tuple[float, float]], max_points: int = 320
) -> list[list[float]]:
    if not coords:
        return []
    if len(coords) <= max_points:
        return [[round(lon, 5), round(lat, 5)] for lat, lon in coords]
    step = (len(coords) - 1) / (max_points - 1)
    sampled = [coords[int(round(i * step))] for i in range(max_points - 1)]
    sampled.append(coords[-1])
    return [[round(lon, 5), round(lat, 5)] for lat, lon in sampled]


def sample_route_checkpoints(
    coords: list[tuple[float, float]], total_distance_miles: float, interval_miles: int
) -> list[SampledCheckpoint]:
    if not coords:
        return []
    if total_distance_miles <= 0.5 or len(coords) == 1:
        return [
            SampledCheckpoint(
                index=0,
                mile_marker=0.0,
                segment_miles=max(0.0, total_distance_miles),
                lat=coords[0][0],
                lon=coords[0][1],
                coord_index=0,
            )
        ]

    cum = cumulative_route_miles(coords, total_distance_miles)
    targets: list[float] = []
    cur = 0.0
    while cur < total_distance_miles:
        targets.append(cur)
        cur += float(interval_miles)
    if not targets or total_distance_miles - targets[-1] >= 1.0:
        targets.append(total_distance_miles)
    elif len(targets) >= 1:
        targets[-1] = total_distance_miles

    points: list[tuple[float, float, float, int]] = []
    ptr = 0
    last_idx = len(coords) - 1
    for target in targets:
        while ptr < last_idx and cum[ptr + 1] < target:
            ptr += 1
        if ptr >= last_idx or abs(cum[ptr] - target) < 1e-6:
            points.append((target, coords[ptr][0], coords[ptr][1], ptr))
        else:
            span = cum[ptr + 1] - cum[ptr]
            t = 0.0 if span <= 1e-9 else (target - cum[ptr]) / span
            lat = coords[ptr][0] + t * (coords[ptr + 1][0] - coords[ptr][0])
            lon = coords[ptr][1] + t * (coords[ptr + 1][1] - coords[ptr][1])
            points.append((target, lat, lon, ptr))

    n = len(points)
    checkpoints: list[SampledCheckpoint] = []
    for i, (mile, lat, lon, c_idx) in enumerate(points):
        if n == 1:
            seg = total_distance_miles
        elif i == 0:
            seg = (points[1][0] - mile) / 2.0
        elif i == n - 1:
            seg = (mile - points[n - 2][0]) / 2.0
        else:
            seg = (points[i + 1][0] - points[i - 1][0]) / 2.0
        checkpoints.append(
            SampledCheckpoint(
                index=i,
                mile_marker=mile,
                segment_miles=seg,
                lat=lat,
                lon=lon,
                coord_index=c_idx,
            )
        )
    return checkpoints


def _parse_osrm_route(route_obj: dict, via_label: str | None = None) -> RawRoute:
    dist_miles = float(route_obj["distance"]) / METERS_PER_MILE
    osrm_hours = float(route_obj["duration"]) / 3600.0
    # Heavy truck travel time respects a 65 mph average speed cap.
    truck_hours = max(osrm_hours, dist_miles / TRUCK_MAX_AVG_MPH)
    return RawRoute(
        distance_miles=dist_miles,
        duration_hours=truck_hours,
        coordinates=decode_polyline(route_obj["geometry"]),
        via_label=via_label,
    )


def _fetch_osrm_request(coords_param: str, alternatives: bool = False) -> dict:
    params = {"overview": "full", "geometries": "polyline"}
    if alternatives:
        params["alternatives"] = "3"
    resp = _session.get(f"{OSRM_BASE_URL}/{coords_param}", params=params, timeout=15)
    resp.raise_for_status()
    return resp.json()


def _route_midpoint(coords: list[tuple[float, float]]) -> tuple[float, float]:
    if not coords:
        return 0.0, 0.0
    return coords[len(coords) // 2]


def _is_distinct_route(candidate: RawRoute, existing: list[RawRoute], strict: bool = True) -> bool:
    cand_mid = _route_midpoint(candidate.coordinates)
    for route in existing:
        dist_diff = abs(candidate.distance_miles - route.distance_miles)
        dist_thresh = max(2.0, 0.015 * route.distance_miles) if strict else 0.4
        ex_mid = _route_midpoint(route.coordinates)
        mid_diff = haversine_miles(*cand_mid, *ex_mid)
        mid_thresh = 5.0 if strict else 0.5
        if dist_diff <= dist_thresh and mid_diff <= mid_thresh:
            return False
    return True


def _fetch_via_candidate(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    via_lat: float,
    via_lon: float,
    via_label: str,
) -> RawRoute | None:
    coords_param = (
        f"{start_lon:.6f},{start_lat:.6f};{via_lon:.6f},{via_lat:.6f};{end_lon:.6f},{end_lat:.6f}"
    )
    try:
        payload = _fetch_osrm_request(coords_param, alternatives=False)
    except requests.RequestException:
        return None
    if payload.get("code") != "Ok" or not payload.get("routes"):
        return None
    return _parse_osrm_route(payload["routes"][0], via_label=via_label)


def fetch_three_routes(
    start_lat: float, start_lon: float, end_lat: float, end_lon: float
) -> list[RawRoute]:
    """Fetch 3 distinct driving routes between start and end using OSRM + via-waypoint fallback."""
    cache_key = f"osrm3:v1:{start_lat:.4f},{start_lon:.4f}:{end_lat:.4f},{end_lon:.4f}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    coords_param = f"{start_lon:.6f},{start_lat:.6f};{end_lon:.6f},{end_lat:.6f}"
    try:
        payload = _fetch_osrm_request(coords_param, alternatives=True)
    except requests.RequestException as exc:
        raise ExternalServiceError(f"Routing service request failed: {exc}") from exc

    code = payload.get("code")
    raw_items = payload.get("routes") or []
    if code == "NoRoute":
        raise InvalidLocationError("No drivable route found between origin and destination.")
    if code != "Ok" or not raw_items:
        raise ExternalServiceError(f"Routing service returned error code: {code}")

    routes: list[RawRoute] = []
    for item in raw_items[:3]:
        parsed = _parse_osrm_route(item)
        mid_lat, mid_lon = _route_midpoint(parsed.coordinates)
        _, _, label = nearest_us_place(mid_lat, mid_lon)
        routes.append(
            RawRoute(
                distance_miles=parsed.distance_miles,
                duration_hours=parsed.duration_hours,
                coordinates=parsed.coordinates,
                via_label=label,
            )
        )

    if len(routes) < 3:
        mid_lat = (start_lat + end_lat) / 2.0
        cos_m = max(0.2, math.cos(math.radians(mid_lat)))
        dx = (end_lon - start_lon) * MILES_PER_DEG_LON_EQ * cos_m
        dy = (end_lat - start_lat) * MILES_PER_DEG_LAT
        straight_miles = max(1.0, math.hypot(dx, dy))
        nx, ny = -dy / straight_miles, dx / straight_miles

        offsets = [
            (1.0, 0.15, 0.50),
            (-1.0, 0.15, 0.50),
            (1.0, 0.26, 0.40),
            (-1.0, 0.26, 0.60),
        ]
        via_candidates: list[tuple[float, float, str]] = []
        seen_via: set[str] = set()
        excludes = [(start_lat, start_lon), (end_lat, end_lon)]
        min_sep = min(12.0, straight_miles * 0.25)

        for sign, perp_frac, along_frac in offsets:
            base_lat = start_lat + along_frac * (end_lat - start_lat)
            base_lon = start_lon + along_frac * (end_lon - start_lon)
            off_miles = max(10.0, min(145.0, straight_miles * perp_frac)) * sign
            tlat = base_lat + (ny * off_miles) / MILES_PER_DEG_LAT
            tlon = base_lon + (nx * off_miles) / (MILES_PER_DEG_LON_EQ * cos_m)
            vlat, vlon, vlabel = nearest_us_place(tlat, tlon, excludes, min_sep)
            if vlabel not in seen_via:
                seen_via.add(vlabel)
                via_candidates.append((vlat, vlon, vlabel))

        base_miles = routes[0].distance_miles
        base_hours = routes[0].duration_hours
        relaxed_pool: list[RawRoute] = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(
                    _fetch_via_candidate,
                    start_lat,
                    start_lon,
                    end_lat,
                    end_lon,
                    vlat,
                    vlon,
                    vlabel,
                )
                for vlat, vlon, vlabel in via_candidates
            ]
            for fut in futures:
                cand = fut.result()
                if cand is None:
                    continue
                within_detour = cand.distance_miles <= max(
                    base_miles * 1.65, base_miles + 10.0
                ) and cand.duration_hours <= max(base_hours * 1.65, base_hours + 1.0)
                if (
                    len(routes) < 3
                    and within_detour
                    and _is_distinct_route(cand, routes, strict=True)
                ):
                    routes.append(cand)
                else:
                    relaxed_pool.append(cand)

        if len(routes) < 3:
            for cand in relaxed_pool:
                if _is_distinct_route(cand, routes, strict=False):
                    routes.append(cand)
                if len(routes) >= 3:
                    break

    cache.set(cache_key, routes, timeout=1800)
    return routes
