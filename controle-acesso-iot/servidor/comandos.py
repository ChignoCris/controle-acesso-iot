"""Envio de comandos para o ESP32 pelo MQTT (usado pelo painel web e pelo admin.py)."""
import json

import paho.mqtt.client as mqtt

import banco
import config

ACOES = ("abrir", "alarme_ligar", "alarme_desligar")


def enviar_comando(con, acao, origem="terminal"):
    if acao not in ACOES:
        raise ValueError(f"acao desconhecida: {acao}")
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    try:
        cliente.connect(config.BROKER, config.PORTA_BROKER, keepalive=30)
    except OSError as erro:
        raise ConnectionError(f"broker {config.BROKER} fora do ar: {erro}") from erro
    cliente.loop_start()
    envio = cliente.publish(f"{config.PREFIXO}/comando", json.dumps({"acao": acao}), qos=1)
    envio.wait_for_publish(timeout=5)
    cliente.loop_stop()
    cliente.disconnect()
    if not envio.is_published():
        raise ConnectionError("o broker nao confirmou o comando")
    # RF08 e RF09: todo comando fica no histórico (UC10)
    banco.registrar_evento(con, "comando", "enviado", detalhe=acao, credencial=origem)
