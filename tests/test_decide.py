"""새 후보 수락·거절·되돌리기(2026-12-31). 위젯 버튼이 부르는 길까지."""
import json
import shutil
import subprocess
import sys
import unittest

from helpers import REPO, SCRIPTS, VaultCase

sys.path.insert(0, str(REPO / "apps" / "widget"))
from jc_widget import actions, model  # noqa: E402

CAND = "Areas/취업/공고 후보함.md"
LEDGER = "Areas/취업/_수집기록.md"


class DecideTest(VaultCase):
    def setUp(self):
        super().setUp()
        self.write_json("items.json", [{"company": n, "title": "설비 AI 데이터 신입", "url": f"https://example.com/{i}", "id": f"t:{i}",
                                        "deadline": "2099-01-20", "region": "서울"} for i, n in enumerate(("가사", "나사", "다사"))])
        r = self.run_script("candidates.py", "ingest", "items.json")
        self.assertEqual(r.code, 0, r.text)

    def test_accept_keeps_and_reject_removes_without_recollecting(self):
        self.assertEqual(self.run_script("candidates.py", "accept", "--id", "t:0").code, 0)
        self.assertEqual(self.run_script("candidates.py", "reject", "--id", "t:1").code, 0)
        self.assertNotIn("가사", self.read(CAND), "수락하면 후보함에서 빠지고")
        row = self.row("가사")
        self.assertEqual((row["진행상태"], row["서류마감"], row["공고 ID"]), ("Not started", "2099-01-20", "t:0"), "진행 중(지원 전)에 올라간다")
        self.assertEqual(row["공고"], "[설비 AI 데이터 신입](https://example.com/0)")
        self.assertNotIn("나사", self.read(CAND))
        self.assertIn("거절", self.read(LEDGER))
        self.run_script("candidates.py", "ingest", "items.json")
        self.assertNotIn("나사", self.read(CAND), "거절한 공고는 다시 들어오지 않는다")
        self.assertNotIn("가사", self.read(CAND), "수락한 공고도 다시 들어오지 않는다")

    def test_every_candidate_gets_an_address(self):
        self.write_json("more.json", [
            {"company": "라사", "title": "AI 데이터 신입", "url": "", "id": "jobkorea:77", "deadline": "2099-01-20", "region": "서울"},
            {"company": "마사", "title": "AI 데이터 신입", "url": "/Recruit/GI_Read/88", "id": "jobkorea:88", "deadline": "2099-01-21", "region": "서울"},
            {"company": "바사", "title": "AI 데이터 신입", "url": "", "id": "", "deadline": "2099-01-22", "region": "서울"}])
        r = self.run_script("candidates.py", "ingest", "more.json")
        self.assertEqual(json.loads(r.out)["no_url"], ["바사 · AI 데이터 신입"])
        text = self.read(CAND)
        self.assertIn("https://www.jobkorea.co.kr/Recruit/GI_Read/77", text)
        self.assertIn("https://www.jobkorea.co.kr/Recruit/GI_Read/88", text)
        self.assertNotIn("바사", text)
        self.assertNotIn("바사", self.read(LEDGER) if self.path(LEDGER).exists() else "", "다음에 주소와 함께 다시 들어올 수 있게")

    def test_undo_restores_rejected_row(self):
        self.run_script("candidates.py", "reject", "--id", "t:2")
        self.assertEqual(self.run_script("candidates.py", "undo").code, 0)
        self.assertIn("| 새로 | 다사 |", self.read(CAND))
        self.assertNotIn("거절", self.read(LEDGER).split("## 기록")[1])
        self.assertNotEqual(self.run_script("candidates.py", "undo").code, 0, "한 번만 되돌린다")

    def test_undo_accept_removes_the_row_only_while_not_applied(self):
        self.run_script("candidates.py", "accept", "--id", "t:0")
        self.assertEqual(self.run_script("candidates.py", "undo").code, 0)
        self.assertIsNone(self.row("가사"))
        self.assertIn("| 새로 | 가사 |", self.read(CAND))
        self.run_script("candidates.py", "accept", "--id", "t:0")
        self.run_script("status_table.py", "set-status", "--id", "t:0", "--state", "지원완료")
        self.assertNotEqual(self.run_script("candidates.py", "undo").code, 0)
        self.assertEqual(self.row("가사")["진행상태"], "지원완료")

    def test_promote_old_liked_rows(self):
        self.run_script("candidates.py", "set-state", "--id", "t:1", "--state", "관심")
        self.run_script("candidates.py", "promote-liked")
        self.assertIsNone(self.row("나사"), "미리보기는 쓰지 않는다")
        self.assertEqual(self.run_script("candidates.py", "promote-liked", "--apply").code, 0)
        self.assertEqual(self.row("나사")["진행상태"], "Not started")
        self.assertNotIn("나사", self.read(CAND))

    def install(self):
        shutil.copytree(SCRIPTS, self.vault / actions.SCRIPTS, ignore=shutil.ignore_patterns("__pycache__"))

    def view(self):
        data, _ = model.load_status(self.vault)
        return model.panel_view(data, model.summarize(data))

    def test_widget_apply_cancel_and_undo(self):
        self.install()
        self.assertTrue(actions.decide(self.vault, "accept", "t:0")[0])
        i = self.view()["prog"][0]
        self.assertEqual((i["company"], i["state"], i["notion"], i["can_apply"], i["key"]), ("가사", "지원 전", "new", True, "t:0"))
        ok, msg = actions.decide(self.vault, "done", "t:0")
        self.assertTrue(ok, msg)
        self.assertEqual([w["company"] for w in self.view()["waits"]], ["가사"])
        self.assertTrue(actions.decide(self.vault, "undo-status")[0])
        self.assertTrue(actions.decide(self.vault, "cancel", "t:0")[0])
        self.assertEqual((self.view()["prog"], self.row("가사")["진행상태"]), ([], "지원취소"))

    def test_notion_page_states(self):
        self.install()
        actions.decide(self.vault, "accept", "t:0")

        def state(*args):
            r = self.run_script("apply_state.py", "set", "--key=t:0", *args)
            self.run_script("dashboard.py", "today", "--write")
            i = self.view()["prog"][0]
            return r.code, i["notion"], i["url"]
        self.assertEqual(state("--state", "writing"), (0, "writing", None))
        self.assertEqual(state("--state", "writing")[0], 3, "작성 중에는 두 번 시작하지 않는다")
        self.assertEqual(state("--state", "done", "--url", "https://example.com/x"), (0, "failed", None), "노션 주소가 아니면 실패")
        self.assertEqual(state("--state", "writing")[0], 0, "실패한 것은 다시")
        self.assertEqual(state("--state", "done", "--url", "https://app.notion.com/p/abc"), (0, "done", "https://app.notion.com/p/abc"))
        self.assertEqual(self.run_script("apply_state.py", "reset", "--company", "가사").code, 0)
        self.run_script("dashboard.py", "today", "--write")
        self.assertEqual(self.view()["prog"][0]["notion"], "new", "기록을 지우면 '노션 작성' 버튼이 다시 나온다")

    def test_runner_preview_does_not_call_claude(self):
        if sys.platform != "win32":
            self.skipTest("PowerShell")
        self.install()
        actions.decide(self.vault, "accept", "t:0")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / "run_apply.ps1"),
                            "-Vault", str(self.vault), "-Key", "t:0", "-DryRun"], capture_output=True, text=True, errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("notion-create-pages", r.stdout)

    def test_widget_buttons_update_counts_and_view(self):
        shutil.copytree(SCRIPTS, self.vault / actions.SCRIPTS, ignore=shutil.ignore_patterns("__pycache__"))
        ok, msg = actions.decide(self.vault, "accept", "t:0")
        self.assertTrue(ok, msg)
        ok, msg = actions.decide(self.vault, "reject", "t:1")
        self.assertTrue(ok, msg)
        data, _ = model.load_status(self.vault)
        v = model.panel_view(data, model.summarize(data))
        self.assertEqual([(c["company"], c["key"]) for c in v["cands"]], [("다사", "t:2")], "결정한 것은 새 후보에서 빠진다")
        page = self.read("Areas/취업/보기/새 후보.md")
        self.assertIn("## 새 후보 1건", page)
        self.assertEqual(json.loads(self.read("Areas/취업/_widget/오늘 현황.json"))["counts"]["filtered_today"], 0)
        self.assertFalse(actions.decide(self.vault, "reject", "없는-id")[0])


if __name__ == "__main__":
    unittest.main()
