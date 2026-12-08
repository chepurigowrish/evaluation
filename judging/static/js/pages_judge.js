import { api, esc, state, toast } from "./api.js";
import { bind3DTiltCards } from "./scene3d.js";

function computeWeightedLive(scoresMap, criteria) {
  if (!criteria.length) return 0;
  let totalWeight = criteria.reduce((acc, c) => acc + (Number(c.weight) > 0 ? Number(c.weight) : 0), 0);
  const useEqual = totalWeight <= 0;
  if (useEqual) totalWeight = criteria.length;
  let sum = 0;
  for (const c of criteria) {
    const raw = Math.max(0, Math.min(Number(scoresMap[String(c.id)] || 0), Number(c.max_score || 100)));
    const pct = (raw / Number(c.max_score || 100)) * 100;
    const w = useEqual ? 1 : Number(c.weight);
    sum += pct * (w / totalWeight);
  }
  return Math.round(sum * 100) / 100;
}

export async function renderJudgeWorkspace(container) {
  if (!state.user || (state.user.role !== "judge" && state.user.role !== "admin")) {
    container.innerHTML = `<div class="card-3d"><p>Please sign in as a Judge to view your assigned teams.</p><button class="btn-3d btn-primary" onclick="navigate('login')">Sign In</button></div>`;
    return;
  }

  const data = await api("/api/judge/workspace");
  const teams = data.teams || [];
  const completed = teams.filter((t) => t.evaluation?.status === "submitted").length;
  const drafts = teams.filter((t) => t.evaluation?.status === "draft").length;
  const pending = teams.length - completed - drafts;

  const assistants = state.user?.assistants || [];

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">⚖️ My Assigned Teams</h1>
        <p class="page-subtitle">Signed in as <strong>${esc(state.user.name)}</strong> · You only see teams specifically assigned to you by the organizer.</p>
        ${
          assistants.length
            ? `<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;">
                 ${assistants.map((a, idx) => `<span class="badge badge-blue">🤝 Assistant ${idx + 1}: ${esc(a)}</span>`).join("")}
               </div>`
            : ""
        }
      </div>
    </div>

    <div class="kpi-grid">
      <div class="card-3d kpi-card accent-blue">
        <div class="kpi-icon-3d bg-blue-3d">📋</div>
        <div><div class="kpi-value">${teams.length}</div><div class="kpi-label">Assigned Teams</div></div>
      </div>
      <div class="card-3d kpi-card accent-green">
        <div class="kpi-icon-3d bg-green-3d">✓</div>
        <div><div class="kpi-value">${completed}</div><div class="kpi-label">Marked & Locked</div></div>
      </div>
      <div class="card-3d kpi-card accent-yellow">
        <div class="kpi-icon-3d bg-yellow-3d">✎</div>
        <div><div class="kpi-value">${drafts}</div><div class="kpi-label">Saved Drafts</div></div>
      </div>
      <div class="card-3d kpi-card accent-red">
        <div class="kpi-icon-3d bg-red-3d">⏳</div>
        <div><div class="kpi-value">${pending}</div><div class="kpi-label">Pending Evaluation</div></div>
      </div>
    </div>

    ${
      !teams.length
        ? `<div class="card-3d accent-yellow"><p style="margin:0;">No teams have been assigned to you yet. Ask the Admin to assign teams in Judge Management.</p></div>`
        : `<div class="grid-3">
             ${teams.map((t, idx) => {
               const ev = t.evaluation;
               const isLocked = ev?.is_locked;
               const isDraft = ev && !isLocked;
               const statusBadge = isLocked
                 ? `<span class="badge badge-green">✓ Marked: ${ev.total_score} pts (v${ev.version})</span>`
                 : isDraft
                 ? `<span class="badge badge-yellow">✎ Saved Draft: ${ev.total_score} pts</span>`
                 : `<span class="badge badge-red">⏳ Pending</span>`;
               return `
                 <div class="card-3d tilt-3d interactive ${["accent-blue", "accent-green", "accent-yellow", "accent-red"][idx % 4]}" style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;">
                   <div>
                     <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
                       <span class="badge badge-blue">Booth ${esc(t.booth_number)}</span>
                       ${statusBadge}
                     </div>
                     <h3 style="margin:0 0 4px;font-family:var(--font-display);font-size:1.15rem;">${esc(t.name)}</h3>
                     <div style="font-weight:600;font-size:0.86rem;color:var(--g-blue);margin-bottom:6px;">${esc(t.project_title)}</div>
                     <p style="margin:0;font-size:0.84rem;color:var(--text-secondary);line-height:1.45;">${esc(t.description)}</p>
                   </div>
                   <div>
                     <button class="btn-3d ${isLocked ? "btn-ghost" : "btn-primary"}" style="width:100%;" onclick="navigate('evaluate', { teamId: ${t.id} })">
                       ${isLocked ? "👁️ View Marked Sheet" : isDraft ? "✎ Resume Saved Draft" : "⚡ Mark Team"}
                     </button>
                   </div>
                 </div>
               `;
             }).join("")}
           </div>`
    }
  `;
  bind3DTiltCards(container);
}

export async function renderQRScanner(container, params = {}) {
  // If deep-linked via ?qr=TOKEN, resolve immediately!
  if (params.qr) {
    await resolveAndOpenQR(container, params.qr);
    return;
  }

  let teams = [];
  try {
    const res = await api("/api/teams");
    teams = res.teams || [];
  } catch {
    teams = [];
  }

  const hasBarcodeDetector = typeof window.BarcodeDetector !== "undefined";

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">📷 QR-Code Team Check-In & Instant Marking</h1>
        <p class="page-subtitle">Scan a team's booth QR badge with your camera, upload a QR image, or enter their QR token to open their evaluation form immediately.</p>
      </div>
    </div>

    <div class="grid-2">
      <div class="card-3d accent-blue">
        <h2 style="margin:0 0 10px;font-family:var(--font-display);font-size:1.2rem;">1. Enter or Scan QR Code</h2>
        <form id="qr-manual-form" style="display:flex;gap:10px;margin-bottom:16px;">
          <input class="input mono" id="qr-token-input" placeholder="Paste QR URL or token (e.g. QR-NEURAL-01)" required />
          <button class="btn-3d btn-primary" type="submit">Open Form</button>
        </form>

        <div style="display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px;">
          <button class="btn-3d btn-green" id="start-cam-btn">🎥 Start Camera Scanner</button>
          <button class="btn-3d btn-ghost" id="stop-cam-btn" style="display:none;">⏹ Stop Camera</button>
          <label class="btn-3d btn-ghost" style="cursor:pointer;">
            🖼️ Scan QR Image File
            <input type="file" id="qr-file-input" accept="image/*" hidden />
          </label>
        </div>

        <div id="qr-camera-stage" style="display:none;border-radius:16px;overflow:hidden;border:2px solid var(--g-blue);position:relative;background:#0F172A;">
          <video id="qr-video" autoplay playsinline style="width:100%;max-height:280px;object-fit:cover;display:block;"></video>
          <div style="padding:8px 12px;color:#fff;font-size:0.8rem;text-align:center;">Point camera at team QR badge...</div>
        </div>

        ${
          !hasBarcodeDetector
            ? `<div class="alert-banner alert-info" style="margin-top:12px;margin-bottom:0;">
                 <span>ℹ️</span>
                 <div>Native camera <code>BarcodeDetector</code> is unavailable in this browser context. You can still paste any QR URL/token above or click a team badge on the right to simulate scanning!</div>
               </div>`
            : ""
        }
      </div>

      <div class="card-3d accent-green">
        <h2 style="margin:0 0 10px;font-family:var(--font-display);font-size:1.2rem;">2. Quick Booth QR Badges (Click to Simulate Scan)</h2>
        <p style="font-size:0.85rem;color:var(--text-secondary);margin-top:0;">
          ${state.user?.role === "judge" ? "Showing your assigned teams' QR badges:" : "Available team QR badges:"}
        </p>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px;">
          ${teams.map((t) => `
            <div class="qr-badge-box" style="cursor:pointer;transition:transform 0.2s;" onclick="navigate('scan', { qr: '${esc(t.qr_token)}' })">
              <img src="/api/qr/svg/${encodeURIComponent(t.qr_token)}" alt="QR ${esc(t.name)}" width="110" height="110" style="border-radius:10px;" />
              <div style="font-weight:700;font-size:0.86rem;text-align:center;">${esc(t.name)}</div>
              <span class="badge badge-blue mono">${esc(t.qr_token)}</span>
            </div>
          `).join("") || `<p style="color:var(--text-muted);">Sign in as a judge or admin to view team QR badges.</p>`}
        </div>
      </div>
    </div>
  `;

  function extractToken(rawText) {
    const val = rawText.trim();
    if (val.includes("qr=")) {
      const m = val.match(/[?&]qr=([^&#]+)/i);
      if (m) return decodeURIComponent(m[1]);
    }
    return val;
  }

  container.querySelector("#qr-manual-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const tok = extractToken(container.querySelector("#qr-token-input").value);
    await resolveAndOpenQR(container, tok);
  });

  let stream = null;
  let scanning = false;
  const videoEl = container.querySelector("#qr-video");
  const camStage = container.querySelector("#qr-camera-stage");
  const startBtn = container.querySelector("#start-cam-btn");
  const stopBtn = container.querySelector("#stop-cam-btn");

  const stopCam = () => {
    scanning = false;
    if (stream) {
      stream.getTracks().forEach((tr) => tr.stop());
      stream = null;
    }
    camStage.style.display = "none";
    startBtn.style.display = "inline-flex";
    stopBtn.style.display = "none";
  };

  stopBtn.addEventListener("click", stopCam);

  startBtn.addEventListener("click", async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      toast("Camera access is not available in this browser.", "warn");
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      videoEl.srcObject = stream;
      camStage.style.display = "block";
      startBtn.style.display = "none";
      stopBtn.style.display = "inline-flex";
      scanning = true;

      if (hasBarcodeDetector) {
        const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
        const tick = async () => {
          if (!scanning) return;
          try {
            const codes = await detector.detect(videoEl);
            if (codes.length > 0 && codes[0].rawValue) {
              const tok = extractToken(codes[0].rawValue);
              stopCam();
              toast(`QR Detected: ${tok}`, "success");
              await resolveAndOpenQR(container, tok);
              return;
            }
          } catch {
            // ignore transient frame error
          }
          requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      }
    } catch (err) {
      toast("Unable to open camera: " + err.message, "error");
    }
  });

  container.querySelector("#qr-file-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!hasBarcodeDetector) {
      toast("Browser BarcodeDetector unavailable for image decoding; enter QR token manually.", "warn");
      return;
    }
    try {
      const bmp = await createImageBitmap(file);
      const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
      const codes = await detector.detect(bmp);
      if (codes.length > 0 && codes[0].rawValue) {
        const tok = extractToken(codes[0].rawValue);
        await resolveAndOpenQR(container, tok);
      } else {
        toast("No QR code found in that image.", "warn");
      }
    } catch (err) {
      toast("Could not decode image: " + err.message, "error");
    }
  });
}

