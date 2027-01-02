#!/usr/bin/env python3
"""공고 후보함 `Areas/취업/공고 후보함.md` 관리와 1차 선별. 볼트 루트에서 실행한다.

쓰는 법:
  python -I -X utf8 candidates.py conditions                 # 검색 조건.md 를 읽어 검색어 목록·제외 조건·N·K 를 JSON으로
  python -I -X utf8 candidates.py ingest <후보.json> [--dry] [--today YYYY-MM-DD]   # 1차 선별 + 중복 제거 + 후보함 기록
  python -I -X utf8 candidates.py expire [--today YYYY-MM-DD]                      # 마감 지난 후보 정리
  python -I -X utf8 candidates.py set-state --id <공고 ID> --state 지원예정|건너뜀|본문확보|점수|새로|마감
  python -I -X utf8 candidates.py accept|reject --id <공고 ID>      # 위젯 버튼. 수락하면 현황표(지원 전)로 옮긴다 · undo 로 한 번 되돌림
  python -I -X utf8 candidates.py promote-liked [--apply]         # 예전에 수락해 '관심'으로 남은 것을 현황표로
  python -I -X utf8 candidates.py set-score --id <공고 ID> --score "78 🟡" [--state 점수] [--deadline YYYY-MM-DD] [--career "경력 3년이상"]
  python -I -X utf8 candidates.py list [--json] [--state 새로]
  python -I -X utf8 candidates.py top [--k K]                 # 미리보기 점수를 낼 후보 K건(점수 없음 · 일치 먼저, 모자라면 약함 · 마감 임박순)
  python -I -X utf8 candidates.py tidy [--apply] [--check-career] [--today …]  # 지금 후보함에 아래 '볼 만한 것만' 기준을 적용(기본 미리보기)
        --check-career: 경력 칸 정보가 없는 후보는 공고의 사이트 요약 칸(경력)을 한 건씩 받아 확인(잡코리아·사람인, 1초 간격)
  python -I -X utf8 candidates.py filtered [--days 7]         # 수집 기록(걸러낸 공고) 보기
  python -I -X utf8 candidates.py restore --id <공고 ID>      # 걸러낸 공고를 후보함으로 되살림
  python -I -X utf8 candidates.py from-table (--id <공고 ID> | --company <회사> [--job <직무>]) [--apply]
        # 지원 현황(현황표)의 'Not started' 행을 후보함으로 되돌림(아직 지원하기로 정하지 않은 공고). 기본 미리보기.
        # 현황표는 고치기 전 사본(_백업/)을 남기고 그 행만 뺀다. raw·wiki·output 문서는 지우지 않는다.

후보 JSON(모델이 검색 결과를 정규화한 것): [{"company","title","url","id","deadline"(YYYY-MM-DD 또는 ""),"region","career","source","query"}]
  `career`: 목록에 따로 적힌 경력 칸 그대로(예: "신입", "경력3년↑", "신입·경력", "경력무관"). 없으면 "". 제목에 경력 말이 없어도 이 칸으로 거른다.
  `query`(그 후보를 찾은 검색어)를 적으면 상한(N)에 걸릴 때 소스·검색어별로 번갈아 담는다(첫 검색어가 상한을 다 쓰지 않게).
1차 선별은 점수가 아니다(기획 02 §6-④): 마감 지남 · 제목의 필수 경력("n년 이상"·"경력채용"·"경력직"·"[경력]", 제목에 신입이 함께 있으면 남김) · 제목의 석사 이상 필수 ·
  제외 키워드/회사 · 이미 있는 공고 ID(현황표·raw·후보함)를 거른다. 방향은 제목이 연결 직무 키워드와 맞는지로 `일치/약함`만 표시한다.
후보함에는 '볼 만한 것만'(2026-11-02 사용자 결정): 걸러낸 공고는 지우지 않고 `_수집기록.md`(수집 기록)에 이유와 함께 옮긴다 — 같은 공고가 다시 들어오지 않게 중복 판정에도 쓴다.
  ① 제목에 직무 무관 낱말(영업·팀장·책임급·시니어·리드·인재풀·생산직 등, `검색 조건.md`의 `제외 직무 낱말`로 바꿈) ② 방향 `약함`인데 관련 낱말(AI·데이터·ML·LLM·예지보전·설비 등)도 없음
  ③ 지역 조건 밖(지역이 안 적힌 공고는 남김) ④ 점수를 냈는데 기준(기본 60, `점수 기준`) 미만이거나 게이트 🚫 ⑤ 14일(`후보 접는 기간`) 동안 손대지 않은 후보는 `후보함_지난`으로 접음(상태 `오래됨`)
쓰는 곳: 후보함, `_수집기록.md`, `_scan-log.md` 세 파일뿐(예외: `from-table`은 사용자 확인 뒤 현황표에서 그 행만 뺀다 — 사본을 남김). raw·wiki·현황표·Notes 는 건드리지 않는다.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jc_job as J  # noqa: E402
import jc_terms as T  # noqa: E402

AREA = Path("Areas/취업")
CAND = AREA / "공고 후보함.md"
COND = AREA / "검색 조건.md"
LOG = AREA / "_scan-log.md"
LEDGER = AREA / "_수집기록.md"
LEDGER_COLS = ["날짜", "회사", "공고", "공고 ID", "링크", "지역", "걸러낸 이유"]
LEDGER_HEAD = """# 수집 기록 — 후보함에 올리지 않은 공고

> `candidates.py`가 쓴다. 후보함에는 볼 만한 공고만 두고, 걸러낸 공고는 지우지 않고 여기에 이유와 함께 남긴다(같은 공고가 다시 들어오지 않게 중복 판정에도 쓴다).
> 잘못 걸러졌으면 `/job-flow`에서 "이 공고 후보함에 넣어줘"(`candidates.py restore --id <공고 ID>`).

