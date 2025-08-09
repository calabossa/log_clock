import math
import sys
from datetime import datetime
from PySide6 import QtCore, QtGui, QtWidgets

APP_NAME = "Logclock"
ORG_NAME = "Whatever"

# === maths: monotone log mapping 
def log_map(x: float, alpha: float = 4.0) -> float:
    a = float(alpha)
    
    return math.log1p(a * (x % 1.0)) / math.log1p(a)

def angle_for_fraction(x: float, alpha: float = 4.0) -> float:
    
    return 2 * math.pi * log_map(x, alpha)

def ease_out_cubic(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    
    return 1 - (1 - t) ** 3

# === pen helper 
def make_pen(color: QtGui.QColor, width: float, round_cap: bool = False) -> QtGui.QPen:
    pen = QtGui.QPen(color)
    pen.setWidthF(width)
    if round_cap:
        pen.setCapStyle(QtCore.Qt.RoundCap)
        
    return pen

def v_add(a: QtCore.QPointF, b: QtCore.QPointF) -> QtCore.QPointF:
    
    return QtCore.QPointF(a.x() + b.x(), a.y() + b.y())

def v_scale(a: QtCore.QPointF, s: float) -> QtCore.QPointF:
    
    return QtCore.QPointF(a.x() * s, a.y() * s)


# === widget window 

class LogClock(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowFlag(QtCore.Qt.FramelessWindowHint, True)
        self.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint, True)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.resize(140, 140)  # can be changed
        self.minute_font_size = 5 # also can be changed..
        self.hour_font_size = 7 # as well as this...
        # UI state
        self._drag = None
        self._locked = False
        self.alpha = 5.0  # mapping strength
        # Animation state (minutes & hours tick with easing)
        self.anim_ms_min = 800
        self.anim_ms_hour = 1200
        self.min_anim_start = None
        self.hour_anim_start = None
        self.prev_minute = None
        self.prev_hour = None
        # Colours (two total for hands)
        self.COL_BG = QtGui.QColor(20, 20, 24)
        self.COL_BG_STROKE = QtGui.QColor(55, 55, 62)
        self.COL_TICK = QtGui.QColor(110, 110, 120)
        self.COL_TICK_MAJOR = QtGui.QColor(180, 180, 190)
        self.COL_NUM_MIN = QtGui.QColor(190, 190, 200)
        self.COL_NUM_HR = QtGui.QColor(210, 210, 220)
        self.COL_HAND = QtGui.QColor("#EDEDED")   # hours and minutes same color
        self.COL_SEC = QtGui.QColor("#FF4A4A")    # seconds    
        self.tray = self._setup_tray()
        self.tray.show()
        # I added this to make surte that the settings will not be reset to default 
        self.settings = QtCore.QSettings(ORG_NAME, APP_NAME)
        self.settings.clear()  
        self._load_settings()
        self._load_settings()
        #  smooth motion
        self.frame_timer = QtCore.QTimer(self)
        self.frame_timer.timeout.connect(self.update)
        self.frame_timer.start(16)  # ~60 FPS

    # === tray icon 
    def _setup_tray(self):
        icon = QtGui.QIcon(self._make_icon())
        tray = QtWidgets.QSystemTrayIcon(icon, self)
        tray.setToolTip(APP_NAME)
        menu = QtWidgets.QMenu()

        act_show = menu.addAction("Show");  act_show.triggered.connect(self.showNormal)
        act_hide = menu.addAction("Hide");  act_hide.triggered.connect(self.hide)
        menu.addSeparator()

        self.act_lock = menu.addAction("Lock position/size")
        self.act_lock.setCheckable(True)
        self.act_lock.triggered.connect(self._toggle_lock)

        sub_op = menu.addMenu("Opacity")
        for pct in (100, 95, 90, 85, 80, 75, 70, 60, 50): # opacity levels. Important - these values will appear in the menue of the widget
            a = sub_op.addAction(f"{pct}%")
            a.triggered.connect(lambda _, p=pct: self.setWindowOpacity(p/100.0))

        menu.addSeparator()
        act_quit = menu.addAction("Quit"); act_quit.triggered.connect(QtWidgets.QApplication.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_click)
        
        # Log scale (alpha) submenu
        self.alpha_actions = {}
        sub_alpha = menu.addMenu("Log scale")
        for val, label in [(2.0, "Soft (α=2)"),
                           (4.0, "Default (α=4)"),
                           (7.0, "Strong (α=7)"),
                           (12.0,"Extreme (α=12)")]:
            act = sub_alpha.addAction(label)
            act.setCheckable(True)
            act.setChecked(abs(self.alpha - val) < 1e-6)
            act.triggered.connect(lambda _, v=val: self._set_alpha(v))
            self.alpha_actions[val] = act

        
        return tray

    def _tray_click(self, reason):
        if reason == QtWidgets.QSystemTrayIcon.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.showNormal(); self.raise_(); self.activateWindow()

    def _toggle_lock(self, checked): self._locked = checked

    def _make_icon(self) -> QtGui.QPixmap:
        pm = QtGui.QPixmap(256, 256); pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        try:
            p.setRenderHint(QtGui.QPainter.Antialiasing, True)
            rect = QtCore.QRectF(8, 8, 240, 240)
            p.setBrush(self.COL_BG)
            p.setPen(make_pen(self.COL_BG_STROKE, 8))
            p.drawEllipse(rect)

            pen = make_pen(self.COL_HAND, 10, round_cap=True)
            p.setPen(pen)
            p.drawLine(rect.center(), rect.center() + QtCore.QPointF(0, -80))
        finally:
            p.end()
            
        return pm

    # === persistence 
    def _load_settings(self):
        geom = self.settings.value("geometry", None)
        if geom: self.restoreGeometry(geom)
        else:
            screen = QtGui.QGuiApplication.primaryScreen().availableGeometry()
            self.move(screen.topRight() - QtCore.QPoint(self.width() + 40, -40))
        self.setWindowOpacity(float(self.settings.value("opacity", 0.9)))
        self._locked = self.settings.value("locked", False, type=bool)
        
        self.alpha = float(self.settings.value("alpha", self.alpha))
        # reflect in tray if it's already built
        for val, act in getattr(self, "alpha_actions", {}).items():
            act.setChecked(abs(val - self.alpha) < 1e-6)
        # reflect lock in tray on first show
        for a in self.tray.contextMenu().actions():
            if a.text().startswith("Lock"): a.setChecked(self._locked); break

    def _save_settings(self):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("opacity", self.windowOpacity())
        self.settings.setValue("locked", self._locked)

    # === dragging 
    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton and not self._locked:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and not self._locked:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e): 
        self._drag = None
    
    def keyPressEvent(self, e):     
        self.hide() if e.key() == QtCore.Qt.Key_Escape else None

    def closeEvent(self, e):
        self._save_settings()
        e.ignore(); self.hide()  # quit from tray to really close the clock (otherwise it is just hidden)

    # === drawing 
    
    def paintEvent(self, _):
        now = datetime.now()
        if self.prev_minute is None: self.prev_minute = now.minute
        if self.prev_hour   is None: self.prev_hour   = now.hour % 12

        if now.second == 0 and (now.minute != self.prev_minute):
            self.min_anim_start = QtCore.QTime.currentTime(); self.prev_minute = now.minute
        if now.minute == 0 and now.second == 0 and (now.hour % 12 != self.prev_hour):
            self.hour_anim_start = QtCore.QTime.currentTime(); self.prev_hour = now.hour % 12

        p = QtGui.QPainter(self)
        try:
            p.setRenderHint(QtGui.QPainter.Antialiasing, True)
            # Geometry
            rect = self.rect().adjusted(6, 6, -6, -6)
            c = rect.center()
            R = min(rect.width(), rect.height()) / 2
            # Face
            p.setBrush(self.COL_BG)
            p.setPen(make_pen(self.COL_BG_STROKE, 2))
            p.drawEllipse(QtCore.QRectF(c.x()-R, c.y()-R, 2*R, 2*R))
            # Rings: the outer to minutes+seconds and the inner to hours
            r_outer_ticks = R * 0.95   # minutes (outer ring)
            r_hour_ticks  = R * 0.68   # optional subtle hour ticks
            r_hour_nums   = R * 0.56   # hours (inner ring)
            
            # scale the numeral with size 
            minute_label_inset = max(6.0, 0.045 * R)
            self._draw_minute_ticks_and_numbers(p, c, r_outer_ticks, inset_px=minute_label_inset, tick_len=5)
            self._draw_hour_ticks(p, c, r_hour_ticks)
            self._draw_hour_numbers(p, c, r_hour_nums)

            # Angles (motion)
            # seconds is smooth
            sec_frac = (now.second + now.microsecond/1_000_000.0) / 60.0
            a_sec = angle_for_fraction(sec_frac, self.alpha)

            # minutes ticks but smoothed within each tick
            cur_min = now.minute
            prev_min = (cur_min - 1) % 60
            a_min_from = angle_for_fraction(prev_min/60.0, self.alpha) if now.second == 0 else None
            a_min_to   = angle_for_fraction(cur_min/60.0,  self.alpha)
            a_min = self._animated_angle(self.min_anim_start, self.anim_ms_min,
                                         a_min_from, a_min_to, default=a_min_to)
            # like for minutes    
            cur_h12 = now.hour % 12
            prev_h12 = (cur_h12 - 1) % 12
            a_hr_from = angle_for_fraction(prev_h12/12.0, self.alpha) if (now.minute == 0 and now.second == 0) else None
            a_hr_to   = angle_for_fraction((cur_h12 + now.minute/60.0)/12.0, self.alpha)
            a_hr = self._animated_angle(self.hour_anim_start, self.anim_ms_hour,
                                        a_hr_from, a_hr_to, default=a_hr_to)

            # Hands style
            self._draw_pointed_hand(p, c, a_hr,  length=R*0.53, base_w=6,  tip_w=1.5, color=self.COL_HAND)
            self._draw_pointed_hand(p, c, a_min, length=R*0.74, base_w=4.5, tip_w=1.2, color=self.COL_HAND)
            self._draw_pointed_hand(p, c, a_sec, length=R*0.82, base_w=2.2, tip_w=0.0, color=self.COL_SEC)
            self._draw_counterweight(p, c, a_sec, length=R*0.20, radius=2.4, color=self.COL_SEC)

            # Center 
            p.setBrush(QtGui.QColor(230, 230, 230)); p.setPen(QtCore.Qt.NoPen)
            p.drawEllipse(c, 3.0, 3.0)
        finally:
            p.end()

    # === helpers for rings 
    def _draw_minute_ticks_and_numbers(self, p, c, r, inset_px=12, tick_len=5):
        # prepare pens/fonts once
        pen_minor = make_pen(self.COL_TICK, 1, round_cap=True)
        pen_num   = make_pen(self.COL_NUM_MIN, 0.5)
    
        for k in range(60):
            ang = angle_for_fraction(k/60.0, self.alpha)
            sn, cs = math.sin(ang), math.cos(ang)
    
            # draw tick
            inner = QtCore.QPointF(c.x() + (r - tick_len) * sn, c.y() - (r - tick_len) * cs)
            outer = QtCore.QPointF(c.x() + r * sn,              c.y() - r * cs)
            p.setPen(pen_minor)
            p.drawLine(inner, outer)
    
            # draw numb every 5 minutes with a small inset
            if k % 5 == 0:
                p.setPen(pen_num)
                f = p.font()
                f.setPointSize(getattr(self, "minute_font_size", 7))
                p.setFont(f)
    
                # place number slightly inside the tick
                tr = inset_px   # pixels inward from tick
                pos = QtCore.QPointF(
                    c.x() + (r - tick_len - tr) * sn,
                    c.y() - (r - tick_len - tr) * cs
                )
                self._draw_centered_text(p, pos, f"{k}")


    def _draw_hour_ticks(self, p, c, r):
        p.setPen(make_pen(QtGui.QColor(90, 90, 100), 1.5, round_cap=True))
        for h in range(12):
            ang = angle_for_fraction(h/12.0, self.alpha)
            sn, cs = math.sin(ang), math.cos(ang)
            inner = QtCore.QPointF(c.x() + (r - 6) * sn, c.y() - (r - 6) * cs)
            outer = QtCore.QPointF(c.x() + (r + 2) * sn, c.y() - (r + 2) * cs)
            p.drawLine(inner, outer)

    def _draw_hour_numbers(self, p, c, r):
        p.setPen(make_pen(self.COL_NUM_HR, 0.5))
        f = p.font(); f.setPointSize(self.hour_font_size); f.setBold(True); p.setFont(f)
        for h in range(1, 13):
            ang = angle_for_fraction(h/12.0, self.alpha)
            sn, cs = math.sin(ang), math.cos(ang)
            pos = QtCore.QPointF(c.x() + r * sn, c.y() - r * cs)
            self._draw_centered_text(p, pos, str(h))

    def _draw_centered_text(self, p, pos, text):
        fm = QtGui.QFontMetrics(p.font())
        w = fm.horizontalAdvance(text); h = fm.height()
        rect = QtCore.QRectF(pos.x() - w/2, pos.y() - h/2, w, h)
        p.drawText(rect, QtCore.Qt.AlignCenter, text)

    # === pointed hand + counterweight
    def _draw_pointed_hand(self, p, c, angle, length, base_w, tip_w, color):
        sn, cs = math.sin(angle), math.cos(angle)
        d = QtCore.QPointF(sn, -cs)   # forward unit-ish vector
        n = QtCore.QPointF(cs,  sn)   # left normal
    
        base_left   = v_add(c, v_scale(n,  base_w/2))
        base_right  = v_add(c, v_scale(n, -base_w/2))
        shoulder    = v_add(c, v_scale(d,  length * 0.82))
        tip_pos     = v_add(c, v_scale(d,  length))
        shoulder_l  = v_add(shoulder, v_scale(n,  tip_w/2))
        shoulder_r  = v_add(shoulder, v_scale(n, -tip_w/2))
    
        poly = QtGui.QPolygonF([base_left, shoulder_l, tip_pos, shoulder_r, base_right])
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(poly)
    
    def _draw_counterweight(self, p, c, angle, length, radius, color):
        sn, cs = math.sin(angle), math.cos(angle)
        back_vec = QtCore.QPointF(-sn, cs)              # backwards along the hand
        back_pt  = v_add(c, v_scale(back_vec, length))
        p.setBrush(color); p.setPen(QtCore.Qt.NoPen)
        p.drawEllipse(back_pt, radius, radius)

    # === animated angle helper 
    def _animated_angle(self, start_time, duration_ms, a_from, a_to, default):
        if start_time is None or a_from is None: return default
        elapsed = start_time.msecsTo(QtCore.QTime.currentTime())
        t = ease_out_cubic(elapsed / duration_ms)
        frm, to = a_from, a_to
        if to <= frm: to += 2 * math.pi
        angle = frm + (to - frm) * t
        if elapsed >= duration_ms:
            if a_to >= 2 * math.pi: a_to -= 2 * math.pi
            return a_to % (2 * math.pi)
        return angle % (2 * math.pi)
    
    # === set alpha (loginess..) in the tray
    def _set_alpha(self, v: float):
        self.alpha = float(v)
        for val, act in getattr(self, "alpha_actions", {}).items():
            act.setChecked(abs(val - self.alpha) < 1e-6)
        self.settings.setValue("alpha", self.alpha)
        self.update()



def main():
    QtCore.QCoreApplication.setOrganizationName(ORG_NAME)
    QtCore.QCoreApplication.setApplicationName(APP_NAME)

    app = QtWidgets.QApplication(sys.argv)

    # Single-instance guard
    lock = QtCore.QLockFile(QtCore.QDir.tempPath() + f"/{APP_NAME}.lock")
    if not lock.tryLock(1): sys.exit(0)

    w = LogClock()
    w.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
