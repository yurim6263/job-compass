"""위젯(apps/widget)의 화면 밖 부분 시험: JSON 읽기·요약·열 대상. PySide6 없이 돈다.
그리고 dashboard.py 가 위젯용 칸(schema·files·doc·후보 마감)을 쓰는지.
"""
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from helpers import REPO, VaultCase

sys.path.insert(0, str(REPO / "apps" / "widget"))
from jc_widget import model, settings  # noqa: E402


class ModelTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.vault = Path(self._tmp.name)

    def put(self, obj):
        p = model.status_path(self.vault)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    def test_missing_and_broken_files_do_not_raise(self):
        self.assertIsNotNone(model.load_status("")[1])
        self.assertIn("/job-flow", model.load_status(self.vault)[1])
        self.put("{ 쓰는 중")
        data, prob = model.load_status(self.vault)
        self.assertIsNone(data)
        self.assertIn("읽지 못했습니다", prob)

    def test_newer_schema_warns_but_shows(self):
        self.put({"schema": 99, "counts": {}})
        data, prob = model.load_status(self.vault)
        self.assertIsNotNone(data)
        self.assertIn("업데이트", prob)

    def test_summary_badge_stale_and_failed_scan(self):
        data = {"generated_at": "2026-11-02T09:22+09:00", "counts": {"urgent": 1, "overdue": 1, "new_candidates_today": 4, "new_candidates": 12},
                "last_scan": {"at": "2026-11-02 09:19", "code": 0}}
        s = model.summarize(data, now=datetime(2026, 11, 2, 10, 0))
        self.assertEqual(s["badge"], 6)
        self.assertEqual(s["notes"], [])
        self.assertEqual(s["last_scan"], "11/02 09:19 성공")
        s = model.summarize({**data, "last_scan": {"at": "2026-11-02 09:19", "code": 1}}, now=datetime(2026, 11, 4, 10, 0))
        kinds = [k for k, _ in s["notes"]]
        self.assertIn("warn", kinds)       # 하루 넘음
        self.assertIn("error", kinds)      # 수집 실패
        self.assertIn("새 소식", model.tooltip(model.summarize({"counts": {}})))

    def test_mood_priority(self):
        self.assertEqual(model.mood({"notes": [("error", "x")], "urgent": 1, "new_today": 3}), "fail")
        self.assertEqual(model.mood({"notes": [("warn", "x")], "urgent": 0, "overdue": 1, "new_today": 3}), "urgent")
        self.assertEqual(model.mood({"notes": [], "urgent": 0, "overdue": 0, "new_today": 2}), "new")
        self.assertEqual(model.mood({"notes": [], "urgent": 0, "overdue": 0, "new_today": 0}), "sleep")

    def test_tab_view_lines(self):
        base = {"notes": [], "urgent": 0, "overdue": 0, "new_today": 0, "in_progress": 3, "last_scan": "11/02 08:00 성공"}
        self.assertEqual(model.tab_view(base), ("none", None, "새 소식 없음", "진행 중 3 · 수집 11/02 08:00 성공"))
        self.assertEqual(model.tab_view({**base, "new_today": 5})[:3], ("new", "5", "새 후보 5"))
        self.assertEqual(model.tab_view({**base, "urgent": 1, "overdue": 1, "new_today": 5})[:3], ("urgent", "2", "마감 임박 2 · 새 후보 5"))
        self.assertEqual(model.tab_view({**base, "notes": [("error", "x")]})[:3], ("fail", "!", "수집 실패"))
        self.assertEqual(model.tab_view({}, has_data=False)[0], "fail")

    def test_panel_view(self):
        data = {"overdue": [{"company": "가사", "state": "Not started"}],
                "urgent": [{"company": "나사", "deadline": "2026-11-05", "state": "자소서 작성중"},
                           {"company": "다사", "deadline": "2026-11-04", "state": "Not started"}],
                "new_candidates": [{"company": "A사", "title": "설비 AI", "score": "62 🟡 🚫경력 필수", "deadline": None,
                                    "link": "https://a.example/1"},
                                   {"company": "B사", "title": "데이터", "score": "", "deadline": "2026-11-20", "link": "javascript:x"}],
                "in_progress": [{"company": "나사", "state": "자소서 작성중", "deadline": "2026-11-05", "doc": "w/a.md",
                                 "steps": {"공고": "✓", "점수": "✓", "조사": "✗", "자소서": "작성중", "방어맵": "✗", "면접": "2회"}}],
                "next_actions": [{"company": "나사", "do": "`/cover-letter 첨삭`"}], "files": {"candidates": "c.md", "today": "t.md"}}
        s = {"urgent": 2, "overdue": 1, "new_today": 2, "new_total": 7, "in_progress": 1, "notion": "on", "notion_pending": 1,
             "last_scan": "11/02 08:00 성공", "notes": [], "generated": "11/02 09:44"}
        v = model.panel_view(data, s, today=date(2026, 11, 2))
        self.assertEqual([x[:2] for x in v["stats"]], [("새 후보", 7), ("진행 중", 1), ("마감 임박", 3), ("결과 대기", 0)])
        self.assertNotIn("alerts", v, "급한 일 줄은 없앰")
        self.assertEqual((v["cands"][0]["score"], v["cands"][0]["gate"]), (62, "🚫경력 필수"))
        self.assertIsNone(v["cands"][1]["score"])
        self.assertIsNone(v["cands"][1]["link"], "http(s) 아닌 링크는 버림")
        self.assertEqual((v["cands"][1]["deadline"], v["cands"][1]["tone"]), ("11/20 · D-18", "grey"))
        self.assertEqual(v["more"], 5)
        self.assertEqual((v["prog"][0]["deadline"], v["prog"][0]["tone"]), ("11/05 · D-3", "amber"))
        self.assertEqual(v["actions"], ["나사 — /cover-letter 첨삭"])
        self.assertEqual(v["foot"], "수집 11/02 08:00 성공 · 노션 켜짐 · 밀린 반영 1")

    def test_panel_wait_list(self):
        data = {"wait_result": [{"company": f"{n}사", "job": "데이터", "status_date": f"2026-10-0{n}"} for n in (1, 2, 3, 4)]
                + [{"company": "옛사"}],
                "in_progress": [{"company": "라사", "state": "Not started", "deadline": "2026-11-01"}]}
        v = model.panel_view(data, {"in_progress": 1}, today=date(2026, 11, 2))
        self.assertEqual(v["stats"][3][:2], ("결과 대기", 5))
        self.assertEqual([(w["company"], w["applied"]) for w in v["waits"]], [("4사", "10/04 지원"), ("3사", "10/03 지원"), ("2사", "10/02 지원"), ("1사", "10/01 지원"), ("옛사", "")])
        self.assertEqual([([w["company"] for w in page], n, total) for page, n, total in (model.page_of(v["waits"], p) for p in (0, 1, 9))],
                         [(["4사", "3사", "2사"], 0, 2), (["1사", "옛사"], 1, 2), (["1사", "옛사"], 1, 2)], "3개씩 · 범위 밖은 마지막 쪽")
        self.assertEqual((v["prog"][0]["state"], v["prog"][0]["tone"]), ("지원 전", "red"))
        old = model.panel_view({"wait_result": [{"company": "옛사"}]}, {}, today=date(2026, 11, 2))
        self.assertEqual(old["waits"], [{"company": "옛사", "job": "", "applied": ""}], "지원일 칸이 없는 옛 JSON")

    def test_notify_only_increases_once(self):
        def s(new=0, urgent=0, overdue=0, fail=False):
            return {"new_today": new, "urgent": urgent, "overdue": overdue, "notes": [("error", "x")] if fail else []}
        d1 = {"generated_at": "2026-11-02T08:01", "today": "2026-11-02",
              "new_candidates": [{"company": "A사", "score": "74 🟡"}, {"company": "B사", "score": ""}]}
        msg, st = model.notify_decision({}, d1, s(new=5))
        self.assertIsNone(msg, "처음 실행은 기준만 저장")
        self.assertEqual(st["new_today"], 5)
        self.assertEqual(model.notify_decision(st, d1, s(new=5)), (None, st), "같은 현황으로는 한 번만")
        d2 = {**d1, "generated_at": "2026-11-02T12:00"}
        msg, st2 = model.notify_decision(st, d2, s(new=8, urgent=1))
        self.assertEqual(msg, "마감 임박 1건 · 새 후보 3건(최고 74점) — 채용 현황을 확인하세요")
        self.assertNotIn("A사", msg)
        msg, st3 = model.notify_decision(st2, {**d2, "generated_at": "2026-11-02T13:00"}, s(new=8, urgent=0))
        self.assertIsNone(msg, "줄어든 것은 알리지 않음")
        d4 = {**d1, "generated_at": "2026-11-03T08:00", "today": "2026-11-03"}
        msg, _ = model.notify_decision(st3, d4, s(new=2))
        self.assertTrue(msg.startswith("새 후보 2건"), "날짜가 바뀌면 오늘 새 후보는 0부터 비교")
        msg, st5 = model.notify_decision(st3, d4, s(fail=True))
        self.assertIn("자동 수집 실패", msg)
        msg, _ = model.notify_decision(st5, {**d4, "generated_at": "2026-11-03T09:00"}, s(fail=True))
        self.assertIsNone(msg, "실패가 이어지면 다시 알리지 않음")

    def test_catchup_needed(self):
        today_scan = {"last_scan": {"at": "2026-11-03 08:00", "code": 0}}
        old_scan = {"last_scan": {"at": "2026-11-02 08:00", "code": 0}}
        self.assertFalse(model.catchup_needed(today_scan, datetime(2026, 11, 3, 10, 0)), "오늘 수집했으면 안 함")
        self.assertFalse(model.catchup_needed(old_scan, datetime(2026, 11, 3, 8, 10)), "예약 시각+20분 전에는 기다림")
        self.assertTrue(model.catchup_needed(old_scan, datetime(2026, 11, 3, 9, 0)))
        self.assertTrue(model.catchup_needed({}, datetime(2026, 11, 3, 9, 0)), "기록이 전혀 없어도 보충")
        self.assertFalse(model.catchup_needed(old_scan, datetime(2026, 11, 3, 9, 0), "2026-11-03"), "하루 한 번만")
        self.assertFalse(model.catchup_needed(old_scan, datetime(2026, 11, 3, 7, 0)))

    def test_d_label(self):
        today = date(2026, 11, 2)
        self.assertEqual(model.d_label("2026-11-05", today), "11/05 (D-3)")
        self.assertEqual(model.d_label("2026-11-02", today), "11/02 (D-day)")
        self.assertEqual(model.d_label(None, today), "마감 미정")

    def test_vault_file_stays_inside_vault(self):
        self.assertEqual(model.vault_file(self.vault, "Areas/취업/공고 후보함.md"), (self.vault / "Areas/취업/공고 후보함.md").resolve())
        self.assertIsNone(model.vault_file(self.vault, "../../Windows/system.ini"))
        self.assertIsNone(model.vault_file(self.vault, None))

    def test_links_and_obsidian_uri(self):
        self.assertIsNone(model.safe_web_link("javascript:alert(1)"))
        self.assertEqual(model.safe_web_link("<https://a.example/1>"), "https://a.example/1")
        self.assertTrue(model.obsidian_uri(Path("C:/v/공고 후보함.md")).startswith("obsidian://open?path=C%3A"))

    def test_floating_position_kept_inside_screens(self):
        screens = [(0, 0, 1920, 1040), (1920, 0, 1280, 984)]          # 주 화면 + 오른쪽 보조 모니터
        self.assertEqual(model.clamp_position((100, 200), (56, 56), screens), (100, 200))
        self.assertEqual(model.clamp_position((2000, 100), (56, 56), screens), (2000, 100), "보조 모니터 위도 그대로")
        default = (1920 - 56, int(1040 * 0.6) - 28)                      # 기본: 주 화면 오른쪽 끝에 붙음
        self.assertEqual(model.clamp_position((3300, 100), (56, 56), screens), default, "모니터를 뺐으면 기본 자리로")
        self.assertEqual(model.clamp_position((1900, 100), (56, 56), screens[:1]), default, "화면 경계에 걸치면 되돌림")
        self.assertEqual(model.clamp_position(None, (56, 56), screens), default)
        self.assertEqual(model.clamp_position((None, None), (56, 56), screens), default)

    def test_dock_to_nearest_side(self):
        scr = (0, 0, 1920, 1040)
        self.assertEqual(model.dock_to_side((1500, 400), (48, 48), scr), (1872, 400), "오른쪽 절반 → 오른쪽 끝")
        self.assertEqual(model.dock_to_side((300, 400), (48, 48), scr), (0, 400), "왼쪽 절반 → 왼쪽 끝")
        self.assertEqual(model.dock_to_side((1500, 1100), (48, 48), scr), (1872, 992), "화면 아래로 끌어도 안으로")
        self.assertEqual(model.dock_to_side((2900, 400), (48, 48), (1920, 0, 1280, 984)), (3152, 400), "보조 모니터 오른쪽 절반")
        self.assertEqual(model.dock_to_side((2300, 400), (48, 48), (1920, 0, 1280, 984)), (1920, 400), "보조 모니터 왼쪽 절반")

    def test_panel_above_tab_at_edge(self):
        scr = (0, 0, 1536, 816)
        self.assertEqual(model.panel_position((340, 590), scr, (700, 52), "right"), (1196, 108), "오른쪽 끝, 탭 바로 위")
        self.assertEqual(model.panel_position((340, 590), scr, (700, 52), "left"), (0, 108), "왼쪽 끝")
        self.assertEqual(model.panel_position((340, 590), scr, (100, 52), "right"), (1196, 154), "위가 모자라면 탭 아래")
        self.assertEqual(model.panel_position((340, 590), scr, (300, 52), "right"), (1196, 226), "위·아래 다 모자라면 화면 안으로")
        self.assertEqual(model.panel_position((340, 590), scr, None, "right"), (1196, 226))

    def test_settings_roundtrip_keeps_defaults(self):
        p = self.vault / "s.json"
        cfg = settings.load(p)
        self.assertTrue(cfg["floating"]["visible"])
        cfg["vault"] = "X"
        cfg["floating"]["x"] = 10
        settings.save(cfg, p)
        again = settings.load(p)
        self.assertEqual((again["vault"], again["floating"]["x"], again["floating"]["visible"]), ("X", 10, True))


