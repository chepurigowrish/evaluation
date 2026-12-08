/**
 * API client, shared app state, toast/modal utilities, and SVG chart generators.
 */

export const state = {
  token: localStorage.getItem("hj_token") || "",
  user: null,
  overview: null,
  currentRoute: "landing",
  routeParams: {},
};

export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const resp = await fetch(path, { ...options, headers });
  const text = await resp.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!resp.ok) {
    const err = new Error(data.error || `Request failed (${resp.status})`);
    err.status = resp.status;
    err.data = data;
    throw err;
  }
  return data;
}

export function toast(message, type = "info") {
  const root = document.getElementById("toast-root");
  if (!root) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateY(8px)";
    el.style.transition = "all 0.25s ease";
    setTimeout(() => el.remove(), 260);
  }, 3400);
}

export function openModal(title, bodyHtml, onMount = null) {
  const root = document.getElementById("modal-root");
  if (!root) return;
  root.hidden = false;
  root.innerHTML = `
    <div class="modal-card" role="dialog" aria-modal="true">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:16px;">
        <h2 style="margin:0;font-family:var(--font-display);font-size:1.25rem;">${esc(title)}</h2>
        <button class="btn-3d btn-ghost btn-sm" id="modal-close-btn">✕ Close</button>
      </div>
      <div id="modal-body-slot">${bodyHtml}</div>
    </div>
  `;
  const close = () => closeModal();
  root.querySelector("#modal-close-btn").addEventListener("click", close);
  root.onclick = (e) => {
    if (e.target === root) close();
  };
  if (onMount) onMount(root.querySelector("#modal-body-slot"));
}

export function closeModal() {
  const root = document.getElementById("modal-root");
  if (!root) return;
  root.hidden = true;
  root.innerHTML = "";
}

export function renderBarChartSVG(items, { valueKey = "value", labelKey = "label", maxVal = 100, colors = ["#1A73E8", "#EA4335", "#FBBC04", "#34A853"] } = {}) {
  if (!items || !items.length) {
    return `<p style="color:var(--text-muted);font-size:0.9rem;">No data available yet.</p>`;
  }
  const rows = items.map((it, idx) => {
    const val = Number(it[valueKey] || 0);
    const pct = Math.max(0, Math.min(100, (val / maxVal) * 100));
    const color = colors[idx % colors.length];
    return `
      <div style="margin-bottom:11px;">
        <div style="display:flex;justify-content:space-between;font-size:0.83rem;font-weight:600;margin-bottom:4px;">
          <span>${esc(it[labelKey])}</span>
          <span class="mono" style="color:${color};font-weight:700;">${val}</span>
        </div>
        <div class="progress-track">
          <div style="width:${pct}%;height:100%;border-radius:999px;background:${color};transition:width 0.45s ease;"></div>
        </div>
      </div>
    `;
  }).join("");
  return `<div>${rows}</div>`;
}
