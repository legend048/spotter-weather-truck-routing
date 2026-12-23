import { Play, Pause, Eye, EyeOff } from "lucide-react";
import { formatUtcShort } from "../api";
import { HeatmapMetric, RISK_COLORS, RISK_ORDER } from "../types";

interface ForecastSliderProps {
  hourOffset: number;
  hoursCount: number;
  timestampUtc: string;
  playing: boolean;
  showHeatmap: boolean;
  metric: HeatmapMetric;
  onHourChange: (hour: number) => void;
  onTogglePlay: () => void;
  onToggleHeatmap: () => void;
  onMetricChange: (metric: HeatmapMetric) => void;
}

const METRICS: { id: HeatmapMetric; label: string }[] = [
  { id: "risk", label: "Risk" },
  { id: "wind", label: "Wind" },
  { id: "rain", label: "Rain" },
  { id: "snow", label: "Snow" },
];

export function ForecastSlider({
  hourOffset,
  hoursCount,
  timestampUtc,
  playing,
  showHeatmap,
  metric,
  onHourChange,
  onTogglePlay,
  onToggleHeatmap,
  onMetricChange,
}: ForecastSliderProps) {
  return (
    <div className="slider-hud">
      <div className="slider-top">
        <div className="slider-controls">
          <button
            type="button"
            className="icon-btn"
            onClick={onTogglePlay}
            title={playing ? "Pause forecast" : "Play 0-48h forecast"}
          >
            {playing ? <Pause size={15} /> : <Play size={15} />}
          </button>
          <div className="slider-time">
            <span className="slider-hour">+{hourOffset}h</span>
            <span className="slider-ts">{timestampUtc ? formatUtcShort(timestampUtc) : ""}</span>
          </div>
        </div>

        <div className="slider-right">
          <div className="segmented segmented-sm">
            {METRICS.map((m) => (
              <button
                key={m.id}
                type="button"
                className={metric === m.id ? "active" : ""}
                onClick={() => onMetricChange(m.id)}
              >
                {m.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            className={`icon-btn ${showHeatmap ? "icon-btn-active" : ""}`}
            onClick={onToggleHeatmap}
            title="Toggle weather heatmap"
          >
            {showHeatmap ? <Eye size={15} /> : <EyeOff size={15} />}
          </button>
        </div>
      </div>

      <input
        type="range"
        min={0}
        max={Math.max(0, hoursCount - 1)}
        step={1}
        value={hourOffset}
        onChange={(e) => onHourChange(Number(e.target.value))}
        className="forecast-range"
      />

      <div className="legend-row">
        {RISK_ORDER.map((lbl) => (
          <span key={lbl} className="legend-item">
            <i style={{ backgroundColor: RISK_COLORS[lbl] }} />
            {lbl}
          </span>
        ))}
      </div>
    </div>
  );
}
