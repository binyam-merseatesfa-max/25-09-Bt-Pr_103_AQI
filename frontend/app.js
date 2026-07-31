/* Air Quality & Allergy Index — frontend logic (vanilla JS, no framework).
 *
 * Flow: fetch /api/cities -> populate selector -> on change, fetch /api/aqi
 * -> render today's index ring, a 5-day SVG trend chart, and per-day chips.
 */

const API_BASE = window.API_BASE || ""; // set to backend origin if cross-origin

const els = {
  city: document.getElementById("city"),
  content: document.getElementById("content"),
};

// ---- Helpers --------------------------------------------------------------

function bandFor(value) {
  if (value <= 20) return { label: "Good", color: "#22c55e" };
  if (value <= 40) return { label: "Fair", color: "#eab308" };
  if (value <= 60) return { label: "Moderate", color: "#f97316" };
  if (value <= 80) return { label: "Poor", color: "#ef4444" };
  return { label: "Very Poor", color: "#991b1b" };
}

function prettyPollen(name) {
  if (!name) return null;
  return name.replace("_pollen", "").replace(/^./, (c) => c.toUpperCase());
}

function fmtDay(iso) {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

// ---- Rendering ------------------------------------------------------------

function renderState(html, isError) {
  els.content.innerHTML = `<div class="state ${isError ? "state-error" : ""}">${html}</div>`;
}

function renderError(message) {
  renderState(`<strong>Something went wrong</strong>${escapeHtml(message)}`, true);
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = String(s);
  return d.innerHTML;
}

// Circular progress ring for today's index (0-100).
function ringSVG(value, color) {
  const r = 54, c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, value)) / 100;
  const dash = c * pct;
  return `
  <svg class="index-ring" viewBox="0 0 120 120">
    <circle cx="60" cy="60" r="${r}" fill="none" stroke="#e2e8f0" stroke-width="12"/>
    <circle cx="60" cy="60" r="${r}" fill="none" stroke="${color}" stroke-width="12"
      stroke-linecap="round" stroke-dasharray="${dash} ${c}"
      transform="rotate(-90 60 60)" style="transition: stroke-dasharray .6s ease"/>
    <text x="60" y="56" text-anchor="middle" font-size="30" font-weight="700"
      fill="#0f172a" font-family="Inter, sans-serif">${value}</text>
    <text x="60" y="78" text-anchor="middle" font-size="11" fill="#64748b"
      font-family="Inter, sans-serif">INDEX</text>
  </svg>`;
}