class DashboardWidgetFieldsTest(VaultCase):
    def test_json_has_widget_fields(self):
        self.add_row("A사", id_="jobkorea:1")
        self.write("Areas/취업/공고 후보함.md", "# 공고 후보함\n\n## 후보\n\n"
                   "| 상태 | 회사 | 공고 | 방향 | 지역 | 서류마감(D-n) | 선별 근거 | 점수 | 링크 | 공고 ID | 발견일 |\n|---|---|---|---|---|---|---|---|---|---|---|\n"
                   "| 점수 | B사 | 설비 AI | 일치 | 서울 | 2026-11-20 (D-18) |  | 74 🟡 | https://www.jobkorea.co.kr/Recruit/GI_Read/2 | jobkorea:2 | 2026-11-02 |\n")
        r = self.run_script("dashboard.py", "today", "--today", "2026-11-02", "--write")
        self.assertEqual(r.code, 0, r.text)
        j = json.loads(self.read("Areas/취업/_widget/오늘 현황.json"))
        self.assertEqual(j["schema"], 1)
        self.assertEqual(j["files"], {"candidates": "Areas/취업/공고 후보함.md", "today": "Areas/취업/오늘 현황.md",
                                      "ledger": "Areas/취업/_수집기록.md", "view_new": "Areas/취업/보기/새 후보.md",
                                      "view_progress": "Areas/취업/보기/진행 중.md", "view_due": "Areas/취업/보기/마감 임박.md",
                                      "view_wait": "Areas/취업/보기/결과 대기.md"})
        self.assertIn("filtered_today", j["counts"])
        self.assertIn("doc", j["in_progress"][0])
        c = j["new_candidates"][0]
        self.assertEqual((c["company"], c["deadline"], c["score"], c["id"]), ("B사", "2026-11-20", "74 🟡", "jobkorea:2"))
        data, prob = model.load_status(self.vault)
        self.assertIsNone(prob)
        self.assertEqual(model.summarize(data)["new_today"], 1)


