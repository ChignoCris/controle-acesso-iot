"""Comandos de administração pelo terminal.

O dia a dia é feito pela aplicação web (app.py). Aqui ficam a configuração inicial e atalhos.
Exemplos:
  python admin.py senha-admin admin            (define a senha do painel web)
  python admin.py token-dispositivo            (gera o token da API /api/valida-tag)
  python admin.py usuario-add "Cristiano Marques" 1234 --tag 04:A3:2B:91
  python admin.py usuarios
  python admin.py horario 07:00 19:00
  python admin.py abrir | ligar-alarme | desligar-alarme
  python admin.py relatorio
"""
import argparse
import getpass
import secrets
import sqlite3

from werkzeug.security import generate_password_hash

import banco
from comandos import enviar_comando


def usuario_add(con, args):
    codigo_hash = None
    if args.codigo:
        if not banco.codigo_valido(args.codigo):
            raise SystemExit("O codigo precisa ter de 4 a 8 numeros.")
        codigo_hash = banco.hash_codigo(args.codigo)
    tag = None
    if args.tag:
        tag = banco.normalizar_tag(args.tag)
        if not tag:
            raise SystemExit("Tag invalida. Use o UID em hexadecimal, ex.: 04:A3:2B:91")
    if not codigo_hash and not tag:
        raise SystemExit("Informe um codigo, uma tag ou os dois.")
    try:
        with con:
            con.execute(
                "INSERT INTO usuarios (nome, codigo_hash, tag_rfid, criado_em) VALUES (?, ?, ?, ?)",
                (args.nome, codigo_hash, tag, banco.data_hora()),
            )
    except sqlite3.IntegrityError:
        raise SystemExit("Esse codigo ou essa tag ja esta em uso.")
    print(f"Usuario cadastrado: {args.nome}")


def usuarios(con, args):
    print(f"{'ID':<4}{'Nome':<26}{'Codigo':<8}{'Tag RFID':<16}{'Ativo':<7}Cadastro")
    for u in con.execute("SELECT * FROM usuarios ORDER BY id"):
        print(f"{u['id']:<4}{u['nome']:<26}{'sim' if u['codigo_hash'] else '-':<8}"
              f"{u['tag_rfid'] or '-':<16}{'sim' if u['ativo'] else 'nao':<7}{u['criado_em']}")


def usuario_desativar(con, args):
    # Desativa em vez de apagar, para manter o histórico (RF06)
    with con:
        cur = con.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (args.id,))
    print("Usuario desativado." if cur.rowcount else "Usuario nao encontrado.")


def horario(con, args):
    for hora in (args.inicio, args.fim):
        if not banco.hora_valida(hora):
            raise SystemExit(f"Hora invalida: {hora} (use HH:MM)")
    banco.gravar_config(con, "hora_inicio", args.inicio)
    banco.gravar_config(con, "hora_fim", args.fim)
    print(f"Horario permitido: {args.inicio} ate {args.fim}")


def senha_admin(con, args):
    senha = args.senha or getpass.getpass("Nova senha do painel: ")
    if len(senha) < 4:
        raise SystemExit("Use uma senha com pelo menos 4 caracteres.")
    banco.gravar_config(con, "admin_usuario", args.usuario)
    banco.gravar_config(con, "admin_senha_hash", generate_password_hash(senha))
    print(f"Login do painel: usuario '{args.usuario}'")


def token_dispositivo(con, args):
    token = secrets.token_urlsafe(24)
    banco.gravar_config(con, "token_dispositivo", token)
    print("Token da API /api/valida-tag (guarde no firmware do leitor):")
    print(token)


def comando(con, acao):
    try:
        enviar_comando(con, acao, origem="terminal")
    except ConnectionError as erro:
        raise SystemExit(f"Comando nao enviado: {erro}")
    print(f"Comando enviado: {acao}")


def relatorio(con, args):
    print(f"Ultimos {args.limite} eventos")
    print(f"{'ID':<5}{'Data e hora':<21}{'Tipo':<18}{'Resultado':<18}{'Usuario':<20}{'Detalhe':<17}Credencial")
    linhas = con.execute(
        "SELECT e.*, u.nome FROM eventos e LEFT JOIN usuarios u ON u.id = e.usuario_id "
        "ORDER BY e.id DESC LIMIT ?",
        (args.limite,),
    ).fetchall()
    for e in reversed(linhas):
        print(f"{e['id']:<5}{e['data_hora']:<21}{e['tipo']:<18}{e['resultado'] or '':<18}"
              f"{e['nome'] or '':<20}{e['detalhe'] or '':<17}{e['credencial'] or ''}")

    print(f"\nUltimas {args.limite} leituras de telemetria")
    print(f"{'ID':<5}{'Data e hora':<21}{'Porta':<9}{'Alarme':<8}{'Presenca':<10}{'RSSI':<7}Uptime (s)")
    linhas = con.execute("SELECT * FROM telemetria ORDER BY id DESC LIMIT ?", (args.limite,)).fetchall()
    for t in reversed(linhas):
        v = {k: "" if t[k] is None else str(t[k]) for k in t.keys()}
        print(f"{v['id']:<5}{v['data_hora']:<21}{v['porta']:<9}{v['alarme']:<8}"
              f"{v['presenca']:<10}{v['rssi']:<7}{v['uptime_s']}")


def main():
    p = argparse.ArgumentParser(description="Administracao do controle de acesso")
    sub = p.add_subparsers(dest="comando", required=True)

    s = sub.add_parser("usuario-add")
    s.add_argument("nome")
    s.add_argument("codigo", nargs="?")
    s.add_argument("--tag")
    sub.add_parser("usuarios")
    s = sub.add_parser("usuario-desativar")
    s.add_argument("id", type=int)
    s = sub.add_parser("horario")
    s.add_argument("inicio")
    s.add_argument("fim")
    s = sub.add_parser("senha-admin")
    s.add_argument("senha", nargs="?")
    s.add_argument("--usuario", default="admin")
    sub.add_parser("token-dispositivo")
    sub.add_parser("abrir")
    sub.add_parser("ligar-alarme")
    sub.add_parser("desligar-alarme")
    s = sub.add_parser("relatorio")
    s.add_argument("--limite", type=int, default=20)

    args = p.parse_args()
    con = banco.conectar()
    acoes = {
        "usuario-add": usuario_add,
        "usuarios": usuarios,
        "usuario-desativar": usuario_desativar,
        "horario": horario,
        "senha-admin": senha_admin,
        "token-dispositivo": token_dispositivo,
        "abrir": lambda c, a: comando(c, "abrir"),
        "ligar-alarme": lambda c, a: comando(c, "alarme_ligar"),
        "desligar-alarme": lambda c, a: comando(c, "alarme_desligar"),
        "relatorio": relatorio,
    }
    acoes[args.comando](con, args)


if __name__ == "__main__":
    main()
