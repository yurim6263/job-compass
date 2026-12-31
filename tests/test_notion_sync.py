"""Notion 반영 계산(notion_sync.py) 시험. Notion은 부르지 않는다 — 무엇을 올릴지·바뀌었는지·선택지 검사·매핑·밀린 반영만 본다."""
import json
import unittest

from helpers import VaultCase

DS = "collection://00000000-0000-0000-0000-000000000000"
PAGE = "https://www.notion.so/00000000000000000000000000000001"


class NotionSyncTest(VaultCase):
    def ns(self, *args):
        return self.run_script("notion_sync.py", *args)

    def js(self, r):
        self.assertEqual(r.code, 0, r.text)
        return json.loads(r.out)

    def test_status_defaults_off_and_nothing_linked(self):
        s = self.js(self.ns("status"))
        self.assertEqual(s["notion"], "off")
        self.assertEqual(s["linked"], {})
        self.assertEqual(s["pending"], 0)
        self.assertIn("지원현황", s["missing_tables"])

    def test_schema_matches_status_values(self):
        sc = self.js(self.ns("schema"))["지원현황"]["props"]
        self.assertIn("지원취소", sc["진행상태"]["options"])
        self.assertNotIn("메모", sc, "현황표 메모는 Notion에 올리지 않는다")

    def test_plan_status_sends_only_five_columns_and_key(self):
        self.add_row("A사", id_="jobkorea:123", fit="74 🟡", memo="연락처 메모", link="[[채용공고_A사\\|설비 AI 개발]]")
        p = self.js(self.ns("plan", "--table", "지원현황"))
        self.assertEqual(p["counts"], {"create": 1, "update": 0, "same": 0})
        it = p["items"][0]
        self.assertEqual(it["key"], "jobkorea:123")
        self.assertEqual(it["props"], {"기업명": "A사", "직무명": "설비 AI 개발", "진행상태": "Not started",
                                       "date:서류마감:start": "2026-12-31", "date:서류마감:is_datetime": 0,
                                       "공고 링크": "https://www.jobkorea.co.kr/Recruit/GI_Read/123", "공고 ID": "jobkorea:123"})
        self.assertEqual(p["problems"], [])

    def test_old_tables_are_ignored(self):
        self.write("Areas/취업/_notion-연결.md", "# 연결\n\n| 표 | 데이터 소스 |\n|---|---|\n| 자소서 | collection://x |\n")
        self.write("Areas/취업/_notion-대기.md", "# 대기\n\n| 날짜 | 표 | 키 | 이유 |\n|---|---|---|---|\n| 2026-11-02 | 자소서 | a | 연결 안 됨 |\n")
        self.assertEqual(self.ns("link", "--table", "지원현황", "--ds", DS).code, 0)
        s = self.js(self.ns("status"))
        self.assertEqual(s["linked"], {"지원현황": DS})
        self.assertEqual(s["pending"], 0)
        self.assertIn("자소서", self.read("Areas/취업/_notion-연결.md"), "옛 줄은 지우지 않는다")
        self.assertNotEqual(self.ns("plan", "--table", "자소서").code, 0)

    def test_record_then_same_then_update(self):
        self.add_row("A사", id_="jobkorea:123")
        it = self.js(self.ns("plan", "--table", "지원현황"))["items"][0]
        self.assertEqual(self.ns("record", "--table", "지원현황", "--key", it["key"], "--page", PAGE, "--hash", it["hash"]).code, 0)
        again = self.js(self.ns("plan", "--table", "지원현황", ))["items"][0]
        self.assertEqual(again["action"], "same", "바뀐 것이 없으면 같음")
        self.assertEqual(again["page"], PAGE)
        self.run_script("status_table.py", "set-status", "--id", "jobkorea:123", "--state", "자소서 작성중")
        self.assertEqual(self.js(self.ns("plan", "--table", "지원현황"))["items"][0]["action"], "update")
        self.assertEqual(self.ns("lookup", "--table", "지원현황", "--key", "jobkorea:123").out.strip(), PAGE)

    def test_record_rejects_non_notion_url(self):
        r = self.ns("record", "--table", "지원현황", "--key", "x", "--page", "https://example.com/p", "--hash", "h")
        self.assertNotEqual(r.code, 0)

    def test_link_and_pending_cycle(self):
        self.assertEqual(self.ns("link", "--table", "지원현황", "--ds", DS, "--hub", PAGE).code, 0)
        self.assertNotEqual(self.ns("link", "--table", "지원현황", "--ds", "https://x").code, 0)
        s = self.js(self.ns("status"))
        self.assertEqual(s["linked"], {"지원현황": DS})
        self.assertEqual(s["hub"], PAGE)
        self.ns("pending", "add", "--table", "지원현황", "--key", "jobkorea:1", "--why", "연결 안 됨")
        self.ns("pending", "add", "--table", "지원현황", "--key", "jobkorea:1", "--why", "연결 안 됨")
        self.assertEqual(self.js(self.ns("status"))["pending"], 1, "같은 건은 한 번만")
        self.ns("record", "--table", "지원현황", "--key", "jobkorea:1", "--page", PAGE, "--hash", "h")
        self.assertEqual(self.js(self.ns("status"))["pending"], 0, "올리면 밀린 반영에서 빠진다")

    def test_diff_shows_differences_without_choosing(self):
        self.add_row("A사", id_="jobkorea:123")
        self.write_json("n.json", [{"기업명": "A사", "직무명": "제조AI", "진행상태": "서류합", "서류마감": "2026-12-31", "공고 ID": "jobkorea:123"},
                                   {"기업명": "C사", "직무명": "데이터", "진행상태": "Not started"}])
        before = self.read("Areas/취업/지원 현황.md")
        d = self.js(self.ns("diff", "--notion", "n.json"))
        self.assertEqual([(x["칸"], x["볼트"], x["노션"]) for x in d["diffs"]], [("진행상태", "Not started", "서류합")])
        self.assertEqual(d["only_in_notion"][0]["기업명"], "C사")
        self.assertEqual(self.read("Areas/취업/지원 현황.md"), before, "diff 는 현황표를 고치지 않는다")


class WidgetJsonTest(VaultCase):
    def test_widget_json_has_notion_and_scan_fields(self):
        self.write("Areas/취업/_scan-log.md", "# 로그\n- 2026-11-02 08:00 · 무인 실행 종료(소요 90초, 코드 0)\n")
        self.write("Areas/취업/_notion-대기.md", "# 대기\n\n| 날짜 | 표 | 키 | 이유 |\n|---|---|---|---|\n| 2026-11-02 | 지원현황 | a | 연결 안 됨 |\n")
        r = self.run_script("dashboard.py", "today", "--today", "2026-11-02", "--write")
        self.assertEqual(r.code, 0, r.text)
        j = json.loads(self.read("Areas/취업/_widget/오늘 현황.json"))
        self.assertEqual(j["notion"], "off")
        self.assertEqual(j["counts"]["notion_pending"], 1)
        self.assertEqual(j["last_scan"], {"at": "2026-11-02 08:00", "code": 0})
        self.assertIn("new_candidates_today", j["counts"])


if __name__ == "__main__":
    unittest.main()
