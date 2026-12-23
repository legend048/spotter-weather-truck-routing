export type RiskLabel = "Low" | "Moderate" | "High" | "Severe" | "No Travel";

export type HeatmapMetric = "risk" | "wind" | "rain" | "snow";

export interface LocationInfo {
  query: string;
  display_name: string;
  lat: number;
  lon: number;
}

export interface Checkpoint {
  index: number;
  mile_marker: number;
  segment_miles: number;
  lat: number;
  lon: number;
  eta_utc: string;
  wind_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  temp_f: number;
  risk_score: number;
  risk_label: RiskLabel;
  risk_color: string;
  load_escalated: boolean;
  reasons: string[];
}

export interface SegmentFeature {
  type: "Feature";
  properties: {
    risk_score: number;
    risk_label: RiskLabel;
    color: string;
  };
  geometry: {
    type: "LineString";
    coordinates: [number, number][];
  };
}

export interface PlaceSuggestion {
  label: string;
  lat: number;
  lon: number;
}

export interface RouteOption {
  id: string;
  name: string;
  corridor_label: string;
  is_recommended: boolean;
  rank: number;
  tags: string[];
  distance_miles: number;
  duration_hours: number;
  arrival_time_utc: string;
  risk_summary: {
    max_risk_score: number;
    max_risk_label: RiskLabel;
    max_risk_color: string;
    average_risk_score: number;
    has_no_travel: boolean;
    miles_by_risk: Record<RiskLabel, number>;
  };
  geometry: [number, number][];
  segments: SegmentFeature[];
  checkpoints: Checkpoint[];
}

export interface HeatmapPoint {
  lat: number;
  lon: number;
  wind: number[];
  rain: number[];
  snow: number[];
  temp_f: number[];
  risk: number[];
}

export interface AnalysisResponse {
  origin: LocationInfo;
  destination: LocationInfo;
  departure_time_utc: string;
  load_weight_lbs: number;
  sample_interval_miles: number;
  recommended_route_id: string;
  recommendation_reason: string;
  travel_not_advised: boolean;
  routes: RouteOption[];
  heatmap: {
    hours_count: number;
    timestamps_utc: string[];
    points: HeatmapPoint[];
  };
  meta: {
    compute_time_ms: number;
    weather_grid_points: number;
  };
}

export interface RouteFormValues {
  origin: string;
  destination: string;
  departureTimeLocal: string;
  loadWeightLbs: number;
  sampleIntervalMiles: 10 | 25 | 50;
}

export const RISK_ORDER: RiskLabel[] = ["Low", "Moderate", "High", "Severe", "No Travel"];

export const RISK_COLORS: Record<RiskLabel, string> = {
  Low: "#10b981",
  Moderate: "#eab308",
  High: "#f97316",
  Severe: "#ef4444",
  "No Travel": "#dc2626",
};
