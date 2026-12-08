import { api, esc, state, toast } from "./api.js";
import { init3DBackground } from "./scene3d.js";
import { renderLanding, renderLeaderboard, renderLogin } from "./pages_public.js";
import { renderEvaluationForm, renderJudgeWorkspace } from "./pages_judge.js";
import {
  renderAdminDashboard,
  renderAnalytics,
  renderEventSetup,
  renderJudgeManagement,
  renderMonitoring,
  renderTeamManagement,
} from "./pages_admin.js";

const ROUTES = {
  landing: renderLanding,
  login: renderLogin,
  leaderboard: renderLeaderboard,
  judge: renderJudgeWorkspace,
  evaluate: renderEvaluationForm,
  admin: renderAdminDashboard,
  "event-setup": renderEventSetup,
  teams: renderTeamManagement,
  judges: renderJudgeManagement,
  monitoring: renderMonitoring,
  analytics: renderAnalytics,
};

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, "");
  if (!raw) return { route: "landing", params: {} };
  const [routePart, queryPart] = raw.split("?");
  const params = {};
  if (queryPart) {
    new URLSearchParams(queryPart).forEach((v, k) => {
      params[k] = v;
    });
  }
  return { route: ROUTES[routePart] ? routePart : "landing", params };
}

export function navigate(route, params = {}) {
  state.currentRoute = route;
  state.routeParams = params;
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && k !== "preloaded") qs.set(k, String(v));
  });
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const targetHash = `#/${route}${suffix}`;
  if (window.location.hash !== targetHash) {
    history.pushState(null, "", targetHash);
  }
  renderCurrentRoute();
}

window.navigate = navigate;

window.refreshHeaderBranding = () => {
  const ev = state.overview?.event;
  if (!ev) return;
  const nameEl = document.getElementById("header-event-name");
  const orgEl = document.getElementById("header-event-org");
  if (nameEl) nameEl.textContent = ev.name;
  if (orgEl) orgEl.textContent = ev.organization;
  document.title = `${ev.name} — Judging Platform`;
};

function renderNavigation() {
  const topNav = document.getElementById("topbar-nav");
  const topActions = document.getElementById("topbar-actions");
  const sidebar = document.getElementById("sidebar");
  const role = state.user?.role;
  const r = state.currentRoute;

  const pill = (route, label) =>
    `<button class="nav-pill ${r === route ? "active" : ""}" onclick="navigate('${route}')">${label}</button>`;

  topNav.innerHTML = [
    pill("landing", "Home"),
    pill("leaderboard", "🏆 Leaderboard"),
    role === "admin" ? pill("admin", "🛡️ Admin") : "",
    role === "judge" ? pill("judge", "⚖️ My Teams") : "",
  ].join("");

  if (state.user) {
    topActions.innerHTML = `
      <span class="badge ${role === "admin" ? "badge-blue" : role === "judge" ? "badge-green" : "badge-yellow"}">
        ${esc(role.toUpperCase())} · ${esc(state.user.name)}
      </span>
      <button class="btn-3d btn-ghost btn-sm" id="logout-btn">Sign Out</button>
    `;
    topActions.querySelector("#logout-btn").addEventListener("click", async () => {
      try {
        await api("/api/auth/logout", { method: "POST" });
      } catch {
        // ignore
      }
      state.token = "";
      state.user = null;
      localStorage.removeItem("hj_token");
      toast("Signed out.", "info");
      renderNavigation();
      navigate("landing");
    });
  } else {
    topActions.innerHTML = `
      <button class="btn-3d btn-primary btn-sm" onclick="navigate('login')">Sign In / Register</button>
    `;
  }

  if (!state.user) {
    sidebar.classList.add("hidden");
    return;
  }

  sidebar.classList.remove("hidden");
  const sideBtn = (route, icon, label) =>
    `<button class="side-btn ${r === route ? "active" : ""}" onclick="navigate('${route}')">
       <span>${icon}</span><span>${label}</span>
     </button>`;

  let items = `<div class="sidebar-section-label">General</div>`;
  items += sideBtn("landing", "🏠", "Event Home");
  items += sideBtn("leaderboard", "🏆", "Leaderboard");

  if (role === "judge") {
    items += `<div class="sidebar-section-label">Judge Workspace</div>`;
    items += sideBtn("judge", "⚖️", "My Assigned Teams");
    items += sideBtn("analytics", "📈", "Analytics");
  }

  if (role === "admin") {
    items += `<div class="sidebar-section-label">Organizer Admin</div>`;
    items += sideBtn("admin", "📊", "Live Dashboard");
    items += sideBtn("event-setup", "⚙️", "Event & Criteria");
    items += sideBtn("teams", "🚀", "Team Management");
    items += sideBtn("judges", "👥", "Judges & Assignments");
    items += sideBtn("monitoring", "🛡️", "Monitoring & Audit");
  }

  sidebar.innerHTML = items;
}

window.onAuthChanged = () => {
  renderNavigation();
};

async function renderCurrentRoute() {
  renderNavigation();
  const main = document.getElementById("main-content");
  const fn = ROUTES[state.currentRoute] || renderLanding;
  try {
    await fn(main, state.routeParams);
  } catch (err) {
    main.innerHTML = `
      <div class="card-3d accent-red">
        <h2 class="page-title" style="color:#C5221F;">Unable to Load View</h2>
        <p>${esc(err.message)}</p>
        <button class="btn-3d btn-primary" onclick="navigate('landing')">Return Home</button>
      </div>
    `;
  }
}

async function bootstrap() {
  init3DBackground();
  try {
    state.overview = await api("/api/overview");
    window.refreshHeaderBranding();
  } catch {
    // ignore
  }
  if (state.token) {
    try {
      const me = await api("/api/auth/me");
      state.user = me.user;
    } catch {
      state.token = "";
      localStorage.removeItem("hj_token");
    }
  }
  const initial = parseHash();
  state.currentRoute = initial.route;
  state.routeParams = initial.params;
  renderCurrentRoute();
}

window.addEventListener("hashchange", () => {
  const parsed = parseHash();
  state.currentRoute = parsed.route;
  state.routeParams = parsed.params;
  renderCurrentRoute();
});

bootstrap();
