#!/usr/bin/env python3
"""위젯의 "노션 작성" 상태 기록 `Areas/취업/_widget/노션 페이지.json`. 볼트 루트에서 실행한다.

쓰는 법:
  python -I -X utf8 apply_state.py set --key <공고 ID 또는 회사|직무> --state writing|done|failed [--url 주소] [--note 한 줄]
  python -I -X utf8 apply_state.py reset --company <회사>      # 그 회사의 '완료·실패' 기록을 지워 '노션 작성' 버튼을 다시 띄운다
  python -I -X utf8 apply_state.py show --key <...>      # 그 줄의 현황표 정보와 상태(JSON)
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jc_job as J  # noqa: E402

FILE = Path("Areas/취업/_widget/노션 페이지.json")
STALE = timedelta(minutes=35)      # 실행 제한 30분 + 여유. 이보다 오래 '작성 중'이면 끊긴 것
NOTION_URL = re.compile(r"^https://(?:www\.|app\.)?notion\.(?:so|com)/[^\s\"'<>]+$")


def row_key(r):
    cid = r.get("공고 ID", "").strip()
    return cid if cid and cid != "—" else f"{r.get('기업명', '')}|{r.get('직무', '')}"


def load():
    try:
        data = json.loads(FILE.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def view(entry, now=None):
    """현황에 실을 값: None(아직 안 만듦) 또는 {state: writing|done|failed, url?}"""
    if not isinstance(entry, dict) or entry.get("state") not in ("writing", "done", "failed"):
        return None
    state = entry["state"]
    if state == "writing":
        try:
            if (now or datetime.now()) - datetime.fromisoformat(entry.get("at", "")) > STALE:
                state = "failed"
        except ValueError:
            state = "failed"
    url = entry.get("url", "")
    if state == "done" and not NOTION_URL.match(url):
        state = "failed"
    return {"state": state, **({"url": url} if state == "done" else {})}


def save(data):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["set", "show", "reset"])
    ap.add_argument("--key", default="")
    ap.add_argument("--company", default="")
    ap.add_argument("--state", choices=["writing", "done", "failed"])
    ap.add_argument("--url", default="")
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    t = J.Table()
    rows = t.as_dicts() if t.head_idx is not None else []
    if a.cmd == "reset":
        keys = {row_key(r) for r in rows if a.company and a.company in r.get("기업명", "")}
        data = load()
        gone = [k for k in keys if (view(data.get(k)) or {}).get("state") in ("done", "failed")]
        for k in gone:
            del data[k]
        if gone:
            save(data)
        print(f"기록 {len(gone)}건 지움")
        return 0 if gone else 1
    row = next((r for r in rows if row_key(r) == a.key), None)
    if row is None:
        print("현황표에 그런 줄이 없다")
        return 1
    data = load()
    if a.cmd == "show":
        print(json.dumps({"row": row, "page": view(data.get(a.key))}, ensure_ascii=False))
        return 0
    if not a.state:
        print("--state 가 필요하다")
        return 2
    if a.state == "writing" and (view(data.get(a.key)) or {}).get("state") in ("writing", "done"):
        print("이미 작성 중이거나 만든 페이지가 있다")
        return 3
    url = a.url if NOTION_URL.match(a.url) else ""
    state = "failed" if a.state == "done" and not url else a.state
    data[a.key] = {"state": state, "at": datetime.now().isoformat(timespec="seconds"), "url": url, "note": a.note[:200]}
    save(data)
    print(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
