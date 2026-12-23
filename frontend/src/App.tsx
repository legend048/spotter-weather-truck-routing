import { useEffect, useState } from "react";
import { Truck } from "lucide-react";
import { analyzeTruckRoutes, defaultDepartureLocal } from "./api";
import { ControlPanel } from "./components/ControlPanel";
import { ForecastSlider } from "./components/ForecastSlider";
import { RouteCards } from "./components/RouteCards";
import { RouteMap } from "./components/RouteMap";
import { AnalysisResponse, Checkpoint, HeatmapMetric, RouteFormValues } from "./types";

const INITIAL_FORM: RouteFormValues = {
  origin: "Denver, CO",
  destination: "Salt Lake City, UT",
  departureTimeLocal: defaultDepartureLocal(),
  loadWeightLbs: 42000,
  sampleIntervalMiles: 25,
};

export function App() {
  const [form, setForm] = useState<RouteFormValues>(INITIAL_FORM);
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string>("");
  const [selectedCheckpoint, setSelectedCheckpoint] = useState<Checkpoint | null>(null);
  const [activeTab, setActiveTab] = useState<"routes" | "checkpoints">("routes");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [hourOffset, setHourOffset] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [metric, setMetric] = useState<HeatmapMetric>("risk");

  const runAnalysis = async (values: RouteFormValues) => {
    setLoading(true);
    setError(null);
    setPlaying(false);
    setSelectedCheckpoint(null);
    try {
      const data = await analyzeTruckRoutes(values);
      setAnalysis(data);
      setSelectedRouteId(data.recommended_route_id);
      setHourOffset(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error analyzing routes.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runAnalysis(INITIAL_FORM);
  }, []);

  useEffect(() => {
    if (!playing || !analysis) return;
    const total = analysis.heatmap.hours_count;
    const timer = window.setInterval(() => {
      setHourOffset((prev) => (prev + 1) % total);
    }, 260);
    return () => window.clearInterval(timer);
  }, [playing, analysis]);

  const handleSelectRoute = (routeId: string) => {
    setSelectedRouteId(routeId);
    setSelectedCheckpoint(null);
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <Truck size={18} />
          </div>
          <div>
            <h1>Spotter Weather Routing</h1>
            <p>3-route ETA risk &amp; load-aware dispatch</p>
          </div>
        </div>

        <ControlPanel
          values={form}
          loading={loading}
          onChange={setForm}
          onChangeAndRun={(next) => {
            setForm(next);
            void runAnalysis(next);
          }}
          onSubmit={() => void runAnalysis(form)}
        />

        {error && <div className="error-banner">{error}</div>}

        {analysis && (
          <>
            <div className="meta-strip">
              <span>{analysis.meta.weather_grid_points} weather cells</span>
              <span>{analysis.meta.compute_time_ms.toFixed(0)} ms</span>
            </div>
            <RouteCards
              routes={analysis.routes}
              selectedRouteId={selectedRouteId}
              recommendationReason={analysis.recommendation_reason}
              travelNotAdvised={analysis.travel_not_advised}
              activeTab={activeTab}
              selectedCheckpointIndex={selectedCheckpoint?.index ?? null}
              onSelectRoute={handleSelectRoute}
              onTabChange={setActiveTab}
              onSelectCheckpoint={(cp) => {
                setSelectedCheckpoint(cp);
                setActiveTab("checkpoints");
              }}
            />
          </>
        )}
      </aside>

      <main className="map-stage">
        <RouteMap
          analysis={analysis}
          selectedRouteId={selectedRouteId}
          selectedCheckpoint={selectedCheckpoint}
          hourOffset={hourOffset}
          showHeatmap={showHeatmap}
          metric={metric}
          onSelectRoute={handleSelectRoute}
          onSelectCheckpoint={(cp) => {
            setSelectedCheckpoint(cp);
            setActiveTab("checkpoints");
          }}
        />

        {analysis && (
          <ForecastSlider
            hourOffset={hourOffset}
            hoursCount={analysis.heatmap.hours_count}
            timestampUtc={analysis.heatmap.timestamps_utc[hourOffset] || ""}
            playing={playing}
            showHeatmap={showHeatmap}
            metric={metric}
            onHourChange={(h) => {
              setPlaying(false);
              setHourOffset(h);
            }}
            onTogglePlay={() => setPlaying((p) => !p)}
            onToggleHeatmap={() => setShowHeatmap((s) => !s)}
            onMetricChange={setMetric}
          />
        )}
      </main>
    </div>
  );
}

export default App;