async function resolveAndOpenQR(container, token) {
  try {
    const res = await api(`/api/qr/resolve?token=${encodeURIComponent(token)}`);
    if (!res.can_evaluate) {
      container.innerHTML = `
        <div class="card-3d accent-blue" style="max-width:620px;margin:24px auto;">
          <span class="badge badge-blue">QR Verified: ${esc(res.team.qr_token)}</span>
          <h2 class="page-title" style="margin-top:8px;">${esc(res.team.name)} — ${esc(res.team.project_title)}</h2>
          <p style="color:var(--text-secondary);">${esc(res.team.description)}</p>
          <div class="alert-banner alert-warn">${esc(res.reason || "Sign in as an assigned judge to open the marking sheet.")}</div>
          <button class="btn-3d btn-primary" onclick="navigate('login')">Sign In as Judge</button>
          <button class="btn-3d btn-ghost" onclick="navigate('scan')">Back to Scanner</button>
        </div>
      `;
      return;
    }
    await renderEvaluationForm(container, { teamId: res.team.id, qr: res.team.qr_token, preloaded: res });
  } catch (err) {
    container.innerHTML = `
      <div class="card-3d accent-red" style="max-width:620px;margin:24px auto;">
        <h2 class="page-title" style="color:#C5221F;">QR Access Restricted</h2>
        <p style="color:var(--text-secondary);">${esc(err.message)}</p>
        <div style="display:flex;gap:10px;margin-top:14px;">
          <button class="btn-3d btn-primary" onclick="navigate('judge')">Go to My Assigned Teams</button>
          <button class="btn-3d btn-ghost" onclick="navigate('scan')">Scan Another QR</button>
        </div>
      </div>
    `;
  }
}

