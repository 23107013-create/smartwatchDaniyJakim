import sys
import math
import random
import socket
import threading
from dataclasses import dataclass
from datetime import datetime

from PyQt6.QtGui import QPixmap
from PyQt6.QtSvg import QSvgRenderer


from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QPainter, QPen, QColor, QFont, QBrush
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QStackedLayout

#---------------------------------------
#Código para renderizar SVG en PyQt6
#------------------------- AGRAGADA POR JAKIM :)

class SvgIcon:
    def __init__(self, path):
        self.renderer = QSvgRenderer(path)

    def draw(self, painter, x, y, size, color=QColor("white")):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Render en un rect
        rect = QRectF(x, y, size, size)

        # Creamos pixmap temporal para cambiar color dinámicamente
        pixmap = QPixmap(int(size), int(size))
        pixmap.fill(Qt.GlobalColor.transparent)

        temp_painter = QPainter(pixmap)
        self.renderer.render(temp_painter)
        temp_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        temp_painter.fillRect(pixmap.rect(), color)
        temp_painter.end()

        painter.drawPixmap(int(x), int(y), pixmap)
        painter.restore()



# -----------------------------


# -----------------------------
#  Networking: Python -> JavaFX (send BPM)
# -----------------------------
class BpmBroadcastServer:
    """
    TCP server muy simple: Java se conecta como cliente, Python envía BPM cada segundo.
    - Host: 127.0.0.1
    - Port: 50505
    Protocolo: línea con entero + "\n", ej "78\n"
    """
    def __init__(self, host="127.0.0.1", port=50505):
        self.host = host
        self.port = port
        self._clients = []
        self._lock = threading.Lock()
        self._running = False

    def start(self):
        self._running = True
        t = threading.Thread(target=self._run, daemon=True)
        t.start()

    def stop(self):
        self._running = False
        with self._lock:
            for c in self._clients:
                try:
                    c.close()
                except Exception:
                    pass
            self._clients.clear()

    def _run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(5)
        srv.settimeout(0.5)

        while self._running:
            try:
                client, _ = srv.accept()
                client.setblocking(True)
                with self._lock:
                    self._clients.append(client)
            except socket.timeout:
                continue
            except Exception:
                break

        try:
            srv.close()
        except Exception:
            pass

    def broadcast_bpm(self, bpm: int):
        dead = []
        msg = f"{bpm}\n".encode("utf-8")
        with self._lock:
            for c in self._clients:
                try:
                    c.sendall(msg)
                except Exception:
                    dead.append(c)
            for d in dead:
                try:
                    d.close()
                except Exception:
                    pass
                if d in self._clients:
                    self._clients.remove(d)


# -----------------------------
#  Simulación de sensores (BPM, pasos, clima, batería, conectividad)
# -----------------------------
@dataclass
class SimState:
    bpm: int = 72
    steps: int = 1200
    battery: int = 86          # %
    temp_c: int = 24
    weather: str = "☁"         # icono simple
    bt: bool = True
    wifi: bool = False
    dnd: bool = False
    silent: bool = True
    gps: bool = False
    hr_sensor: bool = True

    # actividad diaria (para anillos)
    move_goal: int = 500       # "cal" simuladas
    move_now: int = 180
    exercise_goal: int = 30    # min
    exercise_now: int = 12
    stand_goal: int = 12       # horas
    stand_now: int = 6


