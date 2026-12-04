"""Aplicação web do controle de acesso (Entrega 3).

Painel em tempo real, cadastro de usuários e tags, relatório de acessos,
comandos remotos e a API /api/valida-tag para leitores RFID.
Uso: python app.py   (o ingestor.py roda em outro terminal)
"""
import csv
import io
import json
import re
import secrets
import sqlite3
import time
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from flask_sock import Sock
from werkzeug.security import check_password_hash

import banco
from comandos import ACOES, enviar_comando

app = Flask(__name__)
sock = Sock(app)

MOTIVOS = {
    "codigo_invalido": "código inválido",
    "tag_desconhecida": "tag não cadastrada",
    "usuario_inativo": "usuário desativado",
    "fora_do_horario": "fora do horário",
}
NOMES_COMANDO = {"abrir": "abrir porta", "alarme_ligar": "ligar alarme", "alarme_desligar": "desligar alarme"}
TIPOS = {
    "acesso": "Acessos",
    "presenca": "Presença",
    "alarme_disparado": "Alarmes",
    "comando": "Comandos",
    "dispositivo": "Conexão do dispositivo",
    "sem_resposta": "Sem resposta do servidor",
}
SEM_SINAL_APOS = 45  # o ESP32 manda status a cada 15 s


# ---------- Banco e sessão ----------

def db():
    if "con" not in g:
        g.con = banco.conectar()
    return g.con


@app.teardown_appcontext
def fechar_banco(_erro):
    con = g.pop("con", None)
    if con is not None:
        con.close()


def _chave_da_sessao():
    con = banco.conectar()
    chave = banco.ler_config(con, "chave_sessao")
    if not chave:
        chave = secrets.token_hex(32)
        banco.gravar_config(con, "chave_sessao", chave)
    con.close()
    return chave


app.secret_key = _chave_da_sessao()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def conferir_csrf():
    # A API do dispositivo usa token próprio; o resto dos POST precisa do token do formulário
    if request.method == "POST" and request.endpoint != "api_valida_tag":
        enviado = request.form.get("csrf") or request.headers.get("X-CSRF")
        if not enviado or enviado != session.get("csrf"):
            abort(400, "Formulário expirado. Recarregue a página.")