"""
RELATED = re.compile(r"(AI|인공지능|데이터|data|ML|머신\s*러닝|딥\s*러닝|LLM|생성형|GPT|예지\s*보전|CBM|PHM|스마트\s*팩토리|설비|이상\s*탐지|시계열|RUL|MLOps|파이프라인|분석|모델|비전|Vision)", re.I)
ROLE_EXCLUDE = ["영업", "세일즈", "팀장", "책임급", "수석", "시니어", "Senior", "리드", "Lead", "인재풀", "생산직", "생산기술직", "사무보조", "마케팅", "디자이너"]
SCORE_MIN, FOLD_DAYS = 60, 14
REGION_WORDS = ["서울", "경기", "인천", "대구", "부산", "울산", "포항", "대전", "광주", "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
RAW_POSTINGS = Path("Projects/SecondBrain/raw/채용공고")
COLS = ["상태", "회사", "공고", "방향", "지역", "서류마감(D-n)", "선별 근거", "점수", "링크", "공고 ID", "발견일"]
STATES = ["새로", "본문확보", "점수", "관심", "지원예정", "건너뜀", "마감", "오래됨"]
UNDECIDED = ("새로", "본문확보", "점수")          # 아직 수락·거절하지 않은 후보
REJECTED = "거절"                                  # 수집 기록의 걸러낸 이유
H_MAIN, H_PAST = "## 후보", "## 후보함_지난"

HEAD = """# 공고 후보함

> `/job-scan`이 채우고, 수락·거절은 위젯 버튼이나 `/job-flow`로 한다. 아직 고르지 않은 공고의 목록이며 현황표와 분리돼 있다.
> 상태: `새로` → `본문확보` → `점수` → `관심`(수락) → `지원예정`(지원하기로 저장) / `마감`(정리). 거절한 공고는 여기서 지우고 `_수집기록.md`에 한 줄만 남긴다. 마감이 지난 후보는 일주일 뒤 `후보함_지난`으로 접는다(삭제 없음).

"""
TBL = "| " + " | ".join(COLS) + " |\n|" + "---|" * len(COLS) + "\n"

EXP_REQ = re.compile(r"(\d+)\s*년\s*(이상|↑|차\s*이상|~)|경력\s*(필수|\d+\s*년)|\b(\d+)\+\s*years"
                     r"|경력\s*(채용|직|사원|자\s*(채용|모집))|[\[\(【<]\s*경력\s*[\]\)】>]"   # 제목의 "경력채용·경력직·[경력]"
                     r"|\d+\s*[~\-∼〜]\s*\d+\s*년|경력\s*\d+", re.I)          # "3~5년"·"1-3년차"·"경력 3~5년"(범위, 2026-11-02 보강)
EXP_OK = re.compile(r"(신입|경력\s*무관|무관|인턴|신입\s*가능|경력자?\s*우대|\d+\s*년\s*(이하|미만))")
MASTER_REQ = re.compile(r"(석사|박사|석[·ㆍ]박사)\s*(이상\s*)?(필수|만\s*지원)|(석사|박사)\s*이상\s*(?!우대)(?!또는)")
MASTER_OK = re.compile(r"(우대|또는|가능)")


def table_rows(text, header_key):
    """## 섹션 아래의 표를 [dict] 로"""
    if header_key not in text:
        return [], None
    start = text.index(header_key)
    nxt = re.search(r"^## ", text[start + len(header_key):], flags=re.M)
    end = start + len(header_key) + (nxt.start() if nxt else len(text))
    seg = text[start:end]
    cols, rows = None, []
    for ln in seg.splitlines():
        if not ln.lstrip().startswith("|"):
            continue
        c = J.split_row(ln)
        if cols is None:
            cols = c
            continue
        if re.match(r"^[\s:-]+$", "".join(c)):
            continue
        rows.append({k: (c[i] if i < len(c) else "") for i, k in enumerate(cols)})
    return rows, (start, end)


def load():
    if not CAND.exists():
        return [], []
    text = CAND.read_text(encoding="utf-8")
    main, _ = table_rows(text, H_MAIN + "\n")
    past, _ = table_rows(text, H_PAST)
    return main, past


def render_row(d):
    return "| " + " | ".join(J.cell(d.get(c, "")) for c in COLS) + " |"


def save(main, past):
    if CAND.exists():
        J.backup_file(CAND)
    AREA.mkdir(parents=True, exist_ok=True)
    text = HEAD + H_MAIN + "\n\n" + TBL + "\n".join(render_row(d) for d in main) + ("\n" if main else "") + "\n" \
        + H_PAST + "\n\n" + TBL + "\n".join(render_row(d) for d in past) + ("\n" if past else "")
    CAND.write_text(text, encoding="utf-8", newline="\n")


