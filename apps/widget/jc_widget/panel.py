"""현황 창 시안 A(2026-12-31 사용자 확정): 탭 옆에 펼쳐지는 테두리 없는 밝은 유리 패널(90%).
숫자 카드 4개 · 새 후보 · 진행 중 · 결과 대기 · 할 일 · 아래 줄. 직접 그리고, 누를 수 있는 곳은 영역으로 기억한다.
새 후보의 수락·거절·되돌리기만 볼트를 고치고(actions.py), 나머지 버튼은 열기와 다시 읽기다. 숫자 카드를 누르면 옵시디언의 해당 보기 쪽이 열린다.
"""
import time

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

INK, SUB, MUTE, LINE, LINKC = "#1f2933", "#52606d", "#7b8794", "#e4e7eb", "#3b5bdb"
TONES = {"amber": "#f59f00", "coral": "#ff6b6b", "blue": "#4c6ef5", "red": "#e03131", "green": "#2f9e44", "grey": "#7b8794"}
CARD_INK = {"coral": "#e8590c", "blue": "#3b5bdb", "amber": "#b35c00"}
PANEL_ALPHA = 0.90
W = 440
PAD = 18


def font(px, bold=False):
    f = QFont("Malgun Gothic")
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def score_tone(sc):
    return "green" if sc >= 80 else ("amber" if sc >= 60 else "red")


