# Hệ Thống IoT Phát Hiện và Cảnh Báo Ngủ Gật (Anti-Sleep System)

> Tài liệu này giải thích **từ A đến Z** cách hệ thống hoạt động, nguyên lý mạch điện Wokwi và từng phần mã nguồn (`main.py`, `static/index.html`, `wokwi/sketch.ino`) một cách trực quan, dễ hiểu để bạn nắm vững bài khi trình bày / vấn đáp.
>
> 📄 File báo cáo học phần Word chuẩn mẫu đã được lưu tại: **[Bao_Cao_IoT_Anti_Sleep.docx](./Bao_Cao_IoT_Anti_Sleep.docx)**

---

## 1. Cấu trúc thư mục dự án

```text
c:\anit_sleep\
├── main.py                        # Máy chủ Python (AI nhận diện mắt + FastAPI + gửi MQTT)
├── requirements.txt               # Danh sách thư viện Python cần cài
├── static/
│   └── index.html                 # Giao diện Web (hiển thị camera, đèn ảo, còi, nhật ký, Dashboard)
├── snapshots/                     # Tự động lưu ảnh chụp khuôn mặt mỗi khi phát hiện ngủ gật
├── wokwi/
│   ├── sketch.ino                 # Mã nguồn C++/Arduino chạy trên ESP32 (Wokwi)
│   └── diagram.json               # Sơ đồ nối dây phần cứng Wokwi
├── docs/
│   └── wokwi_circuit.png          # Ảnh sơ đồ mạch Wokwi
├── Bao_Cao_IoT_Anti_Sleep.docx    # Báo cáo học phần đầy đủ 6 chương theo đúng mẫu
└── README.md                      # File hướng dẫn & giải thích này
```

*(Lưu ý: Thư mục `smart_light/` nằm cùng chỗ nhưng **không liên quan** đến đề tài Anti-Sleep này.)*

---

## 2. Hình dung tổng thể hệ thống hoạt động như thế nào?

Bạn có thể tưởng tượng hệ thống gồm **3 nhân vật** phối hợp với nhau:

```text
[1] Máy tính (Python + Webcam + Web)
        │
        │  Gửi chữ "OK" / "SLEEPING" / "NO_FACE" / "OFF"
        │  qua Internet (giao thức MQTT)
        ▼
[2] Trạm trung chuyển MQTT Broker (broker.hivemq.com, cổng 1883)
    Kênh (Topic): thang_antisleep_2026/state
        │
        │  Chuyển tiếp ngay lập tức cho ai đang nghe kênh này
        ▼
[3] Mạch ESP32 trên Wokwi (LED xanh + LED đỏ + Còi Buzzer)
```

### Quy trình chạy thực tế theo từng tình huống

| Tình huống của người dùng | Máy tính (`main.py` + `index.html`) làm gì? | Tin nhắn MQTT gửi đi | Mạch ESP32 trên Wokwi làm gì? |
| :--- | :--- | :--- | :--- |
| **Chưa bấm Bắt đầu** | Màn hình chờ, trạng thái `IDLE` | *(chưa gửi)* | Đèn tắt, còi tắt |
| **Đang mở mắt tỉnh táo** (`EAR >= 0.21`) | Khung mặt màu **xanh**, đèn Web xanh sáng, còi Web tắt | `"OK"` | **LED xanh sáng**, LED đỏ tắt, còi tắt |
| **Nhắm mắt liên tục ≥ 2 giây** (`EAR < 0.21`) | Khung mặt + viền video **đỏ**, đèn Web đỏ nhấp nháy, còi Web hú, **tự chụp ảnh lưu vào `snapshots/`**, ghi nhật ký | `"SLEEPING"` | LED xanh tắt, **LED đỏ sáng**, **còi Buzzer kêu ~1 kHz** |
| **Rời khỏi camera ≥ 3 giây** | Hiện chữ `NO FACE`, trạng thái `NO_FACE` | `"NO_FACE"` | **Tắt cả 2 LED và tắt còi** |
| **Bấm nút Dừng** | Đóng camera, trả về `IDLE` | `"OFF"` | **Tắt cả 2 LED và tắt còi** |

> 💡 **Điểm hay của code:** Python **chỉ gửi tin nhắn MQTT khi trạng thái thay đổi** (nhờ dòng `if s == self.state: return` trong hàm `set_state`), nên không làm spam mạng, rất nhẹ và mượt.

