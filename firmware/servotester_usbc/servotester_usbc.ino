// ============================================================
//  Servo Tester over USB-C — прошивка
//  Плата: ESP32 / ESP32-S3 / ESP32-C3 (Arduino core 3.x)
//  Связь с ПК: USB CDC (Serial), протокол — строки ASCII
//  Выход: 50 Гц ШИМ на SERVO_PIN (стандартный сервосигнал)
// ============================================================
//
//  Схема подключения и протокол: см. docs/WIRING.md, docs/PROTOCOL.md
//
//  Почему нужна плата, а не «просто провод USB-C -> серво»:
//  USB-C даёт 5 В и цифровые линии данных, но не даёт 50 Гц ШИМ.
//  Плата принимает команды по USB и сама формирует импульсы для сервы.
// ============================================================

#include <Preferences.h>

// ---------- Настройки под свою плату ----------
#define SERVO_PIN     9      // выход ШИМ. ESP32-S3/C3: любой свободный GPIO
#define PWM_FREQ      50     // Гц, стандарт для сервоприводов
#define PWM_RES_BITS  16     // разрешение таймера
#define FRAME_US      20000  // 1/50 Гц = 20000 мкс

// Пределы, за которые прошивка не выпустит импульс (защита механики)
#define HARD_MIN_US   400
#define HARD_MAX_US   2600

// Плавность: максимальная скорость изменения импульса, мкс/сек.
// Ограничивает бросок тока и рывок при резкой команде. 0 = выключить.
#define SLEW_US_PER_SEC  20000

// Если ПК молчит дольше — считаем, что приложение закрылось
#define LINK_TIMEOUT_MS  5000
// Что делать при потере связи: 1 — отпустить серву (снять ШИМ), 0 — держать
#define FAILSAFE_DETACH  1

// ---------- Состояние ----------
Preferences prefs;

int   minUs     = 1000;
int   centerUs  = 1500;
int   maxUs     = 2000;
int   targetUs  = 1500;
float currentUs = 1500.0f;

bool  sweeping   = false;
int   sweepFrom  = 1000;
int   sweepTo    = 2000;
int   sweepPeriodMs = 2000;
bool  sweepForward  = true;
unsigned long sweepStart = 0;

bool  attached = false;
bool  failsafe = false;
unsigned long lastCmdMs = 0;

uint32_t usToDuty(int us) {
  if (us < 0) us = 0;
  if (us > FRAME_US) us = FRAME_US;
  // 16 бит: 0..65535 на весь период 20000 мкс
  return (uint32_t)((uint64_t)us * ((1u << PWM_RES_BITS) - 1) / FRAME_US);
}

void applyPulse(int us) {
  ledcWrite(SERVO_PIN, usToDuty(us));
}

void attachServo() {
  if (attached) return;
  ledcAttach(SERVO_PIN, PWM_FREQ, PWM_RES_BITS);
  attached = true;
  failsafe = false;
}

void detachServo() {
  if (!attached) return;
  ledcWrite(SERVO_PIN, 0);   // скважность 0 -> импульсов нет
  ledcDetach(SERVO_PIN);
  attached = false;
}

int clampUs(int us) {
  if (us < HARD_MIN_US) return HARD_MIN_US;
  if (us > HARD_MAX_US) return HARD_MAX_US;
  return us;
}

// ---------- Память калибровки ----------
void loadConfig() {
  prefs.begin("servotester", true);
  minUs    = prefs.getInt("min", 1000);
  centerUs = prefs.getInt("ctr", 1500);
  maxUs    = prefs.getInt("max", 2000);
  prefs.end();
  if (!(minUs < centerUs && centerUs < maxUs)) {
    minUs = 1000; centerUs = 1500; maxUs = 2000;
  }
}

void saveConfig() {
  prefs.begin("servotester", false);
  prefs.putInt("min", minUs);
  prefs.putInt("ctr", centerUs);
  prefs.putInt("max", maxUs);
  prefs.end();
}

// ---------- Вывод ----------
void reply(const String &s) {
  Serial.println(s);
}

String statusLine() {
  String s = "STATUS us=";
  s += (int)currentUs;
  s += " target=";  s += targetUs;
  s += " min=";     s += minUs;
  s += " ctr=";     s += centerUs;
  s += " max=";     s += maxUs;
  s += " sweep=";   s += (sweeping ? 1 : 0);
  s += " fs=";      s += (failsafe ? 1 : 0);
  return s;
}