def login_obrigatorio(funcao):
    """RNF01: só o administrador usa a aplicação web."""
    @wraps(funcao)
    def protegida(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login", proxima=request.path))
        return funcao(*args, **kwargs)
    return protegida


# ---------- Textos ----------

def descrever(e):
    tipo, resultado, detalhe = e["tipo"], e["resultado"], e["detalhe"]
    if tipo == "acesso":
        if resultado == "liberado":
            return "Acesso autorizado"
        return f"Acesso negado ({MOTIVOS.get(detalhe, detalhe)})"
    if tipo == "presenca":
        return "Presença fora do horário" if resultado == "fora_do_horario" else "Presença no horário"
    if tipo == "alarme_disparado":
        return "Alarme disparado (intrusão)"
    if tipo == "comando":
        return f"Comando: {NOMES_COMANDO.get(detalhe, detalhe)}"
    if tipo == "dispositivo":
        return "Dispositivo conectado" if resultado == "online" else "Dispositivo desconectado"
    if tipo == "sem_resposta":
        return "Dispositivo ficou sem resposta do servidor"
    return f"{tipo} {resultado or ''}".strip()


def status_do_evento(e):
    if e["tipo"] != "acesso":
        return ""
    return "Autorizado" if e["resultado"] == "liberado" else "Negado"


def evento_para_json(e):
    return {
        "id": e["id"],
        "data_hora": e["data_hora"],
        "descricao": descrever(e),
        "status": status_do_evento(e),
        "usuario": e["nome"] or "",
        "credencial": e["credencial"] or "",
        "alerta": e["tipo"] == "alarme_disparado" or (e["tipo"] == "acesso" and e["resultado"] == "negado"),
    }


def data_br(texto, com_hora=True):
    """'2026-12-03 22:47:35' -> '03/12/2026 22:47'"""
    if not texto:
        return "-"
    data = f"{texto[8:10]}/{texto[5:7]}/{texto[:4]}"
    return f"{data} {texto[11:16]}" if com_hora and len(texto) > 10 else data


app.jinja_env.globals.update(descrever=descrever, status_do_evento=status_do_evento)
app.jinja_env.filters["data_br"] = data_br


# ---------- Estado para o painel ----------

def versao(con):
    linha = con.execute(
        "SELECT (SELECT MAX(id) FROM eventos) AS e, (SELECT MAX(id) FROM telemetria) AS t"
    ).fetchone()
    return (linha["e"], linha["t"])


def montar_estado(con):
    tele = con.execute("SELECT * FROM telemetria ORDER BY id DESC LIMIT 1").fetchone()
    conexao = con.execute(
        "SELECT * FROM eventos WHERE tipo = 'dispositivo' ORDER BY id DESC LIMIT 1"
    ).fetchone()

    online = False
    if tele and banco.segundos_desde(tele["data_hora"]) < SEM_SINAL_APOS:
        online = not (conexao and conexao["resultado"] == "offline" and conexao["data_hora"] >= tele["data_hora"])

    ultimo_alarme = con.execute(
        "SELECT data_hora FROM eventos WHERE tipo = 'alarme_disparado' ORDER BY id DESC LIMIT 1"
    ).fetchone()

    hoje = banco.agora().strftime("%Y-%m-%d")
    contagem = con.execute(
        """SELECT
             SUM(tipo = 'acesso' AND resultado = 'liberado') AS autorizados,
             SUM(tipo = 'acesso' AND resultado = 'negado')   AS negados,
             SUM(tipo = 'alarme_disparado')                  AS alarmes
           FROM eventos WHERE data_hora >= ?""",
        (hoje + " 00:00:00",),
    ).fetchone()

    ultimos = con.execute(
        "SELECT e.*, u.nome FROM eventos e LEFT JOIN usuarios u ON u.id = e.usuario_id "
        "ORDER BY e.id DESC LIMIT 12"
    ).fetchall()

    return {
        "online": online,
        "ultimo_contato": tele["data_hora"] if tele else None,
        "porta": tele["porta"] if tele else None,
        "alarme": bool(tele and tele["alarme"]),
        "presenca": bool(tele and tele["presenca"]),
        "rssi": tele["rssi"] if tele else None,
        "ultimo_alarme": ultimo_alarme["data_hora"] if ultimo_alarme else None,
        "horario": f"{banco.ler_config(con, 'hora_inicio')} às {banco.ler_config(con, 'hora_fim')}",
        "dentro_do_horario": banco.dentro_do_horario(con),
        "hoje": {k: contagem[k] or 0 for k in ("autorizados", "negados", "alarmes")},
        "eventos": [evento_para_json(e) for e in ultimos],
    }


# ---------- Login ----------

@app.route("/login", methods=["GET", "POST"])
def login():
    con = db()
    usuario_admin = banco.ler_config(con, "admin_usuario")
    senha_hash = banco.ler_config(con, "admin_senha_hash")
    if request.method == "POST":
        if not senha_hash:
            flash("Defina a senha antes: python admin.py senha-admin", "erro")
        elif (request.form.get("usuario") == usuario_admin
              and check_password_hash(senha_hash, request.form.get("senha", ""))):
            session.clear()
            session["admin"] = usuario_admin
            proxima = request.args.get("proxima", "")
            return redirect(proxima if proxima.startswith("/") and not proxima.startswith("//") else url_for("painel"))
        else:
            time.sleep(1)  # atrasa tentativas seguidas de senha
            flash("Usuário ou senha incorretos.", "erro")
    return render_template("login.html", sem_senha=not senha_hash)


@app.route("/sair")
def sair():
    session.clear()
    return redirect(url_for("login"))


# ---------- Painel ----------

@app.route("/")
@login_obrigatorio
def painel():
    return render_template("painel.html", estado=montar_estado(db()))


@app.route("/api/estado")
@login_obrigatorio
def api_estado():
    return jsonify(montar_estado(db()))


@sock.route("/ws")
def tempo_real(ws):
    """Envia o estado ao painel sempre que chega um evento ou uma leitura nova."""
    if not session.get("admin"):
        ws.close(reason=1008)
        return
    con = banco.conectar()
    try:
        ultima, enviado_em = None, 0
        while True:
            atual = versao(con)
            # a cada 10 s reenvia mesmo sem novidade, para o "sem sinal" aparecer
            if atual != ultima or time.time() - enviado_em > 10:
                ws.send(json.dumps(montar_estado(con)))
                ultima, enviado_em = atual, time.time()
            time.sleep(1)
    finally:
        con.close()


@app.route("/comando/<acao>", methods=["POST"])
@login_obrigatorio
def comando(acao):
    """RF08 e RF09: comandos remotos para a porta e o alarme."""
    if acao not in ACOES:
        abort(404)
    try:
        enviar_comando(db(), acao, origem=f"painel web ({session['admin']})")
    except ConnectionError as erro:
        return jsonify(ok=False, mensagem=f"Não foi possível enviar: {erro}"), 503
    return jsonify(ok=True, mensagem=f"Comando enviado: {NOMES_COMANDO[acao]}")


# ---------- Usuários (CRUD) ----------

@app.route("/usuarios")
@login_obrigatorio
def usuarios():
    lista = db().execute(
        """SELECT u.*, (SELECT MAX(data_hora) FROM eventos e
                        WHERE e.usuario_id = u.id AND e.tipo = 'acesso' AND e.resultado = 'liberado') AS ultimo_acesso
           FROM usuarios u ORDER BY u.ativo DESC, u.nome"""
    ).fetchall()
    return render_template("usuarios.html", usuarios=lista)


def _ler_formulario(usuario=None):
    """Valida o formulário de usuário. Devolve (dados, erros)."""
    nome = request.form.get("nome", "").strip()
    codigo = request.form.get("codigo", "").strip()
    tag_digitada = request.form.get("tag", "").strip()
    erros = []
    if not nome:
        erros.append("Informe o nome.")
    if codigo and not banco.codigo_valido(codigo):
        erros.append("O código precisa ter de 4 a 8 números.")
    tag = None
    if tag_digitada:
        tag = banco.normalizar_tag(tag_digitada)
        if not tag:
            erros.append("Tag inválida. Use o UID em hexadecimal, ex.: 04:A3:2B:91.")
    tem_codigo = bool(codigo) or bool(usuario and usuario["codigo_hash"] and not request.form.get("remover_codigo"))
    if not tem_codigo and not tag:
        erros.append("O usuário precisa de um código, de uma tag ou dos dois.")
    return {"nome": nome, "codigo": codigo, "tag": tag}, erros


@app.route("/usuarios/novo", methods=["GET", "POST"])
@login_obrigatorio
def usuario_novo():
    if request.method == "POST":
        dados, erros = _ler_formulario()
        if not erros:
            try:
                with db():
                    db().execute(
                        "INSERT INTO usuarios (nome, codigo_hash, tag_rfid, criado_em) VALUES (?, ?, ?, ?)",
                        (dados["nome"], banco.hash_codigo(dados["codigo"]) if dados["codigo"] else None,
                         dados["tag"], banco.data_hora()),
                    )
                flash(f"Usuário {dados['nome']} cadastrado.", "ok")
                return redirect(url_for("usuarios"))
            except sqlite3.IntegrityError:
                erros.append("Esse código ou essa tag já pertence a outro usuário.")
        for erro in erros:
            flash(erro, "erro")
    return render_template("usuario_form.html", usuario=None, form=request.form)


@app.route("/usuarios/<int:id>/editar", methods=["GET", "POST"])
@login_obrigatorio
def usuario_editar(id):
    usuario = db().execute("SELECT * FROM usuarios WHERE id = ?", (id,)).fetchone()
    if usuario is None:
        abort(404)
    if request.method == "POST":
        dados, erros = _ler_formulario(usuario)
        if not erros:
            codigo_hash = usuario["codigo_hash"]
            if dados["codigo"]:
                codigo_hash = banco.hash_codigo(dados["codigo"])
            elif request.form.get("remover_codigo"):
                codigo_hash = None
            try:
                with db():
                    db().execute(
                        "UPDATE usuarios SET nome = ?, codigo_hash = ?, tag_rfid = ? WHERE id = ?",
                        (dados["nome"], codigo_hash, dados["tag"], id),
                    )
                flash(f"Usuário {dados['nome']} atualizado.", "ok")
                return redirect(url_for("usuarios"))
            except sqlite3.IntegrityError:
                erros.append("Esse código ou essa tag já pertence a outro usuário.")
        for erro in erros:
            flash(erro, "erro")
        return render_template("usuario_form.html", usuario=usuario, form=request.form)
    return render_template("usuario_form.html", usuario=usuario,
                           form={"nome": usuario["nome"], "tag": usuario["tag_rfid"] or ""})


@app.route("/usuarios/<int:id>/ativo", methods=["POST"])
@login_obrigatorio
def usuario_ativo(id):
    """Desativa ou reativa. O usuário não é apagado, para manter o histórico (RF06)."""
    usuario = db().execute("SELECT * FROM usuarios WHERE id = ?", (id,)).fetchone()
    if usuario is None:
        abort(404)
    with db():
        db().execute("UPDATE usuarios SET ativo = ? WHERE id = ?", (0 if usuario["ativo"] else 1, id))
    flash(f"Usuário {usuario['nome']} {'desativado' if usuario['ativo'] else 'reativado'}.", "ok")
    return redirect(url_for("usuarios"))


# ---------- Relatório ----------

def _filtros():
    hoje = banco.agora().strftime("%Y-%m-%d")
    f = {
        "de": request.args.get("de", ""),
        "ate": request.args.get("ate", hoje),
        "usuario": request.args.get("usuario", ""),
        "tipo": request.args.get("tipo", ""),
        "status": request.args.get("status", ""),
    }
    for campo in ("de", "ate"):
        if f[campo] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", f[campo]):
            f[campo] = ""
    return f


def _buscar_eventos(con, f, limite=None):
    sql = "SELECT e.*, u.nome FROM eventos e LEFT JOIN usuarios u ON u.id = e.usuario_id WHERE 1 = 1"
    parametros = []
    if f["de"]:
        sql += " AND e.data_hora >= ?"
        parametros.append(f["de"] + " 00:00:00")
    if f["ate"]:
        sql += " AND e.data_hora <= ?"
        parametros.append(f["ate"] + " 23:59:59")
    if f["usuario"].isdigit():
        sql += " AND e.usuario_id = ?"
        parametros.append(int(f["usuario"]))
    if f["tipo"] in TIPOS:
        sql += " AND e.tipo = ?"
        parametros.append(f["tipo"])
    if f["status"] == "autorizado":
        sql += " AND e.tipo = 'acesso' AND e.resultado = 'liberado'"
    elif f["status"] == "negado":
        sql += " AND e.tipo = 'acesso' AND e.resultado = 'negado'"
    sql += " ORDER BY e.id DESC"
    if limite:
        sql += f" LIMIT {int(limite)}"
    return con.execute(sql, parametros).fetchall()


@app.route("/relatorio")
@login_obrigatorio
def relatorio():
    f = _filtros()
    eventos = _buscar_eventos(db(), f, limite=500)
    lista_usuarios = db().execute("SELECT id, nome FROM usuarios ORDER BY nome").fetchall()
    resumo = {
        "total": len(eventos),
        "autorizados": sum(1 for e in eventos if e["tipo"] == "acesso" and e["resultado"] == "liberado"),
        "negados": sum(1 for e in eventos if e["tipo"] == "acesso" and e["resultado"] == "negado"),
        "alarmes": sum(1 for e in eventos if e["tipo"] == "alarme_disparado"),
    }
    return render_template("relatorio.html", eventos=eventos, f=f, usuarios=lista_usuarios,
                           tipos=TIPOS, resumo=resumo)


@app.route("/relatorio.csv")
@login_obrigatorio
def relatorio_csv():
    eventos = _buscar_eventos(db(), _filtros())
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";")
    escritor.writerow(["id", "data_hora", "evento", "status", "usuario", "credencial"])
    for e in reversed(eventos):
        escritor.writerow([e["id"], e["data_hora"], descrever(e), status_do_evento(e),
                           e["nome"] or "", e["credencial"] or ""])
    return Response("﻿" + saida.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=relatorio_acessos.csv"})


# ---------- Configurações ----------

@app.route("/configuracoes", methods=["GET", "POST"])
@login_obrigatorio
def configuracoes():
    con = db()
    if request.method == "POST":
        inicio, fim = request.form.get("inicio", ""), request.form.get("fim", "")
        if banco.hora_valida(inicio) and banco.hora_valida(fim):
            banco.gravar_config(con, "hora_inicio", inicio)
            banco.gravar_config(con, "hora_fim", fim)
            flash(f"Horário permitido: {inicio} às {fim}.", "ok")
            return redirect(url_for("configuracoes"))
        flash("Hora inválida. Use o formato HH:MM.", "erro")
    return render_template(
        "configuracoes.html",
        inicio=banco.ler_config(con, "hora_inicio"),
        fim=banco.ler_config(con, "hora_fim"),
        tem_token=bool(banco.ler_config(con, "token_dispositivo")),
    )


@app.route("/configuracoes/token", methods=["POST"])
@login_obrigatorio
def novo_token():
    token = secrets.token_urlsafe(24)
    banco.gravar_config(db(), "token_dispositivo", token)
    flash(f"Novo token da API (copie agora, ele não aparece de novo): {token}", "ok")
    return redirect(url_for("configuracoes"))


# ---------- API para o leitor RFID ----------

@app.route("/api/valida-tag", methods=["POST"])
def api_valida_tag():
    """O leitor envia o UID da tag e recebe na hora se pode abrir a porta.

    POST /api/valida-tag
    Authorization: Bearer <token do dispositivo>
    {"tag": "04:A3:2B:91"}
    """
    con = db()
    token = banco.ler_config(con, "token_dispositivo")
    enviado = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not token:
        return jsonify(erro="token do dispositivo não configurado"), 503
    if not secrets.compare_digest(enviado, token):
        return jsonify(erro="dispositivo não autorizado"), 401

    dados = request.get_json(silent=True) or {}
    tag = str(dados.get("tag", ""))
    if not tag:
        return jsonify(erro="envie o campo tag"), 400

    usuario, motivo = banco.validar(con, tag=tag)
    credencial = f"tag {banco.normalizar_tag(tag) or tag[:32]}"
    autorizado = banco.registrar_acesso(con, usuario, motivo, credencial)
    resposta = {"autorizado": autorizado, "status": "autorizado" if autorizado else "negado", "motivo": motivo}
    if autorizado:
        resposta["nome"] = usuario["nome"].split()[0]
    return jsonify(resposta)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True)
