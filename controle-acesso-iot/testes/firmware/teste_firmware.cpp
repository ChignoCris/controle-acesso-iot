// Teste do firmware no computador, sem o ESP32.
// As pastas mocks/ trazem versoes simples das bibliotecas do Arduino.
// A ArduinoJson e a original (baixe a pasta src/ da versao 7.4.2 e aponte com -I).
// Compilar: g++ -std=c++17 -x c++ -Imocks -I<caminho>/ArduinoJson/src teste_firmware.cpp -o teste
// Modo API HTTP: acrescente -DUSAR_API_HTTP=1

#include "Arduino.h"
unsigned long g_millis = 0; std::map<int,int> g_pinos; 
SerialMock Serial;
#include "WiFi.h"
WiFiMock WiFi;
#include "PubSubClient.h"
#include "Keypad.h"
std::vector<Publicacao> g_pub; std::deque<char> g_teclas;
#include "SPI.h"
#include "MFRC522.h"
SPIClass SPI; std::deque<std::vector<byte>> g_cartoes;
#if USAR_API_HTTP
#include "HTTPClient.h"
PedidoHttp g_http; int g_http_status = 200; std::string g_http_resposta;
#endif
#include "../../firmware/sketch.ino"
#include <iostream>
int falhas = 0;
void confere(bool ok, const char* oque) { std::cout << (ok ? "ok    " : "FALHOU") << "  " << oque << "\n"; if (!ok) falhas++; }
void roda(unsigned long ms) { for (unsigned long t = 0; t < ms; t += 10) { g_millis += 10; loop(); } }
bool publicou(const char* sufixo, const char* trecho) {
  for (auto& p : g_pub) if (p.topico.find(sufixo) != std::string::npos && p.msg.find(trecho) != std::string::npos) return true;
  return false;
}
void digita(const char* s) { for (; *s; s++) g_teclas.push_back(*s); roda(200); }
int main() {
  setup();
  confere(publicou("/online", "1") && g_pub[0].retido, "publica online=1 retido ao conectar");
  confere(mqtt.assinaturas.size() == 2, "assina /resposta e /comando");
  confere(publicou("/status", "\"porta\":\"fechada\""), "publica status inicial");

  g_pub.clear(); digita("1234#");
  confere(publicou("/pedido", "{\"id\":1,\"codigo\":\"1234\"}"), "envia pedido com o codigo digitado");
  mqtt.injetar(T_RESPOSTA, "{\"id\":1,\"liberado\":true,\"motivo\":\"ok\",\"nome\":\"Cristiano\"}");
  confere(g_pinos[PINO_RELE] == HIGH && g_pinos[PINO_LED_VERDE] == HIGH, "liberado: rele e LED verde ligam");
  confere(publicou("/status", "\"porta\":\"aberta\""), "publica status com porta aberta");
  roda(4800); confere(g_pinos[PINO_RELE] == HIGH, "porta continua aberta antes de 5 s");
  roda(400);  confere(g_pinos[PINO_RELE] == LOW, "porta tranca depois de 5 s (RF03)");

  g_pub.clear(); digita("9999#");
  mqtt.injetar(T_RESPOSTA, "{\"id\":1,\"liberado\":true}");
  confere(g_pinos[PINO_RELE] == LOW, "ignora resposta de pedido antigo");
  roda(5200);
  confere(g_pinos[PINO_LED_VERMELHO] == HIGH && g_pinos[PINO_RELE] == LOW, "sem resposta em 5 s: nega e porta fechada (RNF04)");
  confere(publicou("/evento", "sem_resposta"), "avisa o servidor do sem_resposta");
  roda(2000);

  g_pub.clear(); digita("12#");
  confere(!publicou("/pedido", ""), "codigo com menos de 4 digitos nao e enviado");
  digita("12*3456#");
  confere(publicou("/pedido", "\"codigo\":\"3456\""), "tecla * apaga o que foi digitado");
  mqtt.injetar(T_RESPOSTA, "{\"id\":3,\"liberado\":false,\"motivo\":\"codigo_invalido\"}");
  confere(g_pinos[PINO_LED_VERMELHO] == HIGH && g_pinos[PINO_RELE] == LOW, "negado: LED vermelho, porta fechada");
  roda(2000);

  g_pub.clear(); g_pinos[PINO_PIR] = HIGH; roda(50);
  confere(publicou("/evento", "presenca"), "PIR alto publica evento presenca");
  mqtt.injetar(T_COMANDO, "{\"acao\":\"alarme_ligar\"}"); roda(1000);
  confere(alarmeLigado && g_pinos[1000 + PINO_BUZZER] > 0, "comando alarme_ligar toca o buzzer");
  mqtt.injetar(T_COMANDO, "{\"acao\":\"alarme_desligar\"}"); roda(50);
  confere(!alarmeLigado && g_pinos[1000 + PINO_BUZZER] == 0 && g_pinos[PINO_LED_VERMELHO] == LOW, "comando alarme_desligar para o buzzer");
  mqtt.injetar(T_COMANDO, "{\"acao\":\"abrir\"}");
  confere(g_pinos[PINO_RELE] == HIGH, "comando abrir libera a porta");
  roda(5200);

  // ---- Leitor RFID ----
#if !USAR_API_HTTP
  g_pub.clear(); g_cartoes.push_back({0x01, 0x02, 0x03, 0x04}); roda(50);
  confere(publicou("/pedido", "\"tag\":\"01:02:03:04\""), "RFID: tag lida vai no pedido MQTT no formato 01:02:03:04");
  unsigned long id_tag = idPedido;
  g_cartoes.push_back({0x01, 0x02, 0x03, 0x04}); roda(50);
  confere(idPedido == id_tag, "RFID: mesma tag logo em seguida nao gera outro pedido");
  std::string resp = "{\"id\":" + std::to_string(id_tag) + ",\"liberado\":true,\"nome\":\"Cristiano\"}";
  mqtt.injetar(T_RESPOSTA, resp.c_str());
  confere(g_pinos[PINO_RELE] == HIGH, "RFID: tag autorizada abre a porta");
  roda(5200); roda(2100);
  g_pub.clear(); g_cartoes.push_back({0x04, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66}); roda(50);
  confere(publicou("/pedido", "\"tag\":\"04:11:22:33:44:55:66\""), "RFID: UID de 7 bytes (tag NFC) tambem funciona");
  roda(5200); roda(2100);
#else
  g_http_status = 200; g_http_resposta = "{\"autorizado\":true,\"status\":\"autorizado\",\"motivo\":\"ok\",\"nome\":\"Cristiano\"}";
  g_cartoes.push_back({0x01, 0x02, 0x03, 0x04}); roda(50);
  confere(g_http.url.find("/api/valida-tag") != std::string::npos && g_http.corpo == "{\"tag\":\"01:02:03:04\"}",
          "API: POST /api/valida-tag com o UID da tag");
  confere(g_http.cabecalhos["Authorization"].rfind("Bearer ", 0) == 0, "API: envia o token no cabecalho Authorization");
  confere(g_pinos[PINO_RELE] == HIGH, "API: autorizado abre a porta");
  roda(5200); roda(2100);
  g_http_resposta = "{\"autorizado\":false,\"status\":\"negado\",\"motivo\":\"tag_desconhecida\"}";
  g_cartoes.push_back({0xAA, 0xBB, 0xCC, 0xDD}); roda(50);
  confere(g_pinos[PINO_RELE] == LOW && g_pinos[PINO_LED_VERMELHO] == HIGH, "API: tag negada acende o LED vermelho");
  roda(2100);
  g_http_status = -1; g_cartoes.push_back({0x01, 0x02, 0x03, 0x04}); roda(50);
  confere(g_pinos[PINO_RELE] == LOW && g_pinos[PINO_LED_VERMELHO] == HIGH, "API: servidor fora do ar nega e mantem a porta fechada");
  roda(2100);
  g_http_status = 401; g_cartoes.push_back({0x01, 0x02, 0x03, 0x04}); roda(50);
  confere(g_pinos[PINO_RELE] == LOW, "API: token recusado (401) nao abre a porta");
  roda(2100);
#endif

  mqtt.injetar(T_COMANDO, "1"); mqtt.injetar(T_COMANDO, "lixo{");
  confere(true, "mensagens estranhas nao travam a placa");
  g_pub.clear(); roda(15100);
  confere(publicou("/status", "\"rssi\":-55"), "telemetria periodica a cada 15 s");
  std::cout << (falhas ? "\nHOUVE FALHAS\n" : "\nTodos os testes passaram\n");
  return falhas;
}
