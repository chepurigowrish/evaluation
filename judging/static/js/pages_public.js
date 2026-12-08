import { api, esc, renderBarChartSVG, state, toast } from "./api.js";
import { bind3DTiltCards } from "./scene3d.js";

const G_ACCENTS = ["accent-blue", "accent-red", "accent-yellow", "accent-green"];

export async function renderLanding(container) {
  const overview = await api("/api/overview");
  state.overview = overview;
  const { event, criteria, stats } = overview;

  container.innerHTML = `
    <section class="hero-3d-stage">
      <div>
        <div class="hero-eyebrow">
          <span>✦</span>
          <span>${esc(event.organization)}</span>
        </div>
        <h1 class="hero-title">${esc(event.name)}</h1>
        <p class="hero-subtitle">${esc(event.tagline)} — ${esc(event.description)}</p>

        <div class="hero-meta-row">
          <div class="meta-chip">📅 ${esc(event.dates)}</div>
          <div class="meta-chip">📍 ${esc(event.venue)}</div>
          <div class="meta-chip">🏆 ${stats.teams_count} Teams · ${stats.judges_count} Judges</div>
        </div>

        <div style="display:flex;flex-wrap:wrap;gap:12px;">
          ${
            state.user
              ? `<button class="btn-3d btn-primary" onclick="navigate('${state.user.role === "admin" ? "admin" : state.user.role === "judge" ? "judge" : "leaderboard"}')">
                   Open ${state.user.role === "admin" ? "Admin Dashboard" : state.user.role === "judge" ? "Judge Workspace" : "Leaderboard"} →
                 </button>`
              : `<button class="btn-3d btn-primary" onclick="navigate('login')">Sign In / Register →</button>`
          }
          <button class="btn-3d btn-ghost" onclick="navigate('leaderboard')">🏆 Leaderboard</button>
        </div>
      </div>

      <div class="hero-3d-visual">
        <div class="floating-3d-deck">
          <div class="deck-orb orb-blue"></div>
          <div class="deck-orb orb-red"></div>
          <div class="deck-orb orb-yellow"></div>
          <div class="deck-orb orb-green"></div>
          <div class="deck-card-main">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <span class="badge badge-blue">LIVE JUDGING ENGINE</span>
              <span class="mono" style="color:var(--g-green);font-weight:700;">● ONLINE</span>
            </div>
            <div>
              <div style="font-size:0.78rem;color:var(--text-muted);font-weight:700;text-transform:uppercase;">Evaluations Recorded</div>
              <div style="font-family:var(--font-display);font-size:2.4rem;font-weight:800;color:var(--text-primary);">${stats.evaluations_submitted}</div>
              <div style="font-size:0.82rem;color:var(--text-secondary);">Cryptographically signed & version-tracked</div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <span class="badge badge-green">Assigned Judging</span>
              <span class="badge badge-yellow">Weighted Rubric</span>
              <span class="badge badge-red">Signed Audit</span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <div class="kpi-grid">
      <div class="card-3d tilt-3d interactive kpi-card accent-blue">
        <div class="kpi-icon-3d bg-blue-3d">🚀</div>
        <div>
          <div class="kpi-value">${stats.teams_count}</div>
          <div class="kpi-label">Registered Teams</div>
        </div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-red">
        <div class="kpi-icon-3d bg-red-3d">⚖️</div>
        <div>
          <div class="kpi-value">${stats.judges_count}</div>
          <div class="kpi-label">Expert Judges</div>
        </div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-green">
        <div class="kpi-icon-3d bg-green-3d">✓</div>
        <div>
          <div class="kpi-value">${stats.evaluations_submitted}</div>
          <div class="kpi-label">Signed Evaluations</div>
        </div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-yellow">
        <div class="kpi-icon-3d bg-yellow-3d">📊</div>
        <div>
          <div class="kpi-value">${criteria.length}</div>
          <div class="kpi-label">Weighted Criteria</div>
        </div>
      </div>
    </div>

    <div class="card-3d" style="margin-bottom:24px;">
      <div class="page-header" style="margin-bottom:14px;">
        <div>
          <h2 class="page-title" style="font-size:1.3rem;">Official Evaluation Criteria</h2>
          <p class="page-subtitle">Weighted rubric configured by the event organizer (fully editable by Admin).</p>
        </div>
        <span class="badge badge-blue">Tie-Break Order: ${esc((event.tie_breaker_rules || []).join(" → "))}</span>
      </div>
      <div class="grid-3">
        ${criteria.map((c, idx) => `
          <div class="card-3d tilt-3d interactive ${G_ACCENTS[idx % 4]}" style="padding:18px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
              <strong style="font-family:var(--font-display);font-size:1.02rem;">${esc(c.name)}</strong>
              <span class="badge badge-blue">${esc(c.weight)}% weight</span>
            </div>
            <p style="margin:0 0 10px;font-size:0.86rem;color:var(--text-secondary);line-height:1.45;">${esc(c.description)}</p>
            <div class="mono" style="color:var(--text-muted);">Max Score: ${esc(c.max_score)} pts</div>
          </div>
        `).join("")}
      </div>
    </div>

    <div class="card-3d">
      <h2 class="page-title" style="font-size:1.25rem;margin-bottom:10px;">Hackathon Tracks</h2>
      <div style="display:flex;flex-wrap:wrap;gap:10px;">
        ${(event.tracks || []).map((t, i) => `
          <span class="badge ${["badge-blue", "badge-green", "badge-yellow", "badge-red"][i % 4]}" style="padding:8px 14px;font-size:0.86rem;">
            ${esc(t)}
          </span>
        `).join("")}
      </div>
    </div>
  `;
  bind3DTiltCards(container);
}

