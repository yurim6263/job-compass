#!/usr/bin/env python3
"""같은 말 사전: 공고 거르기와 점수에서 '파이썬'과 'Python' 같은 표기를 같은 낱말로 본다(2026-12-31 사용자 결정).

- 뜻이 같은 표기만 묶는다. 비슷하지만 다른 기술(예: Java ↔ JavaScript, 머신러닝 ↔ 딥러닝)은 묶지 않는다.
- 낱말을 더하려면 SAME 에 한 줄(또는 낱말)을 추가한다. 첫 번째가 대표 표기다.
"""
import re

SAME = [
    ["Python", "파이썬"],
    ["Java", "자바"],
    ["JavaScript", "자바스크립트", "JS"],
    ["TypeScript", "타입스크립트"],
    ["C++", "씨플러스플러스", "CPP"],
    ["SQL", "에스큐엘"],
    ["DB", "데이터베이스", "Database"],
    ["AI", "인공지능", "Artificial Intelligence"],
    ["머신러닝", "Machine Learning", "ML", "기계학습"],
    ["딥러닝", "Deep Learning", "심층학습"],
    ["LLM", "거대언어모델", "대규모 언어 모델", "거대 언어 모델"],
    ["RAG", "검색증강생성", "Retrieval Augmented Generation"],
    ["NLP", "자연어처리", "Natural Language Processing"],
    ["컴퓨터비전", "Computer Vision", "영상인식"],
    ["MLOps", "엠엘옵스"],
    ["TensorFlow", "텐서플로", "텐서플로우"],
    ["PyTorch", "파이토치"],
    ["Docker", "도커"],
    ["Kubernetes", "쿠버네티스", "K8s"],
    ["Linux", "리눅스"],
    ["시계열", "Time Series", "Timeseries"],
    ["이상탐지", "이상 감지", "Anomaly Detection"],
    ["예지보전", "예지 정비", "Predictive Maintenance", "PdM"],
    ["CBM", "상태기반보전", "상태 기반 정비", "Condition Based Maintenance"],
    ["RUL", "잔여수명", "Remaining Useful Life"],
    ["스마트팩토리", "Smart Factory", "스마트공장"],
    ["데이터분석", "Data Analysis", "Data Analytics"],
    ["데이터분석가", "Data Analyst", "데이터 애널리스트"],
    ["데이터엔지니어", "Data Engineer"],
    ["데이터사이언티스트", "Data Scientist"],
    ["백엔드", "Backend", "Back-end"],
    ["프론트엔드", "Frontend", "Front-end"],
    ["개발자", "Developer"],
]


def norm(s):
    return "".join(str(s).lower().split())


ALIAS = {norm(w): norm(group[0]) for group in SAME for w in group}
GROUPS = {norm(group[0]): group for group in SAME}


def canon(s):
    """낱말 하나를 대표 표기로. 사전에 없으면 대소문자·띄어쓰기만 정규화"""
    k = norm(s)
    return ALIAS.get(k, k)


def _found(low, squeezed, word):
    w = word.lower().strip()
    if w.isascii():          # 영문은 다른 영문에 붙어 있으면 다른 낱말(AI ≠ MAIN). 띄어쓰기·붙임표 차이는 허용
        pat = r"[\s\-]*".join(re.escape(p) for p in re.split(r"[\s\-]+", w))
        return re.search(r"(?<![a-z])" + pat + r"(?![a-z])", low) is not None
    w = norm(w)
    if w == "자바":
        return re.search("자바(?!스크립트)", squeezed) is not None
    return w in squeezed


def contains(text, term):
    """text(공고 제목 등)에 term 이나 같은 말이 있는가"""
    low = str(text or "").lower()
    squeezed = norm(low)
    words = GROUPS.get(canon(term), [term])
    return any(_found(low, squeezed, w) for w in words if w.strip())


# 직무명 끝의 '~가·~자·~원'은 공고 제목에서 흔히 빠진다(데이터분석가 → '데이터 분석 담당')
_STEM = (("분석가", "분석"), ("개발자", "개발"), ("연구원", "연구"), ("설계자", "설계"), ("기획자", "기획"), ("운영자", "운영"))


def job_matches(title, job):
    """공고 제목이 직무명에 맞는가: 직무명 그대로(같은 말 포함), 또는 끝말을 뺀 형태"""
    if contains(title, job):
        return True
    k = norm(job)
    for long, short in _STEM:
        if k.endswith(long):
            stem = k[: -len(long)] + short
            if stem in norm(title):
                return True
    return False
