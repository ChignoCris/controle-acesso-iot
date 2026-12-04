#pragma once
// Substituto mínimo do núcleo Arduino para compilar e testar o sketch no PC
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cctype>
#include <string>
#include <vector>
#include <map>
typedef uint8_t byte;
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define HEX 16
extern unsigned long g_millis;
extern std::map<int,int> g_pinos;

inline unsigned long millis() { return g_millis; }
inline void delay(unsigned long ms) { g_millis += ms; }
inline void pinMode(int, int) {}
inline void digitalWrite(int p, int v) { g_pinos[p] = v; }
inline int digitalRead(int p) { return g_pinos[p]; }
inline void tone(int p, unsigned int f, unsigned long d = 0) { g_pinos[1000 + p] = f; }
inline void noTone(int p) { g_pinos[1000 + p] = 0; }
inline bool isDigit(char c) { return std::isdigit((unsigned char)c); }
inline uint32_t esp_random() { return 0xBEEF; }
class String {
 public:
  std::string s;
  String(const char* c = "") : s(c) {}
  String(const std::string& x) : s(x) {}
  String(uint32_t v, int base) { char b[16]; snprintf(b, sizeof b, base == 16 ? "%x" : "%u", v); s = b; }
  const char* c_str() const { return s.c_str(); }
  unsigned int length() const { return s.size(); }
  String& operator+=(char c) { s += c; return *this; }
  String& operator=(const char* c) { s = c; return *this; }
  friend String operator+(const char* a, const String& b) { return String(std::string(a) + b.s); }
  friend String operator+(const String& a, const char* b) { return String(a.s + std::string(b)); }
};
struct SerialMock {
  void begin(long) {}
  template <class T> void print(T v) { (void)v; }
  template <class T> void println(T v) { (void)v; }
  void println() {}
};
extern SerialMock Serial;
