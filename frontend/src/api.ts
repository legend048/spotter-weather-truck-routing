import { AnalysisResponse, PlaceSuggestion, RouteFormValues } from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export async function analyzeTruckRoutes(values: RouteFormValues): Promise<AnalysisResponse> {
  const isoDeparture = values.departureTimeLocal
    ? new Date(values.departureTimeLocal).toISOString()
    : new Date().toISOString();

  const resp = await fetch(`${API_BASE}/api/routes/analyze/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      origin: values.origin.trim(),
      destination: values.destination.trim(),
      departure_time: isoDeparture,
      load_weight_lbs: values.loadWeightLbs,
      sample_interval_miles: values.sampleIntervalMiles,
    }),
  });

  const payload = await resp.json();
  if (!resp.ok) {
    throw new Error(payload?.error || "Failed to analyze truck routes.");
  }
  return payload as AnalysisResponse;
}

export async function fetchPlaceSuggestions(query: string): Promise<PlaceSuggestion[]> {
  const q = query.trim();
  if (q.length < 2) return [];
  const resp = await fetch(`${API_BASE}/api/geocode/?q=${encodeURIComponent(q)}&limit=6`);
  if (!resp.ok) return [];
  const data = await resp.json();
  return Array.isArray(data?.results) ? (data.results as PlaceSuggestion[]) : [];
}

export function formatUtcShort(iso: string): string {
  const dt = new Date(iso);
  return dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function defaultDepartureLocal(): string {
  const d = new Date();
  d.setMinutes(0, 0, 0);
  d.setHours(d.getHours() + 1);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}