if __name__ == "__main__":
    unittest.main()


class WaitResultTest(VaultCase):
    """2026-11-30 사용자 결정: 지원완료는 마감 전후와 상관없이 진행 중에서 빼고, 마감 뒤 14일 동안만 결과 확인 알림."""

    def setUp(self):
        super().setUp()
        self.add_row("A사", id_="a:1", deadline="2026-10-20")     # 마감 지남 13일 → 알림
        self.add_row("B사", id_="b:1", deadline="2026-09-01")     # 마감 지남 62일 → 알림 없이 목록만
        self.add_row("C사", id_="c:1", deadline="2026-12-31")     # 마감 전 → 알림 없음
        self.add_row("D사", id_="d:1", deadline="2026-11-05")     # 지원 전, 마감 임박
        for c in ("A사", "B사", "C사"):
            r = self.run_script("status_table.py", "set-status", "--company", c, "--state", "지원완료")
            self.assertEqual(r.code, 0, r.text)
        r = self.run_script("dashboard.py", "today", "--today", "2026-11-02", "--write")
        self.assertEqual(r.code, 0, r.text)
        self.j = json.loads(self.read("Areas/취업/_widget/오늘 현황.json"))

    def test_json_splits_wait_from_progress(self):
        j = self.j
        self.assertEqual([i["company"] for i in j["in_progress"]], ["D사"], "지원완료는 진행 중에 없다")
        self.assertEqual(j["counts"]["in_progress"], 1)
        self.assertEqual(j["counts"]["wait_result"], 3)
        self.assertEqual(j["counts"]["wait_alert"], 1)
        w = {i["company"]: i for i in j["wait_result"]}
        self.assertEqual((w["A사"]["wait_days"], w["A사"]["alert"]), (13, True))
        self.assertEqual((w["B사"]["wait_days"], w["B사"]["alert"]), (62, False))
        self.assertEqual((w["C사"]["wait_days"] < 0, w["C사"]["alert"]), (True, False))
        self.assertEqual([i["company"] for i in j["next_actions"]], ["D사"], "다음 행동에 결과 대기는 없다")
        self.assertEqual(j["counts"]["urgent"], 1)
        self.assertEqual(j["counts"]["overdue"], 0)

    def test_panel_lists_wait_result(self):
        data, _ = model.load_status(self.vault)
        v = model.panel_view(data, model.summarize(data), today=date(2026, 11, 2))
        self.assertEqual(v["stats"][3][:2], ("결과 대기", 3))
        self.assertEqual(sorted(w["company"] for w in v["waits"]), ["A사", "B사", "C사"])
        self.assertTrue(all(w["job"] and w["applied"].endswith("지원") for w in v["waits"]))
        self.assertEqual([p["company"] for p in v["prog"]], ["D사"])


