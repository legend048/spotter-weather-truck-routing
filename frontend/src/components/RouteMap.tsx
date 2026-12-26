import { useEffect, useRef } from "react";
import maplibregl, { Map as MapLibreMap, GeoJSONSource, Popup } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { AnalysisResponse, Checkpoint, HeatmapMetric } from "../types";

interface RouteMapProps {
  analysis: AnalysisResponse | null;
  selectedRouteId: string;
  selectedCheckpoint: Checkpoint | null;
  hourOffset: number;
  showHeatmap: boolean;
  metric: HeatmapMetric;
  onSelectRoute: (routeId: string) => void;
  onSelectCheckpoint: (cp: Checkpoint) => void;
}

const DARK_STYLE_URL = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json";

function buildHeatmapGeoJson(
  analysis: AnalysisResponse | null,
  hourOffset: number,
  metric: HeatmapMetric
): GeoJSON.FeatureCollection {
  if (!analysis) {
    return { type: "FeatureCollection", features: [] };
  }
  const h = Math.min(Math.max(0, hourOffset), Math.max(0, analysis.heatmap.hours_count - 1));
  return {
    type: "FeatureCollection",
    features: analysis.heatmap.points.map((pt) => {
      let intensity = 0;
      if (metric === "risk") {
        intensity = Math.min(1, Math.max(0.08, (pt.risk[h] ?? 0) / 4));
      } else if (metric === "wind") {
        intensity = Math.min(1, (pt.wind[h] ?? 0) / 55);
      } else if (metric === "rain") {
        intensity = Math.min(1, (pt.rain[h] ?? 0) / 1.0);
      } else {
        intensity = Math.min(1, (pt.snow[h] ?? 0) / 3.0);
      }
      return {
        type: "Feature",
        properties: { intensity },
        geometry: {
          type: "Point",
          coordinates: [pt.lon, pt.lat],
        },
      };
    }),
  };
}