export async function renderLogin(container) {
  container.innerHTML = `
    <div style="max-width:940px;margin:10px auto;">
      <div class="grid-2">
        <div class="card-3d accent-blue">
          <h1 class="page-title" style="font-size:1.5rem;">Sign In</h1>
          <p class="page-subtitle" style="margin-bottom:18px;">Role-based access for Organizers, Judges, and Teams.</p>

          <form id="login-form">
            <div class="field">
              <label for="login-email">Email Address</label>
              <input class="input" id="login-email" type="email" required placeholder="name@hackathon.dev" />
            </div>
            <div class="field">
              <label for="login-password">Password</label>
              <input class="input" id="login-password" type="password" required placeholder="••••••••" />
            </div>
            <button class="btn-3d btn-primary" type="submit" style="width:100%;">Sign In to Workspace</button>
          </form>

          <div style="margin-top:20px;padding-top:16px;border-top:1px solid rgba(15,23,42,0.08);">
            <div style="font-size:0.78rem;font-weight:700;color:var(--text-muted);text-transform:uppercase;margin-bottom:10px;">
              Quick Demo Credentials (One-Click Fill & Sign In)
            </div>
            <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:8px;">
              <button class="btn-3d btn-ghost btn-sm demo-login-btn" data-email="admin@hackathon.dev" data-pass="admin123">
                🛡️ Admin (Elena)
              </button>
              <button class="btn-3d btn-ghost btn-sm demo-login-btn" data-email="marcus@hackathon.dev" data-pass="judge123">
                ⚖️ Judge (Marcus)
              </button>
              <button class="btn-3d btn-ghost btn-sm demo-login-btn" data-email="priya@hackathon.dev" data-pass="judge123">
                ⚖️ Judge (Priya)
              </button>
              <button class="btn-3d btn-ghost btn-sm demo-login-btn" data-email="david@hackathon.dev" data-pass="judge123">
                ⚖️ Judge (David)
              </button>
              <button class="btn-3d btn-ghost btn-sm demo-login-btn" data-email="sofia@hackathon.dev" data-pass="judge123">
                ⚖️ Judge (Sofia)
              </button>
              <button class="btn-3d btn-ghost btn-sm demo-login-btn" data-email="alex@hackathon.dev" data-pass="team123">
                🚀 Team (Alex)
              </button>
            </div>
            <div style="margin-top:8px;font-size:0.76rem;color:var(--text-muted);">
              Admin pass: <code>admin123</code> · Judge pass: <code>judge123</code> · Team pass: <code>team123</code>
            </div>
          </div>
        </div>

        <div class="card-3d accent-green">
          <h2 class="page-title" style="font-size:1.5rem;">Create Account</h2>
          <p class="page-subtitle" style="margin-bottom:18px;">Register as a Judge or Hackathon Participant.</p>

          <form id="register-form">
            <div class="field">
              <label for="reg-name">Full Name</label>
              <input class="input" id="reg-name" required placeholder="e.g. Jordan Lee" />
            </div>
            <div class="field">
              <label for="reg-email">Email</label>
              <input class="input" id="reg-email" type="email" required placeholder="jordan@example.com" />
            </div>
            <div class="field">
              <label for="reg-role">Role</label>
              <select class="select" id="reg-role">
                <option value="judge">Judge (Evaluator)</option>
                <option value="participant">Participant / Viewer</option>
              </select>
            </div>
            <div class="field">
              <label for="reg-expertise">Expertise / Team Name</label>
              <input class="input" id="reg-expertise" placeholder="e.g. Cloud Architecture & AI" />
            </div>
            <div class="field">
              <label for="reg-password">Password (min 4 chars)</label>
              <input class="input" id="reg-password" type="password" required minlength="4" placeholder="Create password" />
            </div>
            <button class="btn-3d btn-green" type="submit" style="width:100%;">Create Account & Enter</button>
          </form>
        </div>
      </div>
    </div>
  `;

  async function performLogin(email, password) {
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      state.token = res.token;
      state.user = res.user;
      localStorage.setItem("hj_token", res.token);
      toast(`Welcome back, ${res.user.name}!`, "success");
      const target = res.user.role === "admin" ? "admin" : res.user.role === "judge" ? "judge" : "leaderboard";
      window.onAuthChanged?.();
      window.navigate(target);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  container.querySelector("#login-form").addEventListener("submit", (e) => {
    e.preventDefault();
    performLogin(
      container.querySelector("#login-email").value,
      container.querySelector("#login-password").value
    );
  });

  container.querySelectorAll(".demo-login-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      performLogin(btn.dataset.email, btn.dataset.pass);
    });
  });

  container.querySelector("#register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          name: container.querySelector("#reg-name").value,
          email: container.querySelector("#reg-email").value,
          role: container.querySelector("#reg-role").value,
          expertise: container.querySelector("#reg-expertise").value,
          password: container.querySelector("#reg-password").value,
        }),
      });
      state.token = res.token;
      state.user = res.user;
      localStorage.setItem("hj_token", res.token);
      toast(`Account created! Signed in as ${res.user.name}.`, "success");
      window.onAuthChanged?.();
      window.navigate(res.user.role === "judge" ? "judge" : "leaderboard");
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

