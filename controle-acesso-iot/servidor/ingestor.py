"""Servidor de ingestão: recebe as mensagens do ESP32 pelo MQTT e grava no SQLite.

Também decide se o acesso é liberado e se o alarme deve disparar.
Uso: python ingestor.py
"""
import json
import logging

import paho.mqtt.client as mqtt

import banco
import config

TOPICOS = {nome: f"{config.PREFIXO}/{nome}" for nome in ("pedido", "resposta", "evento", "status", "comando", "online")}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("ingestor")

con = banco.conectar()


def tratar_pedido(cliente, dados):
    # O teclado manda "codigo". Um leitor RFID ligado ao MQTT mandaria "tag".
    if "tag" in dados:
        usuario, motivo = banco.validar(con, tag=str(dados["tag"]))
        credencial = f"tag {banco.normalizar_tag(str(dados['tag'])) or dados['tag']}"
    else:
        usuario, motivo = banco.validar(con, codigo=dados.get("codigo", ""))
        credencial = "teclado"
    liberado = banco.registrar_acesso(con, usuario, motivo, credencial)
    resposta = {"id": dados.get("id"), "liberado": liberado, "motivo": motivo}
    if liberado:
        resposta["nome"] = usuario["nome"].split()[0]
    cliente.publish(TOPICOS["resposta"], json.dumps(resposta), qos=1)
    nome = usuario["nome"] if usuario else "-"
    log.info("pedido %s: %s (%s, %s)", dados.get("id"), "LIBERADO" if liberado else "NEGADO", nome, motivo)


def tratar_evento(cliente, dados):
    tipo = dados.get("tipo", "desconhecido")
    detalhe = dados.get("detalhe") or None

    if tipo == "presenca":
        if banco.dentro_do_horario(con):
            banco.registrar_evento(con, "presenca", "dentro_do_horario")
            log.info("presenca dentro do horario")
        else:
            # UC03: presença fora do horário dispara o alarme
            banco.registrar_evento(con, "presenca", "fora_do_horario")
            banco.registrar_evento(con, "alarme_disparado", "comando_enviado")
            cliente.publish(TOPICOS["comando"], json.dumps({"acao": "alarme_ligar"}), qos=1)
            log.info("presenca FORA do horario -> alarme ligado")
        return

    banco.registrar_evento(con, tipo, dados.get("resultado"), detalhe=detalhe)
    log.info("evento %s %s", tipo, detalhe or "")


def tratar_status(cliente, dados):
    banco.registrar_telemetria(con, dados)
    log.info("telemetria: porta=%s alarme=%s presenca=%s rssi=%s",
             dados.get("porta"), dados.get("alarme"), dados.get("presenca"), dados.get("rssi"))


def ao_conectar(cliente, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        log.error("falha ao conectar no broker: %s", reason_code)
        return
    log.info("conectado em %s:%s, prefixo %s", config.BROKER, config.PORTA_BROKER, config.PREFIXO)
    for nome in ("pedido", "evento", "status", "online"):
        cliente.subscribe(TOPICOS[nome], qos=1)


def ao_receber(cliente, userdata, msg):
    texto = msg.payload.decode("utf-8", errors="replace")
    try:
        if msg.topic == TOPICOS["online"]:
            # mensagem retida antiga não é um evento novo
            if not msg.retain:
                situacao = "online" if texto == "1" else "offline"
                banco.registrar_evento(con, "dispositivo", situacao)
                log.info("dispositivo %s", situacao)
            return

        dados = json.loads(texto)
        if msg.topic == TOPICOS["pedido"]:
            tratar_pedido(cliente, dados)
        elif msg.topic == TOPICOS["evento"]:
            tratar_evento(cliente, dados)
        elif msg.topic == TOPICOS["status"]:
            tratar_status(cliente, dados)
    except Exception as erro:  # uma mensagem ruim não pode derrubar o servidor
        log.warning("mensagem ignorada em %s: %s (%s)", msg.topic, texto[:80], erro)


def main():
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="servidor-cmsj10171")
    cliente.on_connect = ao_conectar
    cliente.on_message = ao_receber
    cliente.connect(config.BROKER, config.PORTA_BROKER, keepalive=30)
    log.info("banco: %s", config.ARQUIVO_BANCO)
    cliente.loop_forever()


if __name__ == "__main__":
    main()
