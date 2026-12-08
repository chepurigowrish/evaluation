import { api, closeModal, esc, openModal, renderBarChartSVG, state, toast } from "./api.js";
import { bind3DTiltCards } from "./scene3d.js";

function requireAdmin(container) {
  if (!state.user || state.user.role !== "admin") {
    container.innerHTML = `<div class="card-3d accent-red"><h2>Admin Access Required</h2><p>Please sign in as an Organizer / Admin.</p><button class="btn-3d btn-primary" onclick="navigate('login')">Sign In</button></div>`;
    return false;
  }
  return true;
}

export async function renderAdminDashboard(container) {
  if (!requireAdmin(container)) return;
  const data = await api("/api/admin/dashboard");
  const { event, kpis, top_teams, judge_progress, recent_evaluations } = data;

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">📊 Live Event Admin Dashboard</h1>
        <p class="page-subtitle">${esc(event.name)} · Real-time judging telemetry & organizer controls</p>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;">
        <button class="btn-3d btn-ghost" onclick="navigate('event-setup')">⚙️ Edit Event & Criteria</button>
        <button class="btn-3d ${event.leaderboard_published ? "btn-red" : "btn-green"}" id="dash-pub-btn">
          ${event.leaderboard_published ? "🔒 Unpublish Leaderboard" : "🏆 Approve & Publish Leaderboard"}
        </button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="card-3d tilt-3d interactive kpi-card accent-blue">
        <div class="kpi-icon-3d bg-blue-3d">🚀</div>
        <div><div class="kpi-value">${kpis.total_teams}</div><div class="kpi-label">Registered Teams</div></div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-red">
        <div class="kpi-icon-3d bg-red-3d">⚖️</div>
        <div><div class="kpi-value">${kpis.total_judges}</div><div class="kpi-label">Total Judges</div></div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-green">
        <div class="kpi-icon-3d bg-green-3d">✓</div>
        <div><div class="kpi-value">${kpis.evaluations_completed}</div><div class="kpi-label">Evaluations Marked</div></div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-yellow">
        <div class="kpi-icon-3d bg-yellow-3d">⏳</div>
        <div><div class="kpi-value">${kpis.evaluations_pending}</div><div class="kpi-label">Evaluations Pending</div></div>
      </div>
      <div class="card-3d tilt-3d interactive kpi-card accent-blue">
        <div class="kpi-icon-3d bg-blue-3d">★</div>
        <div><div class="kpi-value">${kpis.average_project_score}</div><div class="kpi-label">Avg Project Score</div></div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:20px;">
      <div class="card-3d accent-blue">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
          <h2 style="margin:0;font-family:var(--font-display);font-size:1.15rem;">Judge-Wise Evaluation Progress</h2>
          <button class="btn-3d btn-ghost btn-sm" onclick="navigate('judges')">Manage Judges</button>
        </div>
        ${judge_progress.map((jp) => `
          <div style="margin-bottom:14px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;gap:8px;flex-wrap:wrap;">
              <div>
                <strong>${esc(jp.name)}</strong>
                <span style="font-size:0.78rem;color:var(--text-muted);margin-left:6px;">${esc(jp.expertise)}</span>
              </div>
              <div style="display:flex;gap:6px;align-items:center;">
                <span class="badge badge-green">✓ ${jp.completed} Marked</span>
                ${jp.draft ? `<span class="badge badge-yellow">✎ ${jp.draft} Saved Draft</span>` : ""}
                <span class="mono" style="font-weight:700;">${jp.completed}/${jp.total_assigned} (${jp.progress_pct}%)</span>
              </div>
            </div>
            <div class="progress-track">
              <div class="progress-fill" style="width:${jp.progress_pct}%;"></div>
            </div>
          </div>
        `).join("")}
      </div>

      <div class="card-3d accent-green">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
          <h2 style="margin:0;font-family:var(--font-display);font-size:1.15rem;">Top-Performing Teams (Live)</h2>
          <button class="btn-3d btn-ghost btn-sm" onclick="navigate('leaderboard')">Full Leaderboard</button>
        </div>
        ${
          top_teams.length
            ? top_teams.map((t, idx) => `
                <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 12px;border-radius:12px;background:#F8FAFC;margin-bottom:8px;">
                  <div style="display:flex;align-items:center;gap:10px;">
                    <span class="badge ${idx === 0 ? "badge-yellow" : idx === 1 ? "badge-blue" : "badge-green"}">#${t.rank}</span>
                    <div>
                      <div style="font-weight:700;">${esc(t.team_name)}</div>
                      <div style="font-size:0.78rem;color:var(--text-muted);">${esc(t.track)} · ${t.evaluations_count} judge(s)</div>
                    </div>
                  </div>
                  <strong style="font-family:var(--font-display);font-size:1.2rem;color:var(--g-blue);">${t.average_score}</strong>
                </div>
              `).join("")
            : `<p style="color:var(--text-muted);">No submitted evaluations yet.</p>`
        }
      </div>
    </div>

    <div class="card-3d accent-red">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
        <h2 style="margin:0;font-family:var(--font-display);font-size:1.15rem;">Recent Marked & Saved Evaluations</h2>
        <button class="btn-3d btn-ghost btn-sm" onclick="navigate('monitoring')">Full Audit</button>
      </div>
      ${
        (recent_evaluations || []).length
          ? recent_evaluations.slice(0, 6).map((ev) => `
              <div style="display:flex;align-items:center;justify-content:space-between;padding:9px 12px;border-radius:12px;background:#F8FAFC;margin-bottom:8px;gap:8px;">
                <div>
                  <div style="font-weight:700;">${esc(ev.team_name)}</div>
                  <div style="font-size:0.78rem;color:var(--text-secondary);">Judge: ${esc(ev.judge_name)}</div>
                </div>
                <div style="display:flex;align-items:center;gap:8px;">
                  <span class="badge ${ev.status === "submitted" ? "badge-green" : "badge-yellow"}">
                    ${ev.status === "submitted" ? "✓ Marked" : "✎ Saved Draft"}
                  </span>
                  <strong class="mono" style="color:var(--g-blue);font-size:1rem;">${ev.total_score} pts</strong>
                </div>
              </div>
            `).join("")
          : `<p style="color:var(--text-muted);">No evaluations recorded yet.</p>`
      }
    </div>
  `;

  bind3DTiltCards(container);
  container.querySelector("#dash-pub-btn").addEventListener("click", async () => {
    try {
      await api("/api/admin/leaderboard/publish", {
        method: "POST",
        body: JSON.stringify({ published: !event.leaderboard_published }),
      });
      toast(event.leaderboard_published ? "Leaderboard unpublished." : "Leaderboard published!", "success");
      renderAdminDashboard(container);
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

export async function renderEventSetup(container) {
  if (!requireAdmin(container)) return;
  const overview = await api("/api/overview");
  let event = overview.event;
  let criteria = overview.criteria.map((c) => ({ ...c }));

  function render() {
    const totalWeight = criteria.reduce((s, c) => s + Number(c.weight || 0), 0);
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">⚙️ Event & Rubric Editor</h1>
          <p class="page-subtitle">Edit hackathon names, dates, tracks, tie-breaking rules, and weighted evaluation criteria.</p>
        </div>
      </div>

      <div class="grid-2" style="align-items:start;">
        <div class="card-3d accent-blue">
          <h2 style="margin:0 0 14px;font-family:var(--font-display);font-size:1.2rem;">Hackathon Details & Tie-Breaking</h2>
          <form id="event-settings-form">
            <div class="field"><label>Hackathon Name</label><input class="input" id="ev-name" value="${esc(event.name)}" required /></div>
            <div class="field"><label>Tagline</label><input class="input" id="ev-tagline" value="${esc(event.tagline)}" /></div>
            <div class="form-grid">
              <div class="field"><label>Organization</label><input class="input" id="ev-org" value="${esc(event.organization)}" /></div>
              <div class="field"><label>Dates</label><input class="input" id="ev-dates" value="${esc(event.dates)}" /></div>
            </div>
            <div class="field"><label>Venue</label><input class="input" id="ev-venue" value="${esc(event.venue)}" /></div>
            <div class="field"><label>Description</label><textarea class="textarea" id="ev-desc">${esc(event.description)}</textarea></div>
            <div class="field"><label>Tracks (comma-separated)</label><input class="input" id="ev-tracks" value="${esc((event.tracks || []).join(", "))}" /></div>
            <div class="field">
              <label>Tie-Breaking Rules (comma-separated priority: Criterion Names or <code>earliest_submission</code>)</label>
              <input class="input mono" id="ev-tie" value="${esc((event.tie_breaker_rules || []).join(", "))}" />
            </div>
            <button class="btn-3d btn-primary" type="submit">💾 Save Event Settings</button>
          </form>
        </div>

        <div class="card-3d accent-green">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
            <div>
              <h2 style="margin:0;font-family:var(--font-display);font-size:1.2rem;">Evaluation Criteria</h2>
              <span class="badge ${Math.abs(totalWeight - 100) < 0.01 ? "badge-green" : "badge-yellow"}" id="weight-sum-badge">
                Total Weight: ${totalWeight}%
              </span>
            </div>
            <button class="btn-3d btn-ghost btn-sm" id="add-crit-btn">+ Add Criterion</button>
          </div>

          <div id="criteria-list-editor">
            ${criteria.map((c, idx) => `
              <div style="padding:14px;border-radius:14px;background:#F8FAFC;border:1px solid rgba(15,23,42,0.08);margin-bottom:12px;" data-idx="${idx}">
                <div class="form-grid" style="grid-template-columns:2fr 1fr 1fr auto;gap:8px;align-items:end;">
                  <div class="field" style="margin-bottom:0;"><label>Criterion Name</label><input class="input crit-name-inp" data-idx="${idx}" value="${esc(c.name)}" /></div>
                  <div class="field" style="margin-bottom:0;"><label>Weight (%)</label><input class="input crit-weight-inp" type="number" step="1" data-idx="${idx}" value="${c.weight}" /></div>
                  <div class="field" style="margin-bottom:0;"><label>Max Pts</label><input class="input crit-max-inp" type="number" step="1" data-idx="${idx}" value="${c.max_score}" /></div>
                  <button type="button" class="btn-3d btn-red btn-sm remove-crit-btn" data-idx="${idx}" title="Remove">✕</button>
                </div>
                <div class="field" style="margin-top:8px;margin-bottom:0;">
                  <input class="input crit-desc-inp" data-idx="${idx}" value="${esc(c.description)}" placeholder="Description..." />
                </div>
              </div>
            `).join("")}
          </div>
          <button class="btn-3d btn-green" id="save-criteria-btn" style="width:100%;">💾 Save Criteria & Recalculate Scores</button>
        </div>
      </div>
    `;

    container.querySelector("#event-settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/admin/event", {
          method: "PUT",
          body: JSON.stringify({
            name: container.querySelector("#ev-name").value,
            tagline: container.querySelector("#ev-tagline").value,
            organization: container.querySelector("#ev-org").value,
            dates: container.querySelector("#ev-dates").value,
            venue: container.querySelector("#ev-venue").value,
            description: container.querySelector("#ev-desc").value,
            tracks: container.querySelector("#ev-tracks").value.split(",").map((s) => s.trim()).filter(Boolean),
            tie_breaker_rules: container.querySelector("#ev-tie").value.split(",").map((s) => s.trim()).filter(Boolean),
          }),
        });
        event = res.event;
        state.overview.event = res.event;
        window.refreshHeaderBranding?.();
        toast("Event details & tracks updated across the site!", "success");
        render();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    const syncLocal = () => {
      container.querySelectorAll(".crit-name-inp").forEach((el) => { criteria[el.dataset.idx].name = el.value; });
      container.querySelectorAll(".crit-weight-inp").forEach((el) => { criteria[el.dataset.idx].weight = Number(el.value || 0); });
      container.querySelectorAll(".crit-max-inp").forEach((el) => { criteria[el.dataset.idx].max_score = Number(el.value || 100); });
      container.querySelectorAll(".crit-desc-inp").forEach((el) => { criteria[el.dataset.idx].description = el.value; });
      const sum = criteria.reduce((s, c) => s + Number(c.weight || 0), 0);
      const badge = container.querySelector("#weight-sum-badge");
      badge.textContent = `Total Weight: ${sum}%`;
    };

    container.querySelectorAll(".crit-name-inp, .crit-weight-inp, .crit-max-inp, .crit-desc-inp").forEach((el) => {
      el.addEventListener("input", syncLocal);
    });

    container.querySelector("#add-crit-btn").addEventListener("click", () => {
      syncLocal();
      criteria.push({ name: "New Criterion", description: "Describe what judges evaluate.", weight: 10, max_score: 100 });
      render();
    });

    container.querySelectorAll(".remove-crit-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        syncLocal();
        criteria.splice(Number(btn.dataset.idx), 1);
        render();
      });
    });

    container.querySelector("#save-criteria-btn").addEventListener("click", async () => {
      syncLocal();
      try {
        const res = await api("/api/admin/criteria", {
          method: "PUT",
          body: JSON.stringify({ criteria }),
        });
        criteria = res.criteria;
        toast("Evaluation criteria saved & weighted scores recalculated!", "success");
        render();
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  render();
}

export async function renderTeamManagement(container) {
  if (!requireAdmin(container)) return;
  const [teamsRes, judgesRes, overview] = await Promise.all([
    api("/api/teams"),
    api("/api/admin/judges"),
    api("/api/overview"),
  ]);
  const teams = teamsRes.teams || [];
  const judges = judgesRes.judges || [];
  const tracks = overview.event.tracks || ["General"];

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">🚀 Team Management & Judge Marks</h1>
        <p class="page-subtitle">Add or edit teams, assign judges to each team, and track which judge marked each team and their exact points.</p>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;">
        <button class="btn-3d btn-primary" id="add-team-btn">+ Add Team</button>
        <button class="btn-3d btn-green" id="bulk-import-btn">📥 Bulk Import CSV</button>
      </div>
    </div>

    <div class="card-3d" style="margin-bottom:22px;">
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Team & Booth</th>
              <th>Project Title & Track</th>
              <th>Assigned Judges & Marks Given</th>
              <th>Avg Score</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${teams.map((t) => `
              <tr>
                <td>
                  <strong>${esc(t.name)}</strong>
                  <div class="mono" style="color:var(--text-muted);">Booth ${esc(t.booth_number)}</div>
                </td>
                <td>
                  <div>${esc(t.project_title)}</div>
                  <span class="badge badge-blue">${esc(t.track)}</span>
                </td>
                <td>
                  <div style="display:flex;flex-wrap:wrap;gap:6px;">
                    ${(t.assigned_judges || []).map((j) => {
                      if (j.status === "submitted") {
                        return `<span class="badge badge-green">✓ ${esc(j.name)}: <b>${j.total_score} pts</b></span>`;
                      }
                      if (j.status === "draft") {
                        return `<span class="badge badge-yellow">✎ ${esc(j.name)}: <b>${j.total_score} pts</b> (Draft)</span>`;
                      }
                      return `<span class="badge badge-red">⏳ ${esc(j.name)}: Pending</span>`;
                    }).join("") || `<span style="color:var(--text-muted);">No judges assigned</span>`}
                  </div>
                </td>
                <td>
                  ${
                    t.average_score !== null && t.average_score !== undefined
                      ? `<strong style="font-family:var(--font-display);font-size:1.1rem;color:var(--g-blue);">${t.average_score}</strong>`
                      : `<span style="color:var(--text-muted);">—</span>`
                  }
                </td>
                <td>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <button class="btn-3d btn-green btn-sm assign-team-judges-btn" data-id="${t.id}">Assign Judges</button>
                    <button class="btn-3d btn-ghost btn-sm edit-team-btn" data-id="${t.id}">Edit</button>
                    <button class="btn-3d btn-red btn-sm del-team-btn" data-id="${t.id}">Delete</button>
                  </div>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  function openTeamForm(team = null) {
    const preJudges = new Set(team?.assigned_judge_ids || []);
    openModal(team ? `Edit ${team.name}` : "Register New Team", `
      <form id="team-modal-form">
        <div class="form-grid">
          <div class="field"><label>Team Name</label><input class="input" id="tm-name" value="${esc(team?.name || "")}" required /></div>
          <div class="field"><label>Booth / Table #</label><input class="input" id="tm-booth" value="${esc(team?.booth_number || "D-01")}" /></div>
        </div>
        <div class="field"><label>Project Title</label><input class="input" id="tm-proj" value="${esc(team?.project_title || "")}" required /></div>
        <div class="field">
          <label for="tm-track">Track / Domain (choose from list or type custom)</label>
          <input class="input" id="tm-track" list="tm-track-list" value="${esc(team?.track || tracks[0] || "General")}" required />
          <datalist id="tm-track-list">
            ${Array.from(new Set([...(tracks || []), ...(team?.track ? [team.track] : [])])).map((tr) => `<option value="${esc(tr)}"></option>`).join("")}
          </datalist>
        </div>
        <div class="field"><label>Members (comma-separated)</label><input class="input" id="tm-members" value="${esc((team?.members || []).join(", "))}" /></div>
        <div class="field"><label>Project Description</label><textarea class="textarea" id="tm-desc">${esc(team?.description || "")}</textarea></div>
        <div class="field">
          <label>Assign Judges to Evaluate This Team</label>
          <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;max-height:150px;overflow-y:auto;padding:4px;">
            ${judges.map((j) => `
              <label style="display:flex;align-items:center;gap:7px;padding:6px 8px;border-radius:10px;background:#F8FAFC;border:1px solid rgba(15,23,42,0.08);font-size:0.82rem;cursor:pointer;">
                <input type="checkbox" class="modal-tm-judge" value="${j.id}" ${preJudges.has(j.id) ? "checked" : ""} />
                <span>${esc(j.name)}</span>
              </label>
            `).join("")}
          </div>
        </div>
        <button class="btn-3d btn-primary" type="submit">${team ? "Update Team & Judges" : "Create Team & Assign Judges"}</button>
      </form>
    `, (root) => {
      root.querySelector("#team-modal-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const res = await api(team ? `/api/admin/teams/${team.id}` : "/api/admin/teams", {
            method: team ? "PUT" : "POST",
            body: JSON.stringify({
              name: root.querySelector("#tm-name").value,
              booth_number: root.querySelector("#tm-booth").value,
              project_title: root.querySelector("#tm-proj").value,
              track: root.querySelector("#tm-track").value,
              members: root.querySelector("#tm-members").value,
              description: root.querySelector("#tm-desc").value,
            }),
          });
          const tid = team ? team.id : res.team.id;
          const selectedJudges = Array.from(root.querySelectorAll(".modal-tm-judge:checked")).map((el) => Number(el.value));
          await api(`/api/admin/teams/${tid}/assignments`, {
            method: "PUT",
            body: JSON.stringify({ judge_ids: selectedJudges }),
          });
          closeModal();
          toast(team ? "Team & judge assignments updated." : "Team created & judges assigned!", "success");
          renderTeamManagement(container);
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  container.querySelector("#add-team-btn").addEventListener("click", () => openTeamForm(null));
  container.querySelectorAll(".edit-team-btn").forEach((b) => {
    b.addEventListener("click", () => openTeamForm(teams.find((x) => x.id === Number(b.dataset.id))));
  });
  container.querySelectorAll(".assign-team-judges-btn").forEach((b) => {
    b.addEventListener("click", () => {
      const t = teams.find((x) => x.id === Number(b.dataset.id));
      const preJudges = new Set(t.assigned_judge_ids || []);
      openModal(`Assign Judges — ${t.name}`, `
        <p style="font-size:0.86rem;color:var(--text-secondary);">Select which judges can view and mark <strong>${esc(t.name)}</strong>:</p>
        <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:14px;">
          ${judges.map((j) => `
            <label style="display:flex;align-items:center;gap:8px;padding:8px 10px;border-radius:10px;background:#F8FAFC;border:1px solid rgba(15,23,42,0.08);cursor:pointer;">
              <input type="checkbox" class="quick-tm-judge" value="${j.id}" ${preJudges.has(j.id) ? "checked" : ""} />
              <div>
                <div style="font-weight:600;font-size:0.86rem;">${esc(j.name)}</div>
                <div style="font-size:0.74rem;color:var(--text-muted);">${esc(j.expertise)}</div>
              </div>
            </label>
          `).join("")}
        </div>
        <button class="btn-3d btn-green" id="save-quick-tm-judges">💾 Save Judge Assignments</button>
      `, (root) => {
        root.querySelector("#save-quick-tm-judges").addEventListener("click", async () => {
          const selected = Array.from(root.querySelectorAll(".quick-tm-judge:checked")).map((el) => Number(el.value));
          await api(`/api/admin/teams/${t.id}/assignments`, {
            method: "PUT",
            body: JSON.stringify({ judge_ids: selected }),
          });
          closeModal();
          toast(`Updated judges for ${t.name}!`, "success");
          renderTeamManagement(container);
        });
      });
    });
  });
  container.querySelectorAll(".del-team-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await api(`/api/admin/teams/${b.dataset.id}`, { method: "DELETE" });
      toast("Team deleted.", "info");
      renderTeamManagement(container);
    });
  });

  container.querySelector("#bulk-import-btn").addEventListener("click", () => {
    openModal("Bulk Import Teams (CSV)", `
      <p style="font-size:0.86rem;color:var(--text-secondary);">Paste lines formatted as: <code>Team Name, Project Title, Track, Booth, Description</code></p>
      <textarea class="textarea mono" id="csv-import-text" rows="6" placeholder="SolarBot, Autonomous Panel Cleaner, Climate & Energy, D-04, Robotic dry-cleaning unit"></textarea>
      <button class="btn-3d btn-green" id="run-csv-import" style="margin-top:10px;">Import Teams</button>
    `, (root) => {
      root.querySelector("#run-csv-import").addEventListener("click", async () => {
        const lines = root.querySelector("#csv-import-text").value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
        const parsed = lines.map((line) => {
          const [name, project_title, track, booth_number, description] = line.split(",").map((s) => (s || "").trim());
          return { name, project_title, track: track || "General", booth_number: booth_number || "TBD", description: description || "" };
        }).filter((x) => x.name && x.project_title);
        if (!parsed.length) {
          toast("No valid CSV rows found.", "warn");
          return;
        }
        const res = await api("/api/admin/teams/import", { method: "POST", body: JSON.stringify({ teams: parsed }) });
        closeModal();
        toast(`Imported ${res.imported_count} teams!`, "success");
        renderTeamManagement(container);
      });
    });
  });
}

export async function renderJudgeManagement(container) {
  if (!requireAdmin(container)) return;
  const [judgesRes, teamsRes] = await Promise.all([api("/api/admin/judges"), api("/api/teams")]);
  const judges = judgesRes.judges || [];
  const teams = teamsRes.teams || [];

  function parseTeamNames(raw) {
    return raw
      .split(/[\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function syncTextWithChip(textareaEl, teamName) {
    const list = parseTeamNames(textareaEl.value);
    const idx = list.findIndex((n) => n.toLowerCase() === teamName.toLowerCase());
    if (idx >= 0) {
      list.splice(idx, 1);
    } else {
      list.push(teamName);
    }
    textareaEl.value = list.join(", ");
  }

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">⚖️ Judge Management & Team Assignments</h1>
        <p class="page-subtitle">Add or edit judges, type team names under any judge, and click Save Assignment to assign all typed teams.</p>
      </div>
      <button class="btn-3d btn-primary" id="add-judge-btn">+ Add Judge</button>
    </div>

    <div class="grid-2">
      ${judges.map((j) => {
        const assignedList = j.assigned_teams || [];
        const assignedNamesStr = assignedList.map((at) => at.team_name).join(", ");
        const assignedSet = new Set(assignedList.map((at) => at.team_name.toLowerCase()));
        const assistants = j.assistants || [];
        return `
        <div class="card-3d accent-blue">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;gap:8px;flex-wrap:wrap;">
            <div>
              <h3 style="margin:0;font-family:var(--font-display);font-size:1.18rem;">${esc(j.name)}</h3>
              <div style="font-size:0.83rem;color:var(--text-secondary);">${esc(j.email)} · ${esc(j.expertise || "Generalist")}</div>
              ${
                assistants.length
                  ? `<div style="margin-top:5px;display:flex;gap:5px;flex-wrap:wrap;">
                       ${assistants.map((a, idx) => `<span class="badge badge-blue">🤝 Assistant ${idx + 1}: ${esc(a)}</span>`).join("")}
                     </div>`
                  : ""
              }
            </div>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
              <span class="badge badge-green">✓ ${j.completed_count} Marked</span>
              ${j.draft_count ? `<span class="badge badge-yellow">✎ ${j.draft_count} Draft</span>` : ""}
              <span class="badge badge-slate">${j.total_assigned} Assigned</span>
              <button class="btn-3d btn-ghost btn-sm edit-judge-btn" data-id="${j.id}">Edit</button>
            </div>
          </div>

          <div style="font-size:0.76rem;font-weight:700;text-transform:uppercase;color:var(--text-muted);margin-bottom:6px;">
            Currently Assigned Teams & Marks Given
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px;">
            ${assignedList.map((at) => {
              if (at.status === "submitted") {
                return `<span class="badge badge-green">✓ ${esc(at.team_name)}: <b>${at.total_score} pts</b></span>`;
              }
              if (at.status === "draft") {
                return `<span class="badge badge-yellow">✎ ${esc(at.team_name)}: <b>${at.total_score} pts</b> (Draft)</span>`;
              }
              return `<span class="badge badge-red">⏳ ${esc(at.team_name)}: Pending</span>`;
            }).join("") || `<span style="font-size:0.83rem;color:var(--text-muted);">No teams assigned yet.</span>`}
          </div>

          <div class="form-grid" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:8px;">
            <div class="field" style="margin-bottom:0;">
              <label for="card-asst1-${j.id}">Assistant / Team Member 1</label>
              <input class="input" id="card-asst1-${j.id}" value="${esc(assistants[0] || "")}" placeholder="e.g. Assistant 1 Name" />
            </div>
            <div class="field" style="margin-bottom:0;">
              <label for="card-asst2-${j.id}">Assistant / Team Member 2</label>
              <input class="input" id="card-asst2-${j.id}" value="${esc(assistants[1] || "")}" placeholder="e.g. Assistant 2 Name" />
            </div>
          </div>

          <div class="field" style="margin-bottom:8px;">
            <label for="assign-names-${j.id}">Type Team Names for ${esc(j.name)} (comma or new-line separated)</label>
            <textarea class="textarea assign-names-input" id="assign-names-${j.id}" data-jid="${j.id}" rows="2" placeholder="Type team names (e.g. NeuralMed AI, EcoGrid Pulse, New Team)">${esc(assignedNamesStr)}</textarea>
          </div>

          <div style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:12px;">
            ${teams.map((t) => `
              <button type="button" class="btn-3d btn-sm ${assignedSet.has(t.name.toLowerCase()) ? "btn-primary" : "btn-ghost"} card-team-chip" data-jid="${j.id}" data-tname="${esc(t.name)}" style="padding:4px 10px;font-size:0.75rem;">
                ${assignedSet.has(t.name.toLowerCase()) ? "✓ " : "+ "}${esc(t.name)}
              </button>
            `).join("")}
          </div>

          <button class="btn-3d btn-green btn-sm save-assign-btn" data-jid="${j.id}">💾 Save Assignment</button>
        </div>
      `;
      }).join("")}
    </div>
  `;

  function openJudgeForm(judge = null) {
    const currentNames = (judge?.assigned_teams || []).map((at) => at.team_name);
    const preSet = new Set(currentNames.map((n) => n.toLowerCase()));
    const curAsst = judge?.assistants || [];
    openModal(judge ? `Edit Judge: ${judge.name}` : "Add New Judge & Assign Teams", `
      <form id="judge-modal-form">
        <div class="field"><label>Full Name</label><input class="input" id="jg-name" value="${esc(judge?.name || "")}" required /></div>
        <div class="field"><label>Login Email</label><input class="input" type="email" id="jg-email" value="${esc(judge?.email || "")}" required /></div>
        <div class="field"><label>Expertise / Domain</label><input class="input" id="jg-exp" value="${esc(judge?.expertise || "")}" /></div>
        <div class="field">
          <label>${judge ? "New Password (leave blank to keep existing)" : "Judge Login Password (default: judge123)"}</label>
          <div style="display:flex;gap:8px;">
            <input class="input" type="password" id="jg-pass" placeholder="${judge ? "Leave blank to keep current" : "judge123"}" />
            <button type="button" class="btn-3d btn-ghost btn-sm" id="toggle-jg-pass">👁️</button>
          </div>
        </div>
        <div class="form-grid" style="grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;">
          <div class="field"><label>Assistant / Team Member 1</label><input class="input" id="jg-asst1" value="${esc(curAsst[0] || "")}" placeholder="Assistant 1 name" /></div>
          <div class="field"><label>Assistant / Team Member 2</label><input class="input" id="jg-asst2" value="${esc(curAsst[1] || "")}" placeholder="Assistant 2 name" /></div>
        </div>
        <div class="field">
          <label for="jg-team-names">Add / Edit Team Names for This Judge (comma or new-line separated)</label>
          <textarea class="textarea" id="jg-team-names" rows="3" placeholder="Type team names (existing or new), e.g. NeuralMed AI, EcoGrid Pulse">${esc(currentNames.join(", "))}</textarea>
          <div style="font-size:0.75rem;color:var(--text-muted);margin-top:4px;">Click any existing team chip below to add/remove it, or type new team names directly:</div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;" id="modal-team-chips">
            ${teams.map((t) => `
              <button type="button" class="btn-3d btn-sm ${preSet.has(t.name.toLowerCase()) ? "btn-primary" : "btn-ghost"} modal-team-chip" data-tname="${esc(t.name)}" style="padding:4px 10px;font-size:0.76rem;">
                ${preSet.has(t.name.toLowerCase()) ? "✓ " : "+ "}${esc(t.name)}
              </button>
            `).join("")}
          </div>
        </div>
        <button class="btn-3d btn-green" type="submit" style="width:100%;">💾 ${judge ? "Save Assignment & Update Judge" : "Create Judge & Save Assignment"}</button>
      </form>
    `, (root) => {
      const namesBox = root.querySelector("#jg-team-names");
      const refreshModalChips = () => {
        const active = new Set(parseTeamNames(namesBox.value).map((n) => n.toLowerCase()));
        root.querySelectorAll(".modal-team-chip").forEach((chip) => {
          const tname = chip.dataset.tname;
          const isOn = active.has(tname.toLowerCase());
          chip.classList.toggle("btn-primary", isOn);
          chip.classList.toggle("btn-ghost", !isOn);
          chip.textContent = `${isOn ? "✓ " : "+ "}${tname}`;
        });
      };
      namesBox.addEventListener("input", refreshModalChips);
      root.querySelectorAll(".modal-team-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
          syncTextWithChip(namesBox, chip.dataset.tname);
          refreshModalChips();
        });
      });

      root.querySelector("#toggle-jg-pass").addEventListener("click", () => {
        const inp = root.querySelector("#jg-pass");
        inp.type = inp.type === "password" ? "text" : "password";
      });
      root.querySelector("#judge-modal-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const emailVal = root.querySelector("#jg-email").value.trim();
          const passVal = root.querySelector("#jg-pass").value;
          const assistants = [
            root.querySelector("#jg-asst1").value.trim(),
            root.querySelector("#jg-asst2").value.trim(),
          ].filter(Boolean);
          const res = await api(judge ? `/api/admin/judges/${judge.id}` : "/api/admin/judges", {
            method: judge ? "PUT" : "POST",
            body: JSON.stringify({
              name: root.querySelector("#jg-name").value,
              email: emailVal,
              expertise: root.querySelector("#jg-exp").value,
              password: passVal,
              assistants,
            }),
          });
          const jid = judge ? judge.id : res.judge_id;
          const typedNames = parseTeamNames(namesBox.value);
          await api(`/api/admin/judges/${jid}/assignments`, {
            method: "PUT",
            body: JSON.stringify({ team_names: typedNames }),
          });
          closeModal();
          const pwdNote = !judge ? ` (Login: ${emailVal} / ${passVal || "judge123"})` : "";
          toast(`Saved! ${typedNames.length} team(s) assigned to ${root.querySelector("#jg-name").value}.${pwdNote}`, "success");
          renderJudgeManagement(container);
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  container.querySelectorAll(".card-team-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const jid = chip.dataset.jid;
      const box = container.querySelector(`#assign-names-${jid}`);
      syncTextWithChip(box, chip.dataset.tname);
      const active = new Set(parseTeamNames(box.value).map((n) => n.toLowerCase()));
      container.querySelectorAll(`.card-team-chip[data-jid="${jid}"]`).forEach((c) => {
        const on = active.has(c.dataset.tname.toLowerCase());
        c.classList.toggle("btn-primary", on);
        c.classList.toggle("btn-ghost", !on);
        c.textContent = `${on ? "✓ " : "+ "}${c.dataset.tname}`;
      });
    });
  });

  container.querySelectorAll(".assign-names-input").forEach((box) => {
    box.addEventListener("input", () => {
      const jid = box.dataset.jid;
      const active = new Set(parseTeamNames(box.value).map((n) => n.toLowerCase()));
      container.querySelectorAll(`.card-team-chip[data-jid="${jid}"]`).forEach((c) => {
        const on = active.has(c.dataset.tname.toLowerCase());
        c.classList.toggle("btn-primary", on);
        c.classList.toggle("btn-ghost", !on);
        c.textContent = `${on ? "✓ " : "+ "}${c.dataset.tname}`;
      });
    });
  });

  container.querySelector("#add-judge-btn").addEventListener("click", () => openJudgeForm(null));
  container.querySelectorAll(".edit-judge-btn").forEach((b) => {
    b.addEventListener("click", () => openJudgeForm(judges.find((x) => x.id === Number(b.dataset.id))));
  });
  container.querySelectorAll(".save-assign-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      const jid = Number(b.dataset.jid);
      const box = container.querySelector(`#assign-names-${jid}`);
      const typedNames = parseTeamNames(box.value);
      const assistants = [
        container.querySelector(`#card-asst1-${jid}`).value.trim(),
        container.querySelector(`#card-asst2-${jid}`).value.trim(),
      ].filter(Boolean);
      const [res] = await Promise.all([
        api(`/api/admin/judges/${jid}/assignments`, {
          method: "PUT",
          body: JSON.stringify({ team_names: typedNames }),
        }),
        api(`/api/admin/judges/${jid}/assistants`, {
          method: "PUT",
          body: JSON.stringify({ assistants }),
        }),
      ]);
      const extra = (res.created_teams || []).length ? ` (Created new: ${res.created_teams.join(", ")})` : "";
      toast(`Saved assignment & assistants! ${res.team_ids.length} team(s) assigned.${extra}`, "success");
      renderJudgeManagement(container);
    });
  });
}