class GlassPanel(QWidget):
    def __init__(self, opener, on_refresh, on_scan=None, on_decide=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.opener, self.on_refresh, self.on_scan, self.on_decide = opener, on_refresh, on_scan, on_decide
        self.view, self.problem = None, None
        self.hits = []                 # [(QRectF, 종류, 값)]
        self.hidden_at = 0.0
        self.side = "right"
        self.pages = {"cands": 0, "prog": 0, "waits": 0}
        self.open_key = None           # 펼쳐 둔 '진행 중' 줄
        self.resize(W, 200)

    # --- 내용 ---
    def set_view(self, view, problem):
        self.view, self.problem = view, problem
        h = self._layout(None)
        self.resize(W, int(h))
        self.update()

    def _refit(self):
        """높이가 바뀌면 탭에 붙은 아래쪽 자리를 지킨 채 다시 잰다"""
        bottom = self.y() + self.height()
        self.resize(W, int(self._layout(None)))
        if self.isVisible():
            self.move(self.x(), max(0, bottom - self.height()))
        self.update()

    # --- 그리기(p 가 None 이면 높이만 잰다) ---
    def _text(self, p, x, y, w, t, px=12, color=INK, bold=False, align=Qt.AlignLeft):
        if p is None:
            return
        p.setFont(font(px, bold))
        p.setPen(QColor(color))
        t = p.fontMetrics().elidedText(t, Qt.ElideRight, int(w))
        p.drawText(QRectF(x, y, w, px + 8), align | Qt.AlignVCenter, t)

    def _chip(self, p, x, y, t, tone, px=10):
        f = font(px, True)
        from PySide6.QtGui import QFontMetrics
        w = QFontMetrics(f).horizontalAdvance(t) + 12
        if p is not None:
            c = QColor(TONES.get(tone, tone))
            bg = QColor(c)
            bg.setAlpha(40)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(x, y, w, px + 8), (px + 8) / 2, (px + 8) / 2)
            p.setFont(f)
            p.setPen(c.darker(118))
            p.drawText(QRectF(x, y, w, px + 8), Qt.AlignCenter, t)
        return w

    def _icon_btn(self, p, x, y, kind, value):
        r = QRectF(x, y, 26, 24)
        self.hits.append((r, kind, value))
        if p is None:
            return
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 16))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QPen(QColor(SUB), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if kind == "link":
            p.drawLine(QPointF(x + 10, y + 16), QPointF(x + 17, y + 9))
            p.drawLine(QPointF(x + 12, y + 9), QPointF(x + 17, y + 9))
            p.drawLine(QPointF(x + 17, y + 9), QPointF(x + 17, y + 14))
        else:
            p.drawRoundedRect(QRectF(x + 8.5, y + 5.5, 9, 13), 1.5, 1.5)
            p.drawLine(QPointF(x + 11, y + 10), QPointF(x + 15, y + 10))
            p.drawLine(QPointF(x + 11, y + 13.5), QPointF(x + 15, y + 13.5))

    def _pager(self, p, y, section, items):
        """제목 줄 오른쪽의 ▲ 1/3 ▼. 한 쪽뿐이면 그리지 않는다. (이번 쪽 항목, 왼쪽 끝 x)"""
        from . import model
        shown, page, total = model.page_of(items, self.pages[section])
        self.pages[section] = page
        if total < 2:
            return shown, W - PAD
        x = W - PAD - 84
        for bx, mark, delta, on in ((x, "▲", -1, page > 0), (x + 60, "▼", 1, page < total - 1)):
            r = QRectF(bx, y - 1, 24, 22)
            if on:
                self.hits.append((r, "page_turn", (section, delta)))
            if p is not None:
                p.setPen(QPen(QColor(31, 41, 51, 36), 1))
                p.setBrush(QColor(255, 255, 255, 205))
                p.drawRoundedRect(r, 7, 7)
                p.setFont(font(9))
                p.setPen(QColor(INK if on else "#b6bec8"))
                p.drawText(r, Qt.AlignCenter, mark)
        self._text(p, x + 24, y, 36, f"{page + 1}/{total}", 11, SUB, False, Qt.AlignHCenter)
        return shown, x - 8

    def _decided(self, p, y, v, section):
        """방금 누른 결과와 되돌리기 — 누른 칸 아래에"""
        d = v.get("decided")
        if not d or v.get("decided_in") != section:
            return y
        self._text(p, PAD, y, W - PAD * 2 - 60, d, 11, SUB)
        if v.get("undo"):
            self._link(p, PAD, y, W - PAD * 2, "되돌리기", v["undo"], None, Qt.AlignRight)
        return y + 20

    def _section(self, p, y, title, right=None):
        self._text(p, PAD, y, 160, title, 13, INK, True)
        if right:
            self._text(p, PAD, y, W - PAD * 2, right, 11, MUTE, False, Qt.AlignRight)
        return y + 26

    def _card(self, p, y, h):
        """줄 하나를 담는 옅은 흰 카드"""
        if p is not None:
            p.setPen(QPen(QColor(31, 41, 51, 20), 1))
            p.setBrush(QColor(255, 255, 255, 190))
            p.drawRoundedRect(QRectF(PAD, y, W - PAD * 2, h), 11, 11)

    def _pill(self, p, right, y, t, tone):
        """오른쪽 끝을 맞춘 알약. 폭을 돌려준다"""
        w = self._chip(None, 0, 0, t, tone, 11)
        self._chip(p, right - w, y, t, tone, 11)
        return w

    def _button(self, p, right, y, t, tone, kind, value):
        """오른쪽 끝을 맞춘 누르는 알약. 폭을 돌려준다"""
        w = self._chip(None, 0, 0, t, tone, 11) + 12
        r = QRectF(right - w, y, w, 21)
        self.hits.append((r, kind, value))
        if p is not None:
            c = QColor(TONES[tone])
            bg = QColor(c)
            bg.setAlpha(34)
            p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), 90), 1))
            p.setBrush(bg)
            p.drawRoundedRect(r, 10, 10)
            p.setFont(font(11, True))
            p.setPen(c.darker(130))
            p.drawText(r, Qt.AlignCenter, t)
        return w

    def _link(self, p, x, y, w, t, kind, value, align=Qt.AlignLeft):
        f = font(10, True)
        from PySide6.QtGui import QFontMetrics
        tw = QFontMetrics(f).horizontalAdvance(t)
        rx = x if align == Qt.AlignLeft else x + w - tw
        self.hits.append((QRectF(rx, y, tw, 18), kind, value))
        self._text(p, x, y, w, t, 10, LINKC, True, align)

    def _layout(self, p):
        self.hits = []
        v = self.view or {}
        inner = W - PAD * 2
        right = W - PAD - 10                # 카드 안 오른쪽 끝
        y = 14.0
        self._text(p, PAD, y, 200, "취업 현황", 18, INK, True)
        # 지금 수집 버튼(W4) — 수집 중이면 회색 글자만
        scanning = v.get("scanning")
        label = "수집 중…" if scanning else "지금 수집"
        bx = PAD + 92
        bw = self._chip(None, 0, 0, label, "blue", 10)
        self._chip(p, bx, y + 4, label, "grey" if scanning else "blue", 10)
        if not scanning and self.on_scan:
            self.hits.append((QRectF(bx, y + 4, bw, 18), "scan", None))
        self._text(p, PAD, y + 4, inner - 28, f"{v.get('generated', '?')} 기준", 11, SUB, False, Qt.AlignRight)
        rr = QRectF(W - PAD - 22, y + 2, 22, 22)
        self.hits.append((rr, "refresh", None))
        if p is not None:
            p.setPen(QPen(QColor(SUB), 1.6, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(rr.left() + 5, rr.top() + 5, 12, 12), 60 * 16, 290 * 16)
            p.drawLine(QPointF(rr.left() + 17, rr.top() + 5), QPointF(rr.left() + 17, rr.top() + 9.5))
            p.drawLine(QPointF(rr.left() + 17, rr.top() + 9.5), QPointF(rr.left() + 12.5, rr.top() + 9.5))
        y += 38
        notes = ([("warn", self.problem)] if self.problem else []) + list(v.get("notes", []))
        for level, t in notes[:2]:
            self._text(p, PAD, y, inner, ("⛔ " if level == "error" else "⚠ ") + t, 11,
                       TONES["red"] if level == "error" else "#8a5a00", True)
            y += 19
        if notes:
            y += 4
        # 숫자 카드 4개
        cw = (inner - 24) / 4
        files = v.get("files", {})
        views = [files.get(k) for k in ("view_new", "view_progress", "view_due", "view_wait")]     # 카드 순서와 같다
        for i, (label, n, tone, hot) in enumerate(v.get("stats", [])):
            r = QRectF(PAD + i * (cw + 8), y, cw, 56)
            if views[i]:
                self.hits.append((r, "doc", views[i]))
            if p is not None:
                bg = QColor(TONES[tone])
                bg.setAlpha(36)
                p.setPen(Qt.NoPen)
                p.setBrush(bg if hot else QColor(0, 0, 0, 12))
                p.drawRoundedRect(r, 12, 12)
            self._text(p, r.left() + 12, r.top() + 5, cw - 16, label, 11, SUB)
            self._text(p, r.left() + 12, r.top() + 21, cw - 16, str(n), 23, CARD_INK[tone] if hot else INK, True)
        y += 56 + 10
        # 새 후보
        self._text(p, PAD, y, 160, "새 후보", 13, INK, True)
        cands, end_x = self._pager(p, y, "cands", v.get("cands", []))
        if v.get("filtered") and v.get("files", {}).get("ledger"):
            self._link(p, PAD, y + 1, end_x - PAD, f"오늘 걸러냄 {v['filtered']}건 →", "doc", v["files"]["ledger"], Qt.AlignRight)
        else:
            self._text(p, PAD, y, end_x - PAD, "점수 높은 순", 11, MUTE, False, Qt.AlignRight)
        y += 28
        cand_doc = files.get("view_new") or files.get("candidates")      # 옛 현황이면 원본 후보함
        for c in cands:
            h = 72 if c.get("key") and self.on_decide else 46
            self._card(p, y, h)
            tone = "grey" if c["score"] is None else score_tone(c["score"])
            box = QRectF(PAD + 8, y + 5, 36, 36)
            if p is not None:
                bg = QColor(TONES[tone])
                bg.setAlpha(40)
                p.setPen(Qt.NoPen)
                p.setBrush(bg)
                p.drawRoundedRect(box, 9, 9)
            ink = QColor(TONES[tone]).darker(125).name()
            self._text(p, box.left(), box.top() + 1, 36, "–" if c["score"] is None else str(c["score"]), 15, ink, True, Qt.AlignHCenter)
            self._text(p, box.left(), box.top() + 19, 36, "점수", 9, ink, False, Qt.AlignHCenter)
            end = right
            if c["link"]:
                self._icon_btn(p, right - 26, y + 11, "link", c["link"])
                end = right - 34
            pw = self._pill(p, end, y + 13, c["deadline"], c["tone"])
            tx = PAD + 54
            tw = end - pw - 8 - tx
            self._text(p, tx, y + 4, tw, c["company"], 13, INK, True)
            title = f"{c['gate']} · {c['title']}" if c["gate"] else c["title"]     # 경력 필수 등은 잘리지 않게 앞에
            self._text(p, tx, y + 23, tw, title, 11, SUB)
            if h > 46:
                bw = self._button(p, right, y + 45, "거절", "grey", "reject", c["key"])
                self._button(p, right - bw - 8, y + 45, "수락", "green", "accept", c["key"])
            y += h + 4
        if not cands:
            self._text(p, PAD, y, inner, "새 후보가 없어요", 11, MUTE)
            y += 24
        y = self._decided(p, y, v, "cands")
        if v.get("more"):
            self._link(p, PAD, y, inner, f"그 밖에 {v['more']}건 · 후보함에서 보기 →", "doc", cand_doc)
            y += 18
        # 진행 중
        y += 6
        self._text(p, PAD, y, 160, "진행 중", 13, INK, True)
        prog, _ = self._pager(p, y, "prog", v.get("prog", []))
        y += 28
        for i in prog:
            opened = bool(self.on_decide and i.get("key") and i["key"] == self.open_key)
            self._card(p, y, 68 if opened else 34)
            self._text(p, PAD + 10, y + 7, 96, i["company"], 13, INK, True)
            if i.get("url"):
                self._icon_btn(p, right - 26, y + 5, "page", i["url"])
            elif i.get("doc"):
                self._icon_btn(p, right - 26, y + 5, "doc", i["doc"])
            end = right - 34                       # 문서가 없어도 알약 자리를 맞춤
            pw = self._pill(p, end, y + 7, i["deadline"], i["tone"])
            end -= pw + 8
            if i.get("notion") in ("new", "failed") and self.on_decide:
                label = "노션 작성" if i["notion"] == "new" else "다시 시도"
                end -= self._button(p, end, y + 7, label, "blue" if i["notion"] == "new" else "red", "write", i["key"]) + 8
            elif i.get("notion") == "writing":
                end -= self._pill(p, end, y + 7, "작성 중…", "grey") + 8
            self._text(p, PAD + 116, y + 7, end - (PAD + 116), i["state"], 12, SUB)
            if self.on_decide and i.get("key"):
                self.hits.append((QRectF(PAD, y, inner, 34), "toggle", i["key"]))     # 버튼보다 뒤에 넣어야 버튼이 먼저
            if opened:
                if p is not None:
                    p.setPen(QPen(QColor(LINE), 1))
                    p.drawLine(QPointF(PAD + 1, y + 34), QPointF(W - PAD - 1, y + 34))
                bw = self._button(p, right, y + 41, "지원 취소", "grey", "cancel", i["key"])
                if i.get("can_apply"):
                    self._button(p, right - bw - 8, y + 41, "지원 완료", "blue", "done", i["key"])
            y += 72 if opened else 38
        if not prog:
            self._text(p, PAD, y, inner, "진행 중인 지원이 없어요", 11, MUTE)
            y += 24
        y = self._decided(p, y, v, "prog")
        # 결과 대기
        y += 6
        self._text(p, PAD, y, 160, "결과 대기", 13, INK, True)
        waits, _ = self._pager(p, y, "waits", v.get("waits", []))
        y += 28
        if waits:
            self._card(p, y, 30 * len(waits))
        for n, i in enumerate(waits):
            if n and p is not None:
                p.setPen(QPen(QColor(LINE), 1))
                p.drawLine(QPointF(PAD + 1, y), QPointF(W - PAD - 1, y))
            self._text(p, PAD + 10, y + 5, 96, i["company"], 13, INK, True)
            self._text(p, PAD + 116, y + 5, right - 70 - (PAD + 116), i["job"], 12, SUB)
            self._text(p, right - 68, y + 5, 68, i["applied"], 11, MUTE, False, Qt.AlignRight)
            y += 30
        if not waits:
            self._text(p, PAD, y, inner, "결과를 기다리는 곳이 없어요", 11, MUTE)
            y += 24
        # 할 일
        if v.get("actions"):
            y = self._section(p, y + 8, "할 일")
            for n, t in enumerate(v["actions"], 1):
                self._text(p, PAD, y, inner, f"{n}.  {t}", 12, INK)
                y += 22
        # 아래 줄
        y += 10
        self._text(p, PAD, y, 280, v.get("foot", ""), 11, MUTE)
        if files.get("today"):
            self._link(p, PAD, y, inner, "오늘 현황", "doc", files["today"], Qt.AlignRight)
        if cand_doc:
            self._link(p, PAD, y, inner - 66, "후보함", "doc", cand_doc, Qt.AlignRight)
        return y + 32

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        # 화면 쪽 모서리는 화면 밖으로 넘겨 끝에 딱 붙은 것처럼(탭과 같은 방식)
        if self.side == "left":
            r = QRectF(-18, 4, self.width() - 6 + 18, self.height() - 14)
        else:
            r = QRectF(6, 4, self.width() - 6 + 18, self.height() - 14)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.setPen(Qt.NoPen)
        for dy, a in ((8, 14), (4, 18), (2, 22)):
            p.setBrush(QColor(0, 0, 0, a))
            p.drawPath(path.translated(0, dy))
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor(255, 255, 255, int(255 * PANEL_ALPHA)))
        g.setColorAt(1, QColor(246, 248, 251, int(255 * (PANEL_ALPHA - 0.04))))
        p.setBrush(g)
        p.drawPath(path)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 230), 1))
        p.drawPath(path)
        self._layout(p)
        p.end()

    # --- 마우스·키 ---
    def _hit(self, pos):
        for r, kind, val in self.hits:
            if r.contains(QPointF(pos)):
                return kind, val
        return None, None

    def mouseMoveEvent(self, e):
        kind, val = self._hit(e.position())
        self.setCursor(Qt.PointingHandCursor if kind else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        kind, val = self._hit(e.position())
        if kind in ("link", "page"):
            self.opener.open_link(val)
        elif kind == "doc" and val:
            self.opener.open_doc(val)
        elif kind == "refresh":
            self.on_refresh()
        elif kind in ("accept", "reject", "undo", "done", "cancel", "undo-status", "write") and self.on_decide:
            self.on_decide(kind, val)
        elif kind in ("page_turn", "toggle"):
            if kind == "toggle":
                self.open_key = None if self.open_key == val else val
            else:
                self.pages[val[0]] += val[1]
                self.open_key = None
            self._refit()
        elif kind == "scan" and self.on_scan:
            self.hide()
            self.on_scan()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.isActiveWindow() and self.isVisible():
            self.hide()                       # 바깥을 누르면 닫힘
        super().changeEvent(e)

    def hideEvent(self, e):
        self.hidden_at = time.monotonic()
        super().hideEvent(e)

    def just_hidden(self):
        """탭을 눌러 닫혔다면(바깥 클릭으로 먼저 닫힘) 같은 클릭으로 다시 열지 않게"""
        return time.monotonic() - self.hidden_at < 0.35

    # --- 위치 ---
    def show_near(self, anchor, side):
        """anchor: 탭 위치(QRect) 또는 None(작업 표시줄 근처). side: 탭이 붙은 쪽.
        패널은 탭과 같은 화면 끝에 딱 붙이고(가로는 탭 폭과 상관없이), 탭 바로 위에 연다. 위쪽 공간이 모자라면 탭 아래."""
        self.side = side if anchor is not None else "right"
        scr = (QApplication.screenAt(anchor.center()) if anchor else None) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        from . import model
        x, y = model.panel_position((self.width(), self.height()), (g.x(), g.y(), g.width(), g.height()),
                                    (anchor.y(), anchor.height()) if anchor is not None else None, side)
        self.move(int(x), int(y))
        self.show()
        self.raise_()
        self.activateWindow()