---

## 3. Giải thích Mạch Điện Wokwi (dễ hiểu nhất)

![Sơ đồ mạch ESP32 trên Wokwi](docs/wokwi_circuit.png)

### 3.1. Trong mạch có những linh kiện gì?

1. **ESP32 DevKitC V4 (`esp`)**: Bộ não điều khiển, có sẵn WiFi tích hợp để lên mạng kết nối MQTT Broker.
2. **LED xanh lá (`led1`)**: Báo người dùng đang **TỈNH TÁO (`OK`)**.
3. **LED đỏ (`led2`)**: Báo người dùng đang **NGỦ GẬT (`SLEEPING`)**.
4. **2 Điện trở 220 Ω (`r2`, `r3`)**: Mắc nối tiếp với 2 đèn LED để **hạn dòng điện**.
5. **Còi Buzzer (`bz1`)**: Phát tiếng bíp đánh thức khi ngủ gật.

### 3.2. Sơ đồ nối dây (Pin Mapping)

| Linh kiện | Chân linh kiện | Nối vào chân ESP32 | Trong code `sketch.ino` |
| :--- | :--- | :--- | :--- |
| **LED xanh (`led1`)** | Chân dương Anode (`A`) | Qua điện trở `r2` (220 Ω) → **GPIO 26** | `#define LED_G 26` |
| **LED xanh (`led1`)** | Chân âm Cathode (`C`) | **GND (`GND.1`)** | Nối đất chung |
| **LED đỏ (`led2`)** | Chân dương Anode (`A`) | Qua điện trở `r3` (220 Ω) → **GPIO 27** | `#define LED_R 27` |
| **LED đỏ (`led2`)** | Chân âm Cathode (`C`) | **GND (`GND.1`)** | Nối đất chung |
| **Còi Buzzer (`bz1`)** | Chân dương (`2` - dây đỏ) | **GPIO 25** | `#define BUZ 25` |
| **Còi Buzzer (`bz1`)** | Chân âm (`1` - dây đen) | **GND (`GND.1`)** | Nối đất chung |

### 3.3. Những câu hỏi "Tại sao?" về mạch điện

- **Tại sao LED phải nối qua điện trở 220 Ω?**
  - Chân GPIO của ESP32 xuất ra điện áp `3.3V`, còn LED chỉ chịu được điện áp khoảng `2.0V` và dòng nhỏ (~5–20 mA). Nếu cắm thẳng không có điện trở, dòng điện chạy qua sẽ quá lớn làm **cháy LED hoặc hỏng chân ESP32**.
  - Với điện trở `220 Ω`, dòng điện được giới hạn ở mức an toàn:
    $$I = \frac{3.3 - 2.0}{220} \approx 5.9\text{ mA}$$
- **Tại sao cả 2 LED và còi đều nối về cùng 1 chân `GND.1`?**
  - Vì dòng điện chỉ chạy được khi có mạch kín từ cực dương (chân GPIO khi lên `HIGH` = 3.3V) đi qua linh kiện rồi quay về cực âm chung (`GND` = 0V).
- **Tại sao còi Buzzer không chỉ `digitalWrite(BUZ, HIGH)` mà phải bật/tắt liên tục trong vòng lặp?**
  - Còi Buzzer trên Wokwi là loại **còi thụ động (Piezo)** — nếu chỉ cấp điện `HIGH` đứng yên nó chỉ kêu "tách" 1 cái rồi im. Muốn nó kêu thành tiếng, ta phải bật `HIGH` `500 µs` rồi tắt `LOW` `500 µs` liên tục:
    - 1 chu kỳ = `500 µs + 500 µs = 1000 µs = 0.001 giây`
    - Tần số = `1 / 0.001 = 1000 Hz (1 kHz)` → phát ra tiếng bíp chói, rõ ràng!
  - Cách viết vòng lặp `delayMicroseconds(500)` này còn giúp code **chạy được trên mọi phiên bản Arduino ESP32 Core** mà không sợ lỗi hàm `ledcWriteTone` bị đổi cú pháp.

---

## 4. Giải thích Code Chi Tiết Từng File

### 4.1. File `main.py` (Bộ não xử lý AI + Web Server + gửi MQTT)

File `main.py` chia thành **4 phần rõ rệt**:

