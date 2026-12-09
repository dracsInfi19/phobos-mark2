// Deliberately buggy ESP32 sketch used by the Code Doctor example.
// Every problem below is intentional - paste this into Code Doctor > Check code.

#include <WiFi.h>          // included, so the Wi-Fi rule stays quiet

DHT dht(4, DHT22);         // no #include <DHT.h>, no library installed
Servo myServo;             // no servo library

void setup() {
  Serial.begin(9600);      // monitor in the app is set to 115200
  myServo.attach(13);
  pinMode(34, OUTPUT);     // GPIO34 is input-only
}

void loop() {
  float t = dht.readTemperature();
  Serial.println(t);
  analogWrite(34, 128);    // input-only and no PWM
  delay(1000);             // blocks everything
  String msg = "temp: " + String(t);   // heap fragmentation on small boards
  int raw = analogRead(4); // ADC2 pin while Wi-Fi is used
}