def read_conditions():
    out = {"queries": [], "exclude_keywords": [], "exclude_companies": [], "N": 20, "K": 3, "public": "끔", "regions": "", "types": "",
           "role_exclude": list(ROLE_EXCLUDE), "score_min": SCORE_MIN, "fold_days": FOLD_DAYS, "allowed_regions": [],
           "jobs": [], "terms": []}
    if not COND.exists():
        return out
    text = COND.read_text(encoding="utf-8")
    section = ""
    for ln in text.splitlines():
        if ln.startswith("## "):
            section = ln[3:].strip()
            continue
        if not ln.lstrip().startswith("|"):
            continue
        c = J.split_row(ln)
        if re.match(r"^[\s:-]+$", "".join(c)) or len(c) < 2:
            continue
        if section.startswith("키워드"):
            if c[0] in ("키워드",):
                continue
            for q in re.split(r"\s*/\s*", c[0]):
                if q.strip():
                    out["queries"].append({"query": q.strip(), "direction": c[1] if len(c) > 1 else ""})
        elif section.startswith("조건"):
            k, v = c[0], c[1]
            words = [x.strip() for x in re.split(r"[,/·]", v) if x.strip() and "없음" not in x]
            if k == "직무명":
                out["jobs"] = words
            elif k in ("용어", "관심 용어"):
                out["terms"] = words
            elif "제외 직무" in k:                      # "제외" 보다 먼저 봐야 기본 낱말 목록을 바꿀 수 있다
                out["role_exclude"] = words or out["role_exclude"]
            elif "제외" in k:
                parts = [x.strip() for x in re.split(r"[,/]", v) if x.strip() and "없음" not in x]
                out["exclude_keywords"] += parts
                out["exclude_companies"] += parts
            elif "후보 최대" in k:
                m = re.search(r"\d+", v)
                out["N"] = int(m.group()) if m else 20
            elif "분석 최대" in k:
                m = re.search(r"\d+", v)
                out["K"] = int(m.group()) if m else 3
            elif "공공기관" in k:
                out["public"] = v.strip()
            elif k == "지역":
                out["regions"] = v
                out["allowed_regions"] = [w for w in REGION_WORDS if w in v]
            elif "점수 기준" in k:
                m = re.search(r"\d+", v)
                out["score_min"] = int(m.group()) if m else SCORE_MIN
            elif "접는 기간" in k:
                m = re.search(r"\d+", v)
                out["fold_days"] = int(m.group()) if m else FOLD_DAYS
            elif k == "유형":
                out["types"] = v
    if out["jobs"] or out["terms"]:
        # 직무명·용어를 적었으면 그것이 검색어다. 키워드 표는 '연결 직무' 이름표로만 쓴다
        out["keyword_queries"] = out["queries"]
        out["queries"] = [{"query": w, "direction": linked_direction(w, out["keyword_queries"])} for w in out["jobs"] + out["terms"]]
    return out


def linked_direction(word, queries):
    """직무명·용어에 대응하는 키워드 표의 연결 직무(없으면 빈칸)"""
    return next((q["direction"] for q in queries if T.canon(q["query"]) == T.canon(word)), "")


def matched(title, cond):
    """(맞은 직무명, 맞은 용어)"""
    return ([j for j in cond.get("jobs", []) if T.job_matches(title, j)],
            [t for t in cond.get("terms", []) if T.contains(title, t)])


def match_note(title, cond):
    jobs, terms = matched(title, cond)
    return " · ".join(([f"직무명 {', '.join(jobs)}"] if jobs else []) + ([f"용어 {', '.join(terms)}"] if terms else []))


def match_level(title, cond):
    """직무명·용어 둘 다 맞으면 2, 하나면 1, 없으면 0"""
    jobs, terms = matched(title, cond)
    return bool(jobs) + bool(terms)


def career_required(title, career=""):
    """제목과 목록의 경력 칸(career: '신입'·'경력3년↑'·'신입·경력'·'경력무관' 등)으로 경력 필수인지. 신입·무관·인턴이 같이 있으면 남김"""
    text = f"{title or ''} | {career or ''}"
    if EXP_OK.search(text):
        return False
    if EXP_REQ.search(text):
        return True
    return "경력" in (career or "")          # 목록 칸이 그냥 '경력'이면 경력 필수로 본다


def load_ledger():
    if not LEDGER.exists():
        return []
    rows, _ = table_rows(LEDGER.read_text(encoding="utf-8"), "## 기록")
    return rows


def save_ledger(rows):
    AREA.mkdir(parents=True, exist_ok=True)
    tbl = "| " + " | ".join(LEDGER_COLS) + " |\n|" + "---|" * len(LEDGER_COLS) + "\n"
    body = "\n".join("| " + " | ".join(J.cell(r.get(c, "")) for c in LEDGER_COLS) + " |" for r in rows)
    LEDGER.write_text(LEDGER_HEAD + "## 기록\n\n" + tbl + body + ("\n" if rows else ""), encoding="utf-8", newline="\n")


def ledger_add(entries):
    if entries:
        save_ledger(entries + load_ledger())          # 최신이 위


def region_ok(region, allowed):
    r = (region or "").strip()
    if not allowed or not r or r in ("미기재", "—"):
        return True
    return any(a in r for a in allowed) or any(w in r for w in ("원격", "재택"))


def screen(title, direction, region, cond):
    """후보함에 올리지 않을 이유(없으면 None). ①직무 무관 낱말 ②직무명·용어 어느 것도 안 맞음(안 적었으면: 방향 약함+관련 낱말 없음) ③지역 밖"""
    low = (title or "").lower()
    for w in cond.get("role_exclude", ROLE_EXCLUDE):
        if w and w.lower() in low:
            return f"직무 무관 낱말({w})"
    if cond.get("jobs") or cond.get("terms"):
        if not match_level(title or "", cond):             # 하나만 맞아도 가져온다
            return "직무명·용어에 맞는 말 없음"
    elif not str(direction).startswith("일치") and not RELATED.search(title or ""):
        return "방향 약함(관련 낱말 없음)"
    if not region_ok(region, cond.get("allowed_regions", [])):
        return f"지역 밖({region})"
    return None


def score_reject(score, cond):
    """점수를 냈는데 기준 미만이거나 게이트 🚫 이면 이유. 미산출·빈칸은 None"""
    t = (score or "").strip()
    if "🚫" in t:
        return "게이트(" + t.split("🚫", 1)[1].strip() + ")"
    m = re.match(r"^(\d{1,3})\b", t)
    if m and int(m.group(1)) < cond.get("score_min", SCORE_MIN):
        return f"점수 낮음({t})"
    return None


def to_ledger_row(d, why, today):
    return {"날짜": today.isoformat(), "회사": d.get("회사", ""), "공고": d.get("공고", ""), "공고 ID": d.get("공고 ID", ""),
            "링크": d.get("링크", ""), "지역": d.get("지역", ""), "걸러낸 이유": why}