#### Phần A: Cấu hình thông số (dòng 15–28)
```python
MQTT_HOST = "broker.hivemq.com"
TOPIC = "thang_antisleep_2026/state"   # PHẢI khớp 100% với biến TOPIC bên ESP32

EAR_TH = 0.21          # Ngưỡng nhắm mắt (nhỏ hơn 0.21 coi là đang nhắm mắt)
SLEEP_SECS = 2.0       # Nhắm mắt liên tục đủ 2 giây mới tính là NGỦ GẬT (tránh chớp mắt bị báo nhầm)
NOFACE_SECS = 3.0      # Mất mặt quá 3 giây mới báo NO_FACE

R_EYE = [33, 160, 158, 133, 153, 144]   # 6 số thứ tự điểm mốc của mắt phải
L_EYE = [362, 385, 387, 263, 373, 380]  # 6 số thứ tự điểm mốc của mắt trái
```

#### Phần B: Cách máy tính biết bạn đang mở hay nhắm mắt — Công thức EAR (dòng 46–50)
MediaPipe FaceMesh chấm sẵn **468 điểm** trên khuôn mặt. Với mỗi mắt, ta lấy ra **6 điểm** bao quanh mí mắt (`p0` là khóe mắt ngoài, `p3` là khóe mắt trong; `p1, p2` ở mí trên; `p5, p4` ở mí dưới):

```text
        p1    p2
    p0 ────────── p3      a = khoảng cách dọc (p1 -> p5)
        p5    p4          b = khoảng cách dọc (p2 -> p4)
                          c = chiều rộng ngang của mắt (p0 -> p3)
```

$$\text{EAR} = \frac{a + b}{2 \times c}$$

- **Khi mở mắt:** mí trên và mí dưới cách xa nhau (`a, b` lớn) → `EAR` lớn (khoảng `0.25 – 0.35`).
- **Khi nhắm mắt:** mí trên chạm mí dưới (`a, b` gần bằng 0) → `EAR` tụt xuống nhỏ hơn `0.21`.
- Code tính trung bình EAR của **cả mắt phải và mắt trái**: `(ear_of(R_EYE) + ear_of(L_EYE)) / 2`.

#### Phần C: Lớp `Monitor` (dòng 64–196)
- `start()`: Khi bấm nút **Bắt đầu**, reset các biến đếm (`sleep_count = 0`, xóa log cũ), bật 1 luồng chạy ngầm (`threading.Thread`) gọi hàm `loop()` để không làm đơ giao diện Web.
- `stop()`: Khi bấm nút **Dừng**, tắt vòng lặp camera, đặt trạng thái về `IDLE` và gửi `"OFF"` lên MQTT để tắt đèn/còi bên ESP32.
- `loop()`: Vòng lặp đọc camera liên tục:
  1. Đọc ảnh từ webcam (`cv2.VideoCapture(0, cv2.CAP_DSHOW)`), lật gương (`cv2.flip(img, 1)`).
  2. Chuyển màu BGR → RGB rồi đưa cho MediaPipe FaceMesh tìm khuôn mặt.
  3. Nếu **có khuôn mặt**: tính EAR → nếu `EAR < 0.21` thì bắt đầu bấm giờ `closed_since`; nếu thời gian nhắm mắt `closed_for >= 2.0` giây → `new_state = "SLEEPING"`, còn mở mắt → `new_state = "OK"`. Vẽ khung xanh/đỏ + chữ `OK/SLEEPING EAR=...` lên ảnh.
  4. Nếu **không thấy khuôn mặt**: bấm giờ `no_face_since`; đủ `3.0` giây → `new_state = "NO_FACE"`.
  5. Gọi `self.set_state(new_state, img)`: nếu trạng thái mới **khác** trạng thái cũ thì ghi nhật ký, chụp ảnh lưu vào `snapshots/` (nếu là `SLEEPING`) và `publish(...)` lên MQTT.
  6. Nén khung hình thành JPEG (`self.frame`) để trình duyệt lấy xem trực tiếp.

