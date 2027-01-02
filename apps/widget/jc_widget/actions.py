"""위젯이 볼트를 고치는 유일한 길 — 볼트에 배포된 스크립트를 그대로 부른다.

새 후보: 수락(진행 중·지원 전으로)·거절·되돌리기 → candidates.py
진행 중: 지원 완료·지원 취소·되돌리기 → status_table.py
노션 작성: apply_state.py 로 '작성 중' 표시 뒤 run_apply.ps1 을 뒤에서 실행
어느 쪽이든 직접 파일을 고치지 않고, 끝나면 dashboard.py 로 현황 사본을 다시 만든다.
"""
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(".claude/skills/_공용/scripts")
ACTIONS = ("accept", "reject", "undo", "done", "cancel", "undo-status", "write")
STATUS = {"done": ("지원완료", "위젯에서 지원 완료"), "cancel": ("지원취소", "위젯에서 지원 취소")}
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def python_exe():
    """pythonw 로 켠 위젯에서도 출력이 잡히게 옆의 python.exe 를 쓴다"""
    p = Path(sys.executable)
    q = p.with_name("python.exe")
    return str(q if p.name.lower() == "pythonw.exe" and q.exists() else p)


def _run(vault, script, *args):
    return subprocess.run([python_exe(), "-I", "-X", "utf8", str(Path(vault) / SCRIPTS / script), *args], cwd=str(vault),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=_NO_WINDOW)


def _last(r, fallback):
    return (r.stdout.strip().splitlines() or [fallback])[-1][:80]


def row_args(key):
    """현황표 줄을 가리키는 인자: 공고 ID, 없으면 `회사|직무`"""
    if "|" in key:
        company, job = key.split("|", 1)
        return ["--company", company, "--job", job]
    return ["--id", key]


def command(action, key):
    """(스크립트, 인자) — 볼트를 고치는 한 번의 명령"""
    if action in STATUS:
        state, note = STATUS[action]
        return "status_table.py", ["set-status", *row_args(key), "--state", state, "--note", note]
    if action == "undo-status":
        return "status_table.py", ["undo-status", "--apply"]
    if action == "write":
        return "apply_state.py", ["set", f"--key={key}", "--state", "writing"]
    return "candidates.py", [action, *(["--id", key] if key else [])]


def start_writer(vault, key):
    """노션 작성 실행기를 뒤에서 시작(위젯을 꺼도 계속 돈다)"""
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File",
                      str(Path(vault) / SCRIPTS / "run_apply.ps1"), "-Vault", str(vault), "-Key", key, "-Marked"],
                     cwd=str(vault), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=_NO_WINDOW)


def decide(vault, action, key=None):
    """(성공 여부, 사용자에게 보일 한 줄)"""
    if action not in ACTIONS or not vault:
        return False, "처리할 수 없어요"
    script, args = command(action, key)
    if not (Path(vault) / SCRIPTS / script).exists() or action == "write" and not (Path(vault) / SCRIPTS / "run_apply.ps1").exists():
        return False, "볼트에서 스크립트를 찾지 못했어요"
    try:
        r = _run(vault, script, *args)
        if r.returncode:
            return False, _last(r, "처리하지 못했어요")
        if action == "write":
            try:
                start_writer(vault, key)
            except OSError:
                _run(vault, script, "set", f"--key={key}", "--state", "failed")
                _run(vault, "dashboard.py", "today", "--write")
                return False, "노션 작성을 시작하지 못했어요"
        d = _run(vault, "dashboard.py", "today", "--write")
    except (OSError, subprocess.SubprocessError):
        return False, "처리하지 못했어요"
    if d.returncode:
        return False, "고쳤지만 현황을 다시 만들지 못했어요"
    if action == "write":
        return True, "노션 작성을 시작했어요 — 몇 분 걸려요"
    return True, _last(r, "처리했어요")