def known_ids():
    ids = set()
    t = J.Table()
    if t.head_idx is not None and not t.problems():
        ids |= {d["공고 ID"].strip() for d in t.as_dicts() if d["공고 ID"] not in ("", "—")}
    main, past = load()
    ids |= {d["공고 ID"].strip() for d in main + past if d["공고 ID"]}
    ids |= {r["공고 ID"].strip() for r in load_ledger() if r.get("공고 ID", "").strip() not in ("", "—")}
    raw_text = ""
    if RAW_POSTINGS.exists():
        for f in RAW_POSTINGS.glob("*.md"):
            try:
                raw_text += f.read_text(encoding="utf-8")[:3000] + "\n"
            except OSError:
                pass
    return ids, raw_text


def id_in_raw(cid, raw_text):
    if not cid:
        return False
    num = cid.split(":", 1)[-1]
    site = cid.split(":", 1)[0]
    pat = {"jobkorea": r"(GI_Read/|Gno=|jobkorea:)", "saramin": r"(rec_idx=|saramin:)", "wanted": r"(/wd/|wanted:)"}.get(site, r"(" + re.escape(site) + r":)")
    return re.search(r"(출처|공고 ID):.*" + pat + re.escape(num) + r"(\D|$)", raw_text) is not None


def d_label(d, today):
    n = (d - today).days
    return f"D-{n}" if n > 0 else ("D-day" if n == 0 else f"D+{-n}")


def direction_of(title, queries, cond=None):
    if cond and match_level(title, cond):
        hits = sum(matched(title, cond), [])
        linked = next((d for d in (linked_direction(w, cond.get("keyword_queries", [])) for w in hits) if d), "")
        return f"일치({linked})" if linked else "일치"
    low = title.lower()
    for q in queries:
        words = [w for w in re.split(r"\s+", q["query"].lower()) if w]
        if words and all(T.contains(title, w) for w in words) or q["query"].lower() in low or T.contains(title, q["query"]):
            return f"일치({q['direction']})" if q["direction"] else "일치"
    # 낱말 일부만 겹치면 약함 판정 대신 '약함'
    return "약함"


def cmd_conditions(a):
    print(json.dumps(read_conditions(), ensure_ascii=False, indent=1))
    return 0


def log_line(msg):
    AREA.mkdir(parents=True, exist_ok=True)
    now = J.datetime.now(J.KST).strftime("%Y-%m-%d %H:%M")
    if not LOG.exists():
        LOG.write_text("# 스캔 로그\n\n> `/job-scan` 실행 기록(실행 시각 KST). 마감까지 남은 일수는 실행 시각 기준이다.\n\n", encoding="utf-8")
    with LOG.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"- {now} · {msg}\n")


def interleave(items):
    """상한(N)이 첫 검색어 결과로 다 차 버리지 않게, 후보를 (소스, 검색어)별로 번갈아 한 건씩 놓는다. 같은 입력이면 같은 순서.
    후보에 `query` 가 없으면(또는 한 묶음뿐이면) 받은 순서를 그대로 쓴다."""
    groups, order = {}, []
    for it in items:
        key = (it.get("source", ""), it.get("query", ""))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(it)
    if len(order) < 2:
        return items
    out = []
    for i in range(max(len(g) for g in groups.values())):
        for key in order:
            if i < len(groups[key]):
                out.append(groups[key][i])
    return out


def cmd_ingest(a):
    today = J.parse_date(a.today) if a.today else J.today_kst()
    items = interleave(json.loads(Path(a.file).read_text(encoding="utf-8")))
    cond = read_conditions()
    items.sort(key=lambda it: -match_level(it.get("title", ""), cond))      # 둘 다 맞는 공고가 상한(N) 안에 먼저 든다(같은 수준은 순서 유지)
    ids, raw_text = known_ids()
    main, past = load()
    seen = set(ids)
    rejected_links = {r.get("링크", "").strip() for r in load_ledger() if r.get("걸러낸 이유", "").startswith(REJECTED)} - {""}
    added, stats = [], {"중복": 0, "마감 지남": 0, "경력 제외": 0, "학력 제외": 0, "제외 조건": 0, "볼 필요 낮음": 0, "상한 초과": 0}
    ledger = []

    def drop(it, why, key):
        stats[key] += 1
        ledger.append({"날짜": today.isoformat(), "회사": it.get("company", ""), "공고": it.get("title", ""),
                       "공고 ID": (it.get("id") or "").strip() or "—", "링크": it.get("url", ""), "지역": it.get("region", ""),
                       "걸러낸 이유": why})
    same_firm, no_url = [], []
    stats["주소 없음"] = 0
    for it in items:
        cid = (it.get("id") or "").strip()
        title, comp = it.get("title", ""), it.get("company", "")
        it["url"] = J.web_url(it.get("url"), cid)        # 빠졌거나 반쪽이면 공고 ID로 만든다
        if (cid and (cid in seen or id_in_raw(cid, raw_text))) or (it["url"] and it["url"] in rejected_links):
            stats["중복"] += 1
            continue
        dl = None
        if it.get("deadline"):
            try:
                dl = J.parse_date(it["deadline"])
            except ValueError:
                dl = None
        if dl and dl < today:
            stats["마감 지남"] += 1          # 마감 지난 공고는 기록하지 않는다(다시 와도 또 걸러짐)
            continue
        if career_required(title, it.get("career", "")):
            drop(it, "경력 필수(" + ("목록: " + it["career"] if it.get("career") else "제목") + ")", "경력 제외")
            continue
        if MASTER_REQ.search(title) and not MASTER_OK.search(title):
            drop(it, "석사 이상 필수(제목)", "학력 제외")
            continue
        if any(k and (k in title or k in comp or T.contains(title, k)) for k in cond["exclude_keywords"]) or comp in cond["exclude_companies"]:
            drop(it, "제외 키워드·회사", "제외 조건")
            continue
        direction = direction_of(title, cond["queries"], cond)
        why = screen(title, direction, it.get("region", ""), cond)
        if why:
            drop(it, why, "볼 필요 낮음")
            continue
        if len(added) >= cond["N"]:
            stats["상한 초과"] += 1
            continue
        if not it["url"]:                               # 열어 볼 수 없는 공고는 올리지 않는다(기록도 안 해 다시 수집할 수 있게)
            stats["주소 없음"] += 1
            no_url.append(f"{comp} · {title}")
            continue
        why = [match_note(title, cond)] if match_level(title, cond) else []
        if dl is None:
            why.append("마감 여부 미확인")
        if it.get("source"):
            why.append(f"소스 {it['source']}")
        if it.get("career"):
            why.append(f"경력 칸 {it['career']}")
        d = {"상태": "새로", "회사": comp, "공고": title, "방향": direction, "지역": it.get("region", "") or "미기재",
             "서류마감(D-n)": (f"{dl.isoformat()} ({d_label(dl, today)})" if dl else "마감일 미정"), "선별 근거": " · ".join(why) or "제목·태그 기준",
             "점수": "", "링크": it.get("url", ""), "공고 ID": cid or "—", "발견일": today.isoformat()}
        for ex in main + past + added:
            if ex["회사"] == comp and ex["서류마감(D-n)"][:10] == d["서류마감(D-n)"][:10] and dl is not None and ex["공고 ID"] != d["공고 ID"]:
                same_firm.append(f"{comp} {title} ↔ {ex['공고']}")
        added.append(d)
        if cid:
            seen.add(cid)
    res = {"added": len(added), "filtered": len(ledger), "stats": stats, "same_posting_maybe": same_firm, "no_url": no_url, "more_exists": stats["상한 초과"] > 0,
           "rows": [{"id": d["공고 ID"], "company": d["회사"], "title": d["공고"], "direction": d["방향"], "deadline": d["서류마감(D-n)"]} for d in added]}
    if a.dry:
        res["dry"] = True
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if added:
        save(added + main, past)
    ledger_add(ledger)
    log_line(f"수집 후보 {len(items)}건 → 추가 {len(added)} · 걸러 기록 {len(ledger)}(볼 필요 낮음 {stats['볼 필요 낮음']}) · 중복 {stats['중복']} · 마감 지남 {stats['마감 지남']} · 경력 제외 {stats['경력 제외']} · 학력 제외 {stats['학력 제외']} · 제외 조건 {stats['제외 조건']} · 주소 없음 {stats['주소 없음']}" + (" · 더 있음(상한 초과)" if res["more_exists"] else ""))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def stale(d, today, days):
    try:
        return (today - J.parse_date(d.get("발견일", ""))).days >= days
    except ValueError:
        return False