#### Phần D: Các đường dẫn API của FastAPI (dòng 199–248)
- `GET /`: Mở giao diện web `static/index.html`.
- `POST /api/start` và `POST /api/stop`: Web bấm nút gọi 2 API này để bật/tắt camera.
- `GET /api/status`: Trả về JSON gồm trạng thái hiện tại (`running`, `state`, `ear`, `sleep_count`, `events`, `uptime`).
- `GET /video`: Phát luồng video MJPEG liên tục (mỗi `0.04s` gửi 1 khung hình ≈ 25 FPS). Nếu chưa chạy thì hiện ảnh đen có chữ `"Bam START de bat camera"`.
- `GET /snaps/{name}`: Trả về file ảnh chụp ngủ gật trong thư mục `snapshots/`. Có kiểm tra Regex `^[0-9_]+\.jpg$` để tránh bị truy cập nhầm file hệ thống.

---

### 4.2. File `static/index.html` (Giao diện Web cho người dùng)

1. **Bố cục 3 cột**:
   - **Trái (`nav`)**: Chuyển qua lại giữa tab **🏠 Chung** (xem camera + 2 đèn tròn lớn) và tab **📊 Dashboard** (xem thống kê + toàn bộ ảnh + toàn bộ nhật ký), cộng thêm ô tick **🔊 Còi báo động**.
   - **Giữa (`main`)**: Nút `▶ Bắt đầu`, `■ Dừng`, khung video `<img src="/video">`, và 2 đèn báo **TỈNH TÁO** (xanh) / **NGỦ GẬT** (đỏ nhấp nháy).
   - **Phải (`aside`)**: Khung cảnh báo trạng thái lớn, danh sách 6 ảnh chụp ngủ gật mới nhất (bấm vào ảnh để phóng to Lightbox, nhấn `Esc` hoặc click để đóng) và 8 dòng nhật ký mới nhất.
2. **Cơ chế tự cập nhật (`setInterval(poll, 500)`)**:
   - Cứ mỗi **0.5 giây**, trình duyệt tự gọi `fetch("/api/status")` hỏi máy chủ Python xem tình hình hiện tại thế nào rồi cập nhật đèn, số EAR, thời gian, nhật ký và ảnh chụp.
3. **Còi báo động trên trình duyệt (Web Audio API)**:
   - Trình duyệt mặc định chặn trang web tự phát tiếng, nên khi bạn bấm nút `▶ Bắt đầu`, hàm `unlock()` sẽ mở khóa `AudioContext`.
   - Khi `s.state === "SLEEPING"` (và ô tick còi đang bật), hàm `startSiren()` tạo sóng vuông đổi tần số liên tục `700 Hz ↔ 1100 Hz` mỗi `300 ms` tạo tiếng còi hú; khi tỉnh táo lại thì gọi `stopSiren()` để tắt ngay.

---

### 4.3. File `wokwi/sketch.ino` (Firmware chạy trên ESP32)

- **`setup()`**: Chạy 1 lần duy nhất khi bật nguồn ESP32:
  - Mở Serial Monitor tốc độ `115200` để xem chữ in ra (`WiFi OK`, `Nhan: OK`, `Nhan: SLEEPING`).
  - Đặt 3 chân `LED_G (26)`, `LED_R (27)`, `BUZ (25)` là chân xuất tín hiệu (`OUTPUT`).
  - Kết nối WiFi ảo `Wokwi-GUEST` (không mật khẩu).
  - Khai báo địa chỉ broker `broker.hivemq.com:1883` và dặn thư viện: *"Hễ có tin nhắn gửi đến thì chạy hàm `onMessage`"*.
- **`connectMqtt()`**: Nếu chưa kết nối (hoặc bị rớt mạng), tự tạo tên thiết bị ngẫu nhiên dạng `esp32-XXXX` (để không bị trùng tên với người khác trên HiveMQ), kết nối lại và đăng ký nghe (`subscribe`) kênh `thang_antisleep_2026/state`.
- **`onMessage(...)`**: Chạy tự động ngay khi có tin nhắn từ Python tới:
  - Ghép các byte nhận được thành chuỗi `state` (ví dụ `"OK"`, `"SLEEPING"`).
  - In ra Serial Monitor: `Nhan: SLEEPING`.
  - Bật `LED_G` nếu `state == "OK"`, ngược lại tắt.
  - Bật `LED_R` nếu `state == "SLEEPING"`, ngược lại tắt.
- **`loop()`**: Chạy lặp đi lặp lại mãi mãi:
  - Kiểm tra kết nối MQTT (`connectMqtt()`), gọi `mqtt.loop()` để nhận tin nhắn mới.
  - Nếu `state == "SLEEPING"`, chạy vòng lặp 150 lần bật/tắt chân `BUZ` mỗi 500 µs để còi kêu liên tục ở tần số ~1 kHz.

