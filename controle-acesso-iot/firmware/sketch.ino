// Controle de acesso para sala técnica - ESP32 (simulado no Wokwi)
// Tema Integrador IV - Entregas 2 e 3
// Cristiano Marques da Silva Junior - RA 10171
//
// O ESP32 lê o teclado, o leitor RFID e o sensor PIR e executa o que o servidor responde.
// Quem decide se a porta abre é o servidor.

#include <WiFi.h>
#include <PubSubClient.h>
#include <Keypad.h>
#include <ArduinoJson.h>
#include <SPI.h>
#include <MFRC522.h>

// ---------- Como validar a tag RFID ----------
// 0 = pelo MQTT, no tópico /pedido (funciona no Wokwi gratuito)
// 1 = pela API web POST /api/valida-tag (placa física na mesma rede do servidor,
//     ou Wokwi com o gateway privado, que acessa o computador por host.wokwi.internal)
#ifndef USAR_API_HTTP
#define USAR_API_HTTP 0
#endif

#if USAR_API_HTTP
#include <HTTPClient.h>
const char* URL_API   = "http://host.wokwi.internal:5000/api/valida-tag";
const char* TOKEN_API = "cole-aqui-o-token-gerado-no-painel";
#endif

// ---------- Rede ----------
const char* WIFI_SSID  = "Wokwi-GUEST";
const char* WIFI_SENHA = "";
const char* BROKER     = "broker.hivemq.com";
const uint16_t BROKER_PORTA = 1883;

// Prefixo dos tópicos. Tem que ser igual ao PREFIXO do servidor (config.py)
#define PREFIXO "cmsj10171/acesso/porta01"
const char* T_PEDIDO   = PREFIXO "/pedido";    // ESP32 -> servidor
const char* T_RESPOSTA = PREFIXO "/resposta";  // servidor -> ESP32
const char* T_EVENTO   = PREFIXO "/evento";    // ESP32 -> servidor
const char* T_STATUS   = PREFIXO "/status";    // ESP32 -> servidor (telemetria)
const char* T_COMANDO  = PREFIXO "/comando";   // servidor -> ESP32
const char* T_ONLINE   = PREFIXO "/online";    // "1" conectado, "0" caiu (LWT)

// ---------- Pinos ----------
const int PINO_RELE         = 26;
const int PINO_LED_VERDE    = 25;
const int PINO_LED_VERMELHO = 33;
const int PINO_BUZZER       = 27;
const int PINO_PIR          = 14;
// Leitor RFID RC522 no SPI padrão do ESP32 (SCK 18, MISO 19, MOSI 23)
const int PINO_RFID_SS      = 5;
const int PINO_RFID_RST     = 21;

// ---------- Tempos (ms) ----------
const unsigned long TEMPO_PORTA_ABERTA = 5000;   // RF03: relé ligado por 5 s
const unsigned long LIMITE_RESPOSTA    = 5000;   // RNF04: sem resposta em 5 s, nega
const unsigned long INTERVALO_STATUS   = 15000;  // telemetria periódica
const unsigned long TEMPO_LED_NEGADO   = 1500;
const unsigned long INTERVALO_CARTAO   = 2000;   // evita ler o mesmo cartão várias vezes seguidas

// ---------- Teclado 4x4 ----------
const byte LINHAS = 4;
const byte COLUNAS = 4;
char teclas[LINHAS][COLUNAS] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'}
};
byte pinosLinhas[LINHAS]   = {32, 15, 4, 2};
byte pinosColunas[COLUNAS] = {16, 17, 22, 13};
Keypad teclado = Keypad(makeKeymap(teclas), pinosLinhas, pinosColunas, LINHAS, COLUNAS);

MFRC522 rfid(PINO_RFID_SS, PINO_RFID_RST);
WiFiClient wifi;
PubSubClient mqtt(wifi);

// ---------- Estado ----------
String codigoDigitado = "";
bool aguardandoResposta = false;
unsigned long idPedido = 0;
unsigned long inicioPedido = 0;

bool portaAberta = false;
unsigned long inicioPortaAberta = 0;

bool ledNegado = false;
unsigned long inicioLedNegado = 0;

bool alarmeLigado = false;
bool tomAlto = false;
unsigned long ultimoToqueAlarme = 0;

int ultimoPir = LOW;
unsigned long ultimoStatus = 0;
unsigned long ultimaTentativa = 0;
unsigned long ultimoCartao = 0;

// ---------- Publicações ----------
void publicarStatus() {
  ultimoStatus = millis();
  if (!mqtt.connected()) return;
  char msg[160];
  snprintf(msg, sizeof(msg),
           "{\"porta\":\"%s\",\"alarme\":%d,\"presenca\":%d,\"rssi\":%d,\"uptime_s\":%lu}",
           portaAberta ? "aberta" : "fechada",
           alarmeLigado ? 1 : 0,
           digitalRead(PINO_PIR),
           (int)WiFi.RSSI(),
           millis() / 1000);
  mqtt.publish(T_STATUS, msg);
}