class ScanWarnCompactTest(unittest.TestCase):
    def test_disabled_source_not_warned(self):
        sys.path.insert(0, str(REPO / "skills" / "_공용" / "scripts"))
        import dashboard
        line = ("2026-12-04 소스 실패: 사람인(검색어 '예지보전' 1건 시험, 로딩 문구만 받음 · 로그 기준 5번 연속 실패) "
                "· 잡코리아(응답 없음 · 로그 기준 2번 연속 실패)")
        self.assertEqual(dashboard.compact_scan_warn([line]), ["잡코리아 수집 2번 연속 실패(12/04) — `_scan-log.md`"])

    def test_compact(self):
        sys.path.insert(0, str(REPO / "skills" / "_공용" / "scripts"))
        import dashboard
        line = ("2026-11-30 소스 실패: 가상소스(검색어 1건 시험, 연결 거부 ECONNREFUSED, 재시도 안 함 · 로그 기준 3번 연속 실패) "
                "· 잡코리아는 16개 검색어 모두 읽힘(검색어당 최대 8건)")
        self.assertEqual(dashboard.compact_scan_warn([line.replace("11-30", "11-29").replace("3번", "2번"), line]),
                         ["가상소스 수집 3번 연속 실패(11/30) — `_scan-log.md`"], "소스마다 가장 최근 한 줄")


