const API = {
  health: "/health",
  metrics: "/metrics",
  predict: "/predict",
  predictBatch: "/predict-batch",
  scenario: "/scenario",
  scanLive: "/scan-live",
  autoStart: "/auto-scan/start",
  autoStop: "/auto-scan/stop",
  autoStatus: "/auto-scan/status",
  runsRecent: "/runs/recent",
};

let generatedWards = [];

const topStatus = document.getElementById("top-status");
const resultCard = document.getElementById("result-card");
const recommendationsEl = document.getElementById("recommendations");
const batchBody = document.querySelector("#batch-table tbody");
const scenarioResult = document.getElementById("scenario-result");
const liveOutput = document.getElementById("live-output");
const autoOutput = document.getElementById("auto-output");
const runsOutput = document.getElementById("runs-output");

function toNumber(value) {
  const num = Number(value);
  return Number.isFinite(num) ? num : 0;
}

function getFormPayload() {
  const form = document.getElementById("predict-form");
  const raw = new FormData(form);
  const payload = Object.fromEntries(raw.entries());
  return {
    ward_id: payload.ward_id,
    elevation_m: toNumber(payload.elevation_m),
    slope_deg: toNumber(payload.slope_deg),
    drainage_density: toNumber(payload.drainage_density),
    impervious_ratio: toNumber(payload.impervious_ratio),
    rain_24h_mm: toNumber(payload.rain_24h_mm),
    rain_forecast_6h_mm: toNumber(payload.rain_forecast_6h_mm),
    distance_to_river_km: toNumber(payload.distance_to_river_km),
    drain_blockage_index: toNumber(payload.drain_blockage_index),
    soil_saturation: toNumber(payload.soil_saturation),
    water_level_trend: toNumber(payload.water_level_trend),
    drainage_capacity: toNumber(payload.drainage_capacity),
    flood_history_resilience: toNumber(payload.flood_history_resilience),
    rainfall_resilience: toNumber(payload.rainfall_resilience),
    slope_resilience: toNumber(payload.slope_resilience),
  };
}

function levelClass(level) {
  if (!level) return "moderate";
  const l = level.toLowerCase();
  if (l.includes("low")) return "low";
  if (l.includes("critical")) return "critical";
  if (l.includes("high")) return "high";
  return "moderate";
}

function readOptionalNumber(id) {
  const value = document.getElementById(id).value;
  if (value === "" || value === null || value === undefined) {
    return null;
  }
  return toNumber(value);
}

function renderSingleResult(res) {
  resultCard.innerHTML = `
    <p><strong>Ward:</strong> ${res.ward_id}</p>
    <p><strong>Model Probability:</strong> ${res.model_probability ?? "-"}</p>
    <p><strong>Hazard Index:</strong> ${res.hazard_index ?? "-"}</p>
    <p><strong>Flood Risk Probability:</strong> ${res.flood_risk_probability} <span class="muted">(fusion delta ${res.fusion_delta ?? 0})</span></p>
    <p><strong>Risk Confidence:</strong> ${res.risk_confidence}</p>
    <p><strong>Exposure:</strong> ${res.exposure_level ?? "-"}</p>
    <p><strong>Flood Risk:</strong> <span class="badge ${levelClass(res.flood_risk_level)}">${res.flood_risk_level}</span></p>
    <p><strong>Readiness Score:</strong> ${res.readiness_score}</p>
    <p><strong>Readiness Level:</strong> <span class="badge ${levelClass(res.readiness_level)}">${res.readiness_level}</span></p>
  `;

  recommendationsEl.innerHTML = "";
  (res.recommended_actions || []).forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    recommendationsEl.appendChild(li);
  });
}

async function postJSON(url, payload) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    throw new Error(await resp.text());
  }
  return resp.json();
}

async function getJSON(url) {
  const resp = await fetch(url);
  if (!resp.ok) {
    throw new Error(await resp.text());
  }
  return resp.json();
}

function getLivePayload() {
  const base = getFormPayload();
  const locationQuery = document.getElementById("live-location-query").value.trim();
  const wardId = document.getElementById("live-ward-id").value.trim();
  const manualDrainCap = toNumber(document.getElementById("live-drain-capacity").value);
  const latitude = readOptionalNumber("live-latitude");
  const longitude = readOptionalNumber("live-longitude");
  return {
    location_query: locationQuery || null,
    latitude,
    longitude,
    profile: {
      ward_id: wardId || base.ward_id,
      elevation_m: base.elevation_m,
      slope_deg: base.slope_deg,
      drainage_density: base.drainage_density,
      impervious_ratio: base.impervious_ratio,
      distance_to_river_km: base.distance_to_river_km,
      drainage_capacity: manualDrainCap || base.drainage_capacity,
      flood_history_resilience: base.flood_history_resilience,
      rainfall_resilience: base.rainfall_resilience,
      slope_resilience: base.slope_resilience,
    },
  };
}