// ---------- Команды ----------
void handleLine(String line) {
  line.trim();
  if (line.length() == 0) return;
  lastCmdMs = millis();

  int sp = line.indexOf(' ');
  String cmd = (sp < 0) ? line : line.substring(0, sp);
  String arg = (sp < 0) ? "" : line.substring(sp + 1);
  cmd.toUpperCase();

  if (cmd == "PING") {
    reply("PONG servotester-usbc 1.0");
  }
  else if (cmd == "ID") {
    reply("ID servotester-usbc 1.0 pin=" + String(SERVO_PIN) + " freq=" + String(PWM_FREQ));
  }
  else if (cmd == "GET") {
    reply(statusLine());
  }
  else if (cmd == "SET") {
    int us = clampUs(arg.toInt());
    sweeping = false;
    targetUs = us;
    reply("OK " + String(us));
  }
  else if (cmd == "STOP") {
    sweeping = false;
    targetUs = centerUs;
    reply("OK STOP");
  }
  else if (cmd == "CAL") {
    // CAL <min> <ctr> <max>
    int a = 0, b = 0, c = 0;
    if (sscanf(arg.c_str(), "%d %d %d", &a, &b, &c) == 3) {
      a = clampUs(a); b = clampUs(b); c = clampUs(c);
      if (a < b && b < c) {
        minUs = a; centerUs = b; maxUs = c;
        reply("OK CAL " + String(minUs) + " " + String(centerUs) + " " + String(maxUs));
      } else {
        reply("ERR CAL_ORDER");
      }
    } else {
      reply("ERR CAL_ARGS");
    }
  }
  else if (cmd == "SAVE") {
    saveConfig();
    reply("OK SAVED");
  }
  else if (cmd == "RESET") {
    minUs = 1000; centerUs = 1500; maxUs = 2000;
    sweeping = false;
    targetUs = centerUs;
    saveConfig();
    reply("OK RESET");
  }
  else if (cmd == "SWEEP") {
    // SWEEP <from_us> <to_us> <period_ms>
    int a = 0, b = 0, p = 0;
    if (sscanf(arg.c_str(), "%d %d %d", &a, &b, &p) == 3) {
      sweepFrom = clampUs(a);
      sweepTo   = clampUs(b);
      if (p < 200) p = 200;
      if (p > 60000) p = 60000;
      sweepPeriodMs = p;
      sweeping = true;
      sweepForward = true;
      sweepStart = millis();
      reply("OK SWEEP " + String(sweepFrom) + " " + String(sweepTo) + " " + String(sweepPeriodMs));
    } else {
      reply("ERR SWEEP_ARGS");
    }
  }
  else if (cmd == "ATTACH") {
    attachServo();
    reply("OK ATTACH");
  }
  else if (cmd == "DETACH") {
    detachServo();
    reply("OK DETACH");
  }
  else {
    reply("ERR UNKNOWN_CMD");
  }
}

// ---------- Плавное движение ----------
void updatePulse() {
  float dt = 0.002f;  // цикл loop держим ~2 мс
#if SLEW_US_PER_SEC > 0
  float maxStep = SLEW_US_PER_SEC * dt;
  float diff = (float)targetUs - currentUs;
  if (diff > maxStep) diff = maxStep;
  if (diff < -maxStep) diff = -maxStep;
  currentUs += diff;
#else
  currentUs = (float)targetUs;
#endif
  if (attached && !failsafe) applyPulse((int)(currentUs + 0.5f));
}

void updateSweep() {
  if (!sweeping) return;
  unsigned long t = millis() - sweepStart;
  if (t >= (unsigned long)sweepPeriodMs) {
    sweepStart = millis();
    sweepForward = !sweepForward;
    t = 0;
  }
  float k = (float)t / (float)sweepPeriodMs;
  if (!sweepForward) k = 1.0f - k;
  targetUs = sweepFrom + (int)((sweepTo - sweepFrom) * k);
}

void updateFailsafe() {
  if (!attached) return;
  if (millis() - lastCmdMs > LINK_TIMEOUT_MS) {
    if (!failsafe) {
      failsafe = true;
      sweeping = false;
#if FAILSAFE_DETACH
      detachServo();
#endif
    }
  } else if (failsafe) {
    // связь вернулась — снова берём серву под контроль с центра
    failsafe = false;
    attachServo();
    targetUs = centerUs;
    currentUs = (float)centerUs;
  }
}

// ---------- setup / loop ----------
void setup() {
  Serial.begin(115200);
  delay(300);

  loadConfig();
  targetUs = centerUs;
  currentUs = (float)centerUs;

  attachServo();
  applyPulse(centerUs);

  lastCmdMs = millis();
  reply("READY servotester-usbc 1.0");
  reply(statusLine());
}

void loop() {
  // приём строк
  while (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    if (line.length()) handleLine(line);
  }

  updateSweep();
  updatePulse();
  updateFailsafe();

  delay(2);
}
