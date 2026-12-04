# Controle de Acesso para Salas Técnicas (IoT)

Tema Integrador IV - Internet das Coisas
Cristiano Marques da Silva Junior - RA 10171

Uma porta controlada por ESP32 (simulado no Wokwi). O usuário entra com um código no teclado
ou com uma tag RFID. O servidor decide se a porta abre, grava tudo em SQLite e mostra o que
acontece em um painel web em tempo real. Fora do horário permitido, qualquer movimento na sala
dispara o alarme.

- **Vídeo de demonstração:** LINK_DO_VIDEO
- **Relatório técnico final:** [docs/Relatorio_Tecnico_Final.pdf](docs/Relatorio_Tecnico_Final.pdf)

![Painel durante um alarme de intrusão](docs/telas/painel_alarme.png)

## Como funciona

![Arquitetura do sistema](docs/arquitetura.svg)

```
Teclado / RFID / PIR -> ESP32 --MQTT--> broker --> ingestor.py --> SQLite <-- app.py <--WebSocket--> navegador
                         ^                                                      |
                         +------------- comandos (abrir porta, alarme) ---------+
```

1. O ESP32 lê o código digitado ou a tag RFID e publica um pedido no broker MQTT.
2. O `ingestor.py` confere se a credencial existe, se o usuário está ativo e se está no horário,
   grava o evento e responde. Liberado, o relé abre a porta por 5 segundos.
3. O ESP32 envia o estado da porta, do alarme e do sensor a cada 15 segundos (telemetria).
4. A aplicação web (`app.py`) lê o mesmo banco e atualiza o painel ao vivo pelo WebSocket.
   Os botões do painel publicam comandos que o ESP32 executa.
5. Um leitor RFID na mesma rede também pode validar a tag direto pela API `POST /api/valida-tag`.

## Tecnologias

ESP32 (Arduino/C++) com Keypad, MFRC522, PubSubClient e ArduinoJson · MQTT (broker HiveMQ público) ·
Python 3 com Flask, flask-sock e paho-mqtt · SQLite · HTML, CSS e JavaScript · Wokwi

## Pastas

```
firmware/          código do ESP32 e montagem do Wokwi (teclado, RFID RC522, PIR, relé, LEDs, buzzer)
servidor/
  app.py           aplicação web (painel, usuários, relatório, configurações e API)
  ingestor.py      recebe as mensagens MQTT do ESP32 e grava no banco
  banco.py         acesso ao banco e regras de acesso (usadas pelo MQTT e pela API)
  comandos.py      envio de comandos para o ESP32
  schema.sql       tabelas do banco
  admin.py         configuração inicial e atalhos pelo terminal
  simulador.py     simula o ESP32 para testar sem o Wokwi
  templates/       páginas HTML
  static/          CSS e JavaScript do painel
testes/firmware    teste da lógica do firmware no computador
docs/              relatório final, relatórios de cada entrega e telas
```

## Como executar

1. Instale as dependências:

   ```
   cd servidor
   pip install -r requirements.txt
   ```

2. Defina a senha do painel e cadastre um usuário:

   ```
   python admin.py senha-admin
   python admin.py usuario-add "Cristiano Marques" 1234 --tag 01:02:03:04
   ```

3. Em um terminal, deixe o ingestor rodando:

   ```
   python ingestor.py
   ```

4. Em outro terminal, suba a aplicação web e abra http://localhost:5000 (usuário `admin`):

   ```
   python app.py
   ```

5. No Wokwi, crie um projeto **ESP32**, cole o `sketch.ino`, substitua o `diagram.json` e adicione
   as bibliotecas do `libraries.txt`. Inicie a simulação e digite `1234#` no teclado, ou clique no
   leitor RFID, escolha o **Blue Card** (UID `01:02:03:04`) e clique em **Tap**.

Cartões prontos do leitor no Wokwi: Blue `01:02:03:04`, Green `11:22:33:44`, Yellow `55:66:77:88`,
Red `AA:BB:CC:DD`, NFC `04:11:22:33:44:55:66` e Key Fob `C0:FF:EE:99`.

O banco da Entrega 2 é atualizado sozinho na primeira execução (colunas novas, nenhum dado perdido).

## Firmware

| Componente | Pino do ESP32 |
| --- | --- |
| Teclado 4x4 (linhas / colunas) | 32, 15, 4, 2 / 16, 17, 22, 13 |
| Leitor RFID RC522 (SDA, SCK, MOSI, MISO, RST) | 5, 18, 23, 19, 21 |
| Sensor PIR | 14 |
| Relé da fechadura | 26 |
| LED verde / LED vermelho | 25 / 33 |
| Buzzer | 27 |