def cmd_expire(a):
    today = J.parse_date(a.today) if a.today else J.today_kst()
    main, past = load()
    fold_days = read_conditions()["fold_days"]
    moved, marked = 0, 0
    keep = []
    for d in main:
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", d["서류마감(D-n)"])
        if m and d["상태"] in UNDECIDED + ("관심",):
            dl = J.parse_date(m.group(1))
            if dl < today:
                d["상태"] = "마감"
                marked += 1
            else:
                d["서류마감(D-n)"] = f"{dl.isoformat()} ({d_label(dl, today)})"
        if d["상태"] in UNDECIDED and stale(d, today, fold_days):          # 수락한 '관심'은 오래돼도 접지 않는다
            d["상태"] = "오래됨"
            past.append(d)
            moved += 1
            continue
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", d["서류마감(D-n)"])
        if d["상태"] == "마감" and m and (today - J.parse_date(m.group(1))).days >= 7:
            past.append(d)
            moved += 1
        else:
            keep.append(d)
    if marked or moved:
        save(keep, past)
    print(f"마감으로 표시 {marked}건 · 후보함_지난으로 접음 {moved}건")
    return 0


def cmd_set_state(a):
    if a.state not in STATES:
        J.die(f"상태는 {STATES} 중 하나", 2)
    main, past = load()
    hit = [d for d in main if d["공고 ID"] == a.id]
    if not hit:
        print("그 공고 ID 후보가 없다")
        return 1
    hit[0]["상태"] = a.state
    save(main, past)
    print(f"{hit[0]['회사']} → {a.state}")
    return 0


# ---------- 수락 · 거절 · 되돌리기 (위젯 버튼과 /job-flow 가 함께 쓴다) ----------
LAST = AREA / "_scan-cache" / "마지막-결정.json"


def row_key(d):
    """공고 ID, 없으면 링크"""
    cid = d.get("공고 ID", "").strip()
    return cid if cid and cid != "—" else d.get("링크", "").strip()


def decide(action, key):
    main, past = load()
    hit = next((d for d in main if key and row_key(d) == key), None)
    if hit is None:
        print("후보함에 그 공고가 없다")
        return 1
    before = dict(hit)
    today = J.today_kst()
    added = None
    if action == "accept":
        t = J.Table()
        if t.head_idx is None and Path(J.FILE_TABLE).exists() or t.head_idx is not None and t.problems():
            print("현황표 형식 문제 — 고치지 않았다")
            return 2
        added = add_to_table(t, [hit], today)
        save([d for d in main if d is not hit], past)
    else:
        save([d for d in main if d is not hit], past)
        ledger_add([to_ledger_row(hit, REJECTED, today)])
    LAST.parent.mkdir(parents=True, exist_ok=True)
    LAST.write_text(json.dumps({"action": action, "row": before, **({"added": added[0]} if added else {})}, ensure_ascii=False), encoding="utf-8")
    result = "거절(후보함에서 지움)" if action != "accept" else ("진행 중에 올림(지원 전)" if added else "이미 현황표에 있음")
    print(f"{before['회사']} · {before['공고']} → {result}")
    return 0


# ---------- 수락 → 현황표(2027-01-02 사용자 결정: 수락하면 바로 '진행 중 · 지원 전') ----------
JOB_WORDS = (("CBM시스템개발자", ("cbm", "예지보전", "예지 보전", "pdm")), ("MES", ("mes", "mom", "생산관리시스템")),
             ("LLM응용", ("llm", "rag", "agent", "에이전트", "생성형")), ("제조AI", ("제조", "설비", "스마트팩토리", "공정")),
             ("데이터", ("데이터", "data", "분석")))
