"""AI-Powered Evaluation Assistance Engine.

Provides multi-judge feedback synthesis, strengths/weaknesses extraction,
inter-rater score divergence/anomaly detection, and structured team performance reports.
Strictly assistive: never decides winners autonomously.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List


_POSITIVE_TERMS = {
    "innovative", "novel", "creative", "original", "clean", "scalable", "polished",
    "impressive", "fast", "accurate", "intuitive", "practical", "viable", "clear",
    "confident", "impactful", "useful", "strong", "solid", "robust", "seamless",
    "accessible", "well-structured", "feasible", "promising", "compelling",
}

_IMPROVEMENT_TERMS = {
    "missing", "unclear", "latency", "slow", "incomplete", "prototype", "hardcoded",
    "limited", "complex", "edge", "security", "testing", "monetization", "cost",
    "scalability", "polish", "rush", "rushed", "documentation", "validation", "needs",
    "improve", "weak", "buggy", "narrow", "ambitious", "untested",
}


def _extract_phrases(texts: List[str], vocab: set[str]) -> List[str]:
    counts: Counter[str] = Counter()
    for text in texts:
        words = re.findall(r"[a-zA-Z-]+", text.lower())
        for w in words:
            if w in vocab:
                counts[w] += 1
    return [word for word, _ in counts.most_common(5)]


def analyze_team_evaluations(
    team: Dict[str, Any],
    criteria: List[Dict[str, Any]],
    evaluations: List[Dict[str, Any]],
    event_avg_score: float = 0.0,
) -> Dict[str, Any]:
    """Produce AI synthesis, divergence flags, strengths/weaknesses, and performance report."""
    submitted = [e for e in evaluations if e.get("status") == "submitted"]
    policy_notice = (
        "AI Assistance Policy: Insights are generated to assist human judges and "
        "organizers with synthesis and variance detection. AI never independently decides winners."
    )

    if not submitted:
        return {
            "team_id": team["id"],
            "team_name": team["name"],
            "submitted_count": 0,
            "average_score": None,
            "summary": "Awaiting submitted judge evaluations before AI synthesis can run.",
            "strengths": [],
            "weaknesses": [],
            "anomalies": [],
            "has_divergence_alert": False,
            "criterion_breakdown": [],
            "report_sections": {
                "executive_overview": "No finalized judge evaluations are available yet for this team.",
                "recommendations": ["Follow up with assigned judges to complete their signed marking sheets."],
            },
            "policy_notice": policy_notice,
        }

    total_scores = [float(e["total_score"]) for e in submitted]
    avg_total = round(sum(total_scores) / len(total_scores), 2)
    min_total = min(total_scores)
    max_total = max(total_scores)
    spread = round(max_total - min_total, 2)
    variance = sum((s - avg_total) ** 2 for s in total_scores) / len(total_scores)
    std_dev = round(math.sqrt(variance), 2)

    # Criterion-level breakdown (normalized to 0-100%)
    crit_stats: List[Dict[str, Any]] = []
    for c in criteria:
        cid = str(c["id"])
        max_pts = float(c["max_score"]) or 100.0
        raw_vals: List[float] = []
        pct_vals: List[float] = []
        judge_entries: List[Dict[str, Any]] = []
        for ev in submitted:
            scores_map = ev.get("scores", {})
            val = float(scores_map.get(cid, 0.0))
            pct = (val / max_pts) * 100.0
            raw_vals.append(val)
            pct_vals.append(pct)
            judge_entries.append({
                "judge_name": ev.get("judge_name", "Judge"),
                "score": val,
                "pct": round(pct, 1),
            })
        c_avg_raw = round(sum(raw_vals) / len(raw_vals), 2)
        c_avg_pct = round(sum(pct_vals) / len(pct_vals), 1)
        c_spread_pct = round(max(pct_vals) - min(pct_vals), 1) if len(pct_vals) > 1 else 0.0
        crit_stats.append({
            "criterion_id": c["id"],
            "name": c["name"],
            "weight": c["weight"],
            "max_score": c["max_score"],
            "avg_raw": c_avg_raw,
            "avg_pct": c_avg_pct,
            "spread_pct": c_spread_pct,
            "judge_entries": judge_entries,
        })

    sorted_by_pct = sorted(crit_stats, key=lambda x: x["avg_pct"], reverse=True)
    comments = [str(e.get("overall_comment", "")).strip() for e in submitted if e.get("overall_comment")]
    for e in submitted:
        c_notes = e.get("criterion_comments") or {}
        if isinstance(c_notes, dict):
            comments.extend(str(v).strip() for v in c_notes.values() if v)

    pos_keywords = _extract_phrases(comments, _POSITIVE_TERMS)
    imp_keywords = _extract_phrases(comments, _IMPROVEMENT_TERMS)

    strengths: List[str] = []
    for cs in sorted_by_pct[:2]:
        if cs["avg_pct"] >= 70:
            strengths.append(
                f"High performance in {cs['name']} ({cs['avg_pct']}% average across {len(submitted)} judge(s))."
            )
    if pos_keywords:
        strengths.append(
            f"Judges consistently highlighted: {', '.join(pos_keywords)}."
        )
    if not strengths and sorted_by_pct:
        top = sorted_by_pct[0]
        strengths.append(f"Relative strength in {top['name']} ({top['avg_pct']}%).")

    weaknesses: List[str] = []
    for cs in reversed(sorted_by_pct[-2:]):
        if cs["avg_pct"] < 78:
            weaknesses.append(
                f"Room to strengthen {cs['name']} ({cs['avg_pct']}% average; weight {cs['weight']}%)."
            )
    if imp_keywords:
        weaknesses.append(
            f"Recurring improvement themes noted by judges: {', '.join(imp_keywords)}."
        )
    if not weaknesses and sorted_by_pct:
        low = sorted_by_pct[-1]
        weaknesses.append(f"Lowest relative criterion was {low['name']} ({low['avg_pct']}%), though still solid.")

    # Anomaly & divergence detection
    anomalies: List[Dict[str, Any]] = []
    if len(submitted) >= 2:
        if spread >= 15.0 or std_dev >= 8.5:
            high_ev = max(submitted, key=lambda x: float(x["total_score"]))
            low_ev = min(submitted, key=lambda x: float(x["total_score"]))
            anomalies.append({
                "type": "total_score_divergence",
                "severity": "high" if spread >= 22 else "medium",
                "message": (
                    f"Unusual overall score gap of {spread} pts "
                    f"({high_ev.get('judge_name')} scored {high_ev['total_score']} vs "
                    f"{low_ev.get('judge_name')} scored {low_ev['total_score']}; σ={std_dev})."
                ),
            })
        for cs in crit_stats:
            if cs["spread_pct"] >= 25.0:
                hi = max(cs["judge_entries"], key=lambda x: x["pct"])
                lo = min(cs["judge_entries"], key=lambda x: x["pct"])
                anomalies.append({
                    "type": "criterion_divergence",
                    "severity": "medium",
                    "criterion": cs["name"],
                    "message": (
                        f"'{cs['name']}' varied by {cs['spread_pct']}% "
                        f"({hi['judge_name']}: {hi['pct']}% vs {lo['judge_name']}: {lo['pct']}%)."
                    ),
                })

    delta_vs_event = round(avg_total - event_avg_score, 2) if event_avg_score else 0.0
    standing_phrase = (
        f"performing {abs(delta_vs_event)} pts {'above' if delta_vs_event >= 0 else 'below'} "
        f"the current event mean ({event_avg_score})"
        if event_avg_score
        else f"averaging {avg_total} pts"
    )
    top_crit_name = sorted_by_pct[0]["name"] if sorted_by_pct else "overall execution"
    low_crit_name = sorted_by_pct[-1]["name"] if sorted_by_pct else "polish"

    summary = (
        f"Across {len(submitted)} finalized judge evaluation(s), {team['name']} achieved an average "
        f"weighted score of {avg_total}/100 ({standing_phrase}). Judges rated {top_crit_name} highest, "
        f"while {low_crit_name} represents the primary opportunity for refinement."
    )
    if anomalies:
        summary += f" Note: {len(anomalies)} inter-judge scoring divergence alert(s) flagged for organizer review."

    recommendations = [
        f"Prioritize post-hackathon iteration on {low_crit_name} to boost overall readiness.",
    ]
    if anomalies:
        recommendations.append(
            "Organizer calibration recommended: review flagged judge score divergence before finalizing awards."
        )
    else:
        recommendations.append(
            f"Judge consensus is strong (spread {spread} pts, σ={std_dev}), indicating reliable evaluation."
        )

    return {
        "team_id": team["id"],
        "team_name": team["name"],
        "project_title": team.get("project_title", ""),
        "track": team.get("track", ""),
        "submitted_count": len(submitted),
        "average_score": avg_total,
        "min_score": round(min_total, 2),
        "max_score": round(max_total, 2),
        "spread": spread,
        "std_dev": std_dev,
        "summary": summary,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "anomalies": anomalies,
        "has_divergence_alert": len(anomalies) > 0,
        "criterion_breakdown": crit_stats,
        "judge_feedbacks": [
            {
                "judge_name": e.get("judge_name"),
                "total_score": e.get("total_score"),
                "comment": e.get("overall_comment", ""),
                "submitted_at": e.get("submitted_at"),
                "version": e.get("version", 1),
            }
            for e in submitted
        ],
        "report_sections": {
            "executive_overview": summary,
            "recommendations": recommendations,
        },
        "policy_notice": policy_notice,
    }


def detect_global_anomalies(
    teams: List[Dict[str, Any]],
    criteria: List[Dict[str, Any]],
    evaluations: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Scan all teams and return sorted inter-judge divergence alerts for the admin dashboard."""
    alerts: List[Dict[str, Any]] = []
    by_team: Dict[int, List[Dict[str, Any]]] = {}
    for ev in evaluations:
        if ev.get("status") == "submitted":
            by_team.setdefault(int(ev["team_id"]), []).append(ev)

    for team in teams:
        evs = by_team.get(int(team["id"]), [])
        if len(evs) < 2:
            continue
        analysis = analyze_team_evaluations(team, criteria, evs)
        for anom in analysis["anomalies"]:
            alerts.append({
                "team_id": team["id"],
                "team_name": team["name"],
                "project_title": team.get("project_title", ""),
                **anom,
            })
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    alerts.sort(key=lambda a: severity_rank.get(a.get("severity", "low"), 2))
    return alerts