void publicarEvento(const char* tipo, const char* detalhe) {
  if (!mqtt.connected()) return;
  char msg[160];
  snprintf(msg, sizeof(msg), "{\"tipo\":\"%s\",\"detalhe\":\"%s\"}", tipo, detalhe);
  mqtt.publish(T_EVENTO, msg);
}

// ---------- Atuadores ----------
void bipe(unsigned int frequencia, unsigned long duracao) {
  tone(PINO_BUZZER, frequencia, duracao);
}

void abrirPorta() {
  digitalWrite(PINO_RELE, HIGH);
  digitalWrite(PINO_LED_VERDE, HIGH);
  digitalWrite(PINO_LED_VERMELHO, LOW);
  portaAberta = true;
  inicioPortaAberta = millis();
  bipe(1800, 150);
  Serial.println("Porta liberada");
  publicarStatus();
}

void fecharPorta() {
  digitalWrite(PINO_RELE, LOW);
  digitalWrite(PINO_LED_VERDE, LOW);
  portaAberta = false;
  Serial.println("Porta trancada");
  publicarStatus();
}

void negarAcesso(const char* motivo) {
  digitalWrite(PINO_LED_VERMELHO, HIGH);
  ledNegado = true;
  inicioLedNegado = millis();
  bipe(300, 400);
  Serial.print("Acesso negado: ");
  Serial.println(motivo);
}

void ligarAlarme() {
  if (alarmeLigado) return;
  alarmeLigado = true;
  Serial.println("ALARME LIGADO");
  publicarStatus();
}

void desligarAlarme() {
  alarmeLigado = false;
  noTone(PINO_BUZZER);
  digitalWrite(PINO_LED_VERMELHO, LOW);
  Serial.println("Alarme desligado");
  publicarStatus();
}

// ---------- Mensagens recebidas ----------
void aoReceber(char* topico, byte* dados, unsigned int tamanho) {
  JsonDocument doc;
  if (deserializeJson(doc, dados, tamanho)) {
    Serial.println("Mensagem com JSON invalido, ignorada");
    return;
  }

  if (strcmp(topico, T_RESPOSTA) == 0) {
    // Ignora respostas atrasadas ou de outro pedido
    if (!aguardandoResposta || doc["id"].as<unsigned long>() != idPedido) return;
    aguardandoResposta = false;
    if (doc["liberado"] | false) {
      Serial.print("Bem-vindo, ");
      Serial.println(doc["nome"] | "");
      abrirPorta();
    } else {
      negarAcesso(doc["motivo"] | "negado");
    }
  } else if (strcmp(topico, T_COMANDO) == 0) {
    const char* acao = doc["acao"] | "";
    Serial.print("Comando recebido: ");
    Serial.println(acao);
    if (strcmp(acao, "abrir") == 0) abrirPorta();
    else if (strcmp(acao, "alarme_ligar") == 0) ligarAlarme();
    else if (strcmp(acao, "alarme_desligar") == 0) desligarAlarme();
  }
}

// ---------- Conexões ----------
void conectarWiFi() {
  Serial.print("Conectando ao Wi-Fi");
  WiFi.begin(WIFI_SSID, WIFI_SENHA, 6);
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
  }
  Serial.println(" ok");
}

void conectarMQTT() {
  ultimaTentativa = millis();
  String id = "porta01-" + String((uint32_t)esp_random(), HEX);
  Serial.print("Conectando ao broker... ");
  // Last Will: se a placa cair, o broker publica "0" em /online
  if (mqtt.connect(id.c_str(), nullptr, nullptr, T_ONLINE, 1, true, "0")) {
    Serial.println("ok");
    mqtt.publish(T_ONLINE, "1", true);
    mqtt.subscribe(T_RESPOSTA);
    mqtt.subscribe(T_COMANDO);
    publicarStatus();
  } else {
    Serial.print("falhou, rc=");
    Serial.println(mqtt.state());
  }
}

// ---------- Pedido de acesso ----------
// campo = "codigo" (teclado) ou "tag" (leitor RFID)
void enviarPedido(const char* campo, const char* valor) {
  if (!mqtt.connected()) {
    negarAcesso("sem_conexao");
    return;
  }
  idPedido++;
  char msg[96];
  snprintf(msg, sizeof(msg), "{\"id\":%lu,\"%s\":\"%s\"}", idPedido, campo, valor);
  mqtt.publish(T_PEDIDO, msg);
  aguardandoResposta = true;
  inicioPedido = millis();
  Serial.println("Pedido enviado, aguardando o servidor...");
}