export async function renderLeaderboard(container) {
  const data = await api("/api/leaderboard");
  const isAdmin = state.user?.role === "admin";
  const event = data.event;

  if (!data.published && !isAdmin) {
    container.innerHTML = `
      <div class="card-3d accent-yellow" style="max-width:680px;margin:40px auto;text-align:center;padding:44px 28px;">
        <div style="font-size:3rem;margin-bottom:10px;">⏳</div>
        <h1 class="page-title">Leaderboard Awaiting Organizer Approval</h1>
        <p class="page-subtitle" style="margin:10px auto 20px;max-width:460px;">
          Evaluations are currently being verified. Rankings will appear here once the organizer approves and publishes the official leaderboard.
        </p>
        <button class="btn-3d btn-primary" onclick="navigate('landing')">Return to Event Home</button>
      </div>
    `;
    return;
  }

  const allRankings = data.rankings || [];
  const domainGroups = data.domain_rankings || [];
  let activeDomain = "ALL";

  const renderPodiumSlot = (item, place, rankLabel = null) => {
    if (!item) return "";
    return `
      <div class="podium-slot">
        <div class="podium-team-card">
          <div class="medal-3d medal-${place}">${place}</div>
          <div style="font-family:var(--font-display);font-weight:800;font-size:1.08rem;">${esc(item.team_name)}</div>
          <div style="font-size:0.82rem;color:var(--text-secondary);margin:3px 0 8px;">${esc(item.project_title)}</div>
          <span class="badge badge-blue">${esc(item.track)}</span>
          <div style="font-family:var(--font-display);font-size:1.75rem;font-weight:800;color:var(--g-blue);margin-top:8px;">
            ${item.average_score}
          </div>
          <div style="font-size:0.74rem;color:var(--text-muted);">${item.evaluations_count} judge(s) avg</div>
        </div>
        <div class="podium-pedestal pedestal-${place}">
          <span style="font-size:1.45rem;">${rankLabel || (place === 1 ? "🥇 1st Place" : place === 2 ? "🥈 2nd Place" : "🥉 3rd Place")}</span>
        </div>
      </div>
    `;
  };

  const formatAvgFormula = (r) => {
    if (!r.judge_scores || !r.judge_scores.length) return "Awaiting judge marks";
    if (r.judge_scores.length === 1) return `${r.judge_scores[0].score} (1 judge)`;
    const parts = r.judge_scores.map((js) => js.score).join(" + ");
    return `(${parts}) / ${r.judge_scores.length} = ${r.average_score}`;
  };

  function drawLeaderboardView() {
    const visibleGroups =
      activeDomain === "ALL"
        ? domainGroups
        : domainGroups.filter((g) => g.domain === activeDomain);

    const podiumSource =
      activeDomain === "ALL"
        ? allRankings.filter((r) => r.average_score !== null)
        : (visibleGroups[0]?.teams || []).filter((r) => r.average_score !== null);

    const domainAnalysisChart = domainGroups
      .filter((g) => g.domain_average !== null)
      .map((g) => ({ domain: g.domain, domain_average: g.domain_average }));

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">🏆 Domain-Wise Leaderboard & Analysis</h1>
          <p class="page-subtitle">
            Deterministic domain-wise rankings calculated from the exact average of assigned judges' marks · Tie-breakers: ${esc((event.tie_breaker_rules || []).join(" → "))}
          </p>
        </div>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
          <button class="btn-3d btn-primary btn-sm" id="export-xlsx-btn">📊 Export Excel (.xlsx)</button>
          <button class="btn-3d btn-ghost btn-sm" id="export-csv-btn">📄 Export CSV</button>
          <span class="badge ${data.published ? "badge-green" : "badge-yellow"}" style="padding:8px 14px;">
            ${data.published ? "✓ Published Live" : "🔒 Draft Preview (Admin Only)"}
          </span>
          ${
            isAdmin
              ? `<button class="btn-3d ${data.published ? "btn-red" : "btn-green"}" id="toggle-publish-btn">
                   ${data.published ? "Unpublish Leaderboard" : "Approve & Publish Leaderboard"}
                 </button>`
              : ""
          }
        </div>
      </div>

      ${
        !data.published && isAdmin
          ? `<div class="alert-banner alert-warn">
               <strong>Organizer Draft Mode:</strong> Public viewers and judges cannot see rankings yet. Review scores and click <strong>Approve & Publish Leaderboard</strong> when ready.
             </div>`
          : ""
      }

      <!-- Domain Filter Tabs -->
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:20px;">
        <button class="btn-3d btn-sm ${activeDomain === "ALL" ? "btn-primary" : "btn-ghost"} domain-tab-btn" data-domain="ALL">
          🌐 All Domains (${domainGroups.length})
        </button>
        ${domainGroups.map((g) => `
          <button class="btn-3d btn-sm ${activeDomain === g.domain ? "btn-primary" : "btn-ghost"} domain-tab-btn" data-domain="${esc(g.domain)}">
            ${esc(g.domain)} (${g.evaluated_teams}/${g.total_teams})
          </button>
        `).join("")}
      </div>

      <!-- Domain-Wise Analysis Summary -->
      <div class="grid-2" style="margin-bottom:22px;">
        <div class="card-3d accent-blue">
          <h2 style="margin:0 0 12px;font-family:var(--font-display);font-size:1.15rem;">Domain-Wise Average Comparison</h2>
          ${renderBarChartSVG(domainAnalysisChart, { labelKey: "domain", valueKey: "domain_average", maxVal: 100 })}
        </div>
        <div class="card-3d accent-green">
          <h2 style="margin:0 0 12px;font-family:var(--font-display);font-size:1.15rem;">Domain Leaders & Coverage Analysis</h2>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Domain</th><th>Top Team</th><th>Top Score</th><th>Domain Avg</th><th>Evaluated</th></tr></thead>
              <tbody>
                ${domainGroups.map((g) => `
                  <tr>
                    <td><strong>${esc(g.domain)}</strong></td>
                    <td>${g.top_team ? esc(g.top_team) : `<span style="color:var(--text-muted);">Pending</span>`}</td>
                    <td><strong style="color:var(--g-blue);">${g.top_score !== null ? g.top_score : "—"}</strong></td>
                    <td class="mono">${g.domain_average !== null ? g.domain_average : "—"}</td>
                    <td><span class="badge badge-slate">${g.evaluated_teams}/${g.total_teams}</span></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      ${
        podiumSource.length
          ? `<div class="podium-stage-3d">
               ${renderPodiumSlot(podiumSource[1], 2)}
               ${renderPodiumSlot(podiumSource[0], 1)}
               ${renderPodiumSlot(podiumSource[2], 3)}
             </div>`
          : ""
      }

      <!-- Domain-Wise Top Lists (Zero Duplicates) -->
      ${visibleGroups.map((g, gIdx) => {
        const accent = G_ACCENTS[gIdx % 4];
        return `
          <div class="card-3d ${accent}" style="margin-bottom:20px;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:14px;">
              <div>
                <h2 style="margin:0;font-family:var(--font-display);font-size:1.22rem;">🏷️ ${esc(g.domain)} — Domain Top List</h2>
                <div style="font-size:0.83rem;color:var(--text-secondary);">
                  Domain Average: <strong>${g.domain_average !== null ? g.domain_average : "—"}</strong> · Top Score: <strong>${g.top_score !== null ? g.top_score : "—"}</strong> · ${g.evaluated_teams} of ${g.total_teams} team(s) marked
                </div>
              </div>
              <span class="badge badge-blue">${g.total_teams} Unique Team(s)</span>
            </div>

            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Domain Rank</th>
                    <th>Team & Project</th>
                    <th>Judges' Marks</th>
                    <th>Average Formula</th>
                    <th>Final Score</th>
                  </tr>
                </thead>
                <tbody>
                  ${g.teams.map((r) => `
                    <tr>
                      <td>
                        ${
                          r.domain_rank
                            ? `<strong style="font-family:var(--font-display);font-size:1.08rem;">#${r.domain_rank}</strong>`
                            : `<span class="badge badge-slate">Pending</span>`
                        }
                        ${r.tie_broken ? `<span class="badge badge-yellow">Tie-Break</span>` : ""}
                      </td>
                      <td>
                        <div style="font-weight:700;">${esc(r.team_name)}</div>
                        <div style="font-size:0.8rem;color:var(--text-secondary);">${esc(r.project_title)} · Booth ${esc(r.booth_number)}</div>
                      </td>
                      <td>
                        <div style="display:flex;flex-wrap:wrap;gap:5px;">
                          ${(r.judge_scores || []).map((js) => `<span class="badge badge-slate">${esc(js.judge_name)}: <b>${js.score}</b></span>`).join("") || `<span style="color:var(--text-muted);">No marks yet</span>`}
                        </div>
                      </td>
                      <td class="mono" style="font-size:0.78rem;color:var(--text-secondary);">${esc(formatAvgFormula(r))}</td>
                      <td>
                        ${
                          r.average_score !== null
                            ? `<strong style="font-family:var(--font-display);font-size:1.2rem;color:var(--g-blue);">${r.average_score}</strong>`
                            : "—"
                        }
                      </td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </div>
        `;
      }).join("")}
    `;

    container.querySelectorAll(".domain-tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeDomain = btn.dataset.domain;
        drawLeaderboardView();
      });
    });

    async function downloadExport(ext) {
      try {
        const headers = state.token ? { Authorization: `Bearer ${state.token}` } : {};
        const url = `/api/leaderboard/export.${ext}?domain=${encodeURIComponent(activeDomain)}`;
        const resp = await fetch(url, { headers });
        if (!resp.ok) {
          const errJson = await resp.json().catch(() => ({}));
          throw new Error(errJson.error || `Export failed (${resp.status})`);
        }
        const blob = await resp.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        const suffix = activeDomain === "ALL" ? "all_domains" : activeDomain.toLowerCase().replace(/[^a-z0-9]+/g, "_");
        a.href = blobUrl;
        a.download = `hackathon_leaderboard_${suffix}.${ext}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
        toast(`Downloaded ${a.download}`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    }

    container.querySelector("#export-xlsx-btn")?.addEventListener("click", () => downloadExport("xlsx"));
    container.querySelector("#export-csv-btn")?.addEventListener("click", () => downloadExport("csv"));

    if (isAdmin) {
      container.querySelector("#toggle-publish-btn")?.addEventListener("click", async () => {
        try {
          await api("/api/admin/leaderboard/publish", {
            method: "POST",
            body: JSON.stringify({ published: !data.published }),
          });
          toast(data.published ? "Leaderboard unpublished." : "Official leaderboard approved & published!", "success");
          renderLeaderboard(container);
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
  }

  drawLeaderboardView();
}

export async function renderReports(container, params = {}) {
  const teamsRes = await api("/api/teams");
  const teams = teamsRes.teams || [];
  if (!teams.length) {
    container.innerHTML = `<div class="card-3d"><p>No teams registered yet.</p></div>`;
    return;
  }
  const selectedId = Number(params.teamId || teams[0].id);
  const reportRes = await api(`/api/reports/team/${selectedId}`);
  const { team, report, event } = reportRes;

  container.innerHTML = `
    <div class="page-header no-print">
      <div>
        <h1 class="page-title">🤖 Team Feedback & AI Performance Report</h1>
        <p class="page-subtitle">Synthesized multi-judge insights, strengths, improvement areas, and divergence checks.</p>
      </div>
      <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
        <select class="select" id="report-team-select" style="width:240px;">
          ${teams.map((t) => `<option value="${t.id}" ${t.id === selectedId ? "selected" : ""}>${esc(t.name)} (${esc(t.booth_number)})</option>`).join("")}
        </select>
        <button class="btn-3d btn-primary" onclick="window.print()">🖨️ Print / Export PDF</button>
      </div>
    </div>

    <div class="alert-banner alert-info">
      <span>🛡️</span>
      <div>${esc(report.policy_notice)}</div>
    </div>

    <div class="card-3d accent-blue" style="margin-bottom:20px;">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:16px;">
        <div>
          <span class="badge badge-blue">${esc(team.track)} · Booth ${esc(team.booth_number)}</span>
          <h2 style="font-family:var(--font-display);font-size:1.6rem;margin:8px 0 4px;">${esc(team.name)} — ${esc(team.project_title)}</h2>
          <p style="margin:0;color:var(--text-secondary);">${esc(team.description)}</p>
          <div style="margin-top:8px;font-size:0.84rem;color:var(--text-muted);">
            Members: ${esc((team.members || []).join(", "))} · Event: ${esc(event.name)}
          </div>
        </div>
        <div style="text-align:right;min-width:150px;">
          <div style="font-size:0.78rem;text-transform:uppercase;font-weight:700;color:var(--text-muted);">Average Score</div>
          <div style="font-family:var(--font-display);font-size:2.6rem;font-weight:800;color:var(--g-blue);">
            ${report.average_score !== null ? report.average_score : "—"}
          </div>
          <div style="font-size:0.8rem;color:var(--text-secondary);">
            ${report.submitted_count} finalized judge(s)
            ${report.spread !== undefined ? `· Spread ${report.spread} pts` : ""}
          </div>
        </div>
      </div>
    </div>

    ${
      report.anomalies && report.anomalies.length
        ? `<div class="card-3d accent-red" style="margin-bottom:20px;">
             <h3 style="margin:0 0 10px;color:#C5221F;font-family:var(--font-display);">⚠️ AI Score Divergence Alerts</h3>
             ${report.anomalies.map((a) => `
               <div class="alert-banner alert-danger" style="margin-bottom:8px;">
                 <strong>${esc(a.severity.toUpperCase())}:</strong> ${esc(a.message)}
               </div>
             `).join("")}
           </div>`
        : ""
    }

    <div class="grid-2" style="margin-bottom:20px;">
      <div class="card-3d accent-green">
        <h3 style="margin:0 0 10px;font-family:var(--font-display);">✨ AI Executive Summary & Strengths</h3>
        <p style="line-height:1.6;color:var(--text-secondary);">${esc(report.summary)}</p>
        <h4 style="margin:14px 0 8px;font-size:0.9rem;color:#137333;">Key Strengths</h4>
        <ul style="margin:0;padding-left:18px;line-height:1.6;">
          ${(report.strengths || []).map((s) => `<li>${esc(s)}</li>`).join("") || "<li>Pending submissions</li>"}
        </ul>
      </div>

      <div class="card-3d accent-yellow">
        <h3 style="margin:0 0 10px;font-family:var(--font-display);">🎯 Weaknesses & Actionable Recommendations</h3>
        <h4 style="margin:0 0 8px;font-size:0.9rem;color:#B06000;">Observed Gaps</h4>
        <ul style="margin:0 0 14px;padding-left:18px;line-height:1.6;">
          ${(report.weaknesses || []).map((w) => `<li>${esc(w)}</li>`).join("") || "<li>Pending submissions</li>"}
        </ul>
        <h4 style="margin:0 0 8px;font-size:0.9rem;color:var(--g-blue);">Organizer & Team Recommendations</h4>
        <ul style="margin:0;padding-left:18px;line-height:1.6;">
          ${(report.report_sections?.recommendations || []).map((r) => `<li>${esc(r)}</li>`).join("")}
        </ul>
      </div>
    </div>

    <div class="card-3d" style="margin-bottom:20px;">
      <h3 style="margin:0 0 14px;font-family:var(--font-display);">Criterion-by-Criterion Breakdown</h3>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Criterion</th>
              <th>Weight</th>
              <th>Avg Score</th>
              <th>Inter-Judge Spread</th>
              <th>Individual Judge Scores</th>
            </tr>
          </thead>
          <tbody>
            ${(report.criterion_breakdown || []).map((cb) => `
              <tr>
                <td><strong>${esc(cb.name)}</strong></td>
                <td>${cb.weight}%</td>
                <td><strong style="color:var(--g-blue);">${cb.avg_pct}%</strong> (${cb.avg_raw}/${cb.max_score})</td>
                <td>
                  <span class="badge ${cb.spread_pct >= 25 ? "badge-red" : "badge-green"}">
                    ${cb.spread_pct}% gap
                  </span>
                </td>
                <td>
                  ${cb.judge_entries.map((je) => `<span class="badge badge-slate" style="margin-right:4px;">${esc(je.judge_name)}: ${je.score}</span>`).join("")}
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card-3d">
      <h3 style="margin:0 0 14px;font-family:var(--font-display);">Signed Judge Feedback Notes</h3>
      ${
        (report.judge_feedbacks || []).length
          ? report.judge_feedbacks.map((jf) => `
              <div style="padding:14px;border-radius:14px;background:#F8FAFC;border:1px solid rgba(15,23,42,0.06);margin-bottom:10px;">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                  <strong>${esc(jf.judge_name)} <span class="badge badge-slate">v${jf.version}</span></strong>
                  <span class="badge badge-blue">Score: ${jf.total_score}</span>
                </div>
                <p style="margin:0;color:var(--text-secondary);font-size:0.9rem;">${esc(jf.comment || "No written comments.")}</p>
              </div>
            `).join("")
          : `<p style="color:var(--text-muted);">No finalized judge feedback submitted yet.</p>`
      }
    </div>
  `;

  container.querySelector("#report-team-select").addEventListener("change", (e) => {
    window.navigate("reports", { teamId: e.target.value });
  });
}