CHANNELS = {"jobkorea": "잡코리아", "saramin": "사람인", "wanted": "원티드"}


def job_of(title):
    t = title.lower()
    for job, words in JOB_WORDS:
        if any(w in t for w in words):
            return job
    return "기타"


def table_row(d, today):
    title = d.get("공고", "").replace("[", "(").replace("]", ")").replace("|", "/").strip()
    url = J.web_url(d.get("링크"), d.get("공고 ID"))
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", d.get("서류마감(D-n)", "").strip())
    pid = d.get("공고 ID", "").strip() or "—"
    score = d.get("점수", "").strip()
    region = d.get("지역", "").strip()
    return {"기업명": d.get("회사", ""), "직무": job_of(title), "진행상태": "Not started",
            "유형": "인턴" if "인턴" in title else ("신입" if "신입" in title else ""),
            "서류마감": m.group(1) if m else "", "공고": f"[{title}]({url})" if url and title else title,
            "공고 ID": pid, "채널": CHANNELS.get(pid.split(":")[0], ""), "상태일": today.isoformat(),
            "메모": f"{today.isoformat()} 후보함에서 수락", "적합도": score if J.fit_ok(score) else "",
            "지역": region if region in J.REGIONS else ("미기재" if not region else "그 밖"), "최종 단계": "Not started"}


def same_row(row, d):
    if d["공고 ID"] not in ("", "—"):
        return row["공고 ID"].strip() == d["공고 ID"]
    return row["기업명"] == d["기업명"] and row["공고"] == d["공고"]


def add_to_table(t, cands, today):
    """현황표에 없는 것만 줄로 더한다. 더한 줄(dict) 목록"""
    rows = t.as_dicts() if t.head_idx is not None else []
    added = []
    for c in cands:
        d = table_row(c, today)
        if not any(same_row(r, d) for r in rows):
            rows.append(d)
            added.append(d)
    if added:
        t.save(rows)
    return added


def cmd_promote_liked(a):
    """예전에 수락해 후보함에 '관심'으로 남은 공고를 현황표로 옮긴다(한 번만 쓰는 정리). 기본은 미리보기"""
    main, past = load()
    liked = [d for d in main if d["상태"] == "관심"]
    t = J.Table()
    if t.head_idx is not None and t.problems():
        print("현황표 형식 문제 — 고치지 않는다")
        return 2
    print(f"{'[적용]' if a.apply else '[미리보기]'} 수락해 둔 공고 {len(liked)}건 → 진행 중(지원 전)")
    for d in liked:
        print(f"  {d['회사']} · {d['공고']}")
    if a.apply and liked:
        add_to_table(t, liked, J.today_kst())
        save([d for d in main if d["상태"] != "관심"], past)
    return 0


def cmd_accept(a):
    return decide("accept", a.id.strip())


def cmd_reject(a):
    return decide("reject", a.id.strip())


def cmd_undo(a):
    if not LAST.exists():
        print("되돌릴 결정이 없다")
        return 1
    last = json.loads(LAST.read_text(encoding="utf-8"))
    row, key = last["row"], row_key(last["row"])
    main, past = load()
    main = [d for d in main if row_key(d) != key]
    added = last.get("added")
    if added:                              # 수락 되돌리기: 그때 더한 줄만, 아직 지원 전일 때만 뺀다
        t = J.Table()
        rows = t.as_dicts() if t.head_idx is not None and not t.problems() else None
        hit = next((r for r in rows or [] if same_row(r, added)), None)
        if hit is None or hit["진행상태"] != "Not started":
            print("진행 중에서 이미 바뀌어 되돌리지 않았다")
            return 4
        t.save([r for r in rows if r is not hit])
    if last["action"] == "reject":
        rows = load_ledger()
        gone = next((r for r in rows if r.get("걸러낸 이유") == REJECTED and r.get("공고 ID") == row.get("공고 ID")
                     and r.get("링크") == row.get("링크")), None)
        if gone is not None:
            save_ledger([r for r in rows if r is not gone])
    save([row] + main, past)
    LAST.unlink()
    print(f"{row['회사']} · {row['공고']} → 되돌렸다({row['상태']})")
    return 0


def cmd_set_score(a):
    main, past = load()
    hit = [d for d in main if d["공고 ID"] == a.id]
    if not hit:
        print("그 공고 ID 후보가 없다")
        return 1
    liked = hit[0]["상태"] == "관심"
    hit[0]["점수"] = a.score
    hit[0]["상태"] = "관심" if liked else (a.state or "점수")
    why = score_reject(a.score, read_conditions())
    if a.career and career_required("", a.career):
        why = f"경력 필수(공고 요약 칸: {a.career})"
    if a.deadline:                      # 본문에서 확인한 마감일(목록에는 없던 것). 잘못된 형식이면 고치지 않는다
        try:
            dl = J.parse_date(a.deadline)
            hit[0]["서류마감(D-n)"] = f"{dl.isoformat()} ({d_label(dl, J.today_kst())})"
            hit[0]["선별 근거"] = hit[0]["선별 근거"].replace("마감 여부 미확인", "마감 본문 확인").strip(" ·")
        except ValueError:
            print(f"마감일 형식이 아님(무시): {a.deadline}")
    if why and not liked:                 # 사용자가 수락한 공고는 점수가 낮아도 빼지 않는다
        ledger_add([to_ledger_row(hit[0], why, J.today_kst())])
        main = [d for d in main if d is not hit[0]]
        save(main, past)
        print(f"{hit[0]['회사']} 점수 {a.score} → 후보함에서 빼서 수집 기록으로({why})")
        return 0
    save(main, past)
    print(f"{hit[0]['회사']} 점수 {a.score}")
    return 0


