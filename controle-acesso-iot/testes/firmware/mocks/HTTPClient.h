#pragma once
#include "Arduino.h"
// Cliente HTTP de mentira: guarda o pedido e devolve a resposta preparada pelo teste
struct PedidoHttp { std::string url, corpo; std::map<std::string, std::string> cabecalhos; };
extern PedidoHttp g_http; extern int g_http_status; extern std::string g_http_resposta;
class HTTPClient {
 public:
  bool begin(const char* url) { g_http = PedidoHttp(); g_http.url = url; return true; }
  void setConnectTimeout(int) {}
  void setTimeout(uint16_t) {}
  void addHeader(const char* n, const char* v) { g_http.cabecalhos[n] = v; }
  void addHeader(const char* n, const String& v) { g_http.cabecalhos[n] = v.s; }
  int POST(const char* corpo) { g_http.corpo = corpo; return g_http_status; }
  String getString() { return String(g_http_resposta); }
  void end() {}
};
