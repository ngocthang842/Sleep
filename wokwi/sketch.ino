#include <WiFi.h>         // Kết nối WiFi cho ESP32
#include <PubSubClient.h> // Nhận/gửi tin nhắn qua giao thức MQTT

// 1. Cấu hình WiFi ảo Wokwi & MQTT (TOPIC phải giống hệt trong main.py)
const char* MQTT_HOST = "broker.hivemq.com";          // Địa chỉ trạm trung chuyển tin nhắn (MQTT Broker)
const char* TOPIC     = "thang_antisleep_2026/state"; // Tên kênh nhận (giống hệt bên Python main.py)

// 2. Chân linh kiện (chọn 25, 26, 27 vì an toàn, liền kề & sát GND;
//    né: VP/VN/34/35 chỉ đọc | EN,0,2,12,15 khởi động | D0-D3,CMD,CLK bộ nhớ Flash)
#define LED_G 26 // Đèn xanh (qua trở 220Ω hạn dòng, cực âm về GND)
#define LED_R 27 // Đèn đỏ   (qua trở 220Ω hạn dòng, cực âm về GND)
#define BUZ   25 // Còi báo  (nối thẳng, cực âm về GND)

WiFiClient wifi;         // Bộ kết nối mạng WiFi
PubSubClient mqtt(wifi); // Bộ thu/phát MQTT chạy trên WiFi
String state = "OFF";    // Biến lưu trạng thái hiện tại nhận từ Python (mặc định "OFF")

// 3. Callback: tự chạy mỗi khi nhận tin nhắn mới từ Python qua MQTT
//    (Gom từng ký tự lẻ bằng vòng for -> bật Đèn xanh nếu OK, bật Đèn đỏ nếu SLEEPING)
void onMessage(char* topic, byte* payload, unsigned int len) {
  state = "";                                                    // Xóa chữ cũ để chuẩn bị ghép chữ mới
  for (unsigned int i = 0; i < len; i++) state += (char)payload[i]; // Ghép từng ký tự lẻ thành chuỗi hoàn chỉnh
  Serial.println("Nhan: " + state);
  digitalWrite(LED_G, state == "OK");       // Sáng đèn xanh khi tỉnh táo
  digitalWrite(LED_R, state == "SLEEPING"); // Sáng đèn đỏ khi ngủ gật
}

// 4. Kết nối vào trạm HiveMQ bằng ID ngẫu nhiên (tránh trùng) & đăng ký (subscribe) đúng TOPIC của Python
void connectMqtt() {
  while (!mqtt.connected()) {
    String id = "esp32-" + String(random(0xffff), HEX); // Tạo ID ngẫu nhiên esp32-xxxx
    if (mqtt.connect(id.c_str())) {
      mqtt.subscribe(TOPIC);                            // Đăng ký theo dõi kênh của Python
      Serial.println("MQTT OK");
    } else {
      Serial.println("MQTT loi: " + String(mqtt.state()));
      delay(1000);                                      // Lỗi thì đợi 1s rồi thử nối lại
    }
  }
}

// 5. Khởi tạo (chỉ chạy 1 lần lúc bật mạch): mở Serial, đặt 3 chân OUTPUT, bắt WiFi & hẹn hàm onMessage
void setup() {
  Serial.begin(115200);                                          // Bật màn hình xem log
  pinMode(LED_G, OUTPUT); pinMode(LED_R, OUTPUT); pinMode(BUZ, OUTPUT); // Đặt 3 chân làm đầu ra cấp điện
  WiFi.begin("Wokwi-GUEST", "");                                 // Kết nối WiFi ảo Wokwi
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.println("\nWiFi OK");
  mqtt.setServer(MQTT_HOST, 1883);                               // Lưu địa chỉ trạm HiveMQ (cổng 1883)
  mqtt.setCallback(onMessage);                                   // Dặn sẵn: có tin về thì gọi onMessage()
}

// 6. Vòng lặp chính (chạy mãi mãi): giữ kết nối MQTT & bật/tắt còi 1kHz khi state == "SLEEPING"
void loop() {
  if (!mqtt.connected()) connectMqtt(); // Mất kết nối MQTT thì gọi connectMqtt() nối lại
  mqtt.loop();                          // Giữ kết nối sống và kiểm tra tin nhắn mới
  if (state == "SLEEPING") {            // Nếu đang ngủ gật -> hú còi báo động
    for (int i = 0; i < 150; i++) {
      digitalWrite(BUZ, HIGH); delayMicroseconds(500);
      digitalWrite(BUZ, LOW);  delayMicroseconds(500);
    }
  }
}
