import math
import time
from datetime import UTC, datetime, timedelta

from weather_routing.services.geocoder import resolve_location
from weather_routing.services.osrm import (
    MILES_PER_DEG_LAT,
    MILES_PER_DEG_LON_EQ,
    RawRoute,
    SampledCheckpoint,
    downsample_geojson_coords,
    fetch_three_routes,
    sample_route_checkpoints,
)
from weather_routing.services.risk import (
    RISK_COLORS,
    RISK_LABELS,
    build_recommendation_reason,
    classify_weather_risk,
    route_sort_key,
)
from weather_routing.services.weather import fetch_weather_grid, quantize_coord

MAX_CORRIDOR_GRID_POINTS = 140
HEATMAP_HOURS = 49  # 0..48 hours inclusive


def _build_colored_segments(
    coords: list[tuple[float, float]], checkpoints: list[dict]
) -> list[dict]:
    """Partition route polyline into contiguous GeoJSON LineStrings colored by checkpoint risk."""
    if len(coords) < 2 or not checkpoints:
        return []

    n_cp = len(checkpoints)
    n_pts = len(coords)
    cp_indices = [min(n_pts - 1, max(0, int(cp["coord_index"]))) for cp in checkpoints]

    # Map each vertex to nearest checkpoint index using midpoints.
    vertex_risk: list[int] = []
    cur_cp = 0
    for v in range(n_pts):
        while cur_cp < n_cp - 1:
            mid = (cp_indices[cur_cp] + cp_indices[cur_cp + 1]) / 2.0
            if v > mid:
                cur_cp += 1
            else:
                break
        vertex_risk.append(int(checkpoints[cur_cp]["risk_score"]))

    features: list[dict] = []
    run_start = 0
    for i in range(1, n_pts):
        if vertex_risk[i] != vertex_risk[run_start]:
            seg_pts = coords[run_start : i + 1]
            score = vertex_risk[run_start]
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "risk_score": score,
                        "risk_label": RISK_LABELS[score],
                        "color": RISK_COLORS[score],
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": downsample_geojson_coords(seg_pts, max_points=80),
                    },
                }
            )
            run_start = i

    tail_pts = coords[run_start:]
    if len(tail_pts) >= 2:
        score = vertex_risk[run_start]
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "risk_score": score,
                    "risk_label": RISK_LABELS[score],
                    "color": RISK_COLORS[score],
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": downsample_geojson_coords(tail_pts, max_points=80),
                },
            }
        )
    return features


