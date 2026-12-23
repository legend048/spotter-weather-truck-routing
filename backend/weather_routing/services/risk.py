from dataclasses import dataclass

RISK_LOW = 0
RISK_MODERATE = 1
RISK_HIGH = 2
RISK_SEVERE = 3
RISK_NO_TRAVEL = 4

RISK_LABELS: dict[int, str] = {
    RISK_LOW: "Low",
    RISK_MODERATE: "Moderate",
    RISK_HIGH: "High",
    RISK_SEVERE: "Severe",
    RISK_NO_TRAVEL: "No Travel",
}

RISK_COLORS: dict[int, str] = {
    RISK_LOW: "#10b981",
    RISK_MODERATE: "#eab308",
    RISK_HIGH: "#f97316",
    RISK_SEVERE: "#ef4444",
    RISK_NO_TRAVEL: "#dc2626",
}


@dataclass(frozen=True, slots=True)
class RiskClassification:
    score: int
    label: str
    color: str
    wind_score: int
    rain_score: int
    snow_score: int
    load_escalated: bool
    reasons: list[str]


def classify_wind_risk(wind_mph: float, load_weight_lbs: float) -> tuple[int, bool, str | None]:
    if wind_mph >= 55.0:
        return RISK_NO_TRAVEL, False, f"Wind {wind_mph:.1f} mph (>=55 mph: No Travel for any load)"
    if wind_mph >= 45.0:
        if load_weight_lbs > 30000.0:
            return (
                RISK_NO_TRAVEL,
                True,
                (
                    f"Wind {wind_mph:.1f} mph + load {load_weight_lbs:,.0f} lb "
                    "(>30,000 lb -> No Travel)"
                ),
            )
        return RISK_SEVERE, False, f"Wind {wind_mph:.1f} mph (45-54 mph -> Severe)"
    if wind_mph >= 35.0:
        if load_weight_lbs > 40000.0:
            return (
                RISK_SEVERE,
                True,
                f"Wind {wind_mph:.1f} mph + load {load_weight_lbs:,.0f} lb (>40,000 lb -> Severe)",
            )
        return RISK_HIGH, False, f"Wind {wind_mph:.1f} mph (35-44 mph -> High)"
    if wind_mph >= 25.0:
        return RISK_MODERATE, False, f"Wind {wind_mph:.1f} mph (25-34 mph -> Moderate)"
    return RISK_LOW, False, None


def classify_rain_risk(rain_in_hr: float) -> tuple[int, str | None]:
    if rain_in_hr > 1.00:
        return RISK_NO_TRAVEL, f"Rain {rain_in_hr:.2f} in/hr (>1.00 -> No Travel)"
    if rain_in_hr >= 0.50:
        return RISK_SEVERE, f"Rain {rain_in_hr:.2f} in/hr (0.50-1.00 -> Severe)"
    if rain_in_hr >= 0.25:
        return RISK_HIGH, f"Rain {rain_in_hr:.2f} in/hr (0.25-0.50 -> High)"
    if rain_in_hr >= 0.10:
        return RISK_MODERATE, f"Rain {rain_in_hr:.2f} in/hr (0.10-0.25 -> Moderate)"
    return RISK_LOW, None


def classify_snow_risk(snow_in_hr: float) -> tuple[int, str | None]:
    if snow_in_hr > 3.0:
        return RISK_NO_TRAVEL, f"Snow {snow_in_hr:.2f} in/hr (>3.0 -> No Travel)"
    if snow_in_hr >= 2.0:
        return RISK_SEVERE, f"Snow {snow_in_hr:.2f} in/hr (2.0-3.0 -> Severe)"
    if snow_in_hr >= 1.0:
        return RISK_HIGH, f"Snow {snow_in_hr:.2f} in/hr (1.0-2.0 -> High)"
    if snow_in_hr >= 0.5:
        return RISK_MODERATE, f"Snow {snow_in_hr:.2f} in/hr (0.5-1.0 -> Moderate)"
    return RISK_LOW, None


def classify_weather_risk(
    wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_weight_lbs: float
) -> RiskClassification:
    wind_score, escalated, wind_reason = classify_wind_risk(wind_mph, load_weight_lbs)
    rain_score, rain_reason = classify_rain_risk(rain_in_hr)
    snow_score, snow_reason = classify_snow_risk(snow_in_hr)

    score = max(wind_score, rain_score, snow_score)
    reasons = [r for r in (wind_reason, rain_reason, snow_reason) if r is not None]
    if not reasons:
        reasons = ["Clear / low-risk conditions"]

    return RiskClassification(
        score=score,
        label=RISK_LABELS[score],
        color=RISK_COLORS[score],
        wind_score=wind_score,
        rain_score=rain_score,
        snow_score=snow_score,
        load_escalated=escalated,
        reasons=reasons,
    )


def route_sort_key(route_dict: dict) -> tuple[float, float, float, float, float]:
    miles = route_dict["risk_summary"]["miles_by_risk"]
    return (
        round(float(miles["No Travel"]), 2),
        round(float(miles["Severe"]), 2),
        round(float(miles["High"]), 2),
        round(float(route_dict["risk_summary"]["average_risk_score"]), 4),
        round(float(route_dict["duration_hours"]), 4),
    )


def build_recommendation_reason(best: dict, others: list[dict]) -> str:
    b_miles = best["risk_summary"]["miles_by_risk"]
    if b_miles["No Travel"] > 0:
        return (
            f"All options hit No Travel conditions; {best['name']} minimizes exposure "
            f"({b_miles['No Travel']:.1f} mi No Travel, {b_miles['Severe']:.1f} mi Severe)."
        )
    if not others:
        return f"{best['name']} is recommended with {best['duration_hours']:.1f}h travel time."

    runner = others[0]
    r_miles = runner["risk_summary"]["miles_by_risk"]
    if r_miles["No Travel"] > b_miles["No Travel"]:
        return (
            f"Avoids {r_miles['No Travel']:.1f} mi of No Travel conditions "
            f"present on {runner['name']}."
        )
    if r_miles["Severe"] > b_miles["Severe"]:
        return (
            f"Fewest Severe miles ({b_miles['Severe']:.1f} mi vs {r_miles['Severe']:.1f} mi "
            f"on {runner['name']})."
        )
    if r_miles["High"] > b_miles["High"]:
        return (
            f"Fewest High-risk miles ({b_miles['High']:.1f} mi vs {r_miles['High']:.1f} mi "
            f"on {runner['name']})."
        )
    b_avg = best["risk_summary"]["average_risk_score"]
    r_avg = runner["risk_summary"]["average_risk_score"]
    if r_avg > b_avg + 0.01:
        return f"Lowest average weather risk ({b_avg:.2f} vs {r_avg:.2f} on {runner['name']})."
    return (
        f"Equal weather risk across routes; {best['name']} is fastest "
        f"({best['duration_hours']:.1f}h vs {runner['duration_hours']:.1f}h on {runner['name']})."
    )
