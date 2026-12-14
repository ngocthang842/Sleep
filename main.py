import re, threading, time
from datetime import datetime
from pathlib import Path

import cv2, numpy as np, mediapipe as mp, paho.mqtt.client as mqtt, uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

BASE = Path(__file__).parent
SNAPS = BASE / "snapshots"
SNAPS.mkdir(exist_ok=True)

MQTT_HOST = "broker.hivemq.com"
TOPIC = "thang_antisleep_2026/state"     # PHẢI giống hệt TOPIC trong sketch.ino
EAR_TH, SLEEP_SECS, NOFACE_SECS = 0.21, 2.0, 3.0

# 6 điểm mốc mỗi mắt theo thứ tự: P1(ngoài), P2, P3(trên), P4(trong), P5, P6(dưới)
R_EYE = [33, 160, 158, 133, 153, 144]
L_EYE = [362, 385, 387, 263, 373, 380]

# ---------- MQTT ----------
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
try:
    client.connect(MQTT_HOST, 1883, 60)
    client.loop_start()
    print("MQTT OK:", MQTT_HOST, "| Topic:", TOPIC)
except Exception as e:
    print("Không kết nối được MQTT:", e)

def publish(msg):
    try:
        client.publish(TOPIC, msg, retain=True)   # retain=True: Wokwi vào sau vẫn nhận ngay
    except Exception:
        pass

# ---------- Tiện ích tính EAR & vẽ điểm mắt ----------
def ear_of(p):
    a = np.linalg.norm(p[1] - p[5])               # Đoạn dọc A (P2 - P6)
    b = np.linalg.norm(p[2] - p[4])               # Đoạn dọc B (P3 - P5)
    c = np.linalg.norm(p[0] - p[3])               # Đoạn ngang C (P1 - P4)
    return (a + b) / (2.0 * c), a, b, c

def draw_eye_view(img, rp, lp, er, el):
    vis = img.copy()
    for pts, ear, tag in [(rp, er, "R"), (lp, el, "L")]:
        q = pts.astype(int)
        cv2.line(vis, tuple(q[0]), tuple(q[3]), (255, 255, 0), 1)   # C: ngang (xanh lơ)
        cv2.line(vis, tuple(q[1]), tuple(q[5]), (0, 255, 0), 1)     # A: dọc 1 (xanh lá)
        cv2.line(vis, tuple(q[2]), tuple(q[4]), (255, 0, 255), 1)   # B: dọc 2 (tím)
        for pt in q:
            cv2.circle(vis, tuple(pt), 2, (0, 0, 255), -1)
        pos = (q[0][0], q[1][1] - 10)
        cv2.putText(vis, f"{tag}:{ear:.2f}", pos, 0, 0.5, (0, 0, 0), 3)        # Viền đen cho dễ đọc
        cv2.putText(vis, f"{tag}:{ear:.2f}", pos, 0, 0.5, (255, 255, 255), 1)  # Chữ trắng nét rõ
    return cv2.imencode(".jpg", vis)[1].tobytes()

def make_placeholder():
    img = np.zeros((480, 640, 3), np.uint8)
    cv2.putText(img, "Bam START de bat camera", (110, 245), 0, 0.9, (200, 200, 200), 2)
    return cv2.imencode(".jpg", img)[1].tobytes()

PLACEHOLDER = make_placeholder()