class OpenEndedWaitTest(VaultCase):
    """2026-12-19 사용자 결정: 마감이 없는(상시채용) 지원완료 건도 제출일부터 14일 동안 결과 확인 알림."""

    def setUp(self):
        super().setUp()
        self.add_row("상시사", id_="s:1", deadline="")
        self.add_row("옛상시사", id_="s:2", deadline="")
        for c in ("상시사", "옛상시사"):
            r = self.run_script("status_table.py", "set-status", "--company", c, "--state", "지원완료")
            self.assertEqual(r.code, 0, r.text)

    def _json(self, today):
        r = self.run_script("dashboard.py", "today", "--today", today, "--write")
        self.assertEqual(r.code, 0, r.text)
        return json.loads(self.read("Areas/취업/_widget/오늘 현황.json")), r.text

    def test_open_ended_alert_within_14_days(self):
        j, text = self._json(date.today().isoformat())
        w = {i["company"]: i for i in j["wait_result"]}
        self.assertEqual((w["상시사"]["wait_days"], w["상시사"]["alert"], w["상시사"].get("open_ended")), (0, True, True))
        self.assertEqual(j["counts"]["wait_alert"], 2)
        self.assertIn("결과 확인: 상시사 — 지원 완료, 마감 없음(상시)", text)

    def test_open_ended_alert_expires_after_14_days(self):
        late = (date.today() + timedelta(days=15)).isoformat()
        j, _ = self._json(late)
        w = {i["company"]: i for i in j["wait_result"]}
        self.assertEqual((w["상시사"]["wait_days"], w["상시사"]["alert"]), (15, False))
        self.assertEqual(j["counts"]["wait_alert"], 0)


