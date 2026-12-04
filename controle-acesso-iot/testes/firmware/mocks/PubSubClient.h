#pragma once
#include "WiFi.h"
#include <functional>
struct Publicacao { std::string topico, msg; bool retido; };
extern std::vector<Publicacao> g_pub;
class PubSubClient {
 public:
  typedef void (*Callback)(char*, uint8_t*, unsigned int);
  Callback cb = nullptr; bool conectado = false; std::vector<std::string> assinaturas;
  PubSubClient(WiFiClient&) {}
  void setServer(const char*, uint16_t) {}
  void setCallback(Callback c) { cb = c; }
  bool connect(const char* id, const char* u, const char* p, const char* will, uint8_t q, bool r, const char* wm) { conectado = true; return true; }
  bool connected() { return conectado; }
  bool publish(const char* t, const char* m, bool r = false) { g_pub.push_back({t, m, r}); return true; }
  bool subscribe(const char* t) { assinaturas.push_back(t); return true; }
  bool loop() { return conectado; }
  int state() { return 0; }
  void injetar(const char* t, const char* m) { std::string tt(t); cb(&tt[0], (uint8_t*)m, strlen(m)); }
};
