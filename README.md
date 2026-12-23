# Spotter Weather-Aware Truck Routing

Full-stack React + Django web app that helps truck drivers choose the safest route among 3 options based on checkpoint ETA weather forecasts, load weight, and travel time.

- **Live App**: https://spotter-weather-truck-routing-ebon.vercel.app
- **Backend API**: https://spotter-weather-routing-api-mocha.vercel.app/api/health/

## Stack
- **Backend**: Django 6.1.4, Django REST Framework 3.18.3, `django-cors-headers`, OSRM routing, Open-Meteo batch hourly weather forecasts, offline US Census/GeoNames geocoder (`backend/data/us_places.json`)
- **Frontend**: React 19, TypeScript, Vite, MapLibre GL JS (WebGL dark basemap + heatmap + risk-segmented polylines), Lucide icons

## Local Setup

### Backend (`http://127.0.0.1:8000`)
```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe manage.py runserver
```

### Frontend (`http://127.0.0.1:5173`)
```powershell
cd frontend
npm install
npm run dev
```

Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

## Risk & Load Rules
| Condition | Low | Moderate | High | Severe | No Travel |
| --- | --- | --- | --- | --- | --- |
| Wind | `<25 mph` | `25-34` | `35-44` | `45-54` | `>=55 mph` |
| Rain | `<0.10 in/hr` | `0.10-0.25` | `0.25-0.50` | `0.50-1.00` | `>1.00` |
| Snow | `<0.5 in/hr` | `0.5-1.0` | `1.0-2.0` | `2.0-3.0` | `>3.0` |

Load escalations:
- `>=55 mph` wind -> **No Travel** for any load
- `45-54 mph` wind + `>30,000 lb` -> **No Travel**
- `35-44 mph` wind + `>40,000 lb` -> **Severe**

## Route Recommendation Priority
1. Fewest **No Travel** and **Severe** miles
2. Fewest **High** miles
3. Lowest distance-weighted average risk score
4. Shortest travel time (heavy truck capped at 65 mph average)

## Performance Design
- **Instant offline autocomplete (`GET /api/geocode/?q=`)**: searches 39,831 US Census/GeoNames places in memory with `< 2 ms` latency and zero external API quota.
- **Guaranteed 3 routes**: calls OSRM with `alternatives=3`; when fewer than 3 routes come back, generates perpendicular via-waypoints snapped to dry-land US towns in `us_places.json` (preferring detours `<= 1.65x` the primary route distance) and fetches in parallel.
- **Batched weather grid**: quantizes all checkpoints plus lateral corridor points (`+-22 mi`) onto a `0.25°` grid, caches per cell for 30 minutes, sums `rain + showers` for convective thunderstorm precipitation, and fetches Open-Meteo in parallel batches of 70 coordinates.
- **60 FPS forecast scrubbing**: returns all 49 hourly frames (`0–48h`) in the initial response and updates the MapLibre GL WebGL `heatmap` layer in place via `source.setData(...)`.

## Verification
```powershell
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test -v 2

cd ..\frontend
npx tsc --noEmit
npm run build
```

## Deployment
- **Backend (Vercel)**: deploy `backend/` (`backend/vercel.json` is preconfigured) with `DJANGO_DEBUG=false` and a strong `DJANGO_SECRET_KEY`.
- **Frontend (Vercel)**: deploy `frontend/` (`frontend/vercel.json` is preconfigured) with `VITE_API_BASE_URL` pointing to the deployed backend URL.

## 5–10 Minute Loom Script
1. Show the default `Denver, CO -> Salt Lake City, UT` 3-route comparison and recommendation banner.
2. Scrub and play the `0–48h` weather heatmap slider and switch between `Risk`, `Wind`, `Rain`, and `Snow`.
3. Toggle checkpoint sampling (`10 / 25 / 50 mi`) and load weight (`22k / 35k / 45k lb`) to demonstrate dynamic route risk escalation.
4. Click checkpoints on the timeline and map to show ETA, wind/rain/snow metrics, and rule triggers.
5. Briefly walk through `osrm.py`, `weather.py`, `risk.py`, and `RouteMap.tsx`.
