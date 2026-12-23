import { Loader2, Navigation, Scale, Clock, Radar } from "lucide-react";
import { RouteFormValues } from "../types";

interface ControlPanelProps {
  values: RouteFormValues;
  loading: boolean;
  onChange: (next: RouteFormValues) => void;
  onSubmit: () => void;
}

const PRESET_CORRIDORS = [
  { label: "Denver → SLC", origin: "Denver, CO", destination: "Salt Lake City, UT" },
  { label: "Seattle → Boise", origin: "Seattle, WA", destination: "Boise, ID" },
  { label: "Chicago → NYC", origin: "Chicago, IL", destination: "New York, NY" },
  { label: "Minneapolis → Buffalo", origin: "Minneapolis, MN", destination: "Buffalo, NY" },
];

const LOAD_PRESETS = [22000, 35000, 45000];
const INTERVALS: (10 | 25 | 50)[] = [10, 25, 50];

export function ControlPanel({ values, loading, onChange, onSubmit }: ControlPanelProps) {
  return (
    <form
      className="panel-form"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <div className="field-row">
        <label>
          <span>Origin</span>
          <input
            type="text"
            value={values.origin}
            onChange={(e) => onChange({ ...values, origin: e.target.value })}
            placeholder="e.g. Denver, CO"
            required
          />
        </label>
        <label>
          <span>Destination</span>
          <input
            type="text"
            value={values.destination}
            onChange={(e) => onChange({ ...values, destination: e.target.value })}
            placeholder="e.g. Salt Lake City, UT"
            required
          />
        </label>
      </div>

      <div className="chip-row">
        {PRESET_CORRIDORS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            className="chip"
            onClick={() =>
              onChange({
                ...values,
                origin: preset.origin,
                destination: preset.destination,
              })
            }
          >
            {preset.label}
          </button>
        ))}
      </div>

      <label>
        <span className="label-icon">
          <Clock size={13} /> Departure Date &amp; Time
        </span>
        <input
          type="datetime-local"
          value={values.departureTimeLocal}
          onChange={(e) => onChange({ ...values, departureTimeLocal: e.target.value })}
          required
        />
      </label>

      <div className="field-row">
        <label>
          <span className="label-icon">
            <Scale size={13} /> Load Weight (lb)
          </span>
          <input
            type="number"
            min={0}
            max={120000}
            step={500}
            value={values.loadWeightLbs}
            onChange={(e) =>
              onChange({ ...values, loadWeightLbs: Math.max(0, Number(e.target.value) || 0) })
            }
            required
          />
        </label>
        <div className="interval-group">
          <span className="label-icon">
            <Radar size={13} /> Sampling
          </span>
          <div className="segmented">
            {INTERVALS.map((iv) => (
              <button
                key={iv}
                type="button"
                className={values.sampleIntervalMiles === iv ? "active" : ""}
                onClick={() => onChange({ ...values, sampleIntervalMiles: iv })}
              >
                {iv} mi
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="chip-row">
        {LOAD_PRESETS.map((wt) => (
          <button
            key={wt}
            type="button"
            className={`chip ${values.loadWeightLbs === wt ? "chip-active" : ""}`}
            onClick={() => onChange({ ...values, loadWeightLbs: wt })}
          >
            {(wt / 1000).toFixed(0)}k lb
          </button>
        ))}
      </div>

      <button type="submit" className="btn-primary" disabled={loading}>
        {loading ? (
          <>
            <Loader2 size={15} className="spin" /> Analyzing 3 Routes...
          </>
        ) : (
          <>
            <Navigation size={15} /> Analyze 3 Safe Routes
          </>
        )}
      </button>
    </form>
  );
}
