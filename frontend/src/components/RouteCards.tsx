import { AlertTriangle, CheckCircle2, Clock, Wind, CloudRain, Snowflake } from "lucide-react";
import { formatUtcShort } from "../api";
import { Checkpoint, RISK_COLORS, RISK_ORDER, RouteOption } from "../types";

interface RouteCardsProps {
  routes: RouteOption[];
  selectedRouteId: string;
  recommendationReason: string;
  travelNotAdvised: boolean;
  activeTab: "routes" | "checkpoints";
  selectedCheckpointIndex: number | null;
  onSelectRoute: (routeId: string) => void;
  onTabChange: (tab: "routes" | "checkpoints") => void;
  onSelectCheckpoint: (cp: Checkpoint) => void;
}

export function RouteCards({
  routes,
  selectedRouteId,
  recommendationReason,
  travelNotAdvised,
  activeTab,
  selectedCheckpointIndex,
  onSelectRoute,
  onTabChange,
  onSelectCheckpoint,
}: RouteCardsProps) {
  const activeRoute = routes.find((r) => r.id === selectedRouteId) || routes[0];

  return (
    <div className="results-section">
      {travelNotAdvised && (
        <div className="travel-not-advised-banner">
          <AlertTriangle size={16} />
          <span>Travel Not Advised: All 3 corridors encounter No Travel weather conditions.</span>
        </div>
      )}

      <div className="reason-banner">
        <CheckCircle2 size={15} className="reason-icon" />
        <span>{recommendationReason}</span>
      </div>

      <div className="tabs">
        <button
          type="button"
          className={activeTab === "routes" ? "active" : ""}
          onClick={() => onTabChange("routes")}
        >
          Routes ({routes.length})
        </button>
        <button
          type="button"
          className={activeTab === "checkpoints" ? "active" : ""}
          onClick={() => onTabChange("checkpoints")}
        >
          Checkpoints ({activeRoute ? activeRoute.checkpoints.length : 0})
        </button>
      </div>

      {activeTab === "routes" ? (
        <div className="route-list">
          {routes.map((route) => {
            const isSelected = route.id === activeRoute?.id;
            const totalMi = Math.max(route.distance_miles, 0.1);
            return (
              <div
                key={route.id}
                className={`route-card ${isSelected ? "selected" : ""}`}
                onClick={() => onSelectRoute(route.id)}
              >
                <div className="route-card-top">
                  <div className="route-title">
                    <div className="tag-row">
                      <span className={`rank-pill ${route.is_recommended ? "rank-rec" : ""}`}>
                        {route.is_recommended ? "#1 Recommended" : `#${route.rank}`}
                      </span>
                      {route.tags
                        ?.filter((t) => t !== "Recommended")
                        .map((tag) => (
                          <span key={tag} className="tag-pill">
                            {tag}
                          </span>
                        ))}
                    </div>
                    <span className="route-name">{route.name}</span>
                  </div>
                  <span
                    className="risk-badge"
                    style={{
                      backgroundColor: `${route.risk_summary.max_risk_color}22`,
                      color: route.risk_summary.max_risk_color,
                      borderColor: `${route.risk_summary.max_risk_color}55`,
                    }}
                  >
                    {route.risk_summary.max_risk_label}
                  </span>
                </div>

                {route.risk_summary.has_no_travel && (
                  <div className="no-travel-warn">
                    <AlertTriangle size={13} />
                    No Travel conditions ({route.risk_summary.miles_by_risk["No Travel"]} mi)
                  </div>
                )}

                <div className="route-metrics">
                  <span>{route.distance_miles.toFixed(1)} mi</span>
                  <span>{route.duration_hours.toFixed(1)} hr</span>
                  <span>Avg risk {route.risk_summary.average_risk_score.toFixed(2)}</span>
                </div>

                <div className="eta-line">
                  <Clock size={12} /> ETA {formatUtcShort(route.arrival_time_utc)}
                </div>

                <div className="risk-bar" title="Miles by risk level">
                  {RISK_ORDER.map((lvl) => {
                    const mi = route.risk_summary.miles_by_risk[lvl] || 0;
                    if (mi <= 0) return null;
                    return (
                      <div
                        key={lvl}
                        style={{
                          width: `${(mi / totalMi) * 100}%`,
                          backgroundColor: RISK_COLORS[lvl],
                        }}
                        title={`${lvl}: ${mi.toFixed(1)} mi`}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="checkpoint-list">
          {activeRoute?.checkpoints.map((cp) => {
            const isActive = cp.index === selectedCheckpointIndex;
            return (
              <div
                key={cp.index}
                className={`checkpoint-card ${isActive ? "selected" : ""}`}
                onClick={() => onSelectCheckpoint(cp)}
              >
                <div className="cp-top">
                  <strong>Mile {cp.mile_marker.toFixed(0)}</strong>
                  <span
                    className="risk-badge"
                    style={{
                      backgroundColor: `${cp.risk_color}22`,
                      color: cp.risk_color,
                      borderColor: `${cp.risk_color}55`,
                    }}
                  >
                    {cp.risk_label}
                  </span>
                </div>
                <div className="cp-eta">{formatUtcShort(cp.eta_utc)}</div>
                <div className="cp-stats">
                  <span>
                    <Wind size={11} /> {cp.wind_mph} mph
                  </span>
                  <span>
                    <CloudRain size={11} /> {cp.rain_in_hr.toFixed(2)} in/h
                  </span>
                  <span>
                    <Snowflake size={11} /> {cp.snow_in_hr.toFixed(2)} in/h
                  </span>
                </div>
                {cp.load_escalated && <div className="cp-escalated">{cp.reasons[0]}</div>}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
