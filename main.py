import re
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
import paho.mqtt.client as mqtt
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

BASE = Path(__file__).parent
SNAPS = BASE / "snapshots"
SNAPS.mkdir(exist_ok=True)

MQTT_HOST = "broker.hivemq.com"
TOPIC = "thang_antisleep_2026/state"     # PHẢI giống hệt TOPIC trong code ESP32 (Wokwi)

EAR_TH = 0.21          # EAR nhỏ hơn mức này = mắt nhắm
SLEEP_SECS = 2.0       # nhắm liên tục quá số giây này = ngủ gật
NOFACE_SECS = 3.0      # mất mặt quá số giây này mới báo "không thấy mặt"

R_EYE = [33, 160, 158, 133, 153, 144]     # điểm mốc mắt phải (FaceMesh)
L_EYE = [362, 385, 387, 263, 373, 380]    # mắt trái

# ---------- MQTT ----------
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
try:
    client.connect(MQTT_HOST, 1883, 60)
    client.loop_start()
except Exception as e:
    print("Không kết nối được MQTT:", e)


def publish(msg):
    try:
        client.publish(TOPIC, msg)
    except Exception:
        pass


# ---------- Tiện ích ----------
def ear_of(p):
    a = np.linalg.norm(p[1] - p[5])
    b = np.linalg.norm(p[2] - p[4])
    c = np.linalg.norm(p[0] - p[3])
    return (a + b) / (2.0 * c)


def make_placeholder():
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.putText(img, "Bam START de bat camera", (110, 245),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, (200, 200, 200), 2)
    return cv2.imencode(".jpg", img)[1].tobytes()


PLACEHOLDER = make_placeholder()


# ---------- Bộ giám sát ----------
class Monitor:
    def __init__(self):
        self.running = False
        self.thread = None
        self.frame = None
        self.state = "IDLE"
        self.ear = 0.0
        self.closed_since = None
        self.no_face_since = None
        self.sleep_count = 0
        self.started_at = None
        self.events = []

    def log(self, level, text, img=None):
        e = {"time": datetime.now().strftime("%H:%M:%S"), "level": level, "text": text}
        if img:
            e["img"] = img
        self.events.insert(0, e)
        del self.events[100:]

    def snapshot(self, img):
        snap = img.copy()
        cv2.putText(snap, datetime.now().strftime("%d/%m/%Y %H:%M:%S"), (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{self.sleep_count}.jpg"
        cv2.imwrite(str(SNAPS / name), snap)
        return f"/snaps/{name}"

    def set_state(self, s, img=None):
        if s == self.state:
            return
        self.state = s
        if s == "SLEEPING":
            self.sleep_count += 1
            url = self.snapshot(img) if img is not None else None
            self.log("bad", "Phát hiện NGỦ GẬT (mắt nhắm quá lâu)", url)
            publish("SLEEPING")
        elif s == "OK":
            self.log("ok", "Đã tỉnh táo trở lại")
            publish("OK")
        elif s == "NO_FACE":
            self.log("warn", "Không thấy khuôn mặt")
            publish("NO_FACE")

    def start(self):
        if self.running:
            return
        self.running = True
        self.started_at = time.time()
        self.sleep_count = 0
        self.state = "IDLE"
        self.closed_since = None
        self.no_face_since = None
        self.events.clear()
        self.log("ok", "Bắt đầu giám sát")
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def stop(self):
        if not self.running:
            return
        self.running = False
        if self.thread:
            self.thread.join(timeout=3)
        self.frame = None
        self.state = "IDLE"
        self.log("warn", "Đã dừng giám sát")
        publish("OFF")

    def loop(self):
        mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1, refine_landmarks=True,
            min_detection_confidence=0.5, min_tracking_confidence=0.5)
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)    # Windows. Linux/Mac: bỏ CAP_DSHOW
        while self.running:
            ok, img = cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            img = cv2.flip(img, 1)
            h, w = img.shape[:2]
            res = mesh.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))

            new_state = self.state
            if res.multi_face_landmarks:
                self.no_face_since = None
                lm = res.multi_face_landmarks[0].landmark
                pts = lambda idx: np.array([[lm[i].x * w, lm[i].y * h] for i in idx])
                self.ear = (ear_of(pts(R_EYE)) + ear_of(pts(L_EYE))) / 2

                if self.ear < EAR_TH:
                    if self.closed_since is None:
                        self.closed_since = time.time()
                    closed_for = time.time() - self.closed_since
                else:
                    self.closed_since, closed_for = None, 0

                if closed_for >= SLEEP_SECS:
                    new_state = "SLEEPING"
                elif self.ear >= EAR_TH:
                    new_state = "OK"
                elif self.state not in ("OK", "SLEEPING"):
                    new_state = "OK"

                color = (0, 0, 255) if new_state == "SLEEPING" else (0, 200, 0)
                label = "SLEEPING" if new_state == "SLEEPING" else "OK"
                xs = [p.x * w for p in lm]
                ys = [p.y * h for p in lm]
                cv2.rectangle(img, (int(min(xs)), int(min(ys))),
                              (int(max(xs)), int(max(ys))), color, 2)
                cv2.putText(img, f"{label}  EAR={self.ear:.2f}",
                            (int(min(xs)), max(20, int(min(ys)) - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
            else:
                self.closed_since = None
                if self.no_face_since is None:
                    self.no_face_since = time.time()
                if time.time() - self.no_face_since >= NOFACE_SECS:
                    new_state = "NO_FACE"
                cv2.putText(img, "NO FACE", (20, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 165, 255), 2)

            if new_state == "SLEEPING":                      # viền đỏ cho dễ thấy
                cv2.rectangle(img, (0, 0), (w - 1, h - 1), (0, 0, 255), 8)

            self.set_state(new_state, img)
            self.frame = cv2.imencode(".jpg", img)[1].tobytes()

        cap.release()
        mesh.close()


mon = Monitor()

# ---------- API ----------
app = FastAPI()


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.post("/api/start")
def api_start():
    mon.start()
    return {"ok": True}


@app.post("/api/stop")
def api_stop():
    mon.stop()
    return {"ok": True}


@app.get("/api/status")
def api_status():
    return {"running": mon.running, "state": mon.state, "ear": round(mon.ear, 3),
            "sleep_count": mon.sleep_count, "events": mon.events,
            "uptime": int(time.time() - mon.started_at) if mon.running else 0}


SAFE = re.compile(r"^[0-9_]+\.jpg$")


@app.get("/snaps/{name}")
def snaps(name: str):
    p = SNAPS / name
    if not SAFE.match(name) or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/video")
def video():
    def gen():
        while True:
            f = mon.frame if mon.running and mon.frame else PLACEHOLDER
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + f + b"\r\n"
            time.sleep(0.04)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)