class RollingWithDeadlineWaitTest(VaultCase):
    """2026-12-22 사용자 결정: 상시·수시채용은 접수 마감이 남아 있어도 제출일부터 14일 동안 결과 확인 알림."""

    def setUp(self):
        super().setUp()
        self.future = (date.today() + timedelta(days=40)).isoformat()
        self.add_row("상시마감사", id_="r:1", deadline=self.future)
        self.add_row("일반사", id_="r:2", deadline=self.future)
        r = self.run_script("status_table.py", "set-status", "--company", "상시마감사", "--state", "지원완료", "--note", "상시채용, 조기마감 가능")
        self.assertEqual(r.code, 0, r.text)
        r = self.run_script("status_table.py", "set-status", "--company", "일반사", "--state", "지원완료")
        self.assertEqual(r.code, 0, r.text)

    def _json(self, today):
        r = self.run_script("dashboard.py", "today", "--today", today, "--write")
        self.assertEqual(r.code, 0, r.text)
        return json.loads(self.read("Areas/취업/_widget/오늘 현황.json")), r.text

    def test_rolling_alerts_before_deadline_but_normal_does_not(self):
        j, text = self._json(date.today().isoformat())
        w = {i["company"]: i for i in j["wait_result"]}
        self.assertEqual((w["상시마감사"]["wait_days"], w["상시마감사"]["alert"], w["상시마감사"].get("open_ended")), (0, True, True))
        self.assertFalse(w["일반사"]["alert"])
        self.assertEqual(j["counts"]["wait_alert"], 1)
        self.assertIn("결과 확인: 상시마감사 — 지원 완료, 상시채용(접수 마감", text)

    def test_rolling_alert_expires_after_14_days(self):
        j, _ = self._json((date.today() + timedelta(days=15)).isoformat())
        w = {i["company"]: i for i in j["wait_result"]}
        self.assertFalse(w["상시마감사"]["alert"])


