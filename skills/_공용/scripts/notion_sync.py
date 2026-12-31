#!/usr/bin/env python3
"""Notion 반영의 '계산' 부분. 볼트 루트에서 실행한다. Notion을 직접 부르지 않는다(쓰기는 모델이 Notion 도구로, 이 스크립트는 무엇을 올릴지 정한다).

쓰는 법:
  python -I -X utf8 notion_sync.py schema                             # 지원 현황 표의 기대 칸(이름·종류·선택지)
  python -I -X utf8 notion_sync.py status                             # 설정(on/off)·연결·매핑 수·밀린 반영 수 (JSON)
  python -I -X utf8 notion_sync.py link --table 지원현황 --ds collection://…   [--hub <상위 페이지 주소>]
  python -I -X utf8 notion_sync.py plan --table 지원현황 [--key K]      # 현황표에서 올릴 줄을 만들고 action(create/update/same)을 붙인다
  python -I -X utf8 notion_sync.py record --table 지원현황 --key K --page <노션 페이지 주소> --hash H
  python -I -X utf8 notion_sync.py lookup --table 지원현황 --key K      # 매핑에서 페이지 주소
  python -I -X utf8 notion_sync.py pending add --table 지원현황 --key K --why 이유 | pending list | pending clear [--table T --key K]
  python -I -X utf8 notion_sync.py diff --notion 노션행.json             # 노션에서 가져온 행과 볼트 현황표 비교(고르지 않음)

규칙(2026-12-31 사용자 결정 "표 하나·5칸·묻지 않고 반영"):
  - Notion에는 지원 현황 표 하나만 올린다. 보이는 칸은 기업명·직무명·진행상태·서류마감·공고 링크, `공고 ID`는 짝 찾기용(보기에서 숨김).
  - 볼트 → Notion 한 방향이 기본. Notion → 볼트는 diff 로 차이만 보여 준다.
  - 연결 정보(`_notion-연결.md`)·매핑(`_notion-매핑.md`)·밀린 반영(`_notion-대기.md`)은 볼트 `Areas/취업/`에만 둔다(저장소에 넣지 않는다).
    예전에 쓰던 다른 표의 줄이 남아 있으면 그대로 두고 쓰지 않는다.
  - 밀린 반영에는 내용을 복사하지 않고 "무엇을"만 적는다.
  - 이 스크립트가 쓰는 파일은 위 세 파일뿐이다.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jc_job as J  # noqa: E402
from dashboard import posting_title  # noqa: E402

AREA = Path("Areas/취업")
SETTING = AREA / "설정.md"
F_LINK = AREA / "_notion-연결.md"
F_MAP = AREA / "_notion-매핑.md"
F_PEND = AREA / "_notion-대기.md"
RAW_POSTINGS = Path("Projects/SecondBrain/raw/채용공고")

# 표 이름 → 칸 정의. 종류: title/text/select/date/url
TABLES = {
    "지원현황": {"name": "📋 지원 현황", "title": "기업명", "props": {
        "기업명": ("title",), "직무명": ("text",), "진행상태": ("select", J.STATES), "서류마감": ("date",),
        "공고 링크": ("url",), "공고 ID": ("text",)}},
}
VIEW = ["기업명", "직무명", "진행상태", "서류마감", "공고 링크"]      # Notion 보기에 보이는 칸(공고 ID는 숨김)


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def die(msg, code=2):
    print(msg, file=sys.stderr)
    sys.exit(code)


# ---------- 볼트의 작은 표 파일 ----------
def read_md_table(path):
    if not path.exists():
        return []
    cols, rows = None, []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.lstrip().startswith("|"):
            continue
        c = J.split_row(ln)
        if cols is None:
            cols = c
            continue
        if re.match(r"^[\s:-]+$", "".join(c)):
            continue
        rows.append({k: (c[i] if i < len(c) else "") for i, k in enumerate(cols)})
    return rows


def write_md_table(path, head, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    L = [head, "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    L += ["| " + " | ".join(J.cell(r.get(k, "")) for k in cols) + " |" for r in rows]
    path.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")


MAP_COLS = ["표", "키", "노션 페이지", "올린 날", "지문"]
MAP_HEAD = "# Notion 매핑\n\n> notion_sync.py 가 쓴다. 볼트의 한 건(키)과 Notion 페이지의 짝. 지워져도 다음 반영 때 키로 다시 찾는다(중복을 만들지 않게 먼저 확인)."
LINK_COLS = ["표", "데이터 소스"]
LINK_HEAD = "# Notion 연결\n\n> notion_sync.py link 가 쓴다. 이 볼트의 내용을 올릴 Notion 표. 개인 Notion 주소라 저장소에 넣지 않는다."
PEND_COLS = ["날짜", "표", "키", "이유"]
PEND_HEAD = "# Notion 밀린 반영\n\n> `notion: on`인데 연결이 안 돼 못 올린 건. 내용은 복사하지 않는다(볼트가 원본). 다음 연결 때 \"밀린 반영 N건\"으로 묻는다."


def notion_setting():
    for r in read_md_table(SETTING):
        k = (r.get("항목") or next(iter(r.values()), "")).strip()
        if k == "notion":
            return (r.get("값") or "").strip() or "off"
    return "off"


def links():
    hub = ""
    if F_LINK.exists():
        m = re.search(r"^상위 페이지:\s*(\S+)", F_LINK.read_text(encoding="utf-8"), flags=re.M)
        hub = m.group(1) if m else ""
    return {r["표"]: r["데이터 소스"] for r in read_md_table(F_LINK) if r.get("표")}, hub


def mapping():
    return {(r["표"], r["키"]): r for r in read_md_table(F_MAP)}


def props_hash(props):
    return hashlib.sha1(json.dumps(props, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


# ---------- 값 정리 ----------
def iso(s):
    try:
        return J.parse_date(s.strip()).isoformat() if s and s.strip() else None
    except ValueError:
        return None


def posting_url(pid):
    """공고 ID → 원문 주소. raw 의 `출처:` 줄을 먼저 보고, 없으면 ID 형식으로 만든다."""
    pid = (pid or "").strip()
    if not pid or pid == "—":
        return None
    if RAW_POSTINGS.exists():
        for f in RAW_POSTINGS.glob("*.md"):
            try:
                head = f.read_text(encoding="utf-8").splitlines()[:20]
            except OSError:
                continue
            if any(re.search(r"공고 ID:\s*" + re.escape(pid) + r"(\s|$|\))", ln) for ln in head):
                for ln in head:
                    m = re.search(r"출처:\s*(https?://\S+)", ln)
                    if m:
                        return m.group(1).rstrip(")>")
    site, _, n = pid.partition(":")
    return {"jobkorea": f"https://www.jobkorea.co.kr/Recruit/GI_Read/{n}",
            "saramin": f"https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx={n}",
            "wanted": f"https://www.wanted.co.kr/wd/{n}"}.get(site) or (f"https://{n}" if site == "url" else None)


def status_key(r):
    pid = r["공고 ID"].strip()
    return pid if pid and pid != "—" else f"{r['기업명']}|{r['직무']}"


def put(props, k, v):
    if v is None or v == "" or v == []:
        return           # 비어 있음 = 모름. Notion 값을 지우지 않는다(기획 06 §6-3)
    props[k] = v


def put_date(props, name, v):
    if v:
        props[f"date:{name}:start"] = v
        props[f"date:{name}:is_datetime"] = 0


# ---------- 볼트 → 줄 ----------
def rows_status():
    t = J.Table()
    if t.head_idx is None:
        return []
    if t.problems():
        die("현황표 형식 문제: " + "; ".join(t.problems()) + " — 먼저 /job-flow 로 고친다", 3)
    items = []
    for r in t.as_dicts():
        p = {}
        put(p, "기업명", r["기업명"])
        put(p, "직무명", posting_title(r["공고"]) or r["직무"])
        put(p, "진행상태", r["진행상태"] if r["진행상태"] in J.STATES else None)
        put_date(p, "서류마감", iso(r["서류마감"]))
        put(p, "공고 링크", posting_url(r["공고 ID"]))
        put(p, "공고 ID", r["공고 ID"] if r["공고 ID"] not in ("", "—") else None)
        items.append({"key": status_key(r), "props": p})
    return items


# ---------- 검사 ----------
def validate(table, props):
    spec = TABLES[table]["props"]
    errs = []
    for k, v in props.items():
        base = k.split(":")[1] if k.startswith("date:") else k
        if base not in spec:
            errs.append(f"`{base}`는 {TABLES[table]['name']}의 칸이 아님")
            continue
        kind = spec[base]
        if kind[0] == "select" and v not in kind[1]:
            errs.append(f"`{base}` 값 `{v}`가 선택지 밖")
        elif kind[0] == "url" and not str(v).startswith("http"):
            errs.append(f"`{base}`는 http 주소")
    if TABLES[table]["title"] not in props:
        errs.append(f"제목 칸 `{TABLES[table]['title']}`이 비어 있음")
    return errs


def attach_action(table, items, maps):
    for it in items:
        it["hash"] = props_hash(it["props"])
        m = maps.get((table, it["key"]))
        if not m:
            it["action"] = "create"
        else:
            it["page"] = m["노션 페이지"]
            it["action"] = "same" if m["지문"] == it["hash"] else "update"
    return items


# ---------- 명령 ----------
def cmd_schema(a):
    spec = TABLES["지원현황"]
    out({"지원현황": {"name": spec["name"], "title": spec["title"], "view": VIEW,
                  "props": {k: {"type": v[0], **({"options": v[1]} if v[0] == "select" else {})} for k, v in spec["props"].items()}}})
    return 0


def cmd_status(a):
    lk, hub = links()
    maps = mapping()
    pend = [r for r in read_md_table(F_PEND) if r.get("표") in TABLES]
    out({"notion": notion_setting(), "hub": hub or None, "linked": {t: v for t, v in lk.items() if t in TABLES},
         "missing_tables": [t for t in TABLES if t not in lk],
         "mapped": {t: sum(1 for (tt, _) in maps if tt == t) for t in TABLES},
         "pending": len(pend), "first_sync_done": any(t in TABLES for t, _ in maps)})
    return 0


def cmd_link(a):
    if a.table not in TABLES:
        die(f"표 이름은 {', '.join(TABLES)} 중 하나")
    if not a.ds.startswith("collection://"):
        die("데이터 소스는 collection://… 형식(Notion fetch 결과의 <data-source url>)")
    rows = [r for r in read_md_table(F_LINK) if r.get("표") != a.table] + [{"표": a.table, "데이터 소스": a.ds}]
    _, hub = links()
    hub = a.hub or hub
    head = LINK_HEAD + (f"\n\n상위 페이지: {hub}" if hub else "")
    write_md_table(F_LINK, head, LINK_COLS, sorted(rows, key=lambda r: list(TABLES).index(r["표"]) if r["표"] in TABLES else len(TABLES)))
    print(f"연결 기록: {a.table} → {a.ds}")
    return 0


def cmd_plan(a):
    if a.table not in TABLES:
        die(f"표 이름은 {', '.join(TABLES)} 중 하나")
    items = rows_status()
    if a.key:
        items = [i for i in items if i["key"] == a.key]
    bad = [(i["key"], e) for i in items for e in validate(a.table, i["props"])]
    items = attach_action(a.table, items, mapping())
    lk, _ = links()
    out({"table": a.table, "data_source": lk.get(a.table), "counts": {x: sum(1 for i in items if i["action"] == x) for x in ("create", "update", "same")},
         "problems": [f"{k}: {e}" for k, e in bad], "items": items})
    return 0


def cmd_record(a):
    if a.table not in TABLES:
        die(f"표 이름은 {', '.join(TABLES)} 중 하나")
    if not re.match(r"^https://(www\.|app\.)?notion\.(so|com)/", a.page):
        die("Notion 페이지 주소가 아님")
    a.page = a.page.split("?")[0].split("#")[0]          # `?pvs=…` 같은 보기 값은 떼고 저장
    rows = [r for r in read_md_table(F_MAP) if not (r.get("표") == a.table and r.get("키") == a.key)]
    rows.append({"표": a.table, "키": a.key, "노션 페이지": a.page, "올린 날": J.today_kst().isoformat(), "지문": a.hash})
    write_md_table(F_MAP, MAP_HEAD, MAP_COLS, rows)
    # 올렸으면 밀린 반영에서 지운다
    pend = read_md_table(F_PEND)
    left = [r for r in pend if not (r.get("표") == a.table and r.get("키") == a.key)]
    if len(left) != len(pend):
        write_md_table(F_PEND, PEND_HEAD, PEND_COLS, left)
    print(f"매핑 기록: {a.table} · {a.key}")
    return 0


def cmd_lookup(a):
    m = mapping().get((a.table, a.key))
    if not m:
        print("없음")
        return 1
    print(m["노션 페이지"])
    return 0


def cmd_pending(a):
    rows = read_md_table(F_PEND)
    if a.op == "list":
        out({"pending": rows})
        return 0
    if a.op == "add":
        if not (a.table and a.key and a.why):
            die("pending add 는 --table --key --why 모두 필요")
        if a.table not in TABLES:
            die(f"표 이름은 {', '.join(TABLES)} 중 하나")
        if any(r.get("표") == a.table and r.get("키") == a.key for r in rows):
            print("이미 밀린 반영 목록에 있음")
            return 0
        rows.append({"날짜": J.today_kst().isoformat(), "표": a.table, "키": a.key, "이유": a.why[:80]})
    else:   # clear
        rows = [r for r in rows if a.table and not (r.get("표") == a.table and (not a.key or r.get("키") == a.key))]
    write_md_table(F_PEND, PEND_HEAD, PEND_COLS, rows)
    print(f"밀린 반영 {len(rows)}건")
    return 0


def cmd_diff(a):
    try:
        notion_rows = json.loads(Path(a.notion).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"노션 행 JSON을 읽지 못함: {e}")
    t = J.Table()
    vault = {status_key(r): r for r in t.as_dicts()} if t.head_idx is not None else {}
    by_company = {}
    for r in vault.values():
        by_company.setdefault(r["기업명"], []).append(r)
    diffs, only_notion = [], []
    for n in notion_rows:
        pid = (n.get("공고 ID") or "").strip()
        v = vault.get(pid) if pid else None
        if v is None:
            cand = by_company.get(n.get("기업명", ""), [])
            cand = [c for c in cand if not n.get("직무명") or (posting_title(c["공고"]) or c["직무"]) == n.get("직무명")]
            v = cand[0] if len(cand) == 1 else None
        if v is None:
            only_notion.append({k: n.get(k) for k in ("기업명", "직무명", "진행상태", "서류마감")})
            continue
        for col in ("진행상태", "서류마감"):
            nv = (n.get(col) or "").strip()
            vv = (iso(v[col]) or "") if col == "서류마감" else v[col].strip()
            if nv and nv != vv:                               # Notion 쪽이 비어 있으면 차이로 보지 않는다
                bad = col == "진행상태" and nv not in J.STATES
                diffs.append({"key": status_key(v), "기업명": v["기업명"], "칸": col, "볼트": vv, "노션": nv,
                              **({"주의": "진행상태 값 목록 밖"} if bad else {})})
    out({"diffs": diffs, "only_in_notion": only_notion})
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("schema")
    sub.add_parser("status")
    p = sub.add_parser("link"); p.add_argument("--table", required=True); p.add_argument("--ds", required=True); p.add_argument("--hub")
    p = sub.add_parser("plan"); p.add_argument("--table", required=True); p.add_argument("--key")
    p = sub.add_parser("record"); p.add_argument("--table", required=True); p.add_argument("--key", required=True); p.add_argument("--page", required=True); p.add_argument("--hash", required=True)
    p = sub.add_parser("lookup"); p.add_argument("--table", required=True); p.add_argument("--key", required=True)
    p = sub.add_parser("pending"); p.add_argument("op", choices=["add", "list", "clear"]); p.add_argument("--table"); p.add_argument("--key"); p.add_argument("--why")
    p = sub.add_parser("diff"); p.add_argument("--notion", required=True)
    a = ap.parse_args()
    return {"schema": cmd_schema, "status": cmd_status, "link": cmd_link, "plan": cmd_plan,
            "record": cmd_record, "lookup": cmd_lookup, "pending": cmd_pending, "diff": cmd_diff}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