export async function renderMonitoring(container) {
  if (!requireAdmin(container)) return;
  const data = await api("/api/admin/monitoring");
  const { evaluations, pending_assignments, audit_logs } = data;

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">🛡️ Evaluation Monitoring & Audit Logs</h1>
        <p class="page-subtitle">Track submissions, inspect version history & digital signatures, reopen locked evaluations, and audit every score change.</p>
      </div>
    </div>

    <div class="card-3d accent-blue" style="margin-bottom:22px;">
      <h2 style="margin:0 0 12px;font-family:var(--font-display);font-size:1.18rem;">Recorded Evaluations (${evaluations.length})</h2>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Team</th>
              <th>Judge</th>
              <th>Score</th>
              <th>Status & Lock</th>
              <th>Digital Signature & Version</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${evaluations.map((ev) => `
              <tr>
                <td><strong>${esc(ev.team_name)}</strong></td>
                <td>${esc(ev.judge_name)}</td>
                <td><strong style="color:var(--g-blue);font-size:1.05rem;">${ev.total_score}</strong></td>
                <td>
                  <span class="badge ${ev.is_locked ? "badge-green" : "badge-yellow"}">
                    ${ev.is_locked ? "🔒 Locked" : "✎ Draft / Unlocked"}
                  </span>
                </td>
                <td>
                  <div style="font-size:0.82rem;font-weight:600;">${esc(ev.signature_name || "Unsigned")} (v${ev.version})</div>
                  <div class="mono" style="font-size:0.72rem;color:var(--text-muted);">${esc((ev.signature_hash || "").slice(0, 18))}</div>
                </td>
                <td>
                  <div style="display:flex;gap:6px;">
                    <button class="btn-3d btn-ghost btn-sm view-ver-btn" data-id="${ev.id}">Versions (${ev.versions.length})</button>
                    ${
                      ev.is_locked
                        ? `<button class="btn-3d btn-yellow btn-sm reopen-btn" data-id="${ev.id}">🔓 Reopen</button>`
                        : ""
                    }
                  </div>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="grid-2">
      <div class="card-3d accent-yellow">
        <h2 style="margin:0 0 12px;font-family:var(--font-display);font-size:1.15rem;">Pending Assignments (${pending_assignments.length})</h2>
        ${
          pending_assignments.length
            ? pending_assignments.map((p) => `
                <div style="display:flex;justify-content:space-between;padding:8px 10px;border-radius:10px;background:#F8FAFC;margin-bottom:6px;">
                  <span><strong>${esc(p.judge_name)}</strong> → ${esc(p.team_name)}</span>
                  <span class="badge badge-red">Not Started</span>
                </div>
              `).join("")
            : `<p style="color:var(--text-muted);">All assigned evaluations have been started!</p>`
        }
      </div>

      <div class="card-3d accent-green">
        <h2 style="margin:0 0 12px;font-family:var(--font-display);font-size:1.15rem;">Immutable Audit Trail</h2>
        <div style="max-height:360px;overflow-y:auto;">
          ${audit_logs.map((l) => `
            <div style="padding:8px 10px;border-bottom:1px solid rgba(15,23,42,0.06);font-size:0.82rem;">
              <div style="display:flex;justify-content:space-between;">
                <strong>${esc(l.action)}</strong>
                <span class="mono" style="font-size:0.72rem;color:var(--text-muted);">${esc(l.created_at)}</span>
              </div>
              <div style="color:var(--text-secondary);">
                ${esc(l.actor_name)} (${esc(l.actor_role)}) · ${esc(l.target_type)} #${esc(l.target_id)}
              </div>
            </div>
          `).join("")}
        </div>
      </div>
    </div>
  `;

  container.querySelectorAll(".reopen-btn").forEach((b) => {
    b.addEventListener("click", () => {
      const eid = b.dataset.id;
      openModal("Reopen Locked Evaluation", `
        <p style="font-size:0.9rem;color:var(--text-secondary);">Reopening allows the assigned judge to edit and re-submit. Previous signed versions remain permanently preserved.</p>
        <div class="field"><label>Reason for Reopening</label><input class="input" id="reopen-reason" placeholder="e.g. Judge requested correction after live Q&A" /></div>
        <button class="btn-3d btn-yellow" id="confirm-reopen-btn">🔓 Confirm Reopen</button>
      `, (root) => {
        root.querySelector("#confirm-reopen-btn").addEventListener("click", async () => {
          await api(`/api/admin/evaluations/${eid}/reopen`, {
            method: "POST",
            body: JSON.stringify({ reason: root.querySelector("#reopen-reason").value }),
          });
          closeModal();
          toast("Evaluation reopened for judge editing.", "success");
          renderMonitoring(container);
        });
      });
    });
  });

  container.querySelectorAll(".view-ver-btn").forEach((b) => {
    b.addEventListener("click", () => {
      const ev = evaluations.find((x) => x.id === Number(b.dataset.id));
      openModal(`Version History — ${ev.team_name} (${ev.judge_name})`, `
        ${ev.versions.length
          ? ev.versions.map((v) => `
              <div style="padding:12px;border-radius:12px;background:#F8FAFC;border:1px solid rgba(15,23,42,0.08);margin-bottom:10px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <span class="badge badge-blue">Version v${v.version}</span>
                  <strong style="color:var(--g-blue);">Score: ${v.total_score}</strong>
                </div>
                <div class="mono" style="font-size:0.75rem;color:var(--text-muted);margin:6px 0;">
                  Signed: ${esc(v.signature_name)} · ${esc(v.submitted_at)}<br/>
                  SHA-256: ${esc(v.signature_hash)}
                </div>
                <div style="font-size:0.85rem;">${esc(v.overall_comment || "No comment")}</div>
              </div>
            `).join("")
          : `<p>No finalized versions yet (still a draft).</p>`
        }
      `);
    });
  });
}

export async function renderAnalytics(container) {
  if (!state.user || (state.user.role !== "admin" && state.user.role !== "judge")) {
    container.innerHTML = `<div class="card-3d"><p>Please sign in as a Judge or Admin to view analytics.</p></div>`;
    return;
  }
  const data = await api("/api/analytics");
  const distItems = Object.entries(data.score_distribution || {}).map(([label, value]) => ({ label, value }));
  const maxDist = Math.max(1, ...distItems.map((x) => x.value));

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">📈 Evaluation Analytics</h1>
        <p class="page-subtitle">Score distributions, track benchmarks, and judge scoring calibration.</p>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:20px;">
      <div class="card-3d accent-blue">
        <h2 style="margin:0 0 14px;font-family:var(--font-display);font-size:1.15rem;">Team Average Scores</h2>
        ${renderBarChartSVG(data.team_scores, { labelKey: "team_name", valueKey: "average_score", maxVal: 100 })}
      </div>

      <div class="card-3d accent-green">
        <h2 style="margin:0 0 14px;font-family:var(--font-display);font-size:1.15rem;">Track-Wise Averages</h2>
        ${renderBarChartSVG(data.track_stats, { labelKey: "track", valueKey: "avg_score", maxVal: 100 })}
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:20px;">
      <div class="card-3d accent-yellow">
        <h2 style="margin:0 0 14px;font-family:var(--font-display);font-size:1.15rem;">Score Distribution Histogram</h2>
        ${renderBarChartSVG(distItems, { labelKey: "label", valueKey: "value", maxVal: maxDist })}
      </div>

      <div class="card-3d accent-red">
        <h2 style="margin:0 0 14px;font-family:var(--font-display);font-size:1.15rem;">Judge Scoring Calibration</h2>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Judge</th><th>Count</th><th>Avg</th><th>Min–Max</th></tr></thead>
            <tbody>
              ${(data.judge_stats || []).map((js) => `
                <tr>
                  <td><strong>${esc(js.judge_name)}</strong></td>
                  <td>${js.count}</td>
                  <td><strong style="color:var(--g-blue);">${js.avg_score}</strong></td>
                  <td class="mono">${js.min_score} – ${js.max_score}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}