#if USAR_API_HTTP
// Consulta direta à API web. A chamada espera no máximo LIMITE_RESPOSTA (RNF04).
void validarTagPelaApi(const char* uid) {
  HTTPClient http;
  http.begin(URL_API);
  http.setConnectTimeout(LIMITE_RESPOSTA);
  http.setTimeout(LIMITE_RESPOSTA);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Authorization", String("Bearer ") + TOKEN_API);

  char corpo[64];
  snprintf(corpo, sizeof(corpo), "{\"tag\":\"%s\"}", uid);
  int status = http.POST(corpo);
  if (status != 200) {
    Serial.print("API respondeu ");
    Serial.println(status);
    http.end();
    negarAcesso(status == 401 ? "token_invalido" : "sem_resposta");
    return;
  }

  String texto = http.getString();
  http.end();
  JsonDocument doc;
  DeserializationError erro = deserializeJson(doc, texto.c_str());
  if (erro) {
    negarAcesso("resposta_invalida");
  } else if (doc["autorizado"] | false) {
    Serial.print("Bem-vindo, ");
    Serial.println(doc["nome"] | "");
    abrirPorta();
  } else {
    negarAcesso(doc["motivo"] | "negado");
  }
}
#endif

// ---------- Leitor RFID ----------
void lerCartao() {
  if (aguardandoResposta || millis() - ultimoCartao < INTERVALO_CARTAO) return;
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return;
  ultimoCartao = millis();

  // UID no formato 01:02:03:04 (4, 7 ou 10 bytes)
  char uid[32] = "";
  for (byte i = 0; i < rfid.uid.size && i < 10; i++) {
    char parte[4];
    snprintf(parte, sizeof(parte), i ? ":%02X" : "%02X", rfid.uid.uidByte[i]);
    strcat(uid, parte);
  }
  rfid.PICC_HaltA();

  Serial.print("Tag lida: ");
  Serial.println(uid);
  codigoDigitado = "";
  bipe(1200, 40);
#if USAR_API_HTTP
  validarTagPelaApi(uid);
#else
  enviarPedido("tag", uid);
#endif
}

// ---------- Teclado ----------
void lerTeclado() {
  char tecla = teclado.getKey();
  if (!tecla || aguardandoResposta) return;

  if (tecla == '*') {
    codigoDigitado = "";
    Serial.println();
    Serial.println("Codigo apagado");
    bipe(900, 60);
  } else if (tecla == '#') {
    Serial.println();
    if (codigoDigitado.length() >= 4) {
      enviarPedido("codigo", codigoDigitado.c_str());
    } else {
      negarAcesso("codigo_curto");
    }
    codigoDigitado = "";
  } else if (isDigit(tecla) && codigoDigitado.length() < 8) {
    codigoDigitado += tecla;
    Serial.print("*");
    bipe(1200, 40);
  }
}

// ---------- Programa ----------
void setup() {
  Serial.begin(115200);
  pinMode(PINO_RELE, OUTPUT);
  pinMode(PINO_LED_VERDE, OUTPUT);
  pinMode(PINO_LED_VERMELHO, OUTPUT);
  pinMode(PINO_BUZZER, OUTPUT);
  pinMode(PINO_PIR, INPUT);
  ultimoPir = digitalRead(PINO_PIR);

  SPI.begin();
  rfid.PCD_Init();

  conectarWiFi();
  mqtt.setServer(BROKER, BROKER_PORTA);
  mqtt.setCallback(aoReceber);
  conectarMQTT();

  Serial.println("Aproxime a tag ou digite o codigo e confirme com #. A tecla * apaga.");
}

void loop() {
  if (WiFi.status() == WL_CONNECTED && !mqtt.connected() && millis() - ultimaTentativa > 3000) {
    conectarMQTT();
  }
  mqtt.loop();
  lerTeclado();
  lerCartao();

  unsigned long agora = millis();

  // RNF04: servidor não respondeu a tempo, a porta continua fechada
  if (aguardandoResposta && agora - inicioPedido > LIMITE_RESPOSTA) {
    aguardandoResposta = false;
    negarAcesso("sem_resposta");
    char detalhe[16];
    snprintf(detalhe, sizeof(detalhe), "pedido %lu", idPedido);
    publicarEvento("sem_resposta", detalhe);
  }

  if (portaAberta && agora - inicioPortaAberta > TEMPO_PORTA_ABERTA) {
    fecharPorta();
  }

  if (ledNegado && agora - inicioLedNegado > TEMPO_LED_NEGADO) {
    ledNegado = false;
    if (!alarmeLigado) digitalWrite(PINO_LED_VERMELHO, LOW);
  }

  // Sensor PIR: avisa o servidor quando começa um movimento
  int pir = digitalRead(PINO_PIR);
  if (pir != ultimoPir) {
    ultimoPir = pir;
    if (pir == HIGH) {
      Serial.println("Movimento detectado");
      publicarEvento("presenca", "");
    }
    publicarStatus();
  }

  // Alarme: alterna o tom do buzzer e pisca o LED vermelho
  if (alarmeLigado && agora - ultimoToqueAlarme > 300) {
    ultimoToqueAlarme = agora;
    tomAlto = !tomAlto;
    tone(PINO_BUZZER, tomAlto ? 1500 : 1000);
    digitalWrite(PINO_LED_VERMELHO, tomAlto ? HIGH : LOW);
  }

  if (agora - ultimoStatus > INTERVALO_STATUS) {
    publicarStatus();
  }
}
