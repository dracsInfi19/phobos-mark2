# Changelog

## 0.2.0 - Phobos Mark 2

- Hosted read-only demo mode for Vercel (`VERCEL` / `PHOBOS_CLOUD`), with UI banner and
  disabled USB, port listing and compile/upload.
- Guided board triage decision tree (Board Health).
- Wiring planner and validator: pin capabilities, 5 V / 3.3 V compatibility, rail current
  budget, I2C address clashes, strapping and serial pins, Markdown report export.
- Serial Doctor: live WebSocket monitor, 45 serial/upload/compile signatures, boot-loop,
  garbled-output and silent-board detection.
- Code Doctor: 18 static lint rules, pin-aware checks against the selected board, baud
  mismatch detection, optional arduino-cli compile and upload.
- Library Guide: 28 components with library names, dependencies and PlatformIO `lib_deps`.
- Six board profiles: Arduino Uno, Nano, Mega 2560, ESP32 DevKit V1, NodeMCU ESP8266,
  Raspberry Pi Pico.
- Offline self-test suite (`tests/selftest.py`).