export function RouteMap({
  analysis,
  selectedRouteId,
  selectedCheckpoint,
  hourOffset,
  showHeatmap,
  metric,
  onSelectRoute,
  onSelectCheckpoint,
}: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const readyRef = useRef(false);
  const popupRef = useRef<Popup | null>(null);
  const hoverPopupRef = useRef<Popup | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const callbacksRef = useRef({
    onSelectRoute,
    onSelectCheckpoint,
    analysis,
    selectedRouteId,
    hourOffset,
    showHeatmap,
    metric,
  });
  callbacksRef.current = {
    onSelectRoute,
    onSelectCheckpoint,
    analysis,
    selectedRouteId,
    hourOffset,
    showHeatmap,
    metric,
  };

  const fitRouteBounds = (cur: AnalysisResponse | null, duration = 400) => {
    const map = mapRef.current;
    if (!map || !readyRef.current || !cur) return;
    const bounds = new maplibregl.LngLatBounds();
    cur.routes.forEach((r) => r.geometry.forEach((coord) => bounds.extend(coord)));
    if (!bounds.isEmpty()) {
      map.fitBounds(bounds, {
        padding: { top: 65, bottom: 165, left: 65, right: 65 },
        duration,
      });
    }
  };

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: DARK_STYLE_URL,
      center: [-98.5, 39.8],
      zoom: 3.8,
      attributionControl: { compact: true },
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 110, unit: "imperial" }), "bottom-left");

    map.on("load", () => {
      map.addSource("weather-heatmap-src", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "weather-heatmap-layer",
        type: "heatmap",
        source: "weather-heatmap-src",
        paint: {
          "heatmap-weight": ["get", "intensity"],
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 3, 0.9, 8, 1.5],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 3, 28, 6, 42, 9, 58],
          "heatmap-opacity": 0.62,
          "heatmap-color": [
            "interpolate",
            ["linear"],
            ["heatmap-density"],
            0,
            "rgba(16, 185, 129, 0)",
            0.2,
            "rgba(16, 185, 129, 0.45)",
            0.45,
            "rgba(234, 179, 8, 0.65)",
            0.7,
            "rgba(249, 115, 22, 0.78)",
            0.9,
            "rgba(239, 68, 68, 0.88)",
            1.0,
            "rgba(185, 28, 28, 0.96)",
          ],
        },
      });

      map.addSource("inactive-routes-src", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "inactive-routes-layer",
        type: "line",
        source: "inactive-routes-src",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#64748b",
          "line-width": 4,
          "line-opacity": 0.65,
          "line-dasharray": [2, 1.2],
        },
      });

      map.addSource("active-route-src", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "active-route-casing",
        type: "line",
        source: "active-route-src",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#020617",
          "line-width": 9,
          "line-opacity": 0.85,
        },
      });
      map.addLayer({
        id: "active-route-layer",
        type: "line",
        source: "active-route-src",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": ["get", "color"],
          "line-width": 5,
          "line-opacity": 0.98,
        },
      });

      map.addSource("checkpoints-src", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addLayer({
        id: "checkpoints-layer",
        type: "circle",
        source: "checkpoints-src",
        paint: {
          "circle-radius": 5.5,
          "circle-color": ["get", "risk_color"],
          "circle-stroke-color": "#0f172a",
          "circle-stroke-width": 1.8,
        },
      });

      map.on("click", "inactive-routes-layer", (e) => {
        const routeId = e.features?.[0]?.properties?.route_id;
        if (routeId) callbacksRef.current.onSelectRoute(String(routeId));
      });
      map.on("mouseenter", "inactive-routes-layer", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "inactive-routes-layer", () => {
        map.getCanvas().style.cursor = "";
      });

      map.on("click", "checkpoints-layer", (e) => {
        const props = e.features?.[0]?.properties;
        const { analysis: cur, selectedRouteId: rid } = callbacksRef.current;
        if (!props || !cur) return;
        const route = cur.routes.find((r) => r.id === rid) || cur.routes[0];
        const cp = route?.checkpoints.find((c) => c.index === Number(props.index));
        if (cp) callbacksRef.current.onSelectCheckpoint(cp);
      });
      map.on("mousemove", "checkpoints-layer", (e) => {
        map.getCanvas().style.cursor = "pointer";
        const props = e.features?.[0]?.properties;
        const { analysis: cur, selectedRouteId: rid } = callbacksRef.current;
        if (!props || !cur) return;
        const route = cur.routes.find((r) => r.id === rid) || cur.routes[0];
        const cp = route?.checkpoints.find((c) => c.index === Number(props.index));
        if (!cp) return;
        const etaStr = new Date(cp.eta_utc).toLocaleString(undefined, {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });
        const html = `
          <div class="map-popup">
            <div class="map-popup-head">
              <strong>Mile ${cp.mile_marker.toFixed(0)}</strong>
              <span style="color:${cp.risk_color};font-weight:700">${cp.risk_label}</span>
            </div>
            <div class="map-popup-sub">ETA: ${etaStr}</div>
            <div class="map-popup-grid">
              <span>Wind: ${cp.wind_mph} mph</span>
              <span>Rain: ${cp.rain_in_hr.toFixed(2)} in/h</span>
              <span>Snow: ${cp.snow_in_hr.toFixed(2)} in/h</span>
              <span>Temp: ${cp.temp_f.toFixed(0)} °F</span>
            </div>
          </div>
        `;
        if (!hoverPopupRef.current) {
          hoverPopupRef.current = new maplibregl.Popup({
            offset: 10,
            closeButton: false,
            closeOnClick: false,
          });
        }
        hoverPopupRef.current.setLngLat([cp.lon, cp.lat]).setHTML(html).addTo(map);
      });
      map.on("mouseleave", "checkpoints-layer", () => {
        map.getCanvas().style.cursor = "";
        hoverPopupRef.current?.remove();
      });

      readyRef.current = true;
      updateRoutesAndMarkers();
      updateHeatmap();
      fitRouteBounds(callbacksRef.current.analysis, 0);
    });

    mapRef.current = map;
    return () => {
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      popupRef.current?.remove();
      hoverPopupRef.current?.remove();
      map.remove();
      mapRef.current = null;
      readyRef.current = false;
    };
  }, []);

  const updateHeatmap = () => {
    const map = mapRef.current;
    if (!map || !readyRef.current) return;
    const { analysis: cur, hourOffset: curHour, showHeatmap: curShow, metric: curMetric } =
      callbacksRef.current;
    const src = map.getSource("weather-heatmap-src") as GeoJSONSource | undefined;
    src?.setData(buildHeatmapGeoJson(cur, curHour, curMetric));
    map.setLayoutProperty(
      "weather-heatmap-layer",
      "visibility",
      curShow ? "visible" : "none"
    );
  };

  const updateRoutesAndMarkers = () => {
    const map = mapRef.current;
    if (!map || !readyRef.current) return;
    const { analysis: cur, selectedRouteId: curRouteId } = callbacksRef.current;

    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    const inactiveSrc = map.getSource("inactive-routes-src") as GeoJSONSource | undefined;
    const activeSrc = map.getSource("active-route-src") as GeoJSONSource | undefined;
    const cpSrc = map.getSource("checkpoints-src") as GeoJSONSource | undefined;

    if (!cur) {
      inactiveSrc?.setData({ type: "FeatureCollection", features: [] });
      activeSrc?.setData({ type: "FeatureCollection", features: [] });
      cpSrc?.setData({ type: "FeatureCollection", features: [] });
      return;
    }

    const activeRoute = cur.routes.find((r) => r.id === curRouteId) || cur.routes[0];

    inactiveSrc?.setData({
      type: "FeatureCollection",
      features: cur.routes
        .filter((r) => r.id !== activeRoute.id)
        .map((r) => ({
          type: "Feature",
          properties: { route_id: r.id, name: r.name },
          geometry: { type: "LineString", coordinates: r.geometry },
        })),
    });

    activeSrc?.setData({
      type: "FeatureCollection",
      features: activeRoute.segments,
    });

    cpSrc?.setData({
      type: "FeatureCollection",
      features: activeRoute.checkpoints.map((cp) => ({
        type: "Feature",
        properties: {
          index: cp.index,
          risk_color: cp.risk_color,
          risk_label: cp.risk_label,
        },
        geometry: { type: "Point", coordinates: [cp.lon, cp.lat] },
      })),
    });

    const mkPin = (label: string, cls: string) => {
      const el = document.createElement("div");
      el.className = `map-pin ${cls}`;
      el.textContent = label;
      return el;
    };

    markersRef.current.push(
      new maplibregl.Marker({ element: mkPin("A", "map-pin-start") })
        .setLngLat([cur.origin.lon, cur.origin.lat])
        .addTo(map),
      new maplibregl.Marker({ element: mkPin("B", "map-pin-end") })
        .setLngLat([cur.destination.lon, cur.destination.lat])
        .addTo(map)
    );
  };

  useEffect(() => {
    updateRoutesAndMarkers();
    fitRouteBounds(analysis, 400);
  }, [analysis]);

  useEffect(() => {
    updateRoutesAndMarkers();
  }, [selectedRouteId]);

  useEffect(() => {
    updateHeatmap();
  }, [analysis, hourOffset, showHeatmap, metric]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedCheckpoint) return;
    popupRef.current?.remove();
    const etaStr = new Date(selectedCheckpoint.eta_utc).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
    const html = `
      <div class="map-popup">
        <div class="map-popup-head">
          <strong>Mile ${selectedCheckpoint.mile_marker.toFixed(0)}</strong>
          <span style="color:${selectedCheckpoint.risk_color};font-weight:700">${selectedCheckpoint.risk_label}</span>
        </div>
        <div class="map-popup-sub">ETA: ${etaStr}</div>
        <div class="map-popup-grid">
          <span>Wind: ${selectedCheckpoint.wind_mph} mph</span>
          <span>Rain: ${selectedCheckpoint.rain_in_hr.toFixed(2)} in/h</span>
          <span>Snow: ${selectedCheckpoint.snow_in_hr.toFixed(2)} in/h</span>
          <span>Temp: ${selectedCheckpoint.temp_f.toFixed(0)} °F</span>
        </div>
        <div class="map-popup-reason">${selectedCheckpoint.reasons.join(" · ")}</div>
      </div>
    `;
    popupRef.current = new maplibregl.Popup({ offset: 10, closeButton: true })
      .setLngLat([selectedCheckpoint.lon, selectedCheckpoint.lat])
      .setHTML(html)
      .addTo(map);
    map.easeTo({ center: [selectedCheckpoint.lon, selectedCheckpoint.lat], duration: 350 });
  }, [selectedCheckpoint]);

  return <div ref={containerRef} className="map-canvas" />;
}