export async function renderEvaluationForm(container, params = {}) {
  let payload = params.preloaded;
  if (!payload) {
    if (params.qr) {
      payload = await api(`/api/qr/resolve?token=${encodeURIComponent(params.qr)}`);
    } else if (params.teamId) {
      const ws = await api("/api/judge/workspace");
      const found = (ws.teams || []).find((t) => Number(t.id) === Number(params.teamId));
      if (!found) {
        container.innerHTML = `<div class="card-3d accent-red"><h2>Access Denied</h2><p>This team is not assigned to you.</p></div>`;
        return;
      }
      payload = {
        team: found,
        criteria: ws.criteria,
        evaluation: found.evaluation,
        can_evaluate: true,
        is_admin_preview: state.user?.role === "admin",
      };
    }
  }

  if (!payload || !payload.team) {
    container.innerHTML = `<div class="card-3d"><p>Select an assigned team from your Judge Workspace to enter marks.</p></div>`;
    return;
  }

  const { team, criteria, evaluation, is_admin_preview } = payload;
  const isLocked = Boolean(evaluation?.is_locked);
  const scoresState = {};
  const commentsState = {};
  for (const c of criteria) {
    const cid = String(c.id);
    scoresState[cid] = evaluation?.scores?.[cid] ?? Math.round(Number(c.max_score) * 0.8);
    commentsState[cid] = evaluation?.criterion_comments?.[cid] ?? "";
  }
  const initialTotal = computeWeightedLive(scoresState, criteria);

  container.innerHTML = `
    <div class="page-header">
      <div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:6px;">
          <span class="badge badge-blue">Booth ${esc(team.booth_number)}</span>
          <span class="badge ${isLocked ? "badge-green" : "badge-yellow"}">
            ${isLocked ? `✓ Marked & Locked (v${evaluation.version})` : evaluation ? `✎ Saved Draft (v${evaluation.version})` : "● New Marking Sheet"}
          </span>
        </div>
        <h1 class="page-title">${esc(team.name)} — ${esc(team.project_title)}</h1>
        <p class="page-subtitle">${esc(team.description)}</p>
      </div>
      <div class="card-3d accent-blue" style="padding:14px 22px;text-align:center;min-width:165px;">
        <div style="font-size:0.72rem;font-weight:700;text-transform:uppercase;color:var(--text-muted);">Weighted Total</div>
        <div id="live-total-score" style="font-family:var(--font-display);font-size:2.2rem;font-weight:800;color:var(--g-blue);">${initialTotal}</div>
        <div style="font-size:0.75rem;color:var(--text-muted);">out of 100</div>
      </div>
    </div>

    ${
      isLocked
        ? `<div class="alert-banner alert-success">
             <span>🔒</span>
             <div>
               <strong>Evaluation Finalized & Signed</strong> on <span class="mono">${esc(evaluation.submitted_at)}</span> by <strong>${esc(evaluation.signature_name)}</strong>.
               <br/>SHA-256 Proof: <span class="mono">${esc(evaluation.signature_hash)}</span>
               <br/>Judges cannot modify finalized submissions unless an Admin reopens them.
             </div>
           </div>`
        : is_admin_preview
        ? `<div class="alert-banner alert-info">
             <span>🛡️</span>
             <div><strong>Admin Preview Mode:</strong> Only assigned Judges can submit evaluations.</div>
           </div>`
        : ""
    }

    <form id="evaluation-form">
      <div class="grid-2" style="margin-bottom:20px;">
        ${criteria.map((c, idx) => {
          const cid = String(c.id);
          const val = scoresState[cid];
          const maxS = Number(c.max_score || 100);
          const accent = ["accent-blue", "accent-red", "accent-yellow", "accent-green"][idx % 4];
          return `
            <div class="card-3d ${accent}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
                <strong style="font-family:var(--font-display);font-size:1.05rem;">${esc(c.name)}</strong>
                <span class="badge badge-blue">${c.weight}% weight</span>
              </div>
              <p style="margin:0 0 12px;font-size:0.84rem;color:var(--text-secondary);">${esc(c.description)}</p>
              <div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">
                <input type="range" class="score-slider crit-slider" data-cid="${cid}" min="0" max="${maxS}" step="1" value="${val}" ${isLocked || is_admin_preview ? "disabled" : ""} />
                <input type="number" class="input crit-num mono" data-cid="${cid}" min="0" max="${maxS}" step="0.5" value="${val}" style="width:86px;text-align:center;font-weight:700;" ${isLocked || is_admin_preview ? "disabled" : ""} />
              </div>
              <input type="text" class="input crit-note" data-cid="${cid}" placeholder="Optional note for ${esc(c.name)}..." value="${esc(commentsState[cid])}" ${isLocked || is_admin_preview ? "disabled" : ""} />
            </div>
          `;
        }).join("")}
      </div>

      <div class="card-3d" style="margin-bottom:20px;">
        <div class="field">
          <label for="overall-comment">Overall Evaluation Feedback (Used in Team Report & AI Synthesis)</label>
          <textarea class="textarea" id="overall-comment" placeholder="Highlight strengths, technical depth, feasibility gaps, and constructive advice..." ${isLocked || is_admin_preview ? "disabled" : ""}>${esc(evaluation?.overall_comment || "")}</textarea>
        </div>
      </div>

      <div class="card-3d accent-green">
        <h3 style="margin:0 0 10px;font-family:var(--font-display);font-size:1.15rem;">✍️ Digital Signature & Audit Confirmation</h3>
        ${
          isLocked
            ? `<div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap;">
                 ${
                   evaluation.signature_data?.startsWith("data:image/")
                     ? `<img src="${evaluation.signature_data}" alt="Judge Signature" style="max-height:90px;border:1px solid #E2E8F0;border-radius:10px;background:#fff;padding:6px;" />`
                     : `<div class="badge badge-green" style="padding:10px 16px;font-size:0.95rem;">Signed: ${esc(evaluation.signature_name)}</div>`
                 }
                 <div class="mono" style="font-size:0.78rem;color:var(--text-secondary);">
                   Version: v${evaluation.version}<br/>
                   Timestamp: ${esc(evaluation.submitted_at)}<br/>
                   Verification Hash: ${esc(evaluation.signature_hash)}
                 </div>
               </div>`
            : `<div class="grid-2">
                 <div>
                   <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                     <label style="font-size:0.82rem;font-weight:700;color:var(--text-secondary);">Draw Signature Below</label>
                     <button type="button" class="btn-3d btn-ghost btn-sm" id="clear-sig-btn" ${is_admin_preview ? "disabled" : ""}>Clear Pad</button>
                   </div>
                   <div class="signature-pad-wrap">
                     <canvas id="signature-canvas" class="signature-canvas" width="460" height="150"></canvas>
                   </div>
                 </div>
                 <div>
                   <div class="field">
                     <label for="sig-name">Typed Full Name (Digital Sign-Off)</label>
                     <input class="input" id="sig-name" value="${esc(evaluation?.signature_name || state.user?.name || "")}" placeholder="Enter your full name" ${is_admin_preview ? "disabled" : ""} />
                   </div>
                   <label style="display:flex;align-items:flex-start;gap:10px;font-size:0.86rem;color:var(--text-secondary);cursor:pointer;margin-top:12px;">
                     <input type="checkbox" id="confirm-submit-chk" style="margin-top:3px;" ${is_admin_preview ? "disabled" : ""} />
                     <span>I confirm these marks are final, authentic, and understand I cannot modify this evaluation after final submission unless reopened by the Admin.</span>
                   </label>
                   ${
                     !is_admin_preview
                       ? `<div style="display:flex;gap:10px;margin-top:16px;flex-wrap:wrap;">
                            <button type="button" class="btn-3d btn-ghost" id="save-draft-btn">💾 Save Draft</button>
                            <button type="submit" class="btn-3d btn-green" id="final-submit-btn">🔒 Sign & Submit Final</button>
                          </div>`
                       : ""
                   }
                 </div>
               </div>`
        }
      </div>
    </form>
  `;

  if (isLocked || is_admin_preview) return;

  const totalEl = container.querySelector("#live-total-score");
  const updateTotal = () => {
    totalEl.textContent = computeWeightedLive(scoresState, criteria);
  };

  container.querySelectorAll(".crit-slider").forEach((sl) => {
    sl.addEventListener("input", () => {
      const cid = sl.dataset.cid;
      scoresState[cid] = Number(sl.value);
      container.querySelector(`.crit-num[data-cid="${cid}"]`).value = sl.value;
      updateTotal();
    });
  });

  container.querySelectorAll(".crit-num").forEach((num) => {
    num.addEventListener("input", () => {
      const cid = num.dataset.cid;
      const maxS = Number(num.max || 100);
      const clamped = Math.max(0, Math.min(Number(num.value || 0), maxS));
      scoresState[cid] = clamped;
      container.querySelector(`.crit-slider[data-cid="${cid}"]`).value = clamped;
      updateTotal();
    });
  });

  container.querySelectorAll(".crit-note").forEach((inp) => {
    inp.addEventListener("input", () => {
      commentsState[inp.dataset.cid] = inp.value;
    });
  });

  // Setup Canvas Signature Pad
  const canvas = container.querySelector("#signature-canvas");
  const ctx = canvas.getContext("2d");
  ctx.lineWidth = 2.4;
  ctx.lineCap = "round";
  ctx.strokeStyle = "#1A73E8";
  let drawing = false;
  let hasDrawn = false;

  const getPos = (e) => {
    const rect = canvas.getBoundingClientRect();
    const clientX = e.touches ? e.touches[0].clientX : e.clientX;
    const clientY = e.touches ? e.touches[0].clientY : e.clientY;
    return {
      x: ((clientX - rect.left) / rect.width) * canvas.width,
      y: ((clientY - rect.top) / rect.height) * canvas.height,
    };
  };

  const startDraw = (e) => {
    drawing = true;
    hasDrawn = true;
    const p = getPos(e);
    ctx.beginPath();
    ctx.moveTo(p.x, p.y);
  };
  const moveDraw = (e) => {
    if (!drawing) return;
    e.preventDefault();
    const p = getPos(e);
    ctx.lineTo(p.x, p.y);
    ctx.stroke();
  };
  const endDraw = () => {
    drawing = false;
  };

  canvas.addEventListener("mousedown", startDraw);
  canvas.addEventListener("mousemove", moveDraw);
  window.addEventListener("mouseup", endDraw);
  canvas.addEventListener("touchstart", startDraw, { passive: false });
  canvas.addEventListener("touchmove", moveDraw, { passive: false });
  canvas.addEventListener("touchend", endDraw);

  container.querySelector("#clear-sig-btn").addEventListener("click", () => {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    hasDrawn = false;
  });

  async function sendEvaluation(action) {
    try {
      const sigName = container.querySelector("#sig-name").value.trim();
      const confirmed = container.querySelector("#confirm-submit-chk").checked;
      const sigData = hasDrawn ? canvas.toDataURL("image/png") : (sigName ? `TYPED:${sigName}` : "");
      const res = await api("/api/evaluations", {
        method: "POST",
        body: JSON.stringify({
          team_id: team.id,
          action,
          scores: scoresState,
          criterion_comments: commentsState,
          overall_comment: container.querySelector("#overall-comment").value,
          signature_name: sigName,
          signature_data: sigData,
          confirmed,
        }),
      });
      toast(
        action === "submit"
          ? `Evaluation signed & locked (Score: ${res.evaluation.total_score})!`
          : "Draft saved successfully.",
        "success"
      );
      renderEvaluationForm(container, { teamId: team.id });
    } catch (err) {
      toast(err.message, "error");
    }
  }

  container.querySelector("#save-draft-btn").addEventListener("click", () => sendEvaluation("draft"));
  container.querySelector("#evaluation-form").addEventListener("submit", (e) => {
    e.preventDefault();
    sendEvaluation("submit");
  });
}
