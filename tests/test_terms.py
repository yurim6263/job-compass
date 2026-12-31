"""같은 말 사전과 직무명·용어 거르기(2026-12-31)."""
import json
import sys
import unittest

from helpers import SCRIPTS, VaultCase

sys.path.insert(0, str(SCRIPTS))
import jc_terms as T  # noqa: E402


class SameWordTest(unittest.TestCase):
    def test_canon_and_contains(self):
        self.assertEqual(T.canon("파이썬"), T.canon("Python"))
        self.assertEqual(T.canon("Machine Learning"), T.canon("머신 러닝"))
        self.assertNotEqual(T.canon("Java"), T.canon("JavaScript"))
        self.assertTrue(T.contains("파이썬 개발자 모집", "Python"))
        self.assertTrue(T.contains("AI서비스 기획", "인공지능"))
        self.assertTrue(T.contains("Python3 backend", "파이썬"))
        self.assertFalse(T.contains("MAIN 운영", "AI"))
        self.assertFalse(T.contains("자바스크립트 개발", "Java"))

    def test_job_names(self):
        self.assertTrue(T.job_matches("데이터 분석 담당 (신입)", "데이터분석가"))
        self.assertTrue(T.job_matches("Data Analyst 채용", "데이터분석가"))
        self.assertTrue(T.job_matches("사내 시스템 개발 신입", "시스템개발자"))
        self.assertFalse(T.job_matches("회계 담당", "데이터분석가"))


class ScanFilterTest(VaultCase):
    def test_either_one_passes_and_both_rank_first(self):
        rel = "Areas/취업/검색 조건.md"
        self.write(rel, self.read(rel).replace("| 직무명 | (없음) |", "| 직무명 | 데이터분석가 |")
                   .replace("| 용어 | (없음) |", "| 용어 | CBM, 파이썬 |"))
        titles = [("가사", "데이터 분석 신입"), ("나사", "Python 백엔드 신입"), ("다사", "AI 서비스 신입"), ("라사", "CBM 데이터분석가 신입")]
        self.write_json("items.json", [{"company": n, "title": t, "url": f"https://example.com/{i}", "id": f"t:{i}", "deadline": "2026-11-20", "region": "서울"}
                                       for i, (n, t) in enumerate(titles)])
        r = self.run_script("candidates.py", "conditions")
        self.assertEqual([q["query"] for q in json.loads(r.out)["queries"]], ["데이터분석가", "CBM", "파이썬"])
        r = self.run_script("candidates.py", "ingest", "items.json", "--today", "2026-11-02")
        self.assertEqual(r.code, 0, r.text)
        self.assertEqual([x["company"] for x in json.loads(r.out)["rows"]], ["라사", "가사", "나사"])    # 둘 다 맞은 것 먼저, 다사는 빠짐
        self.assertIn("직무명·용어에 맞는 말 없음", self.read("Areas/취업/_수집기록.md"))
        self.assertIn("직무명 데이터분석가 · 용어 CBM", self.read("Areas/취업/공고 후보함.md"))
