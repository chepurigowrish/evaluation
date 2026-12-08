import tempfile
import unittest
from pathlib import Path

from qr_util import generate_qr_matrix, generate_qr_svg
from server import HackathonApp, calculate_weighted_score


class HackathonPlatformTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_hackathon.db"
        self.app = HackathonApp(self.db_path)

        _, admin_login = self.app.login("admin@hackathon.dev", "admin123")
        self.admin = admin_login["user"]
        _, marcus_login = self.app.login("marcus@hackathon.dev", "judge123")
        self.marcus = marcus_login["user"]
        _, priya_login = self.app.login("priya@hackathon.dev", "judge123")
        self.priya = priya_login["user"]

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_default_criteria_and_admin_edit(self) -> None:
        ov = self.app.get_public_overview()
        crit_names = [c["name"] for c in ov["criteria"]]
        for required in [
            "Innovation",
            "Technical Implementation",
            "Problem Identification",
            "Practical Feasibility",
            "Presentation",
            "Impact / Usefulness",
        ]:
            self.assertIn(required, crit_names)

        code, res = self.app.update_event(self.admin, {"name": "Custom Gemini Hack 2026"})
        self.assertEqual(code, 200)
        self.assertEqual(res["event"]["name"], "Custom Gemini Hack 2026")

        # Non-admin cannot edit event
        code_forbidden, _ = self.app.update_event(self.marcus, {"name": "Hacked"})
        self.assertEqual(code_forbidden, 403)

    def test_judge_sees_only_assigned_teams_and_qr_enforces_assignment(self) -> None:
        marcus_teams = self.app.list_teams(self.marcus)
        marcus_names = {t["name"] for t in marcus_teams}
        # Seed: Marcus is assigned to teams 1, 2, 4, 5 (NOT team 3 SignBridge 3D or team 6 CodeTutor Live)
        self.assertIn("NeuralMed AI", marcus_names)
        self.assertNotIn("SignBridge 3D", marcus_names)

        code_denied, _ = self.app.resolve_qr(self.marcus, "QR-SIGN-03")
        self.assertEqual(code_denied, 403)

        code_ok, qr_ok = self.app.resolve_qr(self.marcus, "QR-FINGUARD-04")
        self.assertEqual(code_ok, 200)
        self.assertTrue(qr_ok["can_evaluate"])

    def test_average_score_calculation_and_weighted_criteria(self) -> None:
        # EcoGrid Pulse (team 2) has seeded scores 85, 90, 80 -> average 85.0
        lb_admin = self.app.get_leaderboard(self.admin)
        ecogrid = next(r for r in lb_admin["rankings"] if r["team_name"] == "EcoGrid Pulse")
        self.assertEqual(ecogrid["average_score"], 85.0)
        self.assertEqual(ecogrid["evaluations_count"], 3)

        # Weighted score calculation check
        sample_criteria = [
            {"id": 1, "weight": 60, "max_score": 100},
            {"id": 2, "weight": 40, "max_score": 100},
        ]
        weighted = calculate_weighted_score({"1": 90, "2": 80}, sample_criteria)
        self.assertEqual(weighted, 86.0)

    def test_lock_reopen_versioning_and_audit_logs(self) -> None:
        # Marcus submits evaluation for FinGuard Zero (team 4)
        ov = self.app.get_public_overview()
        scores = {str(c["id"]): 88 for c in ov["criteria"]}
        code, sub_res = self.app.submit_or_save_evaluation(
            self.marcus,
            {
                "team_id": 4,
                "action": "submit",
                "scores": scores,
                "overall_comment": "Very solid zero-knowledge pipeline.",
                "signature_name": "Marcus Chen",
                "confirmed": True,
            },
        )
        self.assertEqual(code, 200)
        ev = sub_res["evaluation"]
        self.assertTrue(ev["is_locked"])
        self.assertEqual(ev["version"], 1)
        self.assertTrue(len(ev["signature_hash"]) == 64)

        # Marcus tries to edit locked evaluation -> must fail with 403
        code_locked, _ = self.app.submit_or_save_evaluation(
            self.marcus,
            {
                "team_id": 4,
                "action": "submit",
                "scores": scores,
                "signature_name": "Marcus Chen",
                "confirmed": True,
            },
        )
        self.assertEqual(code_locked, 403)

        # Admin reopens evaluation
        code_reopen, _ = self.app.reopen_evaluation(self.admin, ev["id"], reason="Clarification")
        self.assertEqual(code_reopen, 200)

        # Marcus submits updated v2
        scores_v2 = {str(c["id"]): 92 for c in ov["criteria"]}
        code_v2, res_v2 = self.app.submit_or_save_evaluation(
            self.marcus,
            {
                "team_id": 4,
                "action": "submit",
                "scores": scores_v2,
                "overall_comment": "Updated after live Q&A.",
                "signature_name": "Marcus Chen",
                "confirmed": True,
            },
        )
        self.assertEqual(code_v2, 200)
        self.assertEqual(res_v2["evaluation"]["version"], 2)

        # Monitoring shows 2 preserved versions & audit logs
        _, mon = self.app.get_monitoring_data(self.admin)
        ev_mon = next(x for x in mon["evaluations"] if x["id"] == ev["id"])
        self.assertEqual(len(ev_mon["versions"]), 2)
        actions = [l["action"] for l in mon["audit_logs"]]
        self.assertIn("REOPEN_EVALUATION", actions)

    def test_leaderboard_publish_gate(self) -> None:
        # Initially unpublished: public & judge see empty rankings
        pub_before = self.app.get_leaderboard(None)
        self.assertFalse(pub_before["published"])
        self.assertEqual(pub_before["rankings"], [])

        # Admin publishes
        self.app.toggle_leaderboard_publish(self.admin, True)
        pub_after = self.app.get_leaderboard(None)
        self.assertTrue(pub_after["published"])
        self.assertGreater(len(pub_after["rankings"]), 0)
        self.assertEqual(pub_after["rankings"][0]["rank"], 1)

    def test_qr_generation_and_ai_anomaly_report(self) -> None:
        mat = generate_qr_matrix("http://localhost:8000/#/scan?qr=QR-NEURAL-01")
        self.assertGreaterEqual(len(mat), 21)
        svg = generate_qr_svg("http://localhost:8000/#/scan?qr=QR-NEURAL-01")
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)

        # SignBridge 3D (team 3) has intentional inter-judge divergence in seed data
        code, rep_res = self.app.get_team_feedback_report(3)
        self.assertEqual(code, 200)
        self.assertTrue(rep_res["report"]["has_divergence_alert"])
        self.assertIn("never independently decides winners", rep_res["report"]["policy_notice"])

    def test_admin_creates_judge_with_password_assigns_teams_and_judge_marks(self) -> None:
        # 1. Admin creates a new judge with custom password
        code, res = self.app.create_or_update_judge(
            self.admin,
            {
                "name": "Dr. Anita Rao",
                "email": "anita@hackathon.dev",
                "expertise": "Edge AI",
                "password": "anita-secret-pass",
            },
        )
        self.assertEqual(code, 201)
        new_judge_id = res["judge_id"]

        # 2. Admin assigns only Team 1 and Team 6 to Dr. Anita Rao
        acode, _ = self.app.set_judge_assignments(self.admin, new_judge_id, [1, 6])
        self.assertEqual(acode, 200)

        # 3. Judge logs in with her password
        bad_code, _ = self.app.login("anita@hackathon.dev", "wrong-pass")
        self.assertEqual(bad_code, 401)
        lcode, lres = self.app.login("anita@hackathon.dev", "anita-secret-pass")
        self.assertEqual(lcode, 200)
        anita = lres["user"]

        # 4. Judge workspace shows ONLY her 2 assigned teams
        wcode, ws = self.app.get_judge_workspace(anita)
        self.assertEqual(wcode, 200)
        assigned_ids = sorted(t["id"] for t in ws["teams"])
        self.assertEqual(assigned_ids, [1, 6])

        # 5. Judge marks scores for assigned Team 6, and is blocked from unassigned Team 2
        scores = {str(c["id"]): 91 for c in ws["criteria"]}
        scode_ok, sres = self.app.submit_or_save_evaluation(
            anita,
            {
                "team_id": 6,
                "action": "submit",
                "scores": scores,
                "overall_comment": "Very clear interactive debugger!",
                "signature_name": "Dr. Anita Rao",
                "confirmed": True,
            },
        )
        self.assertEqual(scode_ok, 200)
        self.assertEqual(sres["evaluation"]["total_score"], 91.0)

        scode_denied, _ = self.app.submit_or_save_evaluation(
            anita,
            {
                "team_id": 2,
                "action": "submit",
                "scores": scores,
                "signature_name": "Dr. Anita Rao",
                "confirmed": True,
            },
        )
        self.assertEqual(scode_denied, 403)

    def test_admin_sees_judge_marks_in_team_and_judge_dashboards(self) -> None:
        # Admin assigns Marcus to Team 6 and saves a draft, plus checks submitted marks on Team 1
        tcode, _ = self.app.set_team_assignments(self.admin, 6, [self.marcus["id"], self.priya["id"]])
        self.assertEqual(tcode, 200)

        ov = self.app.get_public_overview()
        draft_scores = {str(c["id"]): 77 for c in ov["criteria"]}
        dcode, _ = self.app.submit_or_save_evaluation(
            self.marcus,
            {"team_id": 6, "action": "draft", "scores": draft_scores, "overall_comment": "Initial draft"},
        )
        self.assertEqual(dcode, 200)

        # Team dashboard API includes judge status & points
        teams = self.app.list_teams(self.admin)
        team6 = next(t for t in teams if t["id"] == 6)
        marcus_on_t6 = next(j for j in team6["assigned_judges"] if j["id"] == self.marcus["id"])
        priya_on_t6 = next(j for j in team6["assigned_judges"] if j["id"] == self.priya["id"])
        self.assertEqual(marcus_on_t6["status"], "draft")
        self.assertEqual(marcus_on_t6["total_score"], 77.0)
        self.assertEqual(priya_on_t6["status"], "pending")
        self.assertIsNone(priya_on_t6["total_score"])

        # Judge dashboard API includes team status & points
        jcode, jres = self.app.list_judges(self.admin)
        self.assertEqual(jcode, 200)
        marcus_row = next(j for j in jres["judges"] if j["id"] == self.marcus["id"])
        t6_on_marcus = next(at for at in marcus_row["assigned_teams"] if at["team_id"] == 6)
        self.assertEqual(t6_on_marcus["status"], "draft")
        self.assertEqual(t6_on_marcus["total_score"], 77.0)

    def test_assign_teams_by_typed_names_including_new_team(self) -> None:
        code, res = self.app.set_judge_assignments(
            self.admin,
            self.priya["id"],
            team_names=["NeuralMed AI", "SkyNet Robotics"],
        )
        self.assertEqual(code, 200)
        self.assertEqual(res["created_teams"], ["SkyNet Robotics"])
        self.assertEqual(len(res["team_ids"]), 2)

        _, ws = self.app.get_judge_workspace(self.priya)
        assigned_names = sorted(t["name"] for t in ws["teams"])
        self.assertEqual(assigned_names, ["NeuralMed AI", "SkyNet Robotics"])

    def test_domain_wise_leaderboard_dedup_two_judge_avg_and_assistants(self) -> None:
        # 1. Assign 2 assistants to Marcus
        acode, ares = self.app.set_judge_assistants(self.admin, self.marcus["id"], ["Riya Patel", "Omar Farooq", "ExtraIgnored"])
        self.assertEqual(acode, 200)
        self.assertEqual(ares["assistants"], ["Riya Patel", "Omar Farooq"])
        _, login_m = self.app.login("marcus@hackathon.dev", "judge123")
        self.assertEqual(login_m["user"]["assistants"], ["Riya Patel", "Omar Farooq"])

        # 2. Assign Team 6 (CodeTutor Live, AI & Gemini Agents) to both Marcus and Priya and score 82 and 94 -> avg 88.0
        self.app.set_team_assignments(self.admin, 6, [self.marcus["id"], self.priya["id"]])
        ov = self.app.get_public_overview()
        self.app.submit_or_save_evaluation(
            self.marcus,
            {
                "team_id": 6,
                "action": "submit",
                "scores": {str(c["id"]): 82 for c in ov["criteria"]},
                "signature_name": "Marcus Chen",
                "confirmed": True,
            },
        )
        self.app.submit_or_save_evaluation(
            self.priya,
            {
                "team_id": 6,
                "action": "submit",
                "scores": {str(c["id"]): 94 for c in ov["criteria"]},
                "signature_name": "Priya Nair",
                "confirmed": True,
            },
        )

        # 3. Create a duplicate-named team and ensure leaderboard deduplicates it
        self.app.create_or_update_team(
            self.admin,
            {"name": "codetutor live", "project_title": "Dup Copy", "track": "AI & Gemini Agents"},
        )

        lb = self.app.get_leaderboard(self.admin)
        team_names_low = [r["team_name"].strip().lower() for r in lb["rankings"]]
        self.assertEqual(len(team_names_low), len(set(team_names_low)))

        t6_entry = next(r for r in lb["rankings"] if r["team_id"] == 6)
        self.assertEqual(t6_entry["average_score"], 88.0)
        self.assertEqual(t6_entry["evaluations_count"], 2)

        # Domain-wise rankings & analysis check
        self.assertTrue(len(lb["domain_rankings"]) >= 4)
        ai_domain = next(d for d in lb["domain_rankings"] if d["domain"] == "AI & Gemini Agents")
        self.assertEqual(ai_domain["top_team"], "CodeTutor Live")
        self.assertEqual(ai_domain["top_score"], 88.0)
        self.assertEqual(ai_domain["domain_average"], 88.0)

    def test_leaderboard_excel_and_csv_export(self) -> None:
        import io
        import zipfile

        # Unpublished leaderboard cannot be exported by public
        code_pub, _ = self.app.export_leaderboard_excel(None)
        self.assertEqual(code_pub, 403)

        # Admin can export valid .xlsx with Team Name, Judge Marks, and Final Score
        code_xl, xlsx_bytes = self.app.export_leaderboard_excel(self.admin)
        self.assertEqual(code_xl, 200)
        with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
            names = zf.namelist()
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertIn("xl/worksheets/sheet2.xml", names)
            sheet1 = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("Team Name", sheet1)
            self.assertIn("Judge: Marcus Chen", sheet1)
            self.assertIn("Final Average Score", sheet1)
            self.assertIn("EcoGrid Pulse", sheet1)
            self.assertIn("85.0", sheet1)

        # CSV export check
        code_csv, csv_text = self.app.export_leaderboard_csv(self.admin)
        self.assertEqual(code_csv, 200)
        self.assertIn("Team Name", csv_text)
        self.assertIn("Final Average Score", csv_text)
        self.assertIn("EcoGrid Pulse", csv_text)

    def test_track_editing_and_team_track_sync(self) -> None:
        # 1. Rename HealthTech -> MedTech AI via update_event
        ov = self.app.get_public_overview()
        old_tracks = list(ov["event"]["tracks"])
        new_tracks = ["MedTech AI" if t == "HealthTech" else t for t in old_tracks]
        code, res = self.app.update_event(self.admin, {"tracks": new_tracks})
        self.assertEqual(code, 200)
        self.assertIn("MedTech AI", res["event"]["tracks"])
        self.assertNotIn("HealthTech", res["event"]["tracks"])

        # Team 1 (NeuralMed AI) should now have track == "MedTech AI"
        teams = self.app.list_teams(self.admin)
        team1 = next(t for t in teams if t["id"] == 1)
        self.assertEqual(team1["track"], "MedTech AI")

        # 2. Change a team's track to a custom track and confirm event.tracks includes it
        ucode, ures = self.app.create_or_update_team(
            self.admin,
            {
                "name": team1["name"],
                "project_title": team1["project_title"],
                "track": "Robotics & Edge",
            },
            team_id=1,
        )
        self.assertEqual(ucode, 200)
        self.assertEqual(ures["team"]["track"], "Robotics & Edge")
        self.assertIn("Robotics & Edge", self.app.get_public_overview()["event"]["tracks"])


if __name__ == "__main__":
    unittest.main()