def cmd_top(a):
    """미리보기 점수를 낼 후보 K건: 상태 새로·본문확보 · 점수 없음. 방향 `일치`를 먼저, 모자라면 `약함`으로 채운다
    (약함도 사이트 검색에 걸린 공고다 — 제목에 검색어가 그대로 없을 뿐). 각 묶음 안에서는 마감 임박순, 마감 미정은 최근 발견순."""
    cond = read_conditions()
    k = a.k if a.k is not None else cond["K"]
    main, _ = load()
    pool = [d for d in main if d["상태"] in ("새로", "본문확보") and not d["점수"].strip()]

    def deadline(d):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", d["서류마감(D-n)"])
        return J.parse_date(m.group(1)) if m else None
    dated = sorted((d for d in pool if deadline(d)), key=lambda d: (deadline(d), d["공고 ID"]))          # 마감 있는 것 먼저(임박순)
    undated = sorted((d for d in pool if not deadline(d)), key=lambda d: (d["발견일"], d["공고 ID"]), reverse=True)   # 미정은 최근 발견순
    pool = dated + undated
    pool = [d for d in pool if d["방향"].startswith("일치")] + [d for d in pool if not d["방향"].startswith("일치")]
    pool.sort(key=lambda d: -match_level(d["공고"], cond))          # 직무명·용어 둘 다 맞는 것 먼저(안 적었으면 순서 그대로)
    print(json.dumps([{"id": d["공고 ID"], "company": d["회사"], "title": d["공고"], "url": d["링크"], "deadline": d["서류마감(D-n)"],
                       "region": d["지역"]} for d in pool[:k]], ensure_ascii=False, indent=1))
    return 0


def site_career(pid):
    """공고 요약 페이지 1장만 받아 사이트 요약 칸의 경력 값. 실패하면 ''"""
    import time
    try:
        import fetch_posting as FP
        main_url, reqs = FP.targets(pid.strip(), None)
    except (ValueError, ImportError):
        return ""
    time.sleep(1)
    st, ctype, raw = FP.get(reqs[0][1], main_url)
    if st != 200 or not raw:
        return ""
    return FP.career_hint(FP.meta_summary(FP.decode(raw, ctype))) or ""


def cmd_tidy(a):
    """지금 후보함(새로·본문확보·점수)에 '볼 만한 것만' 기준을 적용. 기본은 미리보기"""
    today = J.parse_date(a.today) if a.today else J.today_kst()
    cond = read_conditions()
    main, past = load()
    keep, to_ledger, to_past = [], [], []
    for d in main:
        if d["상태"] not in ("새로", "본문확보", "점수"):
            keep.append(d)
            continue
        m = re.search(r"경력 칸 ([^·]+)", d.get("선별 근거", ""))
        career = m.group(1).strip() if m else ""
        if not career and a.check_career:
            career = site_career(d.get("공고 ID", ""))
            if career:
                d["선별 근거"] = (d.get("선별 근거", "").rstrip(" ·") + f" · 경력 칸 {career}").strip(" ·")
        why = (("경력 필수(제목·공고 요약 칸)" if career_required(d.get("공고", ""), career) else None)
               or score_reject(d.get("점수", ""), cond) or screen(d.get("공고", ""), d.get("방향", ""), d.get("지역", ""), cond))
        if why:
            to_ledger.append((d, why))
        elif stale(d, today, cond["fold_days"]):
            to_past.append(d)
        else:
            keep.append(d)
    print(f"# 후보함 정리 {'(적용)' if a.apply else '미리보기'} — 지금 {len(main)}건 → 남김 {len(keep)} · 수집 기록으로 {len(to_ledger)} · 지난으로 접음 {len(to_past)}\n")
    print("## 남김\n")
    for d in keep:
        print(f"- [{d['상태']}] {d['회사']} · {d['공고']} · {d['방향']} · {d['지역']} · 점수 {d['점수'] or '—'}")
    print("\n## 수집 기록으로 옮김(지우지 않음)\n")
    for d, why in to_ledger:
        print(f"- {d['회사']} · {d['공고']} — {why}")
    print(f"\n## 후보함_지난으로 접음({cond['fold_days']}일 넘게 손대지 않음)\n")
    for d in to_past:
        print(f"- {d['회사']} · {d['공고']} · 발견 {d['발견일']}")
    if not a.apply:
        print("\n[미리보기] 아무것도 바꾸지 않았다. 적용하려면 --apply")
        return 0
    ledger_add([to_ledger_row(d, why, today) for d, why in to_ledger])
    for d in to_past:
        d["상태"] = "오래됨"
    save(keep, past + to_past)
    log_line(f"후보함 정리 → 남김 {len(keep)} · 수집 기록으로 {len(to_ledger)} · 지난으로 {len(to_past)}")
    return 0


def cmd_filtered(a):
    today = J.today_kst()
    rows = [r for r in load_ledger() if not a.days or _days_ago(r.get("날짜", ""), today) <= a.days]
    print(f"# 수집 기록(걸러낸 공고) — 최근 {a.days}일 {len(rows)}건\n")
    for r in rows:
        print(f"- {r['날짜']} · {r['회사']} · {r['공고']} · {r['공고 ID']} — {r['걸러낸 이유']}")
    return 0


def _days_ago(s, today):
    try:
        return (today - J.parse_date(s)).days
    except ValueError:
        return 9999


def cmd_restore(a):
    rows = load_ledger()
    hit = [r for r in rows if r.get("공고 ID", "").strip() == a.id.strip()]
    if not hit:
        print("수집 기록에 그 공고 ID가 없다")
        return 1
    r = hit[0]
    today = J.today_kst()
    main, past = load()
    d = {"상태": "새로", "회사": r["회사"], "공고": r["공고"], "방향": direction_of(r["공고"], read_conditions()["queries"]),
         "지역": r.get("지역", "") or "미기재", "서류마감(D-n)": "마감일 미정", "선별 근거": f"되살림({r['걸러낸 이유']})",
         "점수": "", "링크": r.get("링크", ""), "공고 ID": r["공고 ID"], "발견일": today.isoformat()}
    save([d] + main, past)
    save_ledger([x for x in rows if x is not r])
    print(f"{r['회사']} · {r['공고']} → 후보함으로 되살림")
    return 0