# ---------- Bộ giám sát ----------
class Monitor:
    def __init__(self):
        self.running = False
        self.thread = self.frame = self.ear_frame = self.started_at = None
        self.closed_since = self.no_face_since = None
        self.state, self.ear, self.ear_r, self.ear_l, self.sleep_count = "IDLE", 0.0, 0.0, 0.0, 0
        self.events = []

    def log(self, level, text, img=None):
        e = {"time": datetime.now().strftime("%H:%M:%S"), "level": level, "text": text}
        if img: e["img"] = img
        self.events.insert(0, e)
        del self.events[100:]

    def snapshot(self, img):
        snap = img.copy()
        cv2.putText(snap, datetime.now().strftime("%d/%m/%Y %H:%M:%S"), (10, 25), 0, 0.7, (0, 255, 255), 2)
        name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{self.sleep_count}.jpg"
        cv2.imwrite(str(SNAPS / name), snap)
        return f"/snaps/{name}"

    def set_state(self, s, img=None):
        if s == self.state: return                 # Chỉ xử lý & gửi MQTT khi đổi trạng thái (chống gửi trùng)
        self.state = s
        if s == "SLEEPING":
            self.sleep_count += 1
            self.log("bad", "Phát hiện NGỦ GẬT (mắt nhắm quá lâu)", self.snapshot(img) if img is not None else None)
        elif s == "OK":
            self.log("ok", "Đã tỉnh táo trở lại")
        elif s == "NO_FACE":
            self.log("warn", "Không thấy khuôn mặt")
        publish(s)

    def start(self):
        if self.running: return
        self.running, self.started_at, self.sleep_count, self.state = True, time.time(), 0, "IDLE"
        self.closed_since = self.no_face_since = None
        self.events.clear()
        self.log("ok", "Bắt đầu giám sát")
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def stop(self):
        if not self.running: return
        self.running = False
        if self.thread: self.thread.join(timeout=3)
        self.frame = self.ear_frame = None
        self.state = "IDLE"
        self.log("warn", "Đã dừng giám sát")
        publish("OFF")

    def loop(self):
        mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1, refine_landmarks=True,
            min_detection_confidence=0.5, min_tracking_confidence=0.5)
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        while self.running:
            ok, img = cap.read()
            if not ok: time.sleep(0.05); continue
            img = cv2.flip(img, 1)
            h, w = img.shape[:2]
            res = mesh.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            new_state = self.state

            if res.multi_face_landmarks:
                self.no_face_since = None
                lm = res.multi_face_landmarks[0].landmark
                pts = lambda idx: np.array([[lm[i].x * w, lm[i].y * h] for i in idx])
                rp, lp = pts(R_EYE), pts(L_EYE)
                self.ear_r, *_ = ear_of(rp)
                self.ear_l, *_ = ear_of(lp)
                self.ear = (self.ear_r + self.ear_l) / 2
                self.ear_frame = draw_eye_view(img, rp, lp, self.ear_r, self.ear_l)

                # Quy tắc 1: EAR < EAR_TH (0.21) -> mắt nhắm, bắt đầu bấm giờ; mở mắt -> reset
                if self.ear < EAR_TH:
                    self.closed_since = self.closed_since or time.time()
                    closed_for = time.time() - self.closed_since
                else:
                    self.closed_since, closed_for = None, 0

                # Quy tắc 2: Nhắm liên tục >= SLEEP_SECS (2.0s) -> SLEEPING (tránh báo nhầm khi chớp mắt)
                if closed_for >= SLEEP_SECS: new_state = "SLEEPING"
                elif self.ear >= EAR_TH or self.state not in ("OK", "SLEEPING"): new_state = "OK"

                color = (0, 0, 255) if new_state == "SLEEPING" else (0, 200, 0)
                label = "SLEEPING" if new_state == "SLEEPING" else "OK"
                xs, ys = [p.x * w for p in lm], [p.y * h for p in lm]
                cv2.rectangle(img, (int(min(xs)), int(min(ys))), (int(max(xs)), int(max(ys))), color, 2)
                cv2.putText(img, f"{label} EAR={self.ear:.2f}", (int(min(xs)), max(20, int(min(ys)) - 8)), 0, 0.6, color, 2)
            else:
                # Quy tắc 3: Không thấy mặt liên tục >= NOFACE_SECS (3.0s) -> NO_FACE
                self.closed_since = self.ear_frame = None
                self.no_face_since = self.no_face_since or time.time()
                if time.time() - self.no_face_since >= NOFACE_SECS: new_state = "NO_FACE"
                cv2.putText(img, "NO FACE", (20, 60), 0, 1, (0, 165, 255), 2)

            if new_state == "SLEEPING":
                cv2.rectangle(img, (0, 0), (w - 1, h - 1), (0, 0, 255), 8)
            self.set_state(new_state, img)
            self.frame = cv2.imencode(".jpg", img)[1].tobytes()

        cap.release()
        mesh.close()

mon = Monitor()
app = FastAPI()
SAFE = re.compile(r"^[0-9_]+\.jpg$")

@app.get("/")
def index(): return FileResponse(BASE / "static" / "index.html")

@app.post("/api/start")
def api_start(): mon.start(); return {"ok": True}

@app.post("/api/stop")
def api_stop(): mon.stop(); return {"ok": True}

@app.get("/api/status")
def api_status():
    return {
        "running": mon.running, "state": mon.state,
        "ear": round(mon.ear, 3), "ear_r": round(mon.ear_r, 3), "ear_l": round(mon.ear_l, 3),
        "sleep_count": mon.sleep_count, "events": mon.events,
        "uptime": int(time.time() - mon.started_at) if mon.running else 0,
    }

@app.get("/snaps/{name}")
def snaps(name: str):
    p = SNAPS / name
    if not SAFE.match(name) or not p.exists(): raise HTTPException(404)
    return FileResponse(p)

def mjpeg(attr):
    while True:
        f = getattr(mon, attr) if mon.running and getattr(mon, attr) else PLACEHOLDER
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + f + b"\r\n"
        time.sleep(0.04)

@app.get("/video")
def video(): return StreamingResponse(mjpeg("frame"), media_type="multipart/x-mixed-replace; boundary=frame")

@app.get("/video_ear")
def video_ear(): return StreamingResponse(mjpeg("ear_frame"), media_type="multipart/x-mixed-replace; boundary=frame")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
