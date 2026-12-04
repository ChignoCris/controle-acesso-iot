"""Simula o ESP32 pelo terminal, publicando as mesmas mensagens do firmware.

Serve para testar o servidor e o banco sem abrir o Wokwi.
Exemplos:
  python simulador.py online
  python simulador.py status [porta] [alarme] [presenca]   ex.: status aberta 0 1
  python simulador.py codigo 1234
  python simulador.py tag 04:A3:2B:91   (como um leitor RFID ligado ao MQTT)
  python simulador.py presenca
  python simulador.py escutar 10      (mostra os comandos recebidos por 10 s)
"""
import json
import sys
import threading
import time

import paho.mqtt.client as mqtt

import config

T = {nome: f"{config.PREFIXO}/{nome}" for nome in ("pedido", "resposta", "evento", "status", "comando", "online")}
inicio = time.time()


def conectar(on_message=None, assinar=()):
    pronto = threading.Event()
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"simulador-{int(time.time() * 1000) % 100000}")

    def ao_conectar(c, userdata, flags, reason_code, properties):
        for topico in assinar:
            c.subscribe(topico, qos=1)
        pronto.set()

    cliente.on_connect = ao_conectar
    cliente.on_message = on_message
    cliente.connect(config.BROKER, config.PORTA_BROKER, keepalive=30)
    cliente.loop_start()
    if not pronto.wait(5):
        raise SystemExit("Nao conectou no broker.")
    time.sleep(0.3)  # tempo para as assinaturas valerem
    return cliente


def esperar(cliente, segundos):
    time.sleep(segundos)
    cliente.loop_stop()
    cliente.disconnect()


def online():
    c = conectar()
    c.publish(T["online"], "1", qos=1, retain=True).wait_for_publish()
    print("Publicado: online = 1")
    esperar(c, 0.5)


def status(porta="fechada", alarme="0", presenca="0"):
    c = conectar()
    dados = {"porta": porta, "alarme": int(alarme), "presenca": int(presenca), "rssi": -57,
             "uptime_s": int(time.time() - inicio) + 120}
    c.publish(T["status"], json.dumps(dados)).wait_for_publish()
    print("Publicado status:", dados)
    esperar(c, 0.5)


def codigo(valor, id_pedido=None, campo="codigo"):
    id_pedido = id_pedido or int(time.time()) % 100000
    resposta = {}
    chegou = threading.Event()

    def ao_receber(c, userdata, msg):
        if msg.topic != T["resposta"]:
            return
        dados = json.loads(msg.payload)
        if isinstance(dados, dict) and dados.get("id") == id_pedido:
            resposta.update(dados)
            chegou.set()

    c = conectar(ao_receber, [T["resposta"]])
    c.publish(T["pedido"], json.dumps({"id": id_pedido, campo: valor})).wait_for_publish()
    print(f"Pedido {id_pedido} enviado com {campo} {valor}")
    if chegou.wait(5):
        print("Resposta do servidor:", resposta)
    else:
        print("Sem resposta em 5 s: acesso negado no dispositivo (RNF04)")
        c.publish(T["evento"], json.dumps({"tipo": "sem_resposta", "detalhe": f"pedido {id_pedido}"}))
    esperar(c, 0.5)


def presenca():
    comandos = []

    def ao_receber(c, userdata, msg):
        if msg.topic == T["comando"]:
            comandos.append(json.loads(msg.payload))

    c = conectar(ao_receber, [T["comando"]])
    c.publish(T["evento"], json.dumps({"tipo": "presenca", "detalhe": ""})).wait_for_publish()
    print("Publicado: presenca")
    esperar(c, 2)
    print("Comandos recebidos:", comandos or "nenhum")


def escutar(segundos):
    def ao_receber(c, userdata, msg):
        if msg.topic == T["comando"]:
            print("Comando recebido:", msg.payload.decode())

    c = conectar(ao_receber, [T["comando"]])
    print(f"Escutando {T['comando']} por {segundos} s")
    esperar(c, segundos)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    acao = sys.argv[1]
    if acao == "online":
        online()
    elif acao == "status":
        status(*sys.argv[2:5])
    elif acao == "codigo":
        codigo(sys.argv[2])
    elif acao == "tag":
        codigo(sys.argv[2], campo="tag")
    elif acao == "presenca":
        presenca()
    elif acao == "escutar":
        escutar(float(sys.argv[2]) if len(sys.argv) > 2 else 10)
    else:
        raise SystemExit(__doc__)