def cmd_from_table(a):
    today = J.today_kst()
    t = J.Table()
    if t.head_idx is None or t.problems():
        print("현황표가 없거나 형식 문제 — 고치지 않는다")
        return 1
    rows = t.as_dicts()
    if a.id:
        hit = [r for r in rows if r["공고 ID"].strip() == a.id.strip()]
    else:
        hit = [r for r in rows if r["기업명"] == a.company and (not a.job or r["직무"] == a.job)]
    if not hit:
        print("현황표에 그런 행이 없다")
        return 1
    if len(hit) > 1:
        print("해당하는 행이 둘 이상이다 — 공고 ID(--id)나 직무(--job)로 하나를 고른다:")
        for r in hit:
            print(f"  {r['기업명']} | {r['직무']} | {r['공고 ID']} | {r['진행상태']}")
        return 5
    r = hit[0]
    if r["진행상태"] != "Not started":
        print(f"{r['기업명']}은 진행상태가 `{r['진행상태']}`이라 되돌리지 않는다(Not started 인 행만)")
        return 4
    m = re.match(r"^\[\[(.+?)\]\]$", r["공고"].strip())
    target = (m.group(1).replace("\\|", "|").split("|")[0] if m else r["공고"]).strip()
    title = target[len("채용공고_" + r["기업명"]):].strip() if target.startswith("채용공고_" + r["기업명"]) else (r["직무"] or target)
    dl = ""
    if r["서류마감"].strip():
        try:
            d = J.parse_date(r["서류마감"])
            dl = f"{d.isoformat()} ({d_label(d, today)})"
        except ValueError:
            dl = ""
    cand = {"상태": "점수" if re.match(r"^\d", r["적합도"].strip()) else "새로", "회사": r["기업명"], "공고": title or r["직무"],
            "방향": "일치", "지역": r["지역"] or "미기재", "서류마감(D-n)": dl or "마감일 미정",
            "선별 근거": f"현황표에서 되돌림 {today.isoformat()} · 공고 문서 [[{target}]]" if m else f"현황표에서 되돌림 {today.isoformat()}",
            "점수": r["적합도"], "링크": J.web_url("", r["공고 ID"]), "공고 ID": r["공고 ID"] or "—", "발견일": today.isoformat()}
    print(f"[{'적용' if a.apply else '미리보기'}] 현황표 → 후보함: {r['기업명']} · {r['직무']} · {r['공고 ID']} · 적합도 {r['적합도'] or '—'}")
    print(f"  후보함에 넣을 줄: [{cand['상태']}] {cand['회사']} · {cand['공고']} · 마감 {cand['서류마감(D-n)']} · 점수 {cand['점수'] or '—'}")
    print("  현황표에서는 이 행만 빠진다(고치기 전 사본은 Areas/취업/_백업/). raw·wiki·output 공고 문서는 그대로 둔다.")
    if not a.apply:
        print("[미리보기] 바꾸지 않았다. 적용하려면 --apply")
        return 0
    main, past = load()
    if any(x["공고 ID"] == cand["공고 ID"] and cand["공고 ID"] != "—" for x in main + past):
        main = [x for x in main if x["공고 ID"] != cand["공고 ID"]]
        past = [x for x in past if x["공고 ID"] != cand["공고 ID"]]
    save([cand] + main, past)
    t.save([x for x in rows if x is not r])
    log_line(f"현황표에서 후보함으로 되돌림: {r['기업명']} · {r['공고 ID']}")
    print("완료")
    return 0


def cmd_list(a):
    main, past = load()
    rows = [d for d in main if not a.state or d["상태"] == a.state]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for i, d in enumerate(rows, 1):
            print(f"{i}. [{d['상태']}] {d['회사']} · {d['공고']} · {d['방향']} · {d['서류마감(D-n)']} · 점수 {d['점수'] or '—'} · {d['공고 ID']}")
        if not rows:
            print("(후보 없음)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("conditions")
    p = sub.add_parser("ingest"); p.add_argument("file"); p.add_argument("--dry", action="store_true"); p.add_argument("--today")
    p = sub.add_parser("expire"); p.add_argument("--today")
    p = sub.add_parser("set-state"); p.add_argument("--id", required=True); p.add_argument("--state", required=True)
    p = sub.add_parser("accept"); p.add_argument("--id", required=True, help="공고 ID(없으면 링크)")
    p = sub.add_parser("reject"); p.add_argument("--id", required=True, help="공고 ID(없으면 링크)")
    sub.add_parser("undo")
    p = sub.add_parser("promote-liked"); p.add_argument("--apply", action="store_true")
    p = sub.add_parser("set-score"); p.add_argument("--id", required=True); p.add_argument("--score", required=True); p.add_argument("--state"); p.add_argument("--deadline"); p.add_argument("--career")
    p = sub.add_parser("list"); p.add_argument("--json", action="store_true"); p.add_argument("--state")
    p = sub.add_parser("top"); p.add_argument("--k", type=int)
    p = sub.add_parser("tidy"); p.add_argument("--apply", action="store_true"); p.add_argument("--today"); p.add_argument("--check-career", action="store_true")
    p = sub.add_parser("filtered"); p.add_argument("--days", type=int, default=7)
    p = sub.add_parser("restore"); p.add_argument("--id", required=True)
    p = sub.add_parser("from-table"); p.add_argument("--id"); p.add_argument("--company"); p.add_argument("--job"); p.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    return {"conditions": cmd_conditions, "ingest": cmd_ingest, "expire": cmd_expire, "set-state": cmd_set_state,
            "set-score": cmd_set_score, "list": cmd_list, "accept": cmd_accept, "reject": cmd_reject, "undo": cmd_undo, "promote-liked": cmd_promote_liked, "top": cmd_top,
            "tidy": cmd_tidy, "filtered": cmd_filtered, "restore": cmd_restore, "from-table": cmd_from_table}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