function renderLiveScanResult(data) {
  const p = data.prediction || {};
  const loc = data.location || {};
  const scan = data.scan_features || {};
  liveOutput.innerHTML = `
    <p><strong>Location:</strong> ${loc.name || "-"} (${loc.latitude ?? "-"}, ${loc.longitude ?? "-"})</p>
    <p><strong>Risk:</strong> <span class="badge ${levelClass(p.flood_risk_level)}">${p.flood_risk_level || "-"}</span></p>
    <p><strong>Probability:</strong> ${p.flood_risk_probability ?? "-"} <span class="muted">(model ${p.model_probability ?? "-"}, hazard ${p.hazard_index ?? "-"})</span></p>
    <p><strong>Exposure:</strong> ${p.exposure_level ?? "-"}</p>
    <p><strong>Radar Signal:</strong> ${scan.radar_signal ?? "-"} | <strong>Radar Peak:</strong> ${scan.radar_peak ?? "-"}</p>
    <p><strong>Rain 24h:</strong> ${scan.rain_24h_mm ?? "-"} mm | <strong>Forecast 6h:</strong> ${scan.rain_forecast_6h_mm ?? "-"} mm</p>
    <p class="muted">${data.precision_note || ""}</p>
  `;
}

function renderAutoStatus(data) {
  const last = data.last_result?.prediction;
  autoOutput.innerHTML = `
    <p><strong>Enabled:</strong> ${data.enabled}</p>
    <p><strong>Thread Alive:</strong> ${data.thread_alive}</p>
    <p><strong>Interval:</strong> ${data.interval_seconds}s</p>
    <p><strong>Runs:</strong> ${data.runs}</p>
    <p><strong>Updated:</strong> ${data.updated_at_utc || "-"}</p>
    <p><strong>Last Error:</strong> ${data.last_error || "None"}</p>
    <p><strong>Last Risk:</strong> ${last ? `${last.flood_risk_probability} (${last.flood_risk_level})` : "-"}</p>
  `;
}

function renderRecentRuns(data) {
  const events = data.events || [];
  if (!events.length) {
    runsOutput.innerHTML = "<p class='muted'>No recent runs yet.</p>";
    return;
  }
  const rows = events.slice(0, 8).map((ev) => {
    const risk = ev.result?.prediction?.flood_risk_probability ?? ev.result?.flood_risk_probability ?? "-";
    const level = ev.result?.prediction?.flood_risk_level ?? ev.result?.flood_risk_level ?? "-";
    return `<tr><td>${ev.kind}</td><td>${ev.timestamp_utc}</td><td>${risk}</td><td>${level}</td></tr>`;
  }).join("");
  runsOutput.innerHTML = `
    <table>
      <thead><tr><th>Type</th><th>Time (UTC)</th><th>Risk</th><th>Level</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function randomWard(wardNumber) {
  return {
    ward_id: `W-${wardNumber}`,
    elevation_m: 7 + Math.random() * 28,
    slope_deg: 0.6 + Math.random() * 4,
    drainage_density: 0.2 + Math.random() * 0.8,
    impervious_ratio: 0.42 + Math.random() * 0.5,
    rain_24h_mm: 80 + Math.random() * 130,
    rain_forecast_6h_mm: 10 + Math.random() * 60,
    distance_to_river_km: 0.4 + Math.random() * 5,
    drain_blockage_index: 0.2 + Math.random() * 0.7,
    soil_saturation: 0.2 + Math.random() * 0.7,
    water_level_trend: -0.2 + Math.random() * 1.2,
    drainage_capacity: 20 + Math.random() * 60,
    flood_history_resilience: 20 + Math.random() * 60,
    rainfall_resilience: 15 + Math.random() * 65,
    slope_resilience: 30 + Math.random() * 50,
  };
}

function renderBatch(predictions) {
  batchBody.innerHTML = "";
  predictions.forEach((item) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${item.ward_id}</td>
      <td>${item.flood_risk_probability}</td>
      <td><span class="badge ${levelClass(item.flood_risk_level)}">${item.flood_risk_level}</span></td>
      <td>${item.readiness_score}</td>
    `;
    batchBody.appendChild(tr);
  });
}

document.getElementById("predict-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  topStatus.textContent = "Running prediction...";
  try {
    const payload = getFormPayload();
    const result = await postJSON(API.predict, payload);
    renderSingleResult(result);
    topStatus.textContent = "Prediction completed.";
  } catch (err) {
    topStatus.textContent = "Prediction failed.";
    resultCard.innerHTML = `<p class="muted">${String(err)}</p>`;
  }
});

