"""새 후보의 수락·거절·되돌리기(2026-12-31). 위젯이 볼트를 고치는 유일한 길 — 볼트에 배포된 스크립트를 그대로 부른다.

직접 파일을 고치지 않는다: candidates.py 가 후보함·수집 기록을 고치고, dashboard.py 가 현황 사본과 보기 쪽을 다시 만든다.
"""
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(".claude/skills/_공용/scripts")
ACTIONS = ("accept", "reject", "undo")


def python_exe():
    """pythonw 로 켠 위젯에서도 출력이 잡히게 옆의 python.exe 를 쓴다"""
    p = Path(sys.executable)
    q = p.with_name("python.exe")
    return str(q if p.name.lower() == "pythonw.exe" and q.exists() else p)


def _run(vault, script, *args):
    return subprocess.run([python_exe(), "-I", "-X", "utf8", str(Path(vault) / SCRIPTS / script), *args], cwd=str(vault),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def decide(vault, action, key=None):
    """(성공 여부, 사용자에게 보일 한 줄)"""
    if action not in ACTIONS or not vault or not (Path(vault) / SCRIPTS / "candidates.py").exists():
        return False, "볼트에서 후보함 스크립트를 찾지 못했어요"
    try:
        r = _run(vault, "candidates.py", action, *(["--id", key] if key else []))
        if r.returncode:
            return False, (r.stdout.strip().splitlines() or ["처리하지 못했어요"])[-1][:80]
        d = _run(vault, "dashboard.py", "today", "--write")
    except (OSError, subprocess.SubprocessError):
        return False, "처리하지 못했어요"
    if d.returncode:
        return False, "후보함은 고쳤지만 현황을 다시 만들지 못했어요"
    return True, r.stdout.strip().splitlines()[-1]
