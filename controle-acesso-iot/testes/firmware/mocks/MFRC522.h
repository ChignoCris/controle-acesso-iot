#pragma once
#include "Arduino.h"
#include <deque>
// Leitor RFID de mentira: o teste coloca UIDs em g_cartoes
extern std::deque<std::vector<byte>> g_cartoes;
class MFRC522 {
 public:
  struct Uid { byte size = 0; byte uidByte[10] = {0}; } uid;
  MFRC522(byte, byte) {}
  void PCD_Init() {}
  bool PICC_IsNewCardPresent() { return !g_cartoes.empty(); }
  bool PICC_ReadCardSerial() {
    auto c = g_cartoes.front(); g_cartoes.pop_front();
    uid.size = c.size(); for (size_t i = 0; i < c.size(); i++) uid.uidByte[i] = c[i];
    return true;
  }
  byte PICC_HaltA() { return 0; }
};