class SensorSimulator:
    def __init__(self):
        self.s = SimState()
        self._bpm_target = self.s.bpm

    def tick_1s(self):
        # BPM: random walk suave con cambios de objetivo
        if random.random() < 0.05:
            self._bpm_target = random.randint(58, 145)

        self.s.bpm += int((self._bpm_target - self.s.bpm) * 0.08) + random.randint(-1, 1)
        self.s.bpm = max(50, min(170, self.s.bpm))

        # pasos
        if random.random() < 0.55:
            self.s.steps += random.randint(1, 6)

        # actividad "move/exercise/stand" (simulado)
        if self.s.bpm > 95:
            self.s.exercise_now = min(self.s.exercise_goal, self.s.exercise_now + 1/60)  # +1s
            self.s.move_now = min(self.s.move_goal, self.s.move_now + random.randint(1, 3))
        else:
            self.s.move_now = min(self.s.move_goal, self.s.move_now + random.randint(0, 1))

        # stand: sube cada ~minuto aleatoriamente
        if random.random() < 0.01 and self.s.stand_now < self.s.stand_goal:
            self.s.stand_now += 1

        # batería: baja lento
        if random.random() < 0.02 and self.s.battery > 0:
            self.s.battery -= 1

        # clima simulado
        if random.random() < 0.01:
            self.s.temp_c += random.choice([-1, 0, 1])
            self.s.temp_c = max(10, min(38, self.s.temp_c))
            self.s.weather = random.choice(["☀", "☁", "☂", "⚡"])

        # conectividad y estados (raros cambios)
        if random.random() < 0.005:
            self.s.wifi = not self.s.wifi
        if random.random() < 0.004:
            self.s.bt = not self.s.bt


