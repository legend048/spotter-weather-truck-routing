import { useEffect, useState } from "react";
import { ArrowLeftRight, Loader2, Navigation, Scale, Clock, Radar } from "lucide-react";
import { fetchPlaceSuggestions } from "../api";
import { PlaceSuggestion, RouteFormValues } from "../types";

interface ControlPanelProps {
  values: RouteFormValues;
  loading: boolean;
  onChange: (next: RouteFormValues) => void;
  onChangeAndRun: (next: RouteFormValues) => void;
  onSubmit: () => void;
}

const PRESET_CORRIDORS = [
  { label: "Denver → SLC", origin: "Denver, CO", destination: "Salt Lake City, UT" },
  { label: "Seattle → Boise", origin: "Seattle, WA", destination: "Boise, ID" },
  { label: "Chicago → NYC", origin: "Chicago, IL", destination: "New York, NY" },
  { label: "Minneapolis → Buffalo", origin: "Minneapolis, MN", destination: "Buffalo, NY" },
];

const LOAD_PRESETS = [22000, 35000, 45000, 80000];
const INTERVALS: (10 | 25 | 50)[] = [10, 25, 50];

export function ControlPanel({
  values,
  loading,
  onChange,
  onChangeAndRun,
  onSubmit,
}: ControlPanelProps) {
  const [activeField, setActiveField] = useState<"origin" | "destination" | null>(null);
  const [suggestions, setSuggestions] = useState<PlaceSuggestion[]>([]);

  useEffect(() => {
    if (!activeField) {
      setSuggestions([]);
      return;
    }
    const query = activeField === "origin" ? values.origin : values.destination;
    if (query.trim().length < 2) {
      setSuggestions([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void fetchPlaceSuggestions(query).then((res) => {
        if (!cancelled) setSuggestions(res);
      });
    }, 120);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeField, values.origin, values.destination]);

  const handlePickSuggestion = (label: string) => {
    if (activeField === "origin") {
      onChange({ ...values, origin: label });
    } else if (activeField === "destination") {
      onChange({ ...values, destination: label });
    }
    setSuggestions([]);
    setActiveField(null);
  };

  const handleSwap = () => {
    const next: RouteFormValues = {
      ...values,
      origin: values.destination,
      destination: values.origin,
    };
    onChangeAndRun(next);
  };

  return (
    <form
      className="panel-form"
      onSubmit={(e) => {
        e.preventDefault();
        setActiveField(null);
        setSuggestions([]);
        onSubmit();
      }}
    >
      <div className="field-row-swap">
        <div className="autocomplete-wrap">
          <label>
            <span>Origin</span>
            <input
              type="text"
              value={values.origin}
              onFocus={() => setActiveField("origin")}
              onBlur={() => window.setTimeout(() => setActiveField(null), 150)}
              onChange={(e) => onChange({ ...values, origin: e.target.value })}
              placeholder="e.g. Denver, CO"
              autoComplete="off"
              required
            />
          </label>
          {activeField === "origin" && suggestions.length > 0 && (
            <ul className="suggest-list">
              {suggestions.map((s) => (
                <li key={s.label} onMouseDown={() => handlePickSuggestion(s.label)}>
                  {s.label}
                </li>
              ))}
            </ul>
          )}
        </div>

        <button
          type="button"
          className="swap-btn"
          title="Swap origin and destination"
          onClick={handleSwap}
        >
          <ArrowLeftRight size={14} />
        </button>

        <div className="autocomplete-wrap">
          <label>
            <span>Destination</span>
            <input
              type="text"
              value={values.destination}
              onFocus={() => setActiveField("destination")}
              onBlur={() => window.setTimeout(() => setActiveField(null), 150)}
              onChange={(e) => onChange({ ...values, destination: e.target.value })}
              placeholder="e.g. Salt Lake City, UT"
              autoComplete="off"
              required
            />
          </label>
          {activeField === "destination" && suggestions.length > 0 && (
            <ul className="suggest-list">
              {suggestions.map((s) => (
                <li key={s.label} onMouseDown={() => handlePickSuggestion(s.label)}>
                  {s.label}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="chip-row">
        {PRESET_CORRIDORS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            className="chip"
            onClick={() =>
              onChangeAndRun({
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
                onClick={() => onChangeAndRun({ ...values, sampleIntervalMiles: iv })}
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
            onClick={() => onChangeAndRun({ ...values, loadWeightLbs: wt })}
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
