#pragma once
#include "Arduino.h"
#include <deque>
#define makeKeymap(x) ((char*)x)
extern std::deque<char> g_teclas;
class Keypad {
 public:
  Keypad(char*, byte*, byte*, byte, byte) {}
  char getKey() { if (g_teclas.empty()) return 0; char c = g_teclas.front(); g_teclas.pop_front(); return c; }
};