# -----------------------------
#  UI: Pantallas + transición
# -----------------------------
class WatchContainer(QWidget):
    """
    Contenedor con transición suave entre pantallas (microanimación).
    """
    def __init__(self, face_widget: QWidget, details_widget: QWidget):
        super().__init__()
        self.setFixedSize(420, 420)
        self.stack = QStackedLayout(self)
        self.stack.addWidget(face_widget)
        self.stack.addWidget(details_widget)
        self.stack.setCurrentIndex(0)

        self._fade = QLabel(self)
        self._fade.hide()
        self._fade.setStyleSheet("background: rgba(0,0,0,0);")

        self.anim = QPropertyAnimation(self._fade, b"windowOpacity")
        self.anim.setDuration(220)
        self.anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

    def toggle(self):
        idx = self.stack.currentIndex()
        nxt = 1 if idx == 0 else 0

        # Microanimación "fade" simple
        self._fade.setGeometry(self.rect())
        self._fade.setWindowOpacity(0.0)
        self._fade.show()

        def halfway():
            self.stack.setCurrentIndex(nxt)

        def done():
            self._fade.hide()

        self.anim.stop()
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.finished.connect(done)

        # Hacemos el cambio a mitad (aprox)
        QTimer.singleShot(self.anim.duration() // 2, halfway)
        self.anim.start()

    def vibration_flash(self):
        """
        Simula vibración: flash sutil + borde.
        """
        self._fade.setGeometry(self.rect())
        self._fade.setStyleSheet("background: rgba(255,255,255,0.06); border: 2px solid rgba(255,255,255,0.10);")
        self._fade.setWindowOpacity(1.0)
        self._fade.show()
        QTimer.singleShot(90, lambda: self._fade.hide())







# -----------------------------
#  Watch Face (híbrida): análogo + digital + complicaciones + anillos
# -----------------------------
class WatchFace(QWidget):
    def __init__(self, sim: SensorSimulator):
        super().__init__()
        self.sim = sim
        self.setFixedSize(420, 420)
        self.setStyleSheet("background: #000000;")

        self._tap_highlight = 0.0
        self._notif_icon = ""

        import os
        BASE = os.path.dirname(os.path.abspath(__file__))

        self.icons = {
            "message": SvgIcon(os.path.join(BASE, "icons", "message.svg")),
            "call": SvgIcon(os.path.join(BASE, "icons", "call.svg")),
            "music": SvgIcon(os.path.join(BASE, "icons", "music.svg")),
            "exercise": SvgIcon(os.path.join(BASE, "icons", "exercise.svg")),
        }


#-------
    def set_notif(self, icon: str):
        icon_alias = {
            "💬": "message",
            "📞": "call",
            "🎵": "music",
            "🏃": "exercise",
            "🏃 START": "exercise",
            "✅ END": "exercise",
        }
        self._notif_icon = icon_alias.get(icon, icon)
        QTimer.singleShot(800, lambda: self._clear_notif())

    def _clear_notif(self):
        self._notif_icon = ""
##############
    def paintEvent(self, _):
        s = self.sim.s
        now = datetime.now()

        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        r = min(w, h) * 0.44

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Fondo y esfera
        p.setBrush(QBrush(QColor(0, 0, 0)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), r + 18, r + 18)

        # Bisel sutil
        p.setPen(QPen(QColor(40, 40, 40), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), r + 18, r + 18)

        # Anillos de actividad (3)
        def ring(rect, frac, color, width):
            p.setPen(QPen(QColor(25, 25, 25), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, -360 * 16)
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, 90 * 16, int(-360 * 16 * frac))

        move_frac = min(1.0, s.move_now / s.move_goal)
        ex_frac = min(1.0, float(s.exercise_now) / s.exercise_goal)
        st_frac = min(1.0, s.stand_now / s.stand_goal)

        ring_rect1 = QRectF(cx - r - 6, cy - r - 6, 2*(r+6), 2*(r+6))
        ring_rect2 = QRectF(cx - r + 14, cy - r + 14, 2*(r-14), 2*(r-14))
        ring_rect3 = QRectF(cx - r + 34, cy - r + 34, 2*(r-34), 2*(r-34))

        ring(ring_rect1, move_frac, QColor(255, 0, 90), 10)
        ring(ring_rect2, ex_frac, QColor(0, 220, 255), 10)
        ring(ring_rect3, st_frac, QColor(180, 255, 0), 10)

        # Marcas de hora (minimalistas)
        p.setPen(QPen(QColor(80, 80, 80), 2))
        for i in range(12):
            ang = (i / 12) * 2 * math.pi
            x1 = cx + math.sin(ang) * (r - 18)
            y1 = cy - math.cos(ang) * (r - 18)
            x2 = cx + math.sin(ang) * (r - 6)
            y2 = cy - math.cos(ang) * (r - 6)
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        # Manecillas (analógico)
        hour = now.hour % 12 + now.minute / 60.0
        minute = now.minute + now.second / 60.0
        second = now.second

        def hand(angle_deg, length, pen: QPen):
            ang = math.radians(angle_deg)
            x = cx + math.sin(ang) * length
            y = cy - math.cos(ang) * length
            p.setPen(pen)
            p.drawLine(QPointF(cx, cy), QPointF(x, y))

        # Hour / Minute: alto contraste
        hand(hour * 30, r * 0.48, QPen(QColor(230, 230, 230), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        hand(minute * 6, r * 0.68, QPen(QColor(230, 230, 230), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        # Segundero: acento (alerta)
        hand(second * 6, r * 0.78, QPen(QColor(255, 40, 40), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))

        # Centro
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(255, 40, 40)))
        p.drawEllipse(QPointF(cx, cy), 4, 4)

        # Hora digital grande (híbrido)
        p.setPen(QColor(240, 240, 240))
        font_time = QFont("Segoe UI", 30, QFont.Weight.Bold)
        p.setFont(font_time)
        time_str = now.strftime("%H:%M")
        p.drawText(QRectF(cx - 120, cy - 52, 240, 54), int(Qt.AlignmentFlag.AlignCenter), time_str)

        # Fecha
        p.setPen(QColor(160, 160, 160))
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Medium))
        date_str = now.strftime("%a %d %b").upper()
        p.drawText(QRectF(cx - 120, cy - 8, 240, 28), int(Qt.AlignmentFlag.AlignCenter), date_str)

        # Complicaciones (pasos, bpm, clima, batería)
        # Pasos (izq)
        p.setPen(QColor(200, 200, 200))
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.Medium))
        p.drawText(QRectF(cx - 150, cy + 48, 120, 22), int(Qt.AlignmentFlag.AlignLeft), f"👟 {s.steps:,}")

        # BPM (der) - color brillante
        bpm_color = QColor(255, 0, 90) if s.bpm >= 100 else QColor(255, 80, 120)
        p.setPen(bpm_color)
        p.drawText(QRectF(cx + 30, cy + 48, 140, 22), int(Qt.AlignmentFlag.AlignRight), f"♥ {s.bpm} BPM")

        # Clima (abajo)
        p.setPen(QColor(200, 200, 200))
        p.drawText(QRectF(cx - 120, cy + 74, 240, 22), int(Qt.AlignmentFlag.AlignCenter),
                   f"{s.weather}  {s.temp_c}°C")

        # Batería barra + alerta si baja
        batt_col = QColor(0, 220, 255) if s.battery > 20 else QColor(255, 180, 0)
        p.setPen(QPen(QColor(50, 50, 50), 1))
        p.setBrush(QBrush(QColor(18, 18, 18)))
        bar = QRectF(cx - 46, cy + 106, 92, 10)
        p.drawRoundedRect(bar, 4, 4)
        fill_w = 92 * (s.battery / 100)
        p.setBrush(QBrush(batt_col))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(cx - 46, cy + 106, fill_w, 10), 4, 4)

        p.setPen(QColor(170, 170, 170))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Medium))
        p.drawText(QRectF(cx - 46, cy + 120, 92, 18), int(Qt.AlignmentFlag.AlignCenter), f"{s.battery}%")

        # Indicadores de estado arriba (BT/WiFi/DND/Silent/GPS/HR)
        status = []
        status.append("🟦" if s.bt else "⬛")     # BT
        status.append("📶" if s.wifi else "·")   # WiFi
        status.append("🔕" if s.dnd else " ")    # DND
        status.append("🔇" if s.silent else " ") # Silent
        status.append("📍" if s.gps else " ")    # GPS
        status.append("♥" if s.hr_sensor else " ")  # HR sensor
        p.setPen(QColor(130, 130, 130))
        p.setFont(QFont("Segoe UI", 11))
        p.drawText(QRectF(cx - 160, cy - 150, 320, 24), int(Qt.AlignmentFlag.AlignCenter), "  ".join(status).strip())

        # Notificación micro (mensaje/llamada/música/ejercicio)
        if self._notif_icon in self.icons:
            self.icons[self._notif_icon].draw(
                p,
                cx - 15,
                cy - 130,
                30,
                QColor(0, 220, 255),
            )


        # “Respuesta visual al toque”
        if self._tap_highlight > 0:
            alpha = int(80 * self._tap_highlight)
            p.setPen(QPen(QColor(255, 255, 255, alpha), 2))
            p.setBrush(QBrush(QColor(255, 255, 255, int(18 * self._tap_highlight))))
            p.drawEllipse(QPointF(cx, cy), r + 10, r + 10)

        p.end()

    def mousePressEvent(self, e):
        # Tap -> resalta + "micro-notif" al azar
        self._tap_highlight = 1.0
        self.update()
        QTimer.singleShot(120, self._fade_tap)

        self.set_notif(random.choice(["message", "call", "music", "exercise"]))
        super().mousePressEvent(e)

    def _fade_tap(self):
        self._tap_highlight = 0.0
        self.update()

    def wheelEvent(self, e):
        # Simulación de corona: rueda ajusta BPM target (para ver sincronía)
        delta = 1 if e.angleDelta().y() > 0 else -1
        self.sim.s.bpm = max(50, min(170, self.sim.s.bpm + delta * 2))
        self.update()
        super().wheelEvent(e)


