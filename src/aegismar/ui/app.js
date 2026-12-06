/*
 * AegisMar geospatial map dashboard (W7-01).
 *
 * Plain browser JavaScript with no build step. It reads the W6-01 read-only API
 * (/health, /api/v1/clusters, /api/v1/anchorages, /api/v1/anomalies) with GET
 * requests only and never writes anything. Every feature property is rendered with
 * textContent (never innerHTML), because values come from data files. The basemap
 * is optional: the analytical layers render without it (offline or blocked tiles).
 */
"use strict";

(function () {
  const API = {
    health: "/health",
    clusters: "/api/v1/clusters",
    anchorages: "/api/v1/anchorages",
    anomalies: "/api/v1/anomalies",
  };
  const METRICS_PRIMARY = "primary_zone_totals";
  const METRICS_FLAG_ONLY = "flag_only_not_additive";
  const DEFAULT_VIEW = { center: [33.72, -118.23], zoom: 11 }; // San Pedro Bay
  const DATA_PANE = "aegismar-data";
  // Optional online basemap. tile.openstreetmap.org requires a Referer (tile usage policy) and
  // answers "403 Access blocked" without one; the page itself sends no referrer, so the tiles
  // opt in to sending the origin only (never the path or query).
  const OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  const TILE_REFERRER_POLICY = "strict-origin-when-cross-origin";
  const TILE_FAILURE_LIMIT = 4; // failed tiles before an unused basemap is switched off
  const MOTION_STATES = ["moving", "mixed", "stationary", "unknown"];
  const COLORS = {
    cluster: "#2b6cb0",
    designated: "#2f855a",
    flagOnly: "#dd6b20",
    informal: "#805ad5",
    anomaly: "#c53030",
    selected: "#111827",
  };
  // Anomaly colour by motion_state: most incidents are stationary (often jitter at berth/anchor).
  const MOTION_COLORS = {
    moving: "#c53030",
    mixed: "#d69e2e",
    stationary: "#718096",
    unknown: "#4a5568",
  };

  // ------------------------------------------------------------------ helpers
  function $(id) {
    return document.getElementById(id);
  }

  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (key === "class") node.className = value;
        else node.setAttribute(key, value);
      }
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function fmt(value, digits) {
    if (value === null || value === undefined) return "—";
    if (typeof value === "number") {
      return Number.isInteger(value) ? value.toLocaleString() : value.toFixed(digits ?? 3);
    }
    return String(value);
  }

  function describeError(result) {
    if (result.error) return result.error;
    const detail = result.body && result.body.detail;
    if (!detail) return "HTTP " + result.status;
    if (typeof detail === "string") return "HTTP " + result.status + ": " + detail;
    if (detail.message) {
      const missing = detail.missing ? " (missing: " + detail.missing.join(", ") + ")" : "";
      return "HTTP " + result.status + ": " + detail.message + missing;
    }
    return "HTTP " + result.status;
  }

  async function getJson(url) {
    try {
      const response = await fetch(url, { method: "GET", headers: { Accept: "application/json" } });
      let body = null;
      try {
        body = await response.json();
      } catch (_) {
        body = null;
      }
      return { ok: response.ok, status: response.status, body: body };
    } catch (err) {
      return { ok: false, status: 0, body: null, error: "API unreachable: " + err.message };
    }
  }

  function isFeatureCollection(doc) {
    return doc && doc.type === "FeatureCollection" && Array.isArray(doc.features);
  }

  function setStatus(name, text, isError) {
    const node = $("status-" + name);
    node.textContent = text;
    node.classList.toggle("error", Boolean(isError));
  }

  // ------------------------------------------------------------------ theme
  // theme.js (in <head>) applies the saved or system theme before first paint; this wires the
  // toggle. Only "light"/"dark" are stored. Until the user picks one, the system setting is
  // followed live.
  const THEME_KEY = "aegismar-theme";
  const THEMES = ["light", "dark"];

  function storedTheme() {
    try {
      const value = window.localStorage.getItem(THEME_KEY);
      return THEMES.indexOf(value) >= 0 ? value : null;
    } catch (_) {
      return null;
    }
  }

  function systemThemeQuery() {
    return window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    const next = theme === "dark" ? "light" : "dark";
    const button = $("theme-toggle");
    const label = "Switch to " + next + " mode";
    button.setAttribute("aria-pressed", String(theme === "dark"));
    button.setAttribute("aria-label", label);
    button.title = label;
    $("theme-label").textContent = next === "dark" ? "Dark" : "Light";
  }

  function currentTheme() {
    const value = document.documentElement.getAttribute("data-theme");
    return THEMES.indexOf(value) >= 0 ? value : "light";
  }

  applyTheme(currentTheme());
  $("theme-toggle").addEventListener("click", function () {
    const theme = currentTheme() === "dark" ? "light" : "dark";
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch (_) {
      // Storage unavailable: the choice still applies for this page view.
    }
    applyTheme(theme);
  });
  const systemQuery = systemThemeQuery();
  if (systemQuery && systemQuery.addEventListener) {
    systemQuery.addEventListener("change", function (event) {
      if (!storedTheme()) applyTheme(event.matches ? "dark" : "light");
    });
  }

  // ------------------------------------------------------------------ map
  // Fixed zoom limits so the view never depends on whether a basemap is loaded.
  const map = L.map("map", { minZoom: 3, maxZoom: 18 }).setView(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom);
  // The analytical layers draw on their own canvas in a dedicated pane above any tiles, so they
  // render identically with the basemap on, off, blocked or offline.
  map.createPane(DATA_PANE).style.zIndex = "450";
  const dataRenderer = L.canvas({ pane: DATA_PANE, padding: 0.5 });
  // Keep Leaflet's size in sync with the CSS grid (window resize, responsive breakpoint).
  if (typeof ResizeObserver === "function") {
    new ResizeObserver(function () {
      map.invalidateSize();
    }).observe($("map"));
  }

  const basemap = L.tileLayer(OSM_TILES, {
    maxZoom: 19,
    referrerPolicy: TILE_REFERRER_POLICY,
    attribution: "&copy; OpenStreetMap contributors",
  });
  const tileStats = { loaded: 0, failed: 0 };

  function setBasemapStatus(text, isError) {
    const node = $("basemap-status");
    node.textContent = text;
    node.classList.toggle("error", Boolean(isError));
  }

  function setBasemap(choice) {
    $("basemap-select").value = choice;
    const online = choice === "osm";
    if (online && !map.hasLayer(basemap)) {
      tileStats.loaded = 0;
      tileStats.failed = 0;
      basemap.addTo(map);
      setBasemapStatus("loading OpenStreetMap tiles…");
    } else if (!online && map.hasLayer(basemap)) {
      map.removeLayer(basemap);
    }
    $("map").classList.toggle("no-basemap", !online);
    if (!online) setBasemapStatus("no basemap (offline); data layers are unaffected");
  }

  basemap.on("tileload", function () {
    tileStats.loaded += 1;
    if (tileStats.loaded === 1) setBasemapStatus("OpenStreetMap tiles loaded");
  });
  basemap.on("tileerror", function () {
    tileStats.failed += 1;
    if (tileStats.loaded === 0 && tileStats.failed >= TILE_FAILURE_LIMIT) {
      // Blocked (for example HTTP 403) or offline: fall back to the plain background.
      setBasemap("none");
      setBasemapStatus(
        "OpenStreetMap tiles failed to load (" + tileStats.failed + " errors: blocked or offline). " +
          "Switched to no basemap; data layers are unaffected.",
        true
      );
    }
  });

  const layers = {
    clusters: L.layerGroup().addTo(map),
    designated: L.layerGroup().addTo(map),
    informal: L.layerGroup().addTo(map),
    anomalies: L.layerGroup().addTo(map),
  };
  let selected = null; // { layer, geo } of the highlighted feature
  let anomalyFeatures = []; // last served anomaly features, filtered client-side by motion_state

  function clusterStyle() {
    return { color: COLORS.cluster, weight: 1.5, fillColor: COLORS.cluster, fillOpacity: 0.3 };
  }

  function designatedStyle(feature) {
    if (feature.properties.metrics_role === METRICS_FLAG_ONLY) {
      return { color: COLORS.flagOnly, weight: 2, dashArray: "6 4", fill: false };
    }
    return { color: COLORS.designated, weight: 1.5, fillColor: COLORS.designated, fillOpacity: 0.2 };
  }

  function informalStyle() {
    return { color: COLORS.informal, weight: 2, dashArray: "4 4", fillColor: COLORS.informal, fillOpacity: 0.15 };
  }

  function motionStateOf(feature) {
    const state = feature.properties && feature.properties.motion_state;
    return MOTION_STATES.indexOf(state) >= 0 ? state : "unknown";
  }

  function anomalyStyle(feature) {
    const score = Number(feature.properties.anomaly_score) || 0;
    const color = MOTION_COLORS[motionStateOf(feature)];
    return { color: color, fillColor: color, weight: 2 + 4 * score, opacity: 0.85, fillOpacity: 0.6 };
  }

  function pointToLayer(styleFn) {
    return function (feature, latlng) {
      return L.circleMarker(latlng, Object.assign({ radius: 6, renderer: dataRenderer, pane: DATA_PANE }, styleFn(feature)));
    };
  }

  function select(geo, layer, kind) {
    if (selected) selected.geo.resetStyle(selected.layer);
    selected = { geo: geo, layer: layer };
    if (layer.setStyle) layer.setStyle({ color: COLORS.selected, weight: 4 });
    if (layer.bringToFront) layer.bringToFront();
    renderDetails(layer.feature, kind);
  }

  function addCollection(group, features, styleFn, kind) {
    group.clearLayers();
    const geo = L.geoJSON(
      { type: "FeatureCollection", features: features },
      {
        pane: DATA_PANE,
        renderer: dataRenderer,
        style: styleFn,
        pointToLayer: pointToLayer(styleFn),
        onEachFeature: function (feature, layer) {
          layer.on("click", function () {
            select(geo, layer, kind);
          });
        },
      }
    );
    group.addLayer(geo);
    return geo;
  }

  function fitToData() {
    map.invalidateSize();
    const bounds = L.latLngBounds([]);
    for (const group of Object.values(layers)) {
      if (!map.hasLayer(group)) continue;
      group.eachLayer(function (geo) {
        if (geo.getBounds) {
          const b = geo.getBounds();
          if (b.isValid()) bounds.extend(b);
        }
      });
    }
    if (bounds.isValid()) map.fitBounds(bounds, { padding: [20, 20], maxZoom: 14 });
    else map.setView(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom);
  }

  // ------------------------------------------------------------------ details
  const KIND_LABELS = {
    cluster: "ST-DBSCAN cluster",
    designated: "Designated anchorage",
    informal: "Candidate informal waiting zone",
    anomaly: "Vessel anomaly incident (vessel_anomaly_v1)",
  };

  function caveatFor(feature, kind) {
    const p = feature.properties;
    if (kind === "designated" && p.metrics_role === METRICS_FLAG_ONLY) {
      return "flag_only_not_additive: these stays are already counted in a primary zone. Never add this zone's counts to totals.";
    }
    if (kind === "informal") {
      return "Unconfirmed candidate (CANDIDATE_INFORMAL_WAITING_ZONE). It may be a marina, mooring or a gap in berth coverage.";
    }
    if (kind === "anomaly") {
      let text =
        "vessel_anomaly_v1 (contract agreed under ADR-010). anomaly_score and every *_score are ECDF " +
        "percentiles against clean DEV-train windows of the same motion state: a relative index, not a " +
        "probability of an anomaly.";
      if (motionStateOf(feature) === "stationary") {
        text += " Stationary incident: often position/speed jitter at berth or anchor (not verified).";
      }
      return text;
    }
    return null;
  }

  function featureTitle(feature, kind) {
    const p = feature.properties;
    if (kind === "cluster") return "Cluster " + p.cluster_id;
    if (kind === "designated") return p.zone_name || p.zone_id || "Anchorage";
    if (kind === "informal") return p.candidate_zone_id || "Candidate zone";
    if (kind === "anomaly") return p.incident_id || "Incident";
    return String(feature.id ?? "Feature");
  }

  function renderFactors(container, p) {
    const contributions = p.factor_contributions;
    if (!contributions || typeof contributions !== "object") return;
    const scores = Object.entries(contributions).filter(function (entry) {
      return entry[0].endsWith("_score") && typeof entry[1] === "number";
    });
    if (!scores.length) return;
    const primaryKey = p.primary_factor ? String(p.primary_factor).toLowerCase() + "_score" : null;
    container.appendChild(el("h3", { class: "detail-kind" }, "Factor contributions"));
    const list = el("div", { class: "factors" });
    scores.sort(function (a, b) {
      return b[1] - a[1];
    });
    for (const [key, value] of scores) {
      const row = el("div", { class: key === primaryKey ? "factor primary" : "factor" });
      row.appendChild(el("span", { class: "factor-name", title: key }, key.replace(/_score$/, "")));
      const bar = el("span", { class: "factor-bar" });
      const fill = el("span", { class: "factor-fill" });
      fill.style.width = Math.max(0, Math.min(1, value)) * 100 + "%";
      bar.appendChild(fill);
      row.appendChild(bar);
      row.appendChild(el("span", { class: "factor-value" }, value.toFixed(2)));
      list.appendChild(row);
    }
    container.appendChild(list);
  }

  function renderDetails(feature, kind) {
    const container = $("details");
    clear(container);
    const p = feature.properties || {};
    container.appendChild(el("p", { class: "detail-title" }, featureTitle(feature, kind)));
    container.appendChild(el("p", { class: "detail-kind" }, KIND_LABELS[kind] || kind));
    const caveat = caveatFor(feature, kind);
    if (caveat) container.appendChild(el("div", { class: "detail-caveat" }, caveat));
    if (kind === "anomaly") renderFactors(container, p);

    const table = el("table", { class: "props" });
    const body = el("tbody");
    for (const [key, value] of Object.entries(p)) {
      if (kind === "anomaly" && key === "factor_contributions") continue;
      const row = el("tr");
      row.appendChild(el("th", { scope: "row" }, key));
      const cell = el("td");
      if (value !== null && typeof value === "object") {
        cell.appendChild(el("pre", null, JSON.stringify(value, null, 2)));
      } else {
        cell.textContent = fmt(value);
      }
      row.appendChild(cell);
      body.appendChild(row);
    }
    table.appendChild(body);
    container.appendChild(table);
  }

  // ------------------------------------------------------------------ loaders
  async function loadHealth() {
    const node = $("health");
    const result = await getJson(API.health);
    node.className = "health";
    if (!result.ok || !result.body) {
      node.classList.add("health-down");
      node.textContent = "API unavailable (" + describeError(result) + ")";
      return;
    }
    const h = result.body;
    const store = h.store || {};
    const errors = Object.keys(store.load_errors || {});
    node.classList.add(h.status === "ok" ? "health-ok" : "health-degraded");
    let text = h.service + " " + h.version + " · " + h.status + (h.read_only ? " · read-only" : "");
    text += " · layers: " + ((store.layers_loaded || []).join(", ") || "none");
    if (errors.length) text += " · load errors: " + errors.join(", ");
    node.textContent = text;
    node.title = text;
  }

  async function loadClusters() {
    const geometry = $("cluster-geometry").value;
    setStatus("clusters", "loading…");
    const result = await getJson(API.clusters + "?geometry=" + encodeURIComponent(geometry));
    if (!result.ok || !isFeatureCollection(result.body)) {
      layers.clusters.clearLayers();
      setStatus("clusters", "unavailable: " + describeError(result), true);
      return;
    }
    const doc = result.body;
    addCollection(layers.clusters, doc.features, clusterStyle, "cluster");
    const meta = doc.metadata || {};
    setStatus(
      "clusters",
      doc.features.length.toLocaleString() + " clusters · noise points excluded: " + fmt(meta.noise_points)
    );
  }

  function renderTotals(totals) {
    const list = $("anchorage-totals");
    clear(list);
    const rows = [
      ["Primary zones", totals.primary_zone_count],
      ["Additive stays (primary only)", totals.additive_stay_count],
      ["Flag-only zones (not added)", totals.flag_only_zone_count],
      ["Candidate informal zones", totals.informal_zone_count],
      ["Candidate informal stays", totals.informal_stay_count],
    ];
    for (const [label, value] of rows) {
      list.appendChild(el("dt", null, label));
      list.appendChild(el("dd", null, fmt(value)));
    }
  }

  async function loadAnchorages() {
    setStatus("designated", "loading…");
    setStatus("informal", "loading…");
    let result = await getJson(API.anchorages + "?include_informal=true");
    let informalAvailable = true;
    if (result.status === 503) {
      // The informal layer may be missing while designated zones are loaded.
      const fallback = await getJson(API.anchorages + "?include_informal=false");
      if (fallback.ok) {
        setStatus("informal", "unavailable: " + describeError(result), true);
        result = fallback;
        informalAvailable = false;
      }
    }
    if (!result.ok || !isFeatureCollection(result.body)) {
      layers.designated.clearLayers();
      layers.informal.clearLayers();
      const message = "unavailable: " + describeError(result);
      setStatus("designated", message, true);
      setStatus("informal", message, true);
      const list = $("anchorage-totals");
      clear(list);
      list.appendChild(el("dt", null, "Status"));
      list.appendChild(el("dd", null, "unavailable"));
      return;
    }
    const doc = result.body;
    const designated = doc.features.filter(function (f) {
      return f.properties.layer === "designated_anchorage";
    });
    const informal = doc.features.filter(function (f) {
      return f.properties.layer === "candidate_informal_zone";
    });
    addCollection(layers.designated, designated, designatedStyle, "designated");
    const flagOnly = designated.filter(function (f) {
      return f.properties.metrics_role === METRICS_FLAG_ONLY;
    }).length;
    setStatus(
      "designated",
      designated.length + " zones (" + (designated.length - flagOnly) + " " + METRICS_PRIMARY + ", " +
        flagOnly + " flag-only)"
    );
    if (informalAvailable) {
      addCollection(layers.informal, informal, informalStyle, "informal");
      setStatus("informal", informal.length + " unconfirmed candidates");
    } else {
      layers.informal.clearLayers();
    }
    renderTotals((doc.metadata && doc.metadata.totals) || {});
  }

  async function loadAnomalies() {
    const minScore = Number($("min-score").value);
    setStatus("anomalies", "loading…");
    const caveat = $("anomaly-caveat");
    const query = minScore > 0 ? "?min_score=" + encodeURIComponent(minScore) : "";
    const result = await getJson(API.anomalies + query);
    if (!result.ok || !isFeatureCollection(result.body)) {
      layers.anomalies.clearLayers();
      setStatus("anomalies", "unavailable: " + describeError(result), true);
      caveat.textContent = "The anomaly export could not be served: " + describeError(result);
      caveat.classList.remove("hidden");
      return;
    }
    const doc = result.body;
    anomalyFeatures = doc.features;
    const available = Boolean(doc.metadata && doc.metadata.anomaly_layer_available);
    if (!available) {
      renderAnomalies();
      setStatus("anomalies", "no vessel_anomaly_v1 export loaded (empty layer)");
      caveat.textContent = "No vessel_anomaly_v1 export is loaded, so the anomaly layer is empty. This does not mean there are no anomalies.";
      caveat.classList.remove("hidden");
    } else {
      renderAnomalies();
      caveat.classList.add("hidden");
    }
  }

  // motion_state is filtered client-side; the API filters only by min_score and mmsi.
  function renderAnomalies() {
    const motion = $("motion-state").value;
    const minScore = Number($("min-score").value);
    const shown = anomalyFeatures.filter(function (f) {
      return motion === "all" || motionStateOf(f) === motion;
    });
    addCollection(layers.anomalies, shown, anomalyStyle, "anomaly");
    if (!anomalyFeatures.length) return;
    const counts = {};
    for (const f of anomalyFeatures) {
      const state = motionStateOf(f);
      counts[state] = (counts[state] || 0) + 1;
    }
    const breakdown = MOTION_STATES.filter(function (s) {
      return counts[s];
    })
      .map(function (s) {
        return s + " " + counts[s].toLocaleString();
      })
      .join(", ");
    let text = shown.length.toLocaleString() + " of " + anomalyFeatures.length.toLocaleString() + " incidents shown";
    if (minScore > 0) text += " (score ≥ " + minScore.toFixed(2) + ")";
    setStatus("anomalies", text + " · " + breakdown);
  }

  // ------------------------------------------------------------------ controls
  function bindToggle(id, layer) {
    $(id).addEventListener("change", function (event) {
      if (event.target.checked) layer.addTo(map);
      else map.removeLayer(layer);
    });
  }

  bindToggle("toggle-clusters", layers.clusters);
  bindToggle("toggle-designated", layers.designated);
  bindToggle("toggle-informal", layers.informal);
  bindToggle("toggle-anomalies", layers.anomalies);

  $("basemap-select").addEventListener("change", function (event) {
    setBasemap(event.target.value);
  });
  $("fit-data").addEventListener("click", fitToData);
  $("cluster-geometry").addEventListener("change", loadClusters);
  $("motion-state").addEventListener("change", renderAnomalies);

  let scoreTimer = null;
  $("min-score").addEventListener("input", function (event) {
    $("min-score-value").textContent = Number(event.target.value).toFixed(2);
    clearTimeout(scoreTimer);
    scoreTimer = setTimeout(loadAnomalies, 250);
  });

  setBasemap($("basemap-select").value);
  Promise.all([loadHealth(), loadClusters(), loadAnchorages(), loadAnomalies()]).then(fitToData);
})();
