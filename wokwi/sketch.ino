#include <WiFi.h>
#include <PubSubClient.h>

const char* WIFI_SSID = "Wokwi-GUEST";   // mạng ảo của Wokwi, không cần mật khẩu
const char* WIFI_PASS = "";
const char* MQTT_HOST = "broker.hivemq.com";
const char* TOPIC     = "thang_antisleep_2026/state";  // ĐỔI thành chuỗi riêng của bạn

#define LED_G 26
#define LED_R 27
#define BUZ   25

WiFiClient wifi;
PubSubClient mqtt(wifi);
String state = "OFF";

void onMessage(char* topic, byte* payload, unsigned int len) {
  state = "";
  for (unsigned int i = 0; i < len; i++) state += (char)payload[i];
  Serial.println("Nhan: " + state);
  digitalWrite(LED_G, state == "OK" ? HIGH : LOW);
  digitalWrite(LED_R, state == "SLEEPING" ? HIGH : LOW);
}

void connectMqtt() {
  while (!mqtt.connected()) {
    String id = "esp32-" + String(random(0xffff), HEX);
    if (mqtt.connect(id.c_str())) mqtt.subscribe(TOPIC);
    else delay(1000);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_G, OUTPUT); pinMode(LED_R, OUTPUT); pinMode(BUZ, OUTPUT);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.println("\nWiFi OK");
  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setCallback(onMessage);
}

void loop() {
  if (!mqtt.connected()) connectMqtt();
  mqtt.loop();
  if (state == "SLEEPING") {            // kêu còi ~1kHz, không phụ thuộc phiên bản core
    for (int i = 0; i < 150; i++) {
      digitalWrite(BUZ, HIGH); delayMicroseconds(500);
      digitalWrite(BUZ, LOW);  delayMicroseconds(500);
    }
  }
}
