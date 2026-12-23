from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import requests
from django.core.cache import cache

from weather_routing.services.exceptions import ExternalServiceError

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_CACHE_TTL = 1800
GRID_STEP_DEG = 0.25
CHUNK_SIZE = 80
REQUEST_HEADERS = {"User-Agent": "SpotterWeatherTruckRouting/1.0"}

_session = requests.Session()
_session.headers.update(REQUEST_HEADERS)


@dataclass(frozen=True, slots=True)
class HourlyWeatherSeries:
    time_to_index: dict[str, int]
    times: list[str]
    wind_mph: list[float]
    rain_in_hr: list[float]
    snow_in_hr: list[float]
    temp_f: list[float]

    def at_datetime(self, dt_utc: datetime) -> tuple[float, float, float, float]:
        """Return (wind_mph, rain_in_hr, snow_in_hr, temp_f) at nearest UTC hour."""
        rounded = dt_utc.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        if dt_utc.minute >= 30:
            rounded += timedelta(hours=1)
        key = rounded.strftime("%Y-%m-%dT%H:%M")
        idx = self.time_to_index.get(key)
        if idx is None:
            if not self.times:
                return 0.0, 0.0, 0.0, 55.0
            idx = 0 if key < self.times[0] else len(self.times) - 1
        return (
            self.wind_mph[idx],
            self.rain_in_hr[idx],
            self.snow_in_hr[idx],
            self.temp_f[idx],
        )


def quantize_coord(lat: float, lon: float) -> tuple[float, float]:
    step = 1.0 / GRID_STEP_DEG
    return (round(lat * step) / step, round(lon * step) / step)


def _cell_cache_key(glat: float, glon: float) -> str:
    return f"weather:v1:{glat:.2f},{glon:.2f}"


def _coerce_float_list(raw_values: list | None, length: int, default: float = 0.0) -> list[float]:
    if not raw_values:
        return [default] * length
    out: list[float] = []
    for v in raw_values[:length]:
        out.append(default if v is None else float(v))
    if len(out) < length:
        out.extend([default] * (length - len(out)))
    return out


def _parse_open_meteo_response(payload: dict | list) -> list[HourlyWeatherSeries]:
    # Open-Meteo returns a dict for 1 coordinate and a list for 2+ coordinates.
    records = payload if isinstance(payload, list) else [payload]
    series_list: list[HourlyWeatherSeries] = []
    for rec in records:
        hourly = rec.get("hourly") or {}
        times = list(hourly.get("time") or [])
        n = len(times)
        wind = _coerce_float_list(hourly.get("wind_speed_10m"), n, 0.0)
        rain_vals = _coerce_float_list(hourly.get("rain"), n, 0.0)
        shower_vals = _coerce_float_list(hourly.get("showers"), n, 0.0)
        rain = [r + sh for r, sh in zip(rain_vals, shower_vals, strict=True)]
        snow = _coerce_float_list(hourly.get("snowfall"), n, 0.0)
        temp_c = _coerce_float_list(hourly.get("temperature_2m"), n, 15.0)
        temp_f = [c * 9.0 / 5.0 + 32.0 for c in temp_c]
        time_to_index = {t: i for i, t in enumerate(times)}
        series_list.append(
            HourlyWeatherSeries(
                time_to_index=time_to_index,
                times=times,
                wind_mph=wind,
                rain_in_hr=rain,
                snow_in_hr=snow,
                temp_f=temp_f,
            )
        )
    return series_list


def _fetch_chunk(
    cells: list[tuple[float, float]],
) -> dict[tuple[float, float], HourlyWeatherSeries]:
    lats = ",".join(f"{lat:.2f}" for lat, _ in cells)
    lons = ",".join(f"{lon:.2f}" for _, lon in cells)
    params = {
        "latitude": lats,
        "longitude": lons,
        "hourly": "wind_speed_10m,rain,showers,snowfall,temperature_2m",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "past_days": "1",
        "forecast_days": "7",
        "timezone": "GMT",
    }
    try:
        resp = _session.get(OPEN_METEO_URL, params=params, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        raise ExternalServiceError(f"Weather forecast service failed: {exc}") from exc

    parsed = _parse_open_meteo_response(payload)
    if len(parsed) != len(cells):
        raise ExternalServiceError(
            f"Weather API returned {len(parsed)} records for {len(cells)} coordinates."
        )
    return dict(zip(cells, parsed, strict=True))


def fetch_weather_grid(
    coords: list[tuple[float, float]],
) -> dict[tuple[float, float], HourlyWeatherSeries]:
    """Fetch and cache hourly Open-Meteo forecasts for unique quantized grid cells."""
    unique_cells = list(dict.fromkeys(quantize_coord(lat, lon) for lat, lon in coords))
    result: dict[tuple[float, float], HourlyWeatherSeries] = {}
    missing: list[tuple[float, float]] = []

    for cell in unique_cells:
        cached = cache.get(_cell_cache_key(*cell))
        if cached is not None:
            result[cell] = cached
        else:
            missing.append(cell)

    if missing:
        chunks = [missing[i : i + CHUNK_SIZE] for i in range(0, len(missing), CHUNK_SIZE)]
        if len(chunks) == 1:
            fetched = _fetch_chunk(chunks[0])
            for cell, series in fetched.items():
                cache.set(_cell_cache_key(*cell), series, timeout=WEATHER_CACHE_TTL)
                result[cell] = series
        else:
            with ThreadPoolExecutor(max_workers=min(3, len(chunks))) as executor:
                for fetched in executor.map(_fetch_chunk, chunks):
                    for cell, series in fetched.items():
                        cache.set(_cell_cache_key(*cell), series, timeout=WEATHER_CACHE_TTL)
                        result[cell] = series

    return result