document.getElementById("btn-health").addEventListener("click", async () => {
  try {
    const resp = await fetch(API.health);
    const data = await resp.json();
    topStatus.textContent = `API ${data.status}`;
  } catch (err) {
    topStatus.textContent = `API unreachable: ${String(err)}`;
  }
});

document.getElementById("btn-metrics").addEventListener("click", async () => {
  try {
    const resp = await fetch(API.metrics);
    const data = await resp.json();
    const m = data.metrics;
    topStatus.textContent = `AUC ${Number(m.roc_auc).toFixed(3)} | F1 ${Number(m.f1).toFixed(3)}`;
  } catch (err) {
    topStatus.textContent = `Metrics unavailable: ${String(err)}`;
  }
});

document.getElementById("btn-history").addEventListener("click", async () => {
  try {
    const runs = await getJSON(`${API.runsRecent}?limit=20`);
    renderRecentRuns(runs);
    topStatus.textContent = `Loaded ${runs.count} recent events.`;
  } catch (err) {
    topStatus.textContent = `History load failed: ${String(err)}`;
  }
});

document.getElementById("btn-live-scan").addEventListener("click", async () => {
  topStatus.textContent = "Running live location scan...";
  try {
    const payload = getLivePayload();
    const data = await postJSON(API.scanLive, payload);
    renderLiveScanResult(data);
    topStatus.textContent = "Live scan completed.";
  } catch (err) {
    topStatus.textContent = `Live scan failed: ${String(err)}`;
  }
});

document.getElementById("btn-auto-start").addEventListener("click", async () => {
  topStatus.textContent = "Starting auto scheduler...";
  try {
    const payload = getLivePayload();
    payload.interval_seconds = toNumber(document.getElementById("auto-interval").value) || 300;
    const data = await postJSON(API.autoStart, payload);
    topStatus.textContent = `Auto run started (${data.interval_seconds}s).`;
    const status = await getJSON(API.autoStatus);
    renderAutoStatus(status);
  } catch (err) {
    topStatus.textContent = `Auto start failed: ${String(err)}`;
  }
});

document.getElementById("btn-auto-stop").addEventListener("click", async () => {
  try {
    const data = await postJSON(API.autoStop, {});
    topStatus.textContent = `Auto run ${data.status}.`;
    const status = await getJSON(API.autoStatus);
    renderAutoStatus(status);
  } catch (err) {
    topStatus.textContent = `Auto stop failed: ${String(err)}`;
  }
});

document.getElementById("btn-auto-status").addEventListener("click", async () => {
  try {
    const status = await getJSON(API.autoStatus);
    renderAutoStatus(status);
    topStatus.textContent = "Auto status refreshed.";
  } catch (err) {
    topStatus.textContent = `Status failed: ${String(err)}`;
  }
});

document.getElementById("btn-generate-wards").addEventListener("click", () => {
  generatedWards = [];
  for (let i = 1; i <= 12; i += 1) {
    generatedWards.push(randomWard(i));
  }
  topStatus.textContent = "12 sample wards generated.";
});

document.getElementById("btn-batch").addEventListener("click", async () => {
  try {
    if (generatedWards.length === 0) {
      generatedWards = [getFormPayload()];
    }
    const data = await postJSON(API.predictBatch, { wards: generatedWards });
    renderBatch(data.ranked_predictions || []);
    topStatus.textContent = `Batch scoring done for ${data.count} wards.`;
  } catch (err) {
    topStatus.textContent = `Batch scoring failed: ${String(err)}`;
  }
});

document.getElementById("btn-scenario").addEventListener("click", async () => {
  const base = getFormPayload();
  const payload = {
    base,
    rain_delta_6h_mm: toNumber(document.getElementById("scenario-rain").value),
    blockage_delta: toNumber(document.getElementById("scenario-blockage").value),
    water_level_delta: toNumber(document.getElementById("scenario-water").value),
  };
  try {
    const data = await postJSON(API.scenario, payload);
    scenarioResult.innerHTML = `
      <p><strong>Baseline:</strong> ${data.baseline.flood_risk_probability} (${data.baseline.flood_risk_level})</p>
      <p><strong>Stress Test:</strong> ${data.stress_test.flood_risk_probability} (${data.stress_test.flood_risk_level})</p>
      <p><strong>Delta Probability:</strong> ${data.delta_probability}</p>
    `;
  } catch (err) {
    scenarioResult.textContent = `Scenario failed: ${String(err)}`;
  }
});

setInterval(async () => {
  try {
    const status = await getJSON(API.autoStatus);
    if (status.enabled) {
      renderAutoStatus(status);
    }
  } catch (_) {
    // Silent polling failures.
  }
}, 10000);