# -----------------------------
#  Pantalla de "detalles" con barras y gráficos extra
# -----------------------------
class DetailsScreen(QWidget):
    def __init__(self, sim: SensorSimulator):
        super().__init__()
        self.sim = sim
        self.setFixedSize(420, 420)
        self.setStyleSheet("background: #000000; color: #EAEAEA;")

    def paintEvent(self, _):
        s = self.sim.s
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.setPen(QColor(240, 240, 240))
        p.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        p.drawText(QRectF(0, 18, self.width(), 30), int(Qt.AlignmentFlag.AlignCenter), "ACTIVITY / STATUS")

        def progress(y, label, value, goal, color):
            p.setPen(QColor(170, 170, 170))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(30, y, f"{label}: {int(value)}/{goal}")

            p.setPen(QPen(QColor(50, 50, 50), 1))
            p.setBrush(QBrush(QColor(18, 18, 18)))
            bar = QRectF(30, y + 10, 360, 14)
            p.drawRoundedRect(bar, 6, 6)

            frac = 0 if goal == 0 else min(1.0, value / goal)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(color))
            p.drawRoundedRect(QRectF(30, y + 10, 360 * frac, 14), 6, 6)

        progress(80, "MOVE", s.move_now, s.move_goal, QColor(255, 0, 90))
        progress(140, "EXERCISE (min)", float(s.exercise_now), s.exercise_goal, QColor(0, 220, 255))
        progress(200, "STAND (h)", s.stand_now, s.stand_goal, QColor(180, 255, 0))

        # Estado sensores y conectividad
        p.setPen(QColor(170, 170, 170))
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Medium))
        lines = [
            f"Bluetooth: {'ON' if s.bt else 'OFF'}",
            f"Wi-Fi: {'ON' if s.wifi else 'OFF'}",
            f"Do Not Disturb: {'ON' if s.dnd else 'OFF'}",
            f"Silent: {'ON' if s.silent else 'OFF'}",
            f"GPS: {'ON' if s.gps else 'OFF'}",
            f"Heart Sensor: {'ON' if s.hr_sensor else 'OFF'}",
        ]
        y0 = 260
        for i, line in enumerate(lines):
            p.drawText(30, y0 + i * 22, line)

        p.end()