class WaitTitleTest(VaultCase):
    """결과 대기에는 직무 분류(LLM응용 등)가 아니라 공고에 적힌 직무명과 지원일을 보여 준다."""

    def test_title_and_applied_date(self):
        self.add_row("제목사", job="LLM응용", id_="t:1", link="[[채용공고_제목사\\|AI 서비스 백엔드 개발자]]")
        self.add_row("무제사", job="LLM응용", id_="t:2")
        for c in ("제목사", "무제사"):
            r = self.run_script("status_table.py", "set-status", "--company", c, "--state", "지원완료")
            self.assertEqual(r.code, 0, r.text)
        r = self.run_script("dashboard.py", "today", "--write")
        self.assertEqual(r.code, 0, r.text)
        data, _ = model.load_status(self.vault)
        v = model.panel_view(data, model.summarize(data))
        w = {i["company"]: i for i in v["waits"]}
        self.assertEqual(w["제목사"]["job"], "AI 서비스 백엔드 개발자")
        self.assertEqual(w["무제사"]["job"], "LLM응용", "공고 칸이 비면 직무 분류")
        self.assertTrue(w["제목사"]["applied"].endswith("지원"))


class ViewPagesTest(VaultCase):
    """옵시디언 보기 4쪽(2026-12-31): 위젯 숫자 칸과 같은 건수, 누르면 열 경로."""

    def test_four_pages_and_widget_paths(self):
        self.add_row("진행사", id_="v:1", deadline="2026-11-05", link="[[채용공고_진행사\\|설비 AI 개발]]")
        self.add_row("대기사", id_="v:2")
        r = self.run_script("status_table.py", "set-status", "--company", "대기사", "--state", "지원완료")
        self.assertEqual(r.code, 0, r.text)
        r = self.run_script("dashboard.py", "today", "--today", "2026-11-02", "--write")
        self.assertEqual(r.code, 0, r.text)
        data, _ = model.load_status(self.vault)
        v = model.panel_view(data, model.summarize(data), today=date(2026, 11, 2))
        pages = {k: self.read(v["files"][f"view_{k}"]) for k in ("new", "progress", "due", "wait")}
        counts = [n for _, n, _, _ in v["stats"]]
        for n, (k, name) in zip(counts, (("new", "새 후보"), ("progress", "진행 중"), ("due", "마감 임박"), ("wait", "결과 대기"))):
            self.assertIn(f"## {name} {n}건", pages[k])
        self.assertIn("| 진행사 | 설비 AI 개발 | 지원 전 |", pages["progress"])
        self.assertIn("[[채용공고_진행사\\|공고]]", pages["due"], "표 안 링크의 | 는 이스케이프")
        self.assertIn("대기사", pages["wait"])
        self.assertNotIn("대기사", pages["progress"])
        self.assertIn("[[Areas/취업/보기/결과 대기\\|", pages["new"].replace("|결과 대기", "\\|결과 대기"), "다른 쪽으로 가는 링크")
        self.assertIn("없음", pages["new"])

