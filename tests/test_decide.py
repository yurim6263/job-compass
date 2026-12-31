"""새 후보 수락·거절·되돌리기(2026-12-31). 위젯 버튼이 부르는 길까지."""
import json
import shutil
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
        self.assertIn("| 관심 | 가사 |", self.read(CAND))
        self.assertNotIn("나사", self.read(CAND))
        self.assertIn("거절", self.read(LEDGER))
        self.run_script("candidates.py", "ingest", "items.json")
        self.assertNotIn("나사", self.read(CAND), "거절한 공고는 다시 들어오지 않는다")
        self.run_script("candidates.py", "expire", "--today", "2098-12-01")
        self.assertIn("| 관심 | 가사 |", self.read(CAND).split("## 후보함_지난")[0], "수락한 것은 오래돼도 접지 않는다")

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
        self.assertIn("## 관심 공고 1건", page)
        self.assertIn("## 새 후보 1건", page)
        self.assertEqual(json.loads(self.read("Areas/취업/_widget/오늘 현황.json"))["counts"]["filtered_today"], 0)
        self.assertFalse(actions.decide(self.vault, "reject", "없는-id")[0])


if __name__ == "__main__":
    unittest.main()