// 5-day line+dots trend chart with colored points per AQI band.
function trendSVG(days) {
  const W = 1000, H = 240, padL = 40, padR = 20, padT = 24, padB = 36;
  const innerW = W - padL - padR, innerH = H - padT - padB;
  const xs = days.map((_, i) => padL + (innerW * i) / Math.max(1, days.length - 1));
  const ys = days.map((d) => padT + innerH * (1 - d.allergy_index / 100));
  const linePath = xs.map((x, i) => `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${ys[i].toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L ${xs[xs.length - 1].toFixed(1)} ${padT + innerH} L ${xs[0].toFixed(1)} ${padT + innerH} Z`;

  const points = days.map((d, i) => {
    const b = bandFor(d.allergy_index);
    return `<circle cx="${xs[i].toFixed(1)}" cy="${ys[i].toFixed(1)}" r="7" fill="${b.color}" stroke="#fff" stroke-width="2">
      <title>${fmtDay(d.date)}: ${d.allergy_index} (${b.label})</title></circle>`;
  }).join("");

  const labels = days.map((d, i) =>
    `<text x="${xs[i].toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="12" fill="#64748b"
       font-family="Inter, sans-serif">${fmtDay(d.date).split(",")[0]}</text>`).join("");

  const yLines = [0, 20, 40, 60, 80, 100].map((v) => {
    const y = padT + innerH * (1 - v / 100);
    return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#eef2f7" stroke-width="1"/>
            <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="10" fill="#94a3b8"
              font-family="Inter, sans-serif">${v}</text>`;
  }).join("");

  return `<svg id="trend-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    ${yLines}
    <path d="${areaPath}" fill="rgba(14,165,233,0.08)"/>
    <path d="${linePath}" fill="none" stroke="#0ea5e9" stroke-width="2.5" stroke-linejoin="round"/>
    ${points}
    ${labels}
  </svg>`;
}

function renderResult(data) {
  const today = data.aqi_daily[0];
  const band = bandFor(today.allergy_index);
  const geoLine = `${data.geo.name}, ${data.geo.country}`;

  let pollenNote = "";
  if (today.has_pollen) {
    const p = prettyPollen(today.dominant_pollen);
    pollenNote = `<div class="pollen-note">Dominant pollen today: <strong>${escapeHtml(p)}</strong> (${today.dominant_pollen_value} grains/m³)</div>`;
  } else {
    pollenNote = `<div class="pollen-note warn">Pollen data not available in this region — index reflects air quality only.</div>`;
  }

  const chips = data.aqi_daily.map((d) => {
    const b = bandFor(d.allergy_index);
    return `<div class="day-chip">
      <div class="d">${escapeHtml(fmtDay(d.date))}</div>
      <div class="v" style="color:${b.color}">${d.allergy_index}</div>
      <div class="l">${b.label}</div>
      <div class="bar" style="background:${b.color}; width:${Math.max(6, d.allergy_index)}%"></div>
    </div>`;
  }).join("");

  const legend = ["Good", "Fair", "Moderate", "Poor", "Very Poor"]
    .map((l) => `<span><span class="dot" style="background:${bandForColorForLabel(l)}"></span>${l}</span>`)
    .join("");

  els.content.innerHTML = `
    <div class="result">
      <div class="today-card">
        ${ringSVG(today.allergy_index, band.color)}
        <div class="today-meta">
          <span class="geo">${escapeHtml(geoLine)}</span>
          <span class="label" style="color:${band.color}">${band.label}</span>
          <span class="desc">Allergy index ${today.allergy_index} of 100 — based on today's air quality${today.has_pollen ? " and dominant pollen" : ""}. AQI max ${today.aqi_max}, average ${today.aqi_avg}.</span>
          ${pollenNote}
        </div>
      </div>

      <div class="trend-card">
        <div class="trend-head">
          <h2>5-day trend</h2>
          <div class="legend">${legend}</div>
        </div>
        ${trendSVG(data.aqi_daily)}
        <div class="trend-foot">${chips}</div>
      </div>

      <span class="cache-badge">${data.served_from_cache ? "served from cache" : "freshly fetched"} · hits: ${data.hit_count}</span>
    </div>`;
}

function bandForColorForLabel(label) {
  return {
    Good: "#22c55e", Fair: "#eab308", Moderate: "#f97316",
    Poor: "#ef4444", "Very Poor": "#991b1b",
  }[label];
}

// ---- App bootstrap --------------------------------------------------------

async function init() {
  try {
    const cities = await getJSON(`${API_BASE}/api/cities`);
    els.city.innerHTML = Object.entries(cities)
      .map(([id, c]) => `<option value="${id}">${escapeHtml(c.name)}, ${escapeHtml(c.country)}</option>`)
      .join("");
    els.city.disabled = false;
    els.city.addEventListener("change", () => loadCity(els.city.value));
    loadCity(els.city.value);
  } catch (e) {
    renderError(`Could not load cities: ${e.message}`);
  }
}

async function loadCity(cityId) {
  renderState("Fetching air quality…");
  try {
    const data = await getJSON(`${API_BASE}/api/aqi?city=${encodeURIComponent(cityId)}`);
    if (!data.aqi_daily || data.aqi_daily.length === 0) {
      renderError("No air-quality data returned for this city.");
      return;
    }
    renderResult(data);
  } catch (e) {
    renderError(e.message);
  }
}

init();

// ---- Wishlist + leaderboard (Phase 5) -------------------------------------

const wishlistForm = document.getElementById("wishlist-form");
const wishlistInput = document.getElementById("wishlist-input");
const wishlistMsg = document.getElementById("wishlist-msg");
const leaderboardList = document.getElementById("leaderboard-list");

async function submitWishlist(city) {
  const res = await fetch(`${API_BASE}/api/wishlist`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ city }),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

function renderLeaderboard(items) {
  if (!items || items.length === 0) {
    leaderboardList.innerHTML = `<li class="leaderboard-empty">No requests yet — be the first!</li>`;
    return;
  }
  const maxCount = items[0].request_count;
  leaderboardList.innerHTML = items.map((item, i) => {
    const pct = Math.max(8, Math.round((item.request_count / maxCount) * 100));
    const medal = i === 0 ? "#f59e0b" : i === 1 ? "#94a3b8" : i === 2 ? "#b45309" : "#cbd5e1";
    return `<li class="leaderboard-item">
      <span class="rank" style="color:${medal}">${i + 1}</span>
      <span class="city-name">${escapeHtml(item.city_name)}</span>
      <span class="count-badge">${item.request_count}</span>
      <span class="count-bar" style="width:${pct}%"></span>
    </li>`;
  }).join("");
}

async function loadLeaderboard() {
  try {
    const items = await getJSON(`${API_BASE}/api/wishlist`);
    renderLeaderboard(items);
  } catch (_) {
    // Silently skip — leaderboard is a nice-to-have, not critical
  }
}

wishlistForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const city = wishlistInput.value.trim();
  if (!city) return;
  wishlistMsg.textContent = "";
  wishlistMsg.classList.remove("error");
  try {
    const data = await submitWishlist(city);
    wishlistMsg.textContent = `Thanks! "${data.city}" now has ${data.request_count} request${data.request_count === 1 ? "" : "s"}.`;
    wishlistInput.value = "";
    await loadLeaderboard();
  } catch (err) {
    wishlistMsg.textContent = err.message;
    wishlistMsg.classList.add("error");
  }
});

loadLeaderboard();
