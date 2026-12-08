"""Hackathon Judging & Evaluation Platform Backend Server.

Pure Python 3.11 HTTP + SQLite REST API + Static SPA host.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import mimetypes
import os
import secrets
import sqlite3
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ai_engine import analyze_team_evaluations, detect_global_anomalies
from excel_util import build_xlsx
from qr_util import generate_qr_svg

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_DB_PATH = BASE_DIR / "hackathon.db"

_DB_LOCK = threading.RLock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_password(password: str, salt: Optional[str] = None) -> str:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 120_000)
    return f"{s}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, hex_dk = stored.split("$", 1)
    except ValueError:
        return False
    expected = hash_password(password, salt).split("$", 1)[1]
    return hmac.compare_digest(expected, hex_dk)


def compute_signature_hash(
    team_id: int,
    judge_id: int,
    scores: Dict[str, float],
    total_score: float,
    signature_name: str,
    timestamp: str,
) -> str:
    canonical = json.dumps(
        {
            "team_id": team_id,
            "judge_id": judge_id,
            "scores": {str(k): float(v) for k, v in sorted(scores.items())},
            "total_score": round(total_score, 4),
            "signature_name": signature_name,
            "timestamp": timestamp,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def calculate_weighted_score(scores: Dict[str, Any], criteria: List[Dict[str, Any]]) -> float:
    """Compute weighted 0-100 score from criterion scores and weights."""
    if not criteria:
        return 0.0
    total_weight = sum(float(c["weight"]) for c in criteria if float(c["weight"]) > 0)
    if total_weight <= 0:
        total_weight = float(len(criteria))
        use_equal = True
    else:
        use_equal = False

    weighted_sum = 0.0
    for c in criteria:
        cid = str(c["id"])
        raw = float(scores.get(cid, 0.0) or 0.0)
        max_s = float(c["max_score"]) or 100.0
        raw = max(0.0, min(raw, max_s))
        pct = (raw / max_s) * 100.0
        w = 1.0 if use_equal else float(c["weight"])
        weighted_sum += pct * (w / total_weight)
    return round(weighted_sum, 2)


def get_conn(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    with _DB_LOCK:
        conn = get_conn(db_path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS event_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    name TEXT NOT NULL,
                    tagline TEXT NOT NULL,
                    organization TEXT NOT NULL,
                    dates TEXT NOT NULL,
                    venue TEXT NOT NULL,
                    description TEXT NOT NULL,
                    tracks_json TEXT NOT NULL,
                    tie_breaker_rules_json TEXT NOT NULL,
                    leaderboard_published INTEGER NOT NULL DEFAULT 0,
                    published_at TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'judge', 'participant')),
                    expertise TEXT NOT NULL DEFAULT '',
                    avatar_color TEXT NOT NULL DEFAULT '#1A73E8',
                    assistants_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS criteria (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    weight REAL NOT NULL DEFAULT 10.0,
                    max_score INTEGER NOT NULL DEFAULT 100,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS teams (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    project_title TEXT NOT NULL,
                    track TEXT NOT NULL DEFAULT 'General',
                    description TEXT NOT NULL DEFAULT '',
                    members_json TEXT NOT NULL DEFAULT '[]',
                    booth_number TEXT NOT NULL DEFAULT 'A-01',
                    repo_url TEXT NOT NULL DEFAULT '',
                    demo_url TEXT NOT NULL DEFAULT '',
                    qr_token TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS assignments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    judge_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                    assigned_at TEXT NOT NULL,
                    UNIQUE (judge_id, team_id)
                );

                CREATE TABLE IF NOT EXISTS evaluations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                    judge_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    scores_json TEXT NOT NULL DEFAULT '{}',
                    criterion_comments_json TEXT NOT NULL DEFAULT '{}',
                    overall_comment TEXT NOT NULL DEFAULT '',
                    total_score REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted')),
                    is_locked INTEGER NOT NULL DEFAULT 0,
                    version INTEGER NOT NULL DEFAULT 1,
                    signature_name TEXT NOT NULL DEFAULT '',
                    signature_data TEXT NOT NULL DEFAULT '',
                    signature_hash TEXT NOT NULL DEFAULT '',
                    submitted_at TEXT,
                    updated_at TEXT NOT NULL,
                    reopened_at TEXT,
                    reopened_by INTEGER,
                    UNIQUE (team_id, judge_id)
                );

                CREATE TABLE IF NOT EXISTS evaluation_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    evaluation_id INTEGER NOT NULL REFERENCES evaluations(id) ON DELETE CASCADE,
                    team_id INTEGER NOT NULL,
                    judge_id INTEGER NOT NULL,
                    version INTEGER NOT NULL,
                    scores_json TEXT NOT NULL,
                    criterion_comments_json TEXT NOT NULL,
                    overall_comment TEXT NOT NULL,
                    total_score REAL NOT NULL,
                    signature_name TEXT NOT NULL,
                    signature_data TEXT NOT NULL,
                    signature_hash TEXT NOT NULL,
                    submitted_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_id INTEGER,
                    actor_name TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.commit()
            try:
                conn.execute("ALTER TABLE users ADD COLUMN assistants_json TEXT NOT NULL DEFAULT '[]'")
                conn.commit()
            except sqlite3.OperationalError:
                pass
            _seed_if_empty(conn)
        finally:
            conn.close()


def _log_audit(
    conn: sqlite3.Connection,
    actor: Optional[Dict[str, Any]],
    action: str,
    target_type: str,
    target_id: Any,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (actor_id, actor_name, actor_role, action, target_type, target_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor["id"] if actor else None,
            actor["name"] if actor else "System",
            actor["role"] if actor else "system",
            action,
            target_type,
            str(target_id),
            json.dumps(details or {}),
            utc_now_iso(),
        ),
    )


def _seed_if_empty(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT COUNT(*) AS c FROM event_settings").fetchone()
    if row["c"] > 0:
        return

    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO event_settings (
            id, name, tagline, organization, dates, venue, description,
            tracks_json, tie_breaker_rules_json, leaderboard_published, published_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Google Buildathon & DevFest Summit 2026",
            "Engineering Tomorrow with AI, Cloud & Human-Centered Design",
            "Google Developer Groups & Innovation Hub",
            "December 12–14, 2026",
            "TechNova Convention Center, Hall B & Virtual",
            (
                "A 48-hour flagship hackathon uniting builders, researchers, and designers to solve "
                "high-impact real-world challenges across Healthcare, Sustainability, FinTech, and Accessibility."
            ),
            json.dumps(["AI & Gemini Agents", "HealthTech", "Climate & Energy", "FinTech & Security", "Civic & Accessibility"]),
            json.dumps(["Innovation", "Technical Implementation", "Impact / Usefulness", "earliest_submission"]),
            0,
            None,
            now,
        ),
    )

    # Criteria
    default_criteria = [
        ("Innovation", "Originality of the concept, creative use of technology, and differentiation.", 20, 100, 1),
        ("Technical Implementation", "Architecture quality, code craftsmanship, scalability, and working demo depth.", 25, 100, 2),
        ("Problem Identification", "Clarity of the problem statement, user pain-point validation, and scope.", 15, 100, 3),
        ("Practical Feasibility", "Real-world deployability, cost realism, operational readiness, and sustainability.", 15, 100, 4),
        ("Presentation", "Clarity of pitch, live demo polish, storytelling, and Q&A handling.", 10, 100, 5),
        ("Impact / Usefulness", "Measurable benefit to target users, social/business value, and adoption potential.", 15, 100, 6),
    ]
    conn.executemany(
        "INSERT INTO criteria (name, description, weight, max_score, sort_order) VALUES (?, ?, ?, ?, ?)",
        default_criteria,
    )

    # Users
    users_seed = [
        ("Dr. Elena Vance", "admin@hackathon.dev", hash_password("admin123"), "admin", "Lead Organizer", "#1A73E8", now),
        ("Marcus Chen", "marcus@hackathon.dev", hash_password("judge123"), "judge", "AI & Distributed Systems", "#4285F4", now),
        ("Priya Nair", "priya@hackathon.dev", hash_password("judge123"), "judge", "Product Design & UX", "#EA4335", now),
        ("David Kim", "david@hackathon.dev", hash_password("judge123"), "judge", "Cloud & Security", "#34A853", now),
        ("Sofia Morales", "sofia@hackathon.dev", hash_password("judge123"), "judge", "Venture & Social Impact", "#FBBC04", now),
        ("Alex Rivera", "alex@hackathon.dev", hash_password("team123"), "participant", "NeuralMed AI Lead", "#1A73E8", now),
    ]
    conn.executemany(
        "INSERT INTO users (name, email, password_hash, role, expertise, avatar_color, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        users_seed,
    )

    # Teams
    teams_seed = [
        (
            "NeuralMed AI",
            "TriageCopilot — Multimodal ER Triage Assistant",
            "HealthTech",
            "Real-time voice & vitals intake triage assistant helping emergency nurses prioritize critical patients.",
            json.dumps(["Alex Rivera", "Maya Lin", "Rohan Patel"]),
            "A-01",
            "https://github.com/example/neuralmed",
            "https://demo.neuralmed.dev",
            "QR-NEURAL-01",
            now,
        ),
        (
            "EcoGrid Pulse",
            "Microgrid Load Balancing via Edge Forecasting",
            "Climate & Energy",
            "Predicts rooftop solar spikes and balances community battery storage with sub-second edge telemetry.",
            json.dumps(["Samira Hassan", "Liam O'Connor"]),
            "A-02",
            "https://github.com/example/ecogrid",
            "https://demo.ecogrid.dev",
            "QR-ECOGRID-02",
            now,
        ),
        (
            "SignBridge 3D",
            "Real-Time Sign Language Avatar Interpreter",
            "Civic & Accessibility",
            "Bidirectional webcam-to-3D avatar interpreter enabling seamless live meetings for Deaf participants.",
            json.dumps(["Nadia Volkov", "Tariq Al-Mansoor", "Chloe Park"]),
            "B-01",
            "https://github.com/example/signbridge",
            "https://demo.signbridge.dev",
            "QR-SIGN-03",
            now,
        ),
        (
            "FinGuard Zero",
            "Zero-Knowledge Fraud & Deepfake Voice Shield",
            "FinTech & Security",
            "Detects synthetic voice spoofing on banking support calls in under 180ms without storing raw audio.",
            json.dumps(["Ethan Brooks", "Zara Siddiqui"]),
            "B-02",
            "https://github.com/example/finguard",
            "https://demo.finguard.dev",
            "QR-FINGUARD-04",
            now,
        ),
        (
            "AgriSense Mesh",
            "LoRaWAN Soil Moisture & Frost Alert Mesh",
            "Climate & Energy",
            "Ultra-low-power field sensor mesh paired with hyperlocal irrigation scheduling for smallholder farms.",
            json.dumps(["Mateo Silva", "Hannah Cho"]),
            "C-01",
            "https://github.com/example/agrisense",
            "https://demo.agrisense.dev",
            "QR-AGRI-05",
            now,
        ),
        (
            "CodeTutor Live",
            "Interactive Visual Debugger for CS1 Students",
            "AI & Gemini Agents",
            "Turns compiler errors into interactive 3D call-stack walkthroughs with Socratic hints.",
            json.dumps(["Lucas Meyer", "Aanya Gupta"]),
            "C-02",
            "https://github.com/example/codetutor",
            "https://demo.codetutor.dev",
            "QR-TUTOR-06",
            now,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO teams (name, project_title, track, description, members_json, booth_number, repo_url, demo_url, qr_token, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        teams_seed,
    )

    # Judge assignments (judges ids 2,3,4,5; teams 1..6)
    assignments_seed = [
        (2, 1, now), (3, 1, now), (4, 1, now),
        (2, 2, now), (3, 2, now), (5, 2, now),
        (3, 3, now), (4, 3, now), (5, 3, now),
        (2, 4, now), (4, 4, now), (5, 4, now),
        (2, 5, now), (5, 5, now),
        (3, 6, now), (4, 6, now),
    ]
    conn.executemany(
        "INSERT INTO assignments (judge_id, team_id, assigned_at) VALUES (?, ?, ?)",
        assignments_seed,
    )

    crit_rows = conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()
    criteria_list = [dict(r) for r in crit_rows]

    # Pre-seed several finalized evaluations so dashboard, leaderboard, AI, and audit logs are immediately alive,
    # while leaving several pending assignments so judges can test QR scanning & live marking!
    def seed_eval(
        team_id: int,
        judge_id: int,
        judge_name: str,
        scores_by_idx: List[int],
        comment: str,
        submitted: bool = True,
        ts: str = "2026-12-08T14:10:00Z",
    ) -> None:
        scores_map = {str(criteria_list[i]["id"]): scores_by_idx[i] for i in range(len(criteria_list))}
        total = calculate_weighted_score(scores_map, criteria_list)
        status = "submitted" if submitted else "draft"
        locked = 1 if submitted else 0
        sig_hash = compute_signature_hash(team_id, judge_id, scores_map, total, judge_name, ts) if submitted else ""
        cur = conn.execute(
            """
            INSERT INTO evaluations (
                team_id, judge_id, scores_json, criterion_comments_json, overall_comment,
                total_score, status, is_locked, version, signature_name, signature_data,
                signature_hash, submitted_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                team_id,
                judge_id,
                json.dumps(scores_map),
                json.dumps({}),
                comment,
                total,
                status,
                locked,
                judge_name if submitted else "",
                f"SIGNED:{judge_name}" if submitted else "",
                sig_hash,
                ts if submitted else None,
                ts,
            ),
        )
        eval_id = cur.lastrowid
        if submitted:
            conn.execute(
                """
                INSERT INTO evaluation_versions (
                    evaluation_id, team_id, judge_id, version, scores_json,
                    criterion_comments_json, overall_comment, total_score,
                    signature_name, signature_data, signature_hash, submitted_at
                ) VALUES (?, ?, ?, 1, ?, '{}', ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    team_id,
                    judge_id,
                    json.dumps(scores_map),
                    comment,
                    total,
                    judge_name,
                    f"SIGNED:{judge_name}",
                    sig_hash,
                    ts,
                ),
            )
            _log_audit(
                conn,
                {"id": judge_id, "name": judge_name, "role": "judge"},
                "SUBMIT_EVALUATION",
                "evaluation",
                eval_id,
                {"team_id": team_id, "total_score": total, "version": 1, "signature_hash": sig_hash[:12]},
            )

    # Team 1: NeuralMed AI — high performer (all 3 judges scored!)
    seed_eval(1, 2, "Marcus Chen", [94, 92, 90, 88, 91, 95], "Strong clinical workflow and clean low-latency inference pipeline. Very compelling live demo.", True, "2026-12-08T13:15:00Z")
    seed_eval(1, 3, "Priya Nair", [91, 88, 93, 86, 94, 92], "Intuitive nurse triage UI and clear problem validation with real ER bottlenecks.", True, "2026-12-08T13:30:00Z")
    seed_eval(1, 4, "David Kim", [90, 93, 88, 89, 89, 91], "Solid offline fallback architecture and thoughtful HIPAA-conscious design.", True, "2026-12-08T13:45:00Z")

    # Team 2: EcoGrid Pulse — exact 85, 90, 80 -> 85 example across judges!
    seed_eval(2, 2, "Marcus Chen", [85, 85, 85, 85, 85, 85], "Innovative forecasting model; practical edge hardware setup.", True, "2026-12-08T14:00:00Z")
    seed_eval(2, 3, "Priya Nair", [90, 90, 90, 90, 90, 90], "Polished dashboard and clear utility value; great presentation.", True, "2026-12-08T14:15:00Z")
    seed_eval(2, 5, "Sofia Morales", [80, 80, 80, 80, 80, 80], "Impactful climate mission, though grid integration needs utility compliance validation.", True, "2026-12-08T14:25:00Z")

    # Team 3: SignBridge 3D — deliberate divergence between judges to showcase AI anomaly detection!
    seed_eval(3, 3, "Priya Nair", [95, 89, 94, 86, 95, 96], "Deeply impactful accessibility breakthrough with seamless 3D avatar rendering.", True, "2026-12-08T14:40:00Z")
    seed_eval(3, 4, "David Kim", [74, 68, 80, 66, 78, 76], "Promising prototype but webcam latency and incomplete grammar edge cases need improvement.", True, "2026-12-08T14:55:00Z")
    # Judge 5 (Sofia) is still pending on Team 3!

    # Team 4: FinGuard Zero — 2 submitted, 1 pending (Marcus Chen pending!)
    seed_eval(4, 4, "David Kim", [88, 92, 86, 84, 85, 89], "Impressive zero-knowledge proof design and fast anti-spoofing inference.", True, "2026-12-08T15:05:00Z")
    seed_eval(4, 5, "Sofia Morales", [84, 86, 88, 82, 84, 87], "Clear enterprise bank demand and feasible B2B deployment path.", True, "2026-12-08T15:20:00Z")

    # Team 5 & 6 left pending / draft so Marcus, Priya, David, Sofia all have live work to evaluate!
    seed_eval(5, 2, "Marcus Chen", [80, 78, 82, 76, 75, 84], "Draft notes: solid LoRa hardware demo, reviewing battery budget.", False, "2026-12-08T15:35:00Z")

    _log_audit(
        conn,
        {"id": 1, "name": "Dr. Elena Vance", "role": "admin"},
        "INITIALIZE_EVENT",
        "event",
        "1",
        {"event": "Google Buildathon & DevFest Summit 2026"},
    )
    conn.commit()


def _row_to_event(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "tagline": row["tagline"],
        "organization": row["organization"],
        "dates": row["dates"],
        "venue": row["venue"],
        "description": row["description"],
        "tracks": json.loads(row["tracks_json"]),
        "tie_breaker_rules": json.loads(row["tie_breaker_rules_json"]),
        "leaderboard_published": bool(row["leaderboard_published"]),
        "published_at": row["published_at"],
        "updated_at": row["updated_at"],
    }


def _row_to_team(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "project_title": row["project_title"],
        "track": row["track"],
        "description": row["description"],
        "members": json.loads(row["members_json"]),
        "booth_number": row["booth_number"],
        "repo_url": row["repo_url"],
        "demo_url": row["demo_url"],
        "qr_token": row["qr_token"],
        "created_at": row["created_at"],
    }


def _row_to_eval(row: sqlite3.Row, judge_name: Optional[str] = None, team_name: Optional[str] = None) -> Dict[str, Any]:
    d = {
        "id": row["id"],
        "team_id": row["team_id"],
        "judge_id": row["judge_id"],
        "scores": json.loads(row["scores_json"]),
        "criterion_comments": json.loads(row["criterion_comments_json"]),
        "overall_comment": row["overall_comment"],
        "total_score": row["total_score"],
        "status": row["status"],
        "is_locked": bool(row["is_locked"]),
        "version": row["version"],
        "signature_name": row["signature_name"],
        "signature_data": row["signature_data"],
        "signature_hash": row["signature_hash"],
        "submitted_at": row["submitted_at"],
        "updated_at": row["updated_at"],
        "reopened_at": row["reopened_at"],
        "reopened_by": row["reopened_by"],
    }
    if judge_name is not None:
        d["judge_name"] = judge_name
    if team_name is not None:
        d["team_name"] = team_name
    return d


def compute_rankings(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Compute deduplicated ranked teams using average submitted score and configurable tie-breaker rules."""
    event = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
    criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
    raw_teams = [_row_to_team(r) for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()]

    # Deduplicate teams by normalized team name (keep earliest created / lowest id)
    seen_team_keys: set[str] = set()
    teams: List[Dict[str, Any]] = []
    for t in raw_teams:
        key = t["name"].strip().lower()
        if key in seen_team_keys:
            continue
        seen_team_keys.add(key)
        teams.append(t)

    assign_counts_rows = conn.execute(
        "SELECT team_id, COUNT(DISTINCT judge_id) AS cnt FROM assignments GROUP BY team_id"
    ).fetchall()
    assigned_count_by_team = {int(r["team_id"]): int(r["cnt"]) for r in assign_counts_rows}

    eval_rows = conn.execute(
        """
        SELECT e.*, u.name AS judge_name
        FROM evaluations e
        JOIN users u ON u.id = e.judge_id
        WHERE e.status = 'submitted'
        ORDER BY e.id
        """
    ).fetchall()

    # Deduplicate evaluations per (team_id, judge_id) so a judge is counted at most once per team
    evals_by_team: Dict[int, List[Dict[str, Any]]] = {}
    seen_team_judge: set[Tuple[int, int]] = set()
    for r in eval_rows:
        pair = (int(r["team_id"]), int(r["judge_id"]))
        if pair in seen_team_judge:
            continue
        seen_team_judge.add(pair)
        ev = _row_to_eval(r, judge_name=r["judge_name"])
        evals_by_team.setdefault(ev["team_id"], []).append(ev)

    crit_by_name = {c["name"].lower(): c for c in criteria}
    tie_rules = event["tie_breaker_rules"]

    ranked_items: List[Dict[str, Any]] = []
    for t in teams:
        evs = evals_by_team.get(t["id"], [])
        if evs:
            avg_score = round(sum(float(e["total_score"]) for e in evs) / len(evs), 2)
            # Per-criterion averages (%)
            crit_avgs: Dict[str, float] = {}
            for c in criteria:
                cid = str(c["id"])
                max_s = float(c["max_score"]) or 100.0
                vals = [(float(e["scores"].get(cid, 0.0)) / max_s) * 100.0 for e in evs]
                crit_avgs[c["name"].lower()] = round(sum(vals) / len(vals), 2)
            earliest_ts = min((e["submitted_at"] or "9999") for e in evs)
        else:
            avg_score = -1.0
            crit_avgs = {}
            earliest_ts = "9999"

        tie_keys: List[Any] = [avg_score]
        tie_detail: List[str] = []
        for rule in tie_rules:
            r_low = str(rule).strip().lower()
            if r_low == "earliest_submission":
                tie_keys.append(-_iso_to_epoch(earliest_ts))
            elif r_low in crit_by_name:
                val = crit_avgs.get(r_low, 0.0)
                tie_keys.append(val)
                if evs:
                    tie_detail.append(f"{crit_by_name[r_low]['name']}: {val}%")

        ranked_items.append({
            "team_id": t["id"],
            "team_name": t["name"],
            "project_title": t["project_title"],
            "track": t["track"],
            "booth_number": t["booth_number"],
            "members": t["members"],
            "qr_token": t["qr_token"],
            "assigned_judges_count": assigned_count_by_team.get(t["id"], 0),
            "evaluations_count": len(evs),
            "average_score": avg_score if evs else None,
            "judge_scores": [
                {"judge_id": e["judge_id"], "judge_name": e["judge_name"], "score": e["total_score"]}
                for e in evs
            ],
            "criterion_averages": crit_avgs,
            "tie_detail": tie_detail,
            "_sort_key": tuple(tie_keys),
        })

    # Sort evaluated teams first descending, unevaluated teams at bottom
    evaluated = [x for x in ranked_items if x["average_score"] is not None]
    unevaluated = [x for x in ranked_items if x["average_score"] is None]
    evaluated.sort(key=lambda x: x["_sort_key"], reverse=True)

    final_list: List[Dict[str, Any]] = []
    for idx, item in enumerate(evaluated, start=1):
        prev = evaluated[idx - 2] if idx > 1 else None
        tied_on_avg = prev is not None and prev["average_score"] == item["average_score"]
        item["rank"] = idx
        item["tie_broken"] = tied_on_avg
        item.pop("_sort_key", None)
        final_list.append(item)
    for item in unevaluated:
        item["rank"] = None
        item["tie_broken"] = False
        item.pop("_sort_key", None)
        final_list.append(item)
    return final_list


def compute_domain_rankings(rankings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group deduplicated rankings by domain (track) with deterministic domain-wise top lists & analysis."""
    by_domain: Dict[str, List[Dict[str, Any]]] = {}
    for item in rankings:
        domain = (item.get("track") or "General").strip() or "General"
        by_domain.setdefault(domain, []).append(item)

    domain_groups: List[Dict[str, Any]] = []
    for domain_name in sorted(by_domain.keys(), key=lambda s: s.lower()):
        items = by_domain[domain_name]
        evaluated = [x for x in items if x["average_score"] is not None]
        unevaluated = [x for x in items if x["average_score"] is None]
        # Preserve overall score/tie-breaker order (highest average first)
        ordered: List[Dict[str, Any]] = []
        for idx, it in enumerate(evaluated, start=1):
            copy_item = dict(it)
            copy_item["domain_rank"] = idx
            ordered.append(copy_item)
        for it in unevaluated:
            copy_item = dict(it)
            copy_item["domain_rank"] = None
            ordered.append(copy_item)

        scores = [float(x["average_score"]) for x in evaluated]
        domain_avg = round(sum(scores) / len(scores), 2) if scores else None
        top_score = max(scores) if scores else None
        top_team = ordered[0]["team_name"] if evaluated else None
        domain_groups.append({
            "domain": domain_name,
            "total_teams": len(items),
            "evaluated_teams": len(evaluated),
            "pending_teams": len(unevaluated),
            "domain_average": domain_avg,
            "top_score": top_score,
            "top_team": top_team,
            "teams": ordered,
        })

    # Sort domains deterministically: evaluated domains with highest top_score/domain_average first, then name
    domain_groups.sort(
        key=lambda d: (
            1 if d["evaluated_teams"] > 0 else 0,
            d["top_score"] if d["top_score"] is not None else -1.0,
            d["domain_average"] if d["domain_average"] is not None else -1.0,
            d["domain"].lower(),
        ),
        reverse=True,
    )
    return domain_groups


def _iso_to_epoch(iso_str: str) -> float:
    if not iso_str or iso_str == "9999":
        return 9999999999.0
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.timestamp()
    except ValueError:
        return 9999999999.0


class HackathonApp:
    """Testable application service layer independent of HTTP socket."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        init_db(self.db_path)

    def _conn(self) -> sqlite3.Connection:
        return get_conn(self.db_path)

    def authenticate(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        with _DB_LOCK:
            conn = self._conn()
            try:
                row = conn.execute(
                    """
                    SELECT u.id, u.name, u.email, u.role, u.expertise, u.avatar_color, u.assistants_json, s.expires_at
                    FROM sessions s
                    JOIN users u ON u.id = s.user_id
                    WHERE s.token = ?
                    """,
                    (token,),
                ).fetchone()
                if not row:
                    return None
                if row["expires_at"] < time.time():
                    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                    conn.commit()
                    return None
                return {
                    "id": row["id"],
                    "name": row["name"],
                    "email": row["email"],
                    "role": row["role"],
                    "expertise": row["expertise"],
                    "avatar_color": row["avatar_color"],
                    "assistants": json.loads(row["assistants_json"] or "[]"),
                }
            finally:
                conn.close()

    def login(self, email: str, password: str) -> Tuple[int, Dict[str, Any]]:
        with _DB_LOCK:
            conn = self._conn()
            try:
                row = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),)).fetchone()
                if not row or not verify_password(password, row["password_hash"]):
                    return 401, {"error": "Invalid email or password."}
                token = secrets.token_urlsafe(32)
                expires = time.time() + 86400 * 7
                conn.execute(
                    "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (token, row["id"], utc_now_iso(), expires),
                )
                conn.commit()
                return 200, {
                    "token": token,
                    "user": {
                        "id": row["id"],
                        "name": row["name"],
                        "email": row["email"],
                        "role": row["role"],
                        "expertise": row["expertise"],
                        "avatar_color": row["avatar_color"],
                        "assistants": json.loads(row["assistants_json"] or "[]"),
                    },
                }
            finally:
                conn.close()

    def register(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        name = str(payload.get("name", "")).strip()
        email = str(payload.get("email", "")).strip()
        password = str(payload.get("password", ""))
        role = str(payload.get("role", "participant")).strip().lower()
        expertise = str(payload.get("expertise", "")).strip()
        if not name or not email or len(password) < 4:
            return 400, {"error": "Name, email, and password (min 4 chars) are required."}
        if role not in ("judge", "participant"):
            role = "participant"
        colors = ["#1A73E8", "#EA4335", "#34A853", "#FBBC04"]
        color = colors[sum(ord(c) for c in email) % len(colors)]
        with _DB_LOCK:
            conn = self._conn()
            try:
                existing = conn.execute("SELECT id FROM users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
                if existing:
                    return 409, {"error": "An account with this email already exists."}
                cur = conn.execute(
                    """
                    INSERT INTO users (name, email, password_hash, role, expertise, avatar_color, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (name, email, hash_password(password), role, expertise, color, utc_now_iso()),
                )
                user_id = cur.lastrowid
                token = secrets.token_urlsafe(32)
                conn.execute(
                    "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (token, user_id, utc_now_iso(), time.time() + 86400 * 7),
                )
                _log_audit(conn, {"id": user_id, "name": name, "role": role}, "REGISTER_USER", "user", user_id, {"email": email, "role": role})
                conn.commit()
                return 201, {
                    "token": token,
                    "user": {
                        "id": user_id,
                        "name": name,
                        "email": email,
                        "role": role,
                        "expertise": expertise,
                        "avatar_color": color,
                    },
                }
            finally:
                conn.close()

    def get_public_overview(self) -> Dict[str, Any]:
        with _DB_LOCK:
            conn = self._conn()
            try:
                event = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                teams_count = conn.execute("SELECT COUNT(*) AS c FROM teams").fetchone()["c"]
                judges_count = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'judge'").fetchone()["c"]
                evals_submitted = conn.execute("SELECT COUNT(*) AS c FROM evaluations WHERE status = 'submitted'").fetchone()["c"]
                return {
                    "event": event,
                    "criteria": criteria,
                    "stats": {
                        "teams_count": teams_count,
                        "judges_count": judges_count,
                        "evaluations_submitted": evals_submitted,
                    },
                }
            finally:
                conn.close()

    def update_event(self, actor: Dict[str, Any], payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                curr = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                name = str(payload.get("name", curr["name"])).strip() or curr["name"]
                tagline = str(payload.get("tagline", curr["tagline"])).strip()
                organization = str(payload.get("organization", curr["organization"])).strip()
                dates = str(payload.get("dates", curr["dates"])).strip()
                venue = str(payload.get("venue", curr["venue"])).strip()
                description = str(payload.get("description", curr["description"])).strip()
                raw_tracks = payload.get("tracks", curr["tracks"])
                if isinstance(raw_tracks, str):
                    raw_tracks = [t.strip() for t in raw_tracks.split(",") if t.strip()]
                tracks = []
                seen_tr: set[str] = set()
                for tr in raw_tracks:
                    clean_tr = str(tr).strip()
                    if clean_tr and clean_tr.lower() not in seen_tr:
                        seen_tr.add(clean_tr.lower())
                        tracks.append(clean_tr)

                # If tracks were renamed positionally, propagate track renames to matching teams
                old_tracks = curr["tracks"]
                if len(tracks) == len(old_tracks):
                    new_lower = {t.lower() for t in tracks}
                    for old_t, new_t in zip(old_tracks, tracks):
                        if old_t != new_t and old_t.lower() not in new_lower:
                            conn.execute("UPDATE teams SET track = ? WHERE track = ?", (new_t, old_t))

                tie_rules = payload.get("tie_breaker_rules", curr["tie_breaker_rules"])
                if isinstance(tie_rules, str):
                    tie_rules = [r.strip() for r in tie_rules.split(",") if r.strip()]
                conn.execute(
                    """
                    UPDATE event_settings
                    SET name=?, tagline=?, organization=?, dates=?, venue=?, description=?,
                        tracks_json=?, tie_breaker_rules_json=?, updated_at=?
                    WHERE id = 1
                    """,
                    (
                        name, tagline, organization, dates, venue, description,
                        json.dumps(tracks), json.dumps(tie_rules), utc_now_iso(),
                    ),
                )
                _log_audit(conn, actor, "UPDATE_EVENT_SETTINGS", "event", "1", {"name": name})
                conn.commit()
                updated = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                return 200, {"event": updated}
            finally:
                conn.close()

    def toggle_leaderboard_publish(self, actor: Dict[str, Any], publish: bool) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                pub_at = utc_now_iso() if publish else None
                conn.execute(
                    "UPDATE event_settings SET leaderboard_published=?, published_at=?, updated_at=? WHERE id=1",
                    (1 if publish else 0, pub_at, utc_now_iso()),
                )
                _log_audit(
                    conn,
                    actor,
                    "PUBLISH_LEADERBOARD" if publish else "UNPUBLISH_LEADERBOARD",
                    "leaderboard",
                    "1",
                    {"published": publish},
                )
                conn.commit()
                updated = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                return 200, {"event": updated}
            finally:
                conn.close()

    def save_criteria(self, actor: Dict[str, Any], criteria_items: List[Dict[str, Any]]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        if not criteria_items:
            return 400, {"error": "At least one evaluation criterion is required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                existing_ids = {
                    r["id"] for r in conn.execute("SELECT id FROM criteria").fetchall()
                }
                incoming_ids = set()
                for idx, item in enumerate(criteria_items, start=1):
                    name = str(item.get("name", "")).strip()
                    if not name:
                        return 400, {"error": "Every criterion must have a name."}
                    desc = str(item.get("description", "")).strip()
                    weight = float(item.get("weight", 10))
                    max_score = max(1, int(item.get("max_score", 100)))
                    cid = item.get("id")
                    if cid and int(cid) in existing_ids:
                        incoming_ids.add(int(cid))
                        conn.execute(
                            "UPDATE criteria SET name=?, description=?, weight=?, max_score=?, sort_order=? WHERE id=?",
                            (name, desc, weight, max_score, idx, int(cid)),
                        )
                    else:
                        cur = conn.execute(
                            "INSERT INTO criteria (name, description, weight, max_score, sort_order) VALUES (?, ?, ?, ?, ?)",
                            (name, desc, weight, max_score, idx),
                        )
                        incoming_ids.add(cur.lastrowid)

                to_delete = existing_ids - incoming_ids
                for del_id in to_delete:
                    conn.execute("DELETE FROM criteria WHERE id = ?", (del_id,))

                # Recalculate total scores across existing evaluations using updated criteria
                new_criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                eval_rows = conn.execute("SELECT id, scores_json FROM evaluations").fetchall()
                for ev in eval_rows:
                    scores = json.loads(ev["scores_json"])
                    new_total = calculate_weighted_score(scores, new_criteria)
                    conn.execute("UPDATE evaluations SET total_score=? WHERE id=?", (new_total, ev["id"]))

                _log_audit(conn, actor, "UPDATE_CRITERIA", "criteria", "all", {"count": len(new_criteria)})
                conn.commit()
                return 200, {"criteria": new_criteria}
            finally:
                conn.close()

    def list_teams(self, actor: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        with _DB_LOCK:
            conn = self._conn()
            try:
                if actor and actor["role"] == "judge":
                    rows = conn.execute(
                        """
                        SELECT t.*
                        FROM teams t
                        JOIN assignments a ON a.team_id = t.id
                        WHERE a.judge_id = ?
                        ORDER BY t.id
                        """,
                        (actor["id"],),
                    ).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM teams ORDER BY id").fetchall()
                teams = [_row_to_team(r) for r in rows]
                # Attach assigned judges + their marks & eval status for admin
                if actor and actor["role"] == "admin":
                    assigns = conn.execute(
                        """
                        SELECT a.team_id, u.id AS judge_id, u.name AS judge_name, u.expertise
                        FROM assignments a JOIN users u ON u.id = a.judge_id
                        ORDER BY u.name
                        """
                    ).fetchall()
                    eval_rows = conn.execute(
                        "SELECT team_id, judge_id, status, is_locked, total_score, version, updated_at, submitted_at FROM evaluations"
                    ).fetchall()
                    eval_map = {
                        (e["team_id"], e["judge_id"]): {
                            "status": e["status"],
                            "is_locked": bool(e["is_locked"]),
                            "total_score": e["total_score"],
                            "version": e["version"],
                            "updated_at": e["updated_at"],
                            "submitted_at": e["submitted_at"],
                        }
                        for e in eval_rows
                    }
                    by_team: Dict[int, List[Dict[str, Any]]] = {}
                    for a in assigns:
                        ev = eval_map.get((a["team_id"], a["judge_id"]))
                        by_team.setdefault(a["team_id"], []).append({
                            "id": a["judge_id"],
                            "name": a["judge_name"],
                            "expertise": a["expertise"],
                            "status": ev["status"] if ev else "pending",
                            "is_locked": ev["is_locked"] if ev else False,
                            "total_score": ev["total_score"] if ev else None,
                            "version": ev["version"] if ev else None,
                        })
                    for t in teams:
                        assigned = by_team.get(t["id"], [])
                        t["assigned_judges"] = assigned
                        t["assigned_judge_ids"] = [j["id"] for j in assigned]
                        submitted_scores = [float(j["total_score"]) for j in assigned if j["status"] == "submitted" and j["total_score"] is not None]
                        t["average_score"] = round(sum(submitted_scores) / len(submitted_scores), 2) if submitted_scores else None
                        t["marked_count"] = sum(1 for j in assigned if j["status"] in ("submitted", "draft"))
                return teams
            finally:
                conn.close()

    def create_or_update_team(self, actor: Dict[str, Any], payload: Dict[str, Any], team_id: Optional[int] = None) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        name = str(payload.get("name", "")).strip()
        project_title = str(payload.get("project_title", "")).strip()
        if not name or not project_title:
            return 400, {"error": "Team name and project title are required."}
        track = str(payload.get("track", "General")).strip() or "General"
        description = str(payload.get("description", "")).strip()
        members = payload.get("members", [])
        if isinstance(members, str):
            members = [m.strip() for m in members.split(",") if m.strip()]
        booth = str(payload.get("booth_number", "A-01")).strip() or "A-01"
        repo_url = str(payload.get("repo_url", "")).strip()
        demo_url = str(payload.get("demo_url", "")).strip()

        with _DB_LOCK:
            conn = self._conn()
            try:
                if team_id:
                    existing = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
                    if not existing:
                        return 404, {"error": "Team not found."}
                    conn.execute(
                        """
                        UPDATE teams SET name=?, project_title=?, track=?, description=?,
                        members_json=?, booth_number=?, repo_url=?, demo_url=? WHERE id=?
                        """,
                        (name, project_title, track, description, json.dumps(members), booth, repo_url, demo_url, team_id),
                    )
                    _log_audit(conn, actor, "UPDATE_TEAM", "team", team_id, {"name": name})
                    tid = team_id
                else:
                    slug = "".join(ch for ch in name.upper() if ch.isalnum())[:6] or "TEAM"
                    qr_token = f"QR-{slug}-{secrets.token_hex(2).upper()}"
                    cur = conn.execute(
                        """
                        INSERT INTO teams (name, project_title, track, description, members_json, booth_number, repo_url, demo_url, qr_token, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (name, project_title, track, description, json.dumps(members), booth, repo_url, demo_url, qr_token, utc_now_iso()),
                    )
                    tid = cur.lastrowid
                    _log_audit(conn, actor, "CREATE_TEAM", "team", tid, {"name": name, "qr_token": qr_token})
                # Ensure any custom track added on a team is also included in event tracks
                ev_row = conn.execute("SELECT tracks_json FROM event_settings WHERE id = 1").fetchone()
                if ev_row:
                    ev_tracks = json.loads(ev_row["tracks_json"] or "[]")
                    if track not in ev_tracks:
                        ev_tracks.append(track)
                        conn.execute("UPDATE event_settings SET tracks_json = ? WHERE id = 1", (json.dumps(ev_tracks),))
                conn.commit()
                team = _row_to_team(conn.execute("SELECT * FROM teams WHERE id = ?", (tid,)).fetchone())
                return 200 if team_id else 201, {"team": team}
            finally:
                conn.close()

    def bulk_import_teams(self, actor: Dict[str, Any], items: List[Dict[str, Any]]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        created = []
        with _DB_LOCK:
            conn = self._conn()
            try:
                for item in items:
                    name = str(item.get("name", "")).strip()
                    project = str(item.get("project_title", "")).strip()
                    if not name or not project:
                        continue
                    track = str(item.get("track", "General")).strip() or "General"
                    desc = str(item.get("description", "")).strip()
                    members = item.get("members", [])
                    if isinstance(members, str):
                        members = [m.strip() for m in members.split(",") if m.strip()]
                    booth = str(item.get("booth_number", "TBD")).strip() or "TBD"
                    slug = "".join(ch for ch in name.upper() if ch.isalnum())[:6] or "TEAM"
                    qr_token = f"QR-{slug}-{secrets.token_hex(2).upper()}"
                    cur = conn.execute(
                        """
                        INSERT INTO teams (name, project_title, track, description, members_json, booth_number, repo_url, demo_url, qr_token, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, '', '', ?, ?)
                        """,
                        (name, project, track, desc, json.dumps(members), booth, qr_token, utc_now_iso()),
                    )
                    created.append(cur.lastrowid)
                _log_audit(conn, actor, "BULK_IMPORT_TEAMS", "team", "bulk", {"imported_count": len(created)})
                conn.commit()
                return 201, {"imported_count": len(created)}
            finally:
                conn.close()

    def delete_team(self, actor: Dict[str, Any], team_id: int) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                row = conn.execute("SELECT name FROM teams WHERE id = ?", (team_id,)).fetchone()
                if not row:
                    return 404, {"error": "Team not found."}
                conn.execute("DELETE FROM teams WHERE id = ?", (team_id,))
                _log_audit(conn, actor, "DELETE_TEAM", "team", team_id, {"name": row["name"]})
                conn.commit()
                return 200, {"deleted": True}
            finally:
                conn.close()

    def list_judges(self, actor: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                rows = conn.execute("SELECT id, name, email, expertise, avatar_color, assistants_json, created_at FROM users WHERE role='judge' ORDER BY id").fetchall()
                assign_rows = conn.execute(
                    """
                    SELECT a.judge_id, a.team_id, t.name AS team_name
                    FROM assignments a JOIN teams t ON t.id = a.team_id
                    """
                ).fetchall()
                eval_rows = conn.execute("SELECT judge_id, team_id, status, is_locked, total_score, version FROM evaluations").fetchall()

                eval_map = {
                    (e["judge_id"], e["team_id"]): {
                        "status": e["status"],
                        "is_locked": bool(e["is_locked"]),
                        "total_score": e["total_score"],
                        "version": e["version"],
                    }
                    for e in eval_rows
                }
                assigned_map: Dict[int, List[Dict[str, Any]]] = {}
                for a in assign_rows:
                    ev = eval_map.get((a["judge_id"], a["team_id"]))
                    assigned_map.setdefault(a["judge_id"], []).append({
                        "team_id": a["team_id"],
                        "team_name": a["team_name"],
                        "status": ev["status"] if ev else "pending",
                        "is_locked": ev["is_locked"] if ev else False,
                        "total_score": ev["total_score"] if ev else None,
                        "version": ev["version"] if ev else None,
                    })

                judges = []
                for r in rows:
                    assigned = assigned_map.get(r["id"], [])
                    done = sum(1 for x in assigned if x["status"] == "submitted")
                    draft_count = sum(1 for x in assigned if x["status"] == "draft")
                    judges.append({
                        "id": r["id"],
                        "name": r["name"],
                        "email": r["email"],
                        "expertise": r["expertise"],
                        "avatar_color": r["avatar_color"],
                        "assistants": json.loads(r["assistants_json"] or "[]"),
                        "assigned_teams": assigned,
                        "assigned_team_ids": [x["team_id"] for x in assigned],
                        "completed_count": done,
                        "draft_count": draft_count,
                        "marked_count": done + draft_count,
                        "total_assigned": len(assigned),
                    })
                return 200, {"judges": judges}
            finally:
                conn.close()

    def create_or_update_judge(self, actor: Dict[str, Any], payload: Dict[str, Any], judge_id: Optional[int] = None) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        name = str(payload.get("name", "")).strip()
        email = str(payload.get("email", "")).strip()
        expertise = str(payload.get("expertise", "")).strip()
        password = str(payload.get("password", ""))
        raw_assistants = payload.get("assistants")
        clean_assistants: Optional[List[str]] = None
        if raw_assistants is not None:
            clean_assistants = [str(a).strip() for a in raw_assistants if str(a).strip()][:2]
        if not name or not email:
            return 400, {"error": "Judge name and email are required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                if judge_id:
                    existing = conn.execute("SELECT * FROM users WHERE id=? AND role='judge'", (judge_id,)).fetchone()
                    if not existing:
                        return 404, {"error": "Judge not found."}
                    assistants_val = (
                        json.dumps(clean_assistants)
                        if clean_assistants is not None
                        else (existing["assistants_json"] or "[]")
                    )
                    if password:
                        conn.execute(
                            "UPDATE users SET name=?, email=?, expertise=?, password_hash=?, assistants_json=? WHERE id=?",
                            (name, email, expertise, hash_password(password), assistants_val, judge_id),
                        )
                    else:
                        conn.execute(
                            "UPDATE users SET name=?, email=?, expertise=?, assistants_json=? WHERE id=?",
                            (name, email, expertise, assistants_val, judge_id),
                        )
                    _log_audit(conn, actor, "UPDATE_JUDGE", "judge", judge_id, {"name": name})
                    jid = judge_id
                else:
                    dup = conn.execute("SELECT id FROM users WHERE LOWER(email)=LOWER(?)", (email,)).fetchone()
                    if dup:
                        return 409, {"error": "Email already registered."}
                    pwd = password or "judge123"
                    colors = ["#1A73E8", "#EA4335", "#34A853", "#FBBC04"]
                    color = colors[sum(ord(c) for c in email) % len(colors)]
                    assistants_val = json.dumps(clean_assistants or [])
                    cur = conn.execute(
                        "INSERT INTO users (name, email, password_hash, role, expertise, avatar_color, assistants_json, created_at) VALUES (?, ?, ?, 'judge', ?, ?, ?, ?)",
                        (name, email, hash_password(pwd), expertise, color, assistants_val, utc_now_iso()),
                    )
                    jid = cur.lastrowid
                    _log_audit(conn, actor, "CREATE_JUDGE", "judge", jid, {"name": name, "email": email})
                conn.commit()
                return 200 if judge_id else 201, {"judge_id": jid}
            finally:
                conn.close()

    def set_judge_assistants(self, actor: Dict[str, Any], judge_id: int, assistants: List[str]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        clean = [str(a).strip() for a in (assistants or []) if str(a).strip()][:2]
        with _DB_LOCK:
            conn = self._conn()
            try:
                judge = conn.execute("SELECT id, name FROM users WHERE id=? AND role='judge'", (judge_id,)).fetchone()
                if not judge:
                    return 404, {"error": "Judge not found."}
                conn.execute("UPDATE users SET assistants_json=? WHERE id=?", (json.dumps(clean), judge_id))
                _log_audit(conn, actor, "UPDATE_JUDGE_ASSISTANTS", "judge", judge_id, {"assistants": clean})
                conn.commit()
                return 200, {"judge_id": judge_id, "assistants": clean}
            finally:
                conn.close()

    def set_judge_assignments(
        self,
        actor: Dict[str, Any],
        judge_id: int,
        team_ids: Optional[List[int]] = None,
        team_names: Optional[List[str]] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                judge = conn.execute("SELECT id, name FROM users WHERE id=? AND role='judge'", (judge_id,)).fetchone()
                if not judge:
                    return 404, {"error": "Judge not found."}

                resolved_ids = {int(tid) for tid in (team_ids or [])}
                created_teams: List[str] = []
                now = utc_now_iso()

                if team_names is not None:
                    existing_rows = conn.execute("SELECT id, name FROM teams").fetchall()
                    by_name = {r["name"].strip().lower(): int(r["id"]) for r in existing_rows}
                    for raw_name in team_names:
                        tname = str(raw_name).strip()
                        if not tname:
                            continue
                        key = tname.lower()
                        if key in by_name:
                            resolved_ids.add(by_name[key])
                        else:
                            slug = "".join(ch for ch in tname.upper() if ch.isalnum())[:6] or "TEAM"
                            qr_token = f"QR-{slug}-{secrets.token_hex(2).upper()}"
                            cur = conn.execute(
                                """
                                INSERT INTO teams (name, project_title, track, description, members_json, booth_number, repo_url, demo_url, qr_token, created_at)
                                VALUES (?, ?, 'General', '', '[]', 'TBD', '', '', ?, ?)
                                """,
                                (tname, f"{tname} Project", qr_token, now),
                            )
                            new_tid = int(cur.lastrowid)
                            by_name[key] = new_tid
                            resolved_ids.add(new_tid)
                            created_teams.append(tname)

                conn.execute("DELETE FROM assignments WHERE judge_id = ?", (judge_id,))
                clean_ids = sorted(resolved_ids)
                for tid in clean_ids:
                    conn.execute(
                        "INSERT OR IGNORE INTO assignments (judge_id, team_id, assigned_at) VALUES (?, ?, ?)",
                        (judge_id, tid, now),
                    )
                _log_audit(
                    conn,
                    actor,
                    "ASSIGN_TEAMS_TO_JUDGE",
                    "judge",
                    judge_id,
                    {"judge_name": judge["name"], "team_ids": clean_ids, "created_teams": created_teams},
                )
                conn.commit()
                return 200, {"judge_id": judge_id, "team_ids": clean_ids, "created_teams": created_teams}
            finally:
                conn.close()

    def set_team_assignments(self, actor: Dict[str, Any], team_id: int, judge_ids: List[int]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                team = conn.execute("SELECT id, name FROM teams WHERE id=?", (team_id,)).fetchone()
                if not team:
                    return 404, {"error": "Team not found."}
                conn.execute("DELETE FROM assignments WHERE team_id = ?", (team_id,))
                now = utc_now_iso()
                clean_ids = sorted({int(jid) for jid in judge_ids})
                for jid in clean_ids:
                    conn.execute(
                        "INSERT OR IGNORE INTO assignments (judge_id, team_id, assigned_at) VALUES (?, ?, ?)",
                        (jid, team_id, now),
                    )
                _log_audit(
                    conn,
                    actor,
                    "ASSIGN_JUDGES_TO_TEAM",
                    "team",
                    team_id,
                    {"team_name": team["name"], "judge_ids": clean_ids},
                )
                conn.commit()
                return 200, {"team_id": team_id, "judge_ids": clean_ids}
            finally:
                conn.close()

    def get_judge_workspace(self, actor: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] not in ("judge", "admin"):
            return 403, {"error": "Judge or Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                if actor["role"] == "judge":
                    rows = conn.execute(
                        """
                        SELECT t.*, a.assigned_at
                        FROM teams t
                        JOIN assignments a ON a.team_id = t.id
                        WHERE a.judge_id = ?
                        ORDER BY t.id
                        """,
                        (actor["id"],),
                    ).fetchall()
                    eval_rows = conn.execute(
                        "SELECT * FROM evaluations WHERE judge_id = ?",
                        (actor["id"],),
                    ).fetchall()
                    eval_by_team = {e["team_id"]: _row_to_eval(e, judge_name=actor["name"]) for e in eval_rows}
                else:
                    rows = conn.execute("SELECT * FROM teams ORDER BY id").fetchall()
                    eval_by_team = {}

                assigned_teams = []
                for r in rows:
                    t = _row_to_team(r)
                    t["evaluation"] = eval_by_team.get(t["id"])
                    assigned_teams.append(t)
                return 200, {"teams": assigned_teams, "criteria": criteria}
            finally:
                conn.close()

    def resolve_qr(self, actor: Optional[Dict[str, Any]], token: str) -> Tuple[int, Dict[str, Any]]:
        with _DB_LOCK:
            conn = self._conn()
            try:
                row = conn.execute("SELECT * FROM teams WHERE UPPER(qr_token) = UPPER(?)", (token.strip(),)).fetchone()
                if not row:
                    return 404, {"error": f"No team matched QR code '{token}'."}
                team = _row_to_team(row)
                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                if not actor:
                    return 200, {"team": team, "criteria": criteria, "can_evaluate": False, "reason": "Sign in as an assigned judge to evaluate."}

                if actor["role"] == "admin":
                    return 200, {"team": team, "criteria": criteria, "can_evaluate": True, "is_admin_preview": True}

                if actor["role"] == "judge":
                    assigned = conn.execute(
                        "SELECT 1 FROM assignments WHERE judge_id = ? AND team_id = ?",
                        (actor["id"], team["id"]),
                    ).fetchone()
                    if not assigned:
                        return 403, {
                            "error": f"You are not assigned to evaluate {team['name']}. Ask an organizer to assign this team to you.",
                            "team": {"id": team["id"], "name": team["name"], "booth_number": team["booth_number"]},
                        }
                    ev_row = conn.execute(
                        "SELECT * FROM evaluations WHERE team_id = ? AND judge_id = ?",
                        (team["id"], actor["id"]),
                    ).fetchone()
                    return 200, {
                        "team": team,
                        "criteria": criteria,
                        "can_evaluate": True,
                        "evaluation": _row_to_eval(ev_row, judge_name=actor["name"]) if ev_row else None,
                    }
                return 403, {"error": "Only assigned judges can open evaluation marking sheets."}
            finally:
                conn.close()

    def submit_or_save_evaluation(self, actor: Dict[str, Any], payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "judge":
            return 403, {"error": "Only judges can submit evaluations."}
        team_id = int(payload.get("team_id", 0))
        action = str(payload.get("action", "draft")).lower()
        if action not in ("draft", "submit"):
            return 400, {"error": "Action must be 'draft' or 'submit'."}

        with _DB_LOCK:
            conn = self._conn()
            try:
                team = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
                if not team:
                    return 404, {"error": "Team not found."}
                assigned = conn.execute(
                    "SELECT 1 FROM assignments WHERE judge_id = ? AND team_id = ?",
                    (actor["id"], team_id),
                ).fetchone()
                if not assigned:
                    return 403, {"error": "Access denied: you are not assigned to evaluate this team."}

                existing = conn.execute(
                    "SELECT * FROM evaluations WHERE team_id = ? AND judge_id = ?",
                    (team_id, actor["id"]),
                ).fetchone()
                if existing and existing["is_locked"]:
                    return 403, {"error": "Evaluation is finalized and locked. Only the Admin can reopen it."}

                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                raw_scores = payload.get("scores", {}) or {}
                clean_scores: Dict[str, float] = {}
                for c in criteria:
                    cid = str(c["id"])
                    val = float(raw_scores.get(cid, 0.0) or 0.0)
                    max_s = float(c["max_score"]) or 100.0
                    clean_scores[cid] = round(max(0.0, min(val, max_s)), 2)

                total_score = calculate_weighted_score(clean_scores, criteria)
                crit_comments = payload.get("criterion_comments", {}) or {}
                overall_comment = str(payload.get("overall_comment", "")).strip()
                sig_name = str(payload.get("signature_name", "")).strip()
                sig_data = str(payload.get("signature_data", "")).strip()
                confirmed = bool(payload.get("confirmed", False))

                if action == "submit":
                    if not confirmed:
                        return 400, {"error": "Digital confirmation checkbox is required before final submission."}
                    if not sig_name and not sig_data:
                        return 400, {"error": "A digital signature (drawn or typed full name) is required to finalize."}
                    if not sig_name:
                        sig_name = actor["name"]

                now = utc_now_iso()
                status = "submitted" if action == "submit" else "draft"
                is_locked = 1 if action == "submit" else 0
                sig_hash = (
                    compute_signature_hash(team_id, actor["id"], clean_scores, total_score, sig_name, now)
                    if action == "submit"
                    else ""
                )

                if existing:
                    # If this evaluation was previously submitted and reopened, bump version on next final submit!
                    has_prior_versions = conn.execute(
                        "SELECT MAX(version) AS mv FROM evaluation_versions WHERE evaluation_id = ?",
                        (existing["id"],),
                    ).fetchone()["mv"]
                    next_version = (has_prior_versions + 1) if (has_prior_versions and action == "submit") else existing["version"]

                    conn.execute(
                        """
                        UPDATE evaluations SET
                            scores_json=?, criterion_comments_json=?, overall_comment=?, total_score=?,
                            status=?, is_locked=?, version=?, signature_name=?, signature_data=?,
                            signature_hash=?, submitted_at=?, updated_at=?
                        WHERE id=?
                        """,
                        (
                            json.dumps(clean_scores), json.dumps(crit_comments), overall_comment, total_score,
                            status, is_locked, next_version, sig_name, sig_data, sig_hash,
                            now if action == "submit" else existing["submitted_at"], now, existing["id"],
                        ),
                    )
                    eval_id = existing["id"]
                    version_num = next_version
                else:
                    version_num = 1
                    cur = conn.execute(
                        """
                        INSERT INTO evaluations (
                            team_id, judge_id, scores_json, criterion_comments_json, overall_comment,
                            total_score, status, is_locked, version, signature_name, signature_data,
                            signature_hash, submitted_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                        """,
                        (
                            team_id, actor["id"], json.dumps(clean_scores), json.dumps(crit_comments),
                            overall_comment, total_score, status, is_locked, sig_name, sig_data,
                            sig_hash, now if action == "submit" else None, now,
                        ),
                    )
                    eval_id = cur.lastrowid

                if action == "submit":
                    conn.execute(
                        """
                        INSERT INTO evaluation_versions (
                            evaluation_id, team_id, judge_id, version, scores_json,
                            criterion_comments_json, overall_comment, total_score,
                            signature_name, signature_data, signature_hash, submitted_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            eval_id, team_id, actor["id"], version_num, json.dumps(clean_scores),
                            json.dumps(crit_comments), overall_comment, total_score,
                            sig_name, sig_data, sig_hash, now,
                        ),
                    )
                    _log_audit(
                        conn, actor, "SUBMIT_EVALUATION", "evaluation", eval_id,
                        {"team_id": team_id, "team_name": team["name"], "total_score": total_score, "version": version_num, "signature_hash": sig_hash[:12]},
                    )
                else:
                    _log_audit(
                        conn, actor, "SAVE_DRAFT_EVALUATION", "evaluation", eval_id,
                        {"team_id": team_id, "team_name": team["name"], "total_score": total_score},
                    )
                conn.commit()
                saved = conn.execute("SELECT * FROM evaluations WHERE id = ?", (eval_id,)).fetchone()
                return 200, {"evaluation": _row_to_eval(saved, judge_name=actor["name"], team_name=team["name"])}
            finally:
                conn.close()

    def reopen_evaluation(self, actor: Dict[str, Any], eval_id: int, reason: str = "") -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Only Admin can reopen finalized evaluations."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                ev = conn.execute("SELECT * FROM evaluations WHERE id = ?", (eval_id,)).fetchone()
                if not ev:
                    return 404, {"error": "Evaluation not found."}
                now = utc_now_iso()
                conn.execute(
                    "UPDATE evaluations SET is_locked=0, status='draft', reopened_at=?, reopened_by=?, updated_at=? WHERE id=?",
                    (now, actor["id"], now, eval_id),
                )
                _log_audit(
                    conn, actor, "REOPEN_EVALUATION", "evaluation", eval_id,
                    {"team_id": ev["team_id"], "judge_id": ev["judge_id"], "previous_version": ev["version"], "reason": reason},
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM evaluations WHERE id = ?", (eval_id,)).fetchone()
                return 200, {"evaluation": _row_to_eval(updated)}
            finally:
                conn.close()

    def get_admin_dashboard(self, actor: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                event = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                teams = [_row_to_team(r) for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()]
                judges = conn.execute("SELECT id, name, email, expertise, avatar_color FROM users WHERE role='judge' ORDER BY id").fetchall()
                assignments = conn.execute("SELECT * FROM assignments").fetchall()
                eval_rows = conn.execute(
                    """
                    SELECT e.*, u.name AS judge_name, t.name AS team_name
                    FROM evaluations e
                    JOIN users u ON u.id = e.judge_id
                    JOIN teams t ON t.id = e.team_id
                    ORDER BY e.updated_at DESC
                    """
                ).fetchall()

                evals = [_row_to_eval(r, judge_name=r["judge_name"], team_name=r["team_name"]) for r in eval_rows]
                submitted_evals = [e for e in evals if e["status"] == "submitted"]
                draft_evals = [e for e in evals if e["status"] == "draft"]

                total_assigned = len(assignments)
                completed_count = len(submitted_evals)
                pending_count = max(0, total_assigned - completed_count)
                avg_project_score = (
                    round(sum(float(e["total_score"]) for e in submitted_evals) / len(submitted_evals), 2)
                    if submitted_evals else 0.0
                )

                # Judge-wise progress
                eval_status_map = {(e["judge_id"], e["team_id"]): e["status"] for e in evals}
                judge_progress = []
                for j in judges:
                    j_assigns = [a for a in assignments if a["judge_id"] == j["id"]]
                    j_done = sum(1 for a in j_assigns if eval_status_map.get((j["id"], a["team_id"])) == "submitted")
                    j_draft = sum(1 for a in j_assigns if eval_status_map.get((j["id"], a["team_id"])) == "draft")
                    total_j = len(j_assigns)
                    pct = round((j_done / total_j) * 100, 1) if total_j else 0.0
                    judge_progress.append({
                        "id": j["id"],
                        "name": j["name"],
                        "expertise": j["expertise"],
                        "avatar_color": j["avatar_color"],
                        "completed": j_done,
                        "draft": j_draft,
                        "pending": max(0, total_j - j_done),
                        "total_assigned": total_j,
                        "progress_pct": pct,
                    })

                rankings = compute_rankings(conn)
                top_teams = [r for r in rankings if r["average_score"] is not None][:5]
                anomalies = detect_global_anomalies(teams, criteria, submitted_evals)

                # Criteria average across all submitted evals
                criteria_avgs = []
                for c in criteria:
                    cid = str(c["id"])
                    max_s = float(c["max_score"]) or 100.0
                    if submitted_evals:
                        vals = [(float(e["scores"].get(cid, 0.0)) / max_s) * 100.0 for e in submitted_evals]
                        c_avg = round(sum(vals) / len(vals), 1)
                    else:
                        c_avg = 0.0
                    criteria_avgs.append({"name": c["name"], "weight": c["weight"], "avg_pct": c_avg})

                return 200, {
                    "event": event,
                    "kpis": {
                        "total_teams": len(teams),
                        "total_judges": len(judges),
                        "total_assignments": total_assigned,
                        "evaluations_completed": completed_count,
                        "evaluations_pending": pending_count,
                        "evaluations_draft": len(draft_evals),
                        "average_project_score": avg_project_score,
                        "anomaly_count": len(anomalies),
                    },
                    "top_teams": top_teams,
                    "judge_progress": judge_progress,
                    "criteria_averages": criteria_avgs,
                    "anomalies": anomalies,
                    "recent_evaluations": evals[:10],
                }
            finally:
                conn.close()

    def get_monitoring_data(self, actor: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] != "admin":
            return 403, {"error": "Admin access required."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                eval_rows = conn.execute(
                    """
                    SELECT e.*, u.name AS judge_name, t.name AS team_name, t.qr_token
                    FROM evaluations e
                    JOIN users u ON u.id = e.judge_id
                    JOIN teams t ON t.id = e.team_id
                    ORDER BY e.updated_at DESC
                    """
                ).fetchall()
                evals = []
                for r in eval_rows:
                    ev = _row_to_eval(r, judge_name=r["judge_name"], team_name=r["team_name"])
                    ev["qr_token"] = r["qr_token"]
                    versions = conn.execute(
                        "SELECT * FROM evaluation_versions WHERE evaluation_id = ? ORDER BY version DESC",
                        (ev["id"],),
                    ).fetchall()
                    ev["versions"] = [
                        {
                            "version": v["version"],
                            "total_score": v["total_score"],
                            "scores": json.loads(v["scores_json"]),
                            "overall_comment": v["overall_comment"],
                            "signature_name": v["signature_name"],
                            "signature_hash": v["signature_hash"],
                            "submitted_at": v["submitted_at"],
                        }
                        for v in versions
                    ]
                    evals.append(ev)

                # Also list pending assignments without an evaluation record yet
                pending_rows = conn.execute(
                    """
                    SELECT a.judge_id, a.team_id, a.assigned_at, u.name AS judge_name, t.name AS team_name
                    FROM assignments a
                    JOIN users u ON u.id = a.judge_id
                    JOIN teams t ON t.id = a.team_id
                    LEFT JOIN evaluations e ON e.judge_id = a.judge_id AND e.team_id = a.team_id
                    WHERE e.id IS NULL
                    ORDER BY t.id, u.name
                    """
                ).fetchall()
                pending = [dict(r) for r in pending_rows]

                logs = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 100").fetchall()
                audit_logs = [
                    {
                        "id": l["id"],
                        "actor_name": l["actor_name"],
                        "actor_role": l["actor_role"],
                        "action": l["action"],
                        "target_type": l["target_type"],
                        "target_id": l["target_id"],
                        "details": json.loads(l["details_json"]),
                        "created_at": l["created_at"],
                    }
                    for l in logs
                ]
                return 200, {"evaluations": evals, "pending_assignments": pending, "audit_logs": audit_logs}
            finally:
                conn.close()

    def get_leaderboard(self, actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        with _DB_LOCK:
            conn = self._conn()
            try:
                event = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                is_admin = bool(actor and actor["role"] == "admin")
                if not event["leaderboard_published"] and not is_admin:
                    return {
                        "published": False,
                        "event": event,
                        "rankings": [],
                        "domain_rankings": [],
                        "message": "The official leaderboard is awaiting organizer approval and publication.",
                    }
                rankings = compute_rankings(conn)
                domain_rankings = compute_domain_rankings(rankings)
                return {
                    "published": event["leaderboard_published"],
                    "published_at": event["published_at"],
                    "event": event,
                    "rankings": rankings,
                    "domain_rankings": domain_rankings,
                }
            finally:
                conn.close()

    def _build_leaderboard_export_table(
        self, actor: Optional[Dict[str, Any]], domain_filter: Optional[str] = None
    ) -> Tuple[int, Any]:
        lb = self.get_leaderboard(actor)
        if not lb.get("published") and not (actor and actor["role"] == "admin"):
            return 403, {"error": "The official leaderboard has not been published by the organizer yet."}

        domain_groups = lb.get("domain_rankings") or []
        if domain_filter and domain_filter != "ALL":
            domain_groups = [g for g in domain_groups if g["domain"] == domain_filter]

        # Collect ordered unique judge names who gave marks (plus all registered judges in DB)
        with _DB_LOCK:
            conn = self._conn()
            try:
                judge_rows = conn.execute("SELECT name FROM users WHERE role='judge' ORDER BY id").fetchall()
                judge_names = [r["name"] for r in judge_rows]
            finally:
                conn.close()

        seen_judges = set(judge_names)
        for g in domain_groups:
            for t in g["teams"]:
                for js in t.get("judge_scores", []):
                    jn = js["judge_name"]
                    if jn not in seen_judges:
                        seen_judges.add(jn)
                        judge_names.append(jn)

        headers = [
            "Domain Rank",
            "Overall Rank",
            "Domain / Track",
            "Team Name",
            "Project Title",
            *[f"Judge: {jn}" for jn in judge_names],
            "Judge Marks Breakdown",
            "Judges Marked",
            "Final Average Score",
            "Status",
        ]

        rows: List[List[Any]] = []
        for g in domain_groups:
            for t in g["teams"]:
                score_by_judge = {js["judge_name"]: js["score"] for js in t.get("judge_scores", [])}
                breakdown = " | ".join(f"{js['judge_name']}: {js['score']}" for js in t.get("judge_scores", []))
                rows.append([
                    t["domain_rank"] if t.get("domain_rank") is not None else "Pending",
                    t["rank"] if t.get("rank") is not None else "Pending",
                    t["track"],
                    t["team_name"],
                    t["project_title"],
                    *[score_by_judge.get(jn, "") for jn in judge_names],
                    breakdown or "Awaiting marks",
                    f"{t['evaluations_count']}/{t.get('assigned_judges_count', t['evaluations_count'])}",
                    t["average_score"] if t["average_score"] is not None else "",
                    "Marked" if t["average_score"] is not None else "Pending",
                ])

        summary_headers = [
            "Domain / Track",
            "Top Team",
            "Top Score",
            "Domain Average",
            "Evaluated Teams",
            "Total Teams",
        ]
        summary_rows = [
            [
                g["domain"],
                g["top_team"] or "Pending",
                g["top_score"] if g["top_score"] is not None else "",
                g["domain_average"] if g["domain_average"] is not None else "",
                g["evaluated_teams"],
                g["total_teams"],
            ]
            for g in domain_groups
        ]
        return 200, (headers, rows, summary_headers, summary_rows)

    def export_leaderboard_excel(
        self, actor: Optional[Dict[str, Any]], domain_filter: Optional[str] = None
    ) -> Tuple[int, Any]:
        code, res = self._build_leaderboard_export_table(actor, domain_filter)
        if code != 200:
            return code, res
        headers, rows, summary_headers, summary_rows = res
        xlsx_bytes = build_xlsx([
            ("Leaderboard", headers, rows),
            ("Domain Summary", summary_headers, summary_rows),
        ])
        return 200, xlsx_bytes

    def export_leaderboard_csv(
        self, actor: Optional[Dict[str, Any]], domain_filter: Optional[str] = None
    ) -> Tuple[int, Any]:
        code, res = self._build_leaderboard_export_table(actor, domain_filter)
        if code != 200:
            return code, res
        headers, rows, _, _ = res
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        writer.writerows(rows)
        return 200, buf.getvalue()

    def get_team_feedback_report(self, team_id: int) -> Tuple[int, Dict[str, Any]]:
        with _DB_LOCK:
            conn = self._conn()
            try:
                team_row = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
                if not team_row:
                    return 404, {"error": "Team not found."}
                team = _row_to_team(team_row)
                event = _row_to_event(conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone())
                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                eval_rows = conn.execute(
                    """
                    SELECT e.*, u.name AS judge_name
                    FROM evaluations e JOIN users u ON u.id = e.judge_id
                    WHERE e.team_id = ?
                    ORDER BY e.submitted_at
                    """,
                    (team_id,),
                ).fetchall()
                evals = [_row_to_eval(r, judge_name=r["judge_name"]) for r in eval_rows]

                all_sub = conn.execute("SELECT total_score FROM evaluations WHERE status='submitted'").fetchall()
                event_avg = round(sum(float(r["total_score"]) for r in all_sub) / len(all_sub), 2) if all_sub else 0.0

                report = analyze_team_evaluations(team, criteria, evals, event_avg_score=event_avg)
                return 200, {"event": event, "team": team, "criteria": criteria, "report": report}
            finally:
                conn.close()

    def get_analytics(self, actor: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if actor["role"] not in ("admin", "judge"):
            return 403, {"error": "Access denied."}
        with _DB_LOCK:
            conn = self._conn()
            try:
                criteria = [dict(r) for r in conn.execute("SELECT * FROM criteria ORDER BY sort_order, id").fetchall()]
                teams = [_row_to_team(r) for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()]
                eval_rows = conn.execute(
                    """
                    SELECT e.*, u.name AS judge_name, t.name AS team_name, t.track
                    FROM evaluations e
                    JOIN users u ON u.id = e.judge_id
                    JOIN teams t ON t.id = e.team_id
                    WHERE e.status = 'submitted'
                    """
                ).fetchall()
                evals = []
                for r in eval_rows:
                    ev = _row_to_eval(r, judge_name=r["judge_name"], team_name=r["team_name"])
                    ev["track"] = r["track"]
                    evals.append(ev)

                # Score distribution buckets
                buckets = {"90-100": 0, "80-89": 0, "70-79": 0, "60-69": 0, "<60": 0}
                for e in evals:
                    s = float(e["total_score"])
                    if s >= 90:
                        buckets["90-100"] += 1
                    elif s >= 80:
                        buckets["80-89"] += 1
                    elif s >= 70:
                        buckets["70-79"] += 1
                    elif s >= 60:
                        buckets["60-69"] += 1
                    else:
                        buckets["<60"] += 1

                # Track averages
                track_scores: Dict[str, List[float]] = {}
                for e in evals:
                    track_scores.setdefault(e["track"], []).append(float(e["total_score"]))
                track_stats = [
                    {"track": tr, "avg_score": round(sum(vals) / len(vals), 2), "eval_count": len(vals)}
                    for tr, vals in track_scores.items()
                ]

                # Judge scoring behavior
                judge_scores: Dict[str, List[float]] = {}
                for e in evals:
                    judge_scores.setdefault(e["judge_name"], []).append(float(e["total_score"]))
                judge_stats = [
                    {
                        "judge_name": jn,
                        "avg_score": round(sum(vals) / len(vals), 2),
                        "min_score": round(min(vals), 2),
                        "max_score": round(max(vals), 2),
                        "count": len(vals),
                    }
                    for jn, vals in judge_scores.items()
                ]

                anomalies = detect_global_anomalies(teams, criteria, evals)
                rankings = compute_rankings(conn)
                return 200, {
                    "score_distribution": buckets,
                    "track_stats": track_stats,
                    "judge_stats": judge_stats,
                    "anomalies": anomalies,
                    "team_scores": [
                        {"team_name": r["team_name"], "average_score": r["average_score"]}
                        for r in rankings if r["average_score"] is not None
                    ],
                }
            finally:
                conn.close()


def make_handler(app: HackathonApp):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep server stdout clean and concise
            sys.stdout.write(f"[{utc_now_iso()}] {self.address_string()} - {format % args}\n")

        def _send_json(self, code: int, payload: Any) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, code: int, content: str, content_type: str = "text/plain; charset=utf-8") -> None:
            body = content.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _current_user(self) -> Optional[Dict[str, Any]]:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                return app.authenticate(auth[7:].strip())
            return None

        def _serve_static(self, rel_path: str) -> None:
            clean = rel_path.split("?", 1)[0].lstrip("/")
            if not clean:
                clean = "index.html"
            target = (STATIC_DIR / clean).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                target = STATIC_DIR / "index.html"
            data = target.read_bytes()
            ctype, _ = mimetypes.guess_type(str(target))
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            user = self._current_user()

            try:
                if path == "/api/health":
                    self._send_json(200, {"status": "ok", "time": utc_now_iso()})
                    return

                if path == "/api/overview":
                    self._send_json(200, app.get_public_overview())
                    return

                if path == "/api/auth/me":
                    if not user:
                        self._send_json(401, {"error": "Not authenticated."})
                        return
                    self._send_json(200, {"user": user})
                    return

                if path == "/api/teams":
                    self._send_json(200, {"teams": app.list_teams(user)})
                    return

                if path.startswith("/api/qr/svg/"):
                    token = urllib.parse.unquote(path[len("/api/qr/svg/"):])
                    host = self.headers.get("Host", "localhost:8000")
                    scheme = "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
                    payload_url = f"{scheme}://{host}/#/scan?qr={urllib.parse.quote(token)}"
                    svg = generate_qr_svg(payload_url, size_px=240, accent="#1A73E8")
                    self._send_text(200, svg, "image/svg+xml; charset=utf-8")
                    return

                if path == "/api/qr/resolve":
                    token = query.get("token", [""])[0]
                    code, res = app.resolve_qr(user, token)
                    self._send_json(code, res)
                    return

                if path == "/api/judge/workspace":
                    if not user:
                        self._send_json(401, {"error": "Authentication required."})
                        return
                    code, res = app.get_judge_workspace(user)
                    self._send_json(code, res)
                    return

                if path == "/api/admin/dashboard":
                    if not user:
                        self._send_json(401, {"error": "Authentication required."})
                        return
                    code, res = app.get_admin_dashboard(user)
                    self._send_json(code, res)
                    return

                if path == "/api/admin/judges":
                    if not user:
                        self._send_json(401, {"error": "Authentication required."})
                        return
                    code, res = app.list_judges(user)
                    self._send_json(code, res)
                    return

                if path == "/api/admin/monitoring":
                    if not user:
                        self._send_json(401, {"error": "Authentication required."})
                        return
                    code, res = app.get_monitoring_data(user)
                    self._send_json(code, res)
                    return

                if path == "/api/leaderboard":
                    self._send_json(200, app.get_leaderboard(user))
                    return

                if path == "/api/leaderboard/export.xlsx":
                    domain = query.get("domain", ["ALL"])[0]
                    code, payload = app.export_leaderboard_excel(user, domain_filter=domain)
                    if code != 200:
                        self._send_json(code, payload)
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                    self.send_header("Content-Disposition", 'attachment; filename="hackathon_leaderboard.xlsx"')
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(payload)
                    return

                if path == "/api/leaderboard/export.csv":
                    domain = query.get("domain", ["ALL"])[0]
                    code, payload = app.export_leaderboard_csv(user, domain_filter=domain)
                    if code != 200:
                        self._send_json(code, payload)
                        return
                    data_bytes = payload.encode("utf-8-sig")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header("Content-Disposition", 'attachment; filename="hackathon_leaderboard.csv"')
                    self.send_header("Content-Length", str(len(data_bytes)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data_bytes)
                    return

                if path == "/api/analytics":
                    if not user:
                        self._send_json(401, {"error": "Authentication required."})
                        return
                    code, res = app.get_analytics(user)
                    self._send_json(code, res)
                    return

                if path.startswith("/api/reports/team/"):
                    tid = int(path[len("/api/reports/team/"):])
                    code, res = app.get_team_feedback_report(tid)
                    self._send_json(code, res)
                    return

                self._serve_static(path)
            except Exception as exc:
                self._send_json(500, {"error": f"Server error: {exc}"})

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            user = self._current_user()
            try:
                body = self._read_json()

                if path == "/api/auth/login":
                    code, res = app.login(str(body.get("email", "")), str(body.get("password", "")))
                    self._send_json(code, res)
                    return

                if path == "/api/auth/register":
                    code, res = app.register(body)
                    self._send_json(code, res)
                    return

                if path == "/api/auth/logout":
                    auth = self.headers.get("Authorization", "")
                    if auth.startswith("Bearer "):
                        tok = auth[7:].strip()
                        with _DB_LOCK:
                            c = app._conn()
                            c.execute("DELETE FROM sessions WHERE token = ?", (tok,))
                            c.commit()
                            c.close()
                    self._send_json(200, {"ok": True})
                    return

                if not user:
                    self._send_json(401, {"error": "Authentication required."})
                    return

                if path == "/api/admin/teams":
                    code, res = app.create_or_update_team(user, body)
                    self._send_json(code, res)
                    return

                if path == "/api/admin/teams/import":
                    code, res = app.bulk_import_teams(user, body.get("teams", []))
                    self._send_json(code, res)
                    return

                if path == "/api/admin/judges":
                    code, res = app.create_or_update_judge(user, body)
                    self._send_json(code, res)
                    return

                if path == "/api/admin/leaderboard/publish":
                    code, res = app.toggle_leaderboard_publish(user, bool(body.get("published", True)))
                    self._send_json(code, res)
                    return

                if path == "/api/evaluations":
                    code, res = app.submit_or_save_evaluation(user, body)
                    self._send_json(code, res)
                    return

                if path.startswith("/api/admin/evaluations/") and path.endswith("/reopen"):
                    eid = int(path[len("/api/admin/evaluations/"):-len("/reopen")])
                    code, res = app.reopen_evaluation(user, eid, str(body.get("reason", "")))
                    self._send_json(code, res)
                    return

                self._send_json(404, {"error": "Endpoint not found."})
            except Exception as exc:
                self._send_json(400, {"error": f"Request error: {exc}"})

        def do_PUT(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            user = self._current_user()
            if not user:
                self._send_json(401, {"error": "Authentication required."})
                return
            try:
                body = self._read_json()
                if path == "/api/admin/event":
                    code, res = app.update_event(user, body)
                    self._send_json(code, res)
                    return

                if path == "/api/admin/criteria":
                    code, res = app.save_criteria(user, body.get("criteria", []))
                    self._send_json(code, res)
                    return

                if path.startswith("/api/admin/teams/") and path.endswith("/assignments"):
                    tid = int(path[len("/api/admin/teams/"):-len("/assignments")])
                    code, res = app.set_team_assignments(user, tid, body.get("judge_ids", []))
                    self._send_json(code, res)
                    return

                if path.startswith("/api/admin/teams/"):
                    tid = int(path[len("/api/admin/teams/"):])
                    code, res = app.create_or_update_team(user, body, team_id=tid)
                    self._send_json(code, res)
                    return

                if path.startswith("/api/admin/judges/") and path.endswith("/assistants"):
                    jid = int(path[len("/api/admin/judges/"):-len("/assistants")])
                    code, res = app.set_judge_assistants(user, jid, body.get("assistants", []))
                    self._send_json(code, res)
                    return

                if path.startswith("/api/admin/judges/") and path.endswith("/assignments"):
                    jid = int(path[len("/api/admin/judges/"):-len("/assignments")])
                    code, res = app.set_judge_assignments(
                        user,
                        jid,
                        team_ids=body.get("team_ids"),
                        team_names=body.get("team_names"),
                    )
                    self._send_json(code, res)
                    return

                if path.startswith("/api/admin/judges/"):
                    jid = int(path[len("/api/admin/judges/"):])
                    code, res = app.create_or_update_judge(user, body, judge_id=jid)
                    self._send_json(code, res)
                    return

                self._send_json(404, {"error": "Endpoint not found."})
            except Exception as exc:
                self._send_json(400, {"error": f"Request error: {exc}"})

        def do_DELETE(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            user = self._current_user()
            if not user:
                self._send_json(401, {"error": "Authentication required."})
                return
            try:
                if path.startswith("/api/admin/teams/"):
                    tid = int(path[len("/api/admin/teams/"):])
                    code, res = app.delete_team(user, tid)
                    self._send_json(code, res)
                    return
                self._send_json(404, {"error": "Endpoint not found."})
            except Exception as exc:
                self._send_json(400, {"error": f"Request error: {exc}"})

    return Handler


def run_server(port: int = 8000) -> None:
    app = HackathonApp(DEFAULT_DB_PATH)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    print(f"Hackathon Judging Platform running on http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    p = int(os.environ.get("PORT", "8000"))
    run_server(p)
