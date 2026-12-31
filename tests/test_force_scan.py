"""위젯 "지금 수집"은 오늘 이미 수집했어도 다시 한다(2026-12-31). 판정만 시험한다 — claude 는 부르지 않는다."""
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime

from helpers import SCRIPTS, VaultCase


@unittest.skipUnless(sys.platform == "win32", "PowerShell 판정")
class ForceScanTest(VaultCase):
    def check(self, local):
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / "run_scan.ps1"),
                            "-Vault", str(self.vault), "-GuardCheck", "-DailyAt", "00:00"],
                           capture_output=True, text=True, env={**os.environ, "LOCALAPPDATA": str(local)})
        return r.stdout.strip().splitlines()[-1]

    def test_fresh_flag_overrides_once_a_day_rule(self):
        self.write("Areas/취업/_scan-log.md", f"# 로그\n- {datetime.now():%Y-%m-%d %H:%M} · 수집 후보 1건\n")
        local = self.vault.parent / "local"
        flag = local / "job-compass-widget" / "force-scan"
        self.assertEqual(self.check(local), "SKIP")
        flag.parent.mkdir(parents=True)
        flag.write_text("1", encoding="utf-8")
        self.assertEqual(self.check(local), "RUN")
        old = time.time() - 600
        os.utime(flag, (old, old))
        self.assertEqual(self.check(local), "SKIP", "오래된 표시는 무시")