def _build_corridor_padding(
    raw_routes: list[RawRoute],
    route_checkpoints: list[list[SampledCheckpoint]],
    lateral_miles: float = 22.0,
) -> list[tuple[float, float]]:
    """Generate lateral points along each route so the weather heatmap forms a wide corridor."""
    pads: list[tuple[float, float]] = []
    for route, cps in zip(raw_routes, route_checkpoints, strict=True):
        if len(cps) < 2:
            continue
        stride = max(1, len(cps) // 10)
        for i in range(0, len(cps), stride):
            cp = cps[i]
            nxt = cps[min(len(cps) - 1, i + 1)]
            prv = cps[max(0, i - 1)]
            cos_l = max(0.2, math.cos(math.radians(cp.lat)))
            dx = (nxt.lon - prv.lon) * MILES_PER_DEG_LON_EQ * cos_l
            dy = (nxt.lat - prv.lat) * MILES_PER_DEG_LAT
            length = math.hypot(dx, dy)
            if length <= 1e-6:
                continue
            nx, ny = -dy / length, dx / length
            for sign in (-1.0, 1.0):
                plat = cp.lat + (ny * lateral_miles * sign) / MILES_PER_DEG_LAT
                plon = cp.lon + (nx * lateral_miles * sign) / (MILES_PER_DEG_LON_EQ * cos_l)
                pads.append((plat, plon))
    return pads


def analyze_truck_routes(
    origin_query: str,
    destination_query: str,
    departure_time: datetime | None = None,
    load_weight_lbs: float = 35000.0,
    sample_interval_miles: int = 25,
) -> dict:
    t0 = time.perf_counter()
    dep_utc = (
        datetime.now(UTC)
        if departure_time is None
        else (
            departure_time.replace(tzinfo=UTC)
            if departure_time.tzinfo is None
            else departure_time.astimezone(UTC)
        )
    )

    origin = resolve_location(origin_query)
    destination = resolve_location(destination_query)
    raw_routes = fetch_three_routes(
        origin.latitude, origin.longitude, destination.latitude, destination.longitude
    )

    route_checkpoints = [
        sample_route_checkpoints(r.coordinates, r.distance_miles, sample_interval_miles)
        for r in raw_routes
    ]

    # Collect unique checkpoint coords first, then fill budget with lateral corridor padding.
    all_cp_coords = [(cp.lat, cp.lon) for cps in route_checkpoints for cp in cps]
    unique_cp_cells = list(dict.fromkeys(quantize_coord(lat, lon) for lat, lon in all_cp_coords))
    padding_coords = _build_corridor_padding(raw_routes, route_checkpoints, lateral_miles=22.0)

    heatmap_cells: list[tuple[float, float]] = list(unique_cp_cells)
    seen_cells = set(heatmap_cells)
    for plat, plon in padding_coords:
        cell = quantize_coord(plat, plon)
        if cell in seen_cells:
            continue
        if len(heatmap_cells) >= MAX_CORRIDOR_GRID_POINTS:
            break
        seen_cells.add(cell)
        heatmap_cells.append(cell)

    weather_grid = fetch_weather_grid(heatmap_cells)

    routes_out: list[dict] = []
    for idx, (raw, cps) in enumerate(zip(raw_routes, route_checkpoints, strict=True)):
        miles_by_risk = {label: 0.0 for label in RISK_LABELS.values()}
        weighted_risk_sum = 0.0
        max_risk_score = 0
        cp_payload: list[dict] = []

        for cp in cps:
            frac = 0.0 if raw.distance_miles <= 0 else cp.mile_marker / raw.distance_miles
            eta_utc = dep_utc + timedelta(hours=raw.duration_hours * frac)
            cell = quantize_coord(cp.lat, cp.lon)
            series = weather_grid[cell]
            wind, rain, snow, temp_f = series.at_datetime(eta_utc)
            risk = classify_weather_risk(wind, rain, snow, load_weight_lbs)

            miles_by_risk[risk.label] += cp.segment_miles
            weighted_risk_sum += risk.score * cp.segment_miles
            if risk.score > max_risk_score:
                max_risk_score = risk.score

            cp_payload.append(
                {
                    "index": cp.index,
                    "coord_index": cp.coord_index,
                    "mile_marker": round(cp.mile_marker, 1),
                    "segment_miles": round(cp.segment_miles, 1),
                    "lat": round(cp.lat, 5),
                    "lon": round(cp.lon, 5),
                    "eta_utc": eta_utc.isoformat(),
                    "wind_mph": round(wind, 1),
                    "rain_in_hr": round(rain, 2),
                    "snow_in_hr": round(snow, 2),
                    "temp_f": round(temp_f, 1),
                    "risk_score": risk.score,
                    "risk_label": risk.label,
                    "risk_color": risk.color,
                    "load_escalated": risk.load_escalated,
                    "reasons": risk.reasons,
                }
            )

        avg_risk = weighted_risk_sum / max(raw.distance_miles, 0.01)
        arrival_utc = dep_utc + timedelta(hours=raw.duration_hours)
        via_text = f"Via {raw.via_label}" if raw.via_label else f"Option {idx + 1}"
        segments = _build_colored_segments(raw.coordinates, cp_payload)
        # Remove internal coord_index before sending over JSON.
        for cp_item in cp_payload:
            cp_item.pop("coord_index", None)

        routes_out.append(
            {
                "id": f"route-{idx + 1}",
                "name": via_text,
                "corridor_label": raw.via_label or f"Corridor {idx + 1}",
                "is_recommended": False,
                "rank": idx + 1,
                "distance_miles": round(raw.distance_miles, 1),
                "duration_hours": round(raw.duration_hours, 2),
                "arrival_time_utc": arrival_utc.isoformat(),
                "risk_summary": {
                    "max_risk_score": max_risk_score,
                    "max_risk_label": RISK_LABELS[max_risk_score],
                    "max_risk_color": RISK_COLORS[max_risk_score],
                    "average_risk_score": round(avg_risk, 3),
                    "has_no_travel": miles_by_risk["No Travel"] > 0.0,
                    "miles_by_risk": {k: round(v, 1) for k, v in miles_by_risk.items()},
                },
                "geometry": downsample_geojson_coords(raw.coordinates, max_points=320),
                "segments": segments,
                "checkpoints": cp_payload,
            }
        )

    routes_out.sort(key=route_sort_key)
    fastest_id = min(routes_out, key=lambda r: r["duration_hours"])["id"]
    shortest_id = min(routes_out, key=lambda r: r["distance_miles"])["id"]
    for rank, r_item in enumerate(routes_out, start=1):
        r_item["rank"] = rank
        r_item["is_recommended"] = rank == 1
        tags: list[str] = []
        if r_item["is_recommended"]:
            tags.append("Recommended")
        if r_item["id"] == fastest_id:
            tags.append("Fastest")
        if r_item["id"] == shortest_id:
            tags.append("Shortest")
        r_item["tags"] = tags

    travel_not_advised = bool(routes_out[0]["risk_summary"]["has_no_travel"])
    reason = build_recommendation_reason(routes_out[0], routes_out[1:])

    # Build compact 0..48h heatmap arrays for smooth 60 FPS WebGL scrubbing.
    timestamps = [dep_utc + timedelta(hours=h) for h in range(HEATMAP_HOURS)]
    heatmap_points: list[dict] = []
    for cell in heatmap_cells:
        series = weather_grid.get(cell)
        if series is None:
            continue
        winds: list[float] = []
        rains: list[float] = []
        snows: list[float] = []
        temps: list[float] = []
        risks: list[int] = []
        for ts in timestamps:
            w, r_in, s_in, t_f = series.at_datetime(ts)
            rk = classify_weather_risk(w, r_in, s_in, load_weight_lbs)
            winds.append(round(w, 1))
            rains.append(round(r_in, 2))
            snows.append(round(s_in, 2))
            temps.append(round(t_f, 0))
            risks.append(rk.score)
        heatmap_points.append(
            {
                "lat": round(cell[0], 3),
                "lon": round(cell[1], 3),
                "wind": winds,
                "rain": rains,
                "snow": snows,
                "temp_f": temps,
                "risk": risks,
            }
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "origin": {
            "query": origin.query,
            "display_name": origin.display_name,
            "lat": round(origin.latitude, 5),
            "lon": round(origin.longitude, 5),
        },
        "destination": {
            "query": destination.query,
            "display_name": destination.display_name,
            "lat": round(destination.latitude, 5),
            "lon": round(destination.longitude, 5),
        },
        "departure_time_utc": dep_utc.isoformat(),
        "load_weight_lbs": round(load_weight_lbs, 0),
        "sample_interval_miles": sample_interval_miles,
        "recommended_route_id": routes_out[0]["id"],
        "recommendation_reason": reason,
        "travel_not_advised": travel_not_advised,
        "routes": routes_out,
        "heatmap": {
            "hours_count": HEATMAP_HOURS,
            "timestamps_utc": [ts.isoformat() for ts in timestamps],
            "points": heatmap_points,
        },
        "meta": {
            "compute_time_ms": elapsed_ms,
            "weather_grid_points": len(heatmap_points),
        },
    }