---

## 5. Hướng dẫn chạy hệ thống (Demo trực tiếp)

### Bước 1: Chạy mạch ESP32 trên Wokwi
1. Mở [wokwi.com](https://wokwi.com), tạo dự án **ESP32 (Arduino)**.
2. Copy nội dung `wokwi/sketch.ino` dán vào tab `sketch.ino` và `wokwi/diagram.json` dán vào tab `diagram.json`.
3. Vào tab **Library Manager** trên Wokwi, cài thư viện **`PubSubClient`**.
4. Nhấn nút **Play (màu xanh)** để chạy mô phỏng. Chờ Serial Monitor hiện **`WiFi OK`** là ESP32 đã sẵn sàng lắng nghe MQTT.

### Bước 2: Chạy máy chủ Python trên máy tính
Mở PowerShell tại thư mục `c:\anit_sleep`:

```powershell
# Nếu chưa cài thư viện (chỉ cần chạy 1 lần):
.\venv311\Scripts\pip.exe install -r requirements.txt

# Khởi chạy ứng dụng:
.\venv311\Scripts\python.exe main.py
```

### Bước 3: Mở giao diện Web và kiểm thử
1. Mở trình duyệt truy cập: **http://127.0.0.1:8000**
2. Nhấn nút **`▶ Bắt đầu`** → Webcam bật lên, khi mở mắt sẽ hiện `OK`, đèn xanh trên Web và **LED xanh trên Wokwi** cùng sáng.
3. Thử **nhắm mắt giữ yên ≥ 2 giây** → Web báo `⚠ NGỦ GẬT!`, đèn đỏ nhấp nháy, còi Web hú, ảnh chụp xuất hiện bên phải, đồng thời trên **Wokwi LED đỏ sáng và còi Buzzer kêu**.
4. Mở mắt trở lại → hệ thống quay về `OK`, còi tắt, đèn xanh sáng lại.
5. Nhấn **`■ Dừng`** → gửi `"OFF"` qua MQTT, tắt cả đèn và còi trên Wokwi.

> ⚠️ **Lưu ý quan trọng:** Biến `TOPIC` trong `main.py` (dòng 20) và trong `wokwi/sketch.ino` (dòng 7) **bắt buộc phải giống hệt nhau từng ký tự** (`thang_antisleep_2026/state`), nếu không ESP32 sẽ không nhận được lệnh!

---

## 6. Bộ câu hỏi vấn đáp nhanh (Chuẩn bị khi báo cáo)

1. **Hỏi: Tại sao lại dùng giao thức MQTT mà không dùng HTTP giữa Python và ESP32?**
   - *Trả lời:* MQTT nhẹ hơn HTTP rất nhiều, thiết kế riêng cho IoT theo mô hình Publish/Subscribe. ESP32 không cần phải mở server hay liên tục gửi request hỏi máy tính, chỉ cần subscribe 1 topic và nhận thông điệp tức thì ngay khi trạng thái thay đổi.
2. **Hỏi: Chớp mắt bình thường hệ thống có báo nhầm là ngủ gật không?**
   - *Trả lời:* Không, vì chớp mắt bình thường chỉ mất khoảng 0.1–0.3 giây, trong khi hệ thống yêu cầu `EAR < 0.21` liên tục đủ **`SLEEP_SECS = 2.0` giây** mới kích hoạt cảnh báo `SLEEPING`.
3. **Hỏi: Tại sao trong `sketch.ino` lại tạo Client ID ngẫu nhiên `"esp32-" + String(random(0xffff), HEX)`?**
   - *Trả lời:* Vì `broker.hivemq.com` là broker công cộng dùng chung cho nhiều người. Nếu đặt cố định 1 Client ID trùng với người khác, broker sẽ tự đá kết nối cũ ra gây mất kết nối liên tục.
4. **Hỏi: Nếu muốn đem mạch này ra lắp trên bo ESP32 thật ngoài đời thì cần sửa gì trong code?**
   - *Trả lời:* Giữ nguyên 100% logic và sơ đồ chân, chỉ cần đổi `WIFI_SSID` và `WIFI_PASS` trong `sketch.ino` thành tên và mật khẩu WiFi thật là nạp chạy được ngay.