#-------------------------
#  App principal
# -----------------------------
class SmartWatchApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Smartwatch UI (Python + JavaFX Heart Sync)")
        self.setFixedSize(420, 420)

        self.sim = SensorSimulator()
        self.server = BpmBroadcastServer()
        self.server.start()

        self.face = WatchFace(self.sim)
        self.details = DetailsScreen(self.sim)
        self.container = WatchContainer(self.face, self.details)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.container)
        self.setLayout(layout)

        # Timer 1s para tiempo real + envío BPM + repintado
        self.t = QTimer(self)
        self.t.timeout.connect(self._tick)
        self.t.start(1000)

    def _tick(self):
        self.sim.tick_1s()
        self.server.broadcast_bpm(self.sim.s.bpm)
        self.face.update()
        self.details.update()

        # “Animación al iniciar/finalizar actividad” (simulada con notificación)
        if self.sim.s.bpm > 120 and random.random() < 0.08:
            self.container.vibration_flash()
            self.face.set_notif("exercise")
        if self.sim.s.bpm < 90 and random.random() < 0.05:
            self.face.set_notif("message")

    def keyPressEvent(self, e):
        # Botones laterales simulados:
        # SPACE = cambiar pantalla, D = toggle DND, S = toggle silent, G = toggle GPS
        if e.key() == Qt.Key.Key_Space:
            self.container.toggle()
        elif e.key() == Qt.Key.Key_D:
            self.sim.s.dnd = not self.sim.s.dnd
            self.container.vibration_flash()
        elif e.key() == Qt.Key.Key_S:
            self.sim.s.silent = not self.sim.s.silent
            self.container.vibration_flash()
        elif e.key() == Qt.Key.Key_G:
            self.sim.s.gps = not self.sim.s.gps
            self.container.vibration_flash()
        super().keyPressEvent(e)

    def closeEvent(self, e):
        self.server.stop()
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    w = SmartWatchApp()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