A tag lida é validada pelo MQTT (padrão, funciona no Wokwi gratuito). Com `#define USAR_API_HTTP 1`
no `sketch.ino`, o ESP32 consulta direto a API `POST /api/valida-tag`. Para isso a placa precisa
alcançar o servidor: uma placa física na mesma rede (troque `URL_API` pelo IP do computador) ou o
Wokwi com gateway privado, que acessa o computador por `host.wokwi.internal`. Cole em `TOKEN_API`
o token gerado em Configurações.

## Aplicação web

| Página | O que faz |
| --- | --- |
| Painel | estado da porta, do alarme, do sensor e do dispositivo em tempo real (WebSocket), últimos eventos e botões de comando |
| Usuários | cadastrar, editar, desativar e reativar usuários; vincular código e tag RFID |
| Relatório | histórico com filtro por período, usuário, tipo e status, e exportação em CSV |
| Configurações | horário permitido e token do leitor RFID |

## API para o leitor RFID

```
POST /api/valida-tag
Authorization: Bearer <token>          (gerado em Configurações ou com admin.py token-dispositivo)
Content-Type: application/json

{"tag": "01:02:03:04"}
```

Resposta:

```
{"autorizado": true, "status": "autorizado", "motivo": "ok", "nome": "Cristiano"}
{"autorizado": false, "status": "negado", "motivo": "tag_desconhecida"}
```

Motivos possíveis: `ok`, `tag_desconhecida`, `usuario_inativo`, `fora_do_horario`.
Toda consulta fica registrada no histórico. Token errado recebe `401`.

## Tópicos MQTT

Broker: `broker.hivemq.com`, porta 1883. Prefixo: `cmsj10171/acesso/porta01`

| Tópico | Sentido | Exemplo |
| --- | --- | --- |
| `/pedido` | ESP32 -> servidor | `{"id":1,"codigo":"1234"}` ou `{"id":1,"tag":"01:02:03:04"}` |
| `/resposta` | servidor -> ESP32 | `{"id":1,"liberado":true,"motivo":"ok","nome":"Cristiano"}` |
| `/evento` | ESP32 -> servidor | `{"tipo":"presenca","detalhe":""}` |
| `/status` | ESP32 -> servidor | `{"porta":"fechada","alarme":0,"presenca":0,"rssi":-57,"uptime_s":120}` |
| `/comando` | servidor -> ESP32 | `{"acao":"alarme_ligar"}` |
| `/online` | ESP32 -> servidor | `1` ou `0` (mensagem retida) |

## Testar sem o Wokwi

Com o `ingestor.py` e o `app.py` rodando, em outro terminal:

```
python simulador.py online
python simulador.py status
python simulador.py codigo 1234
python simulador.py tag 01:02:03:04
python simulador.py presenca
```

## Segurança

- Só o administrador entra na aplicação web; a senha fica salva como hash.
- O código de acesso é salvo como HMAC-SHA256, nunca em texto puro.
- Os formulários usam token contra CSRF e a API do leitor exige token próprio.
- Eventos gravados não podem ser alterados nem apagados (gatilhos no SQLite).
- O broker público é aberto: os testes usam só dados fictícios. Em uso real, o broker seria
  privado, com usuário, senha e TLS, e a aplicação rodaria atrás de HTTPS.

## Testes

**Firmware**, no computador, sem o ESP32 (precisa da pasta `src` da ArduinoJson 7.4.2):

```
cd testes/firmware
g++ -std=c++17 -x c++ -Imocks -I<caminho>/ArduinoJson/src teste_firmware.cpp -o teste && ./teste
g++ -std=c++17 -x c++ -DUSAR_API_HTTP=1 -Imocks -I<caminho>/ArduinoJson/src teste_firmware.cpp -o teste && ./teste
```

**Servidor e aplicação web**: com o broker, o `ingestor.py` e o `app.py` rodando, use o
`simulador.py` (seção "Testar sem o Wokwi") e acompanhe o painel.

| O que foi testado | Verificações |
| --- | --- |
| Firmware, modo MQTT | 24 de 24 |
| Firmware, modo API HTTP | 26 de 26 |
| Servidor e banco (Entrega 2) | 10 de 10 cenários |
| Aplicação web no navegador, ponta a ponta (Entrega 3) | 32 de 32 |

## Entregas

| Entrega | Documento |
| --- | --- |
| 1. Concepção e modelagem | [docs/entregas/Entrega1_Concepcao_e_Modelagem.pdf](docs/entregas/Entrega1_Concepcao_e_Modelagem.pdf) |
| 2. Protótipo de borda e ingestão | [docs/entregas/Entrega2_Prototipo_Borda_e_Ingestao.pdf](docs/entregas/Entrega2_Prototipo_Borda_e_Ingestao.pdf) |
| 3. Sistema web e dashboard | [docs/entregas/Entrega3_Sistema_Web_e_Dashboard.pdf](docs/entregas/Entrega3_Sistema_Web_e_Dashboard.pdf) |
| 4. Relatório técnico final | [docs/Relatorio_Tecnico_Final.pdf](docs/Relatorio_Tecnico_Final.pdf) |
