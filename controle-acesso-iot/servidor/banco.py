"""Acesso ao banco SQLite e regras de acesso usadas pelo MQTT e pela API web."""
import hashlib
import hmac
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config

SCHEMA = Path(__file__).with_name("schema.sql")
FORMATO = "%Y-%m-%d %H:%M:%S"


def agora():
    return datetime.now(ZoneInfo(config.FUSO))


def data_hora():
    return agora().strftime(FORMATO)


def segundos_desde(texto):
    """Quantos segundos se passaram desde uma data_hora gravada no banco."""
    momento = datetime.strptime(texto, FORMATO).replace(tzinfo=ZoneInfo(config.FUSO))
    return (agora() - momento).total_seconds()


_tabelas_prontas = False


def conectar():
    global _tabelas_prontas
    con = sqlite3.connect(config.ARQUIVO_BANCO, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if not _tabelas_prontas:  # cria/atualiza as tabelas uma vez por processo
        con.execute("PRAGMA journal_mode = WAL")  # web e ingestor usam o banco ao mesmo tempo
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
        _atualizar_banco_antigo(con)
        _tabelas_prontas = True
    return con


def _atualizar_banco_antigo(con):
    """Bancos criados na Entrega 2 não têm as colunas novas."""
    colunas = {linha["name"] for linha in con.execute("PRAGMA table_info(usuarios)")}
    if "tag_rfid" not in colunas:
        con.execute("ALTER TABLE usuarios ADD COLUMN tag_rfid TEXT")
    codigo = next(c for c in con.execute("PRAGMA table_info(usuarios)") if c["name"] == "codigo_hash")
    if codigo["notnull"]:
        # Na Entrega 2 o código era obrigatório. Agora o usuário pode ter só a tag.
        con.execute("PRAGMA foreign_keys = OFF")
        con.executescript("""
            BEGIN;
            CREATE TABLE usuarios_novo (
                id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, codigo_hash TEXT UNIQUE,
                tag_rfid TEXT, ativo INTEGER NOT NULL DEFAULT 1, criado_em TEXT NOT NULL);
            INSERT INTO usuarios_novo SELECT id, nome, codigo_hash, tag_rfid, ativo, criado_em FROM usuarios;
            DROP TABLE usuarios;
            ALTER TABLE usuarios_novo RENAME TO usuarios;
            COMMIT;
        """)
        con.execute("PRAGMA foreign_keys = ON")
    colunas = {linha["name"] for linha in con.execute("PRAGMA table_info(eventos)")}
    if "credencial" not in colunas:
        con.execute("ALTER TABLE eventos ADD COLUMN credencial TEXT")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_usuarios_tag ON usuarios(tag_rfid)")
    con.commit()


# ---------- Credenciais ----------

def hash_codigo(codigo):
    return hmac.new(config.SEGREDO, codigo.encode(), hashlib.sha256).hexdigest()


def codigo_valido(codigo):
    return codigo.isdigit() and 4 <= len(codigo) <= 8


def normalizar_tag(tag):
    """Aceita '04a32b91', '04 A3 2B 91' ou '04:A3:2B:91' e devolve '04:A3:2B:91'.
    O RC522 lê UIDs de 4, 7 ou 10 bytes."""
    hexa = re.sub(r"[^0-9A-Fa-f]", "", tag or "").upper()
    if len(hexa) not in (8, 14, 20):
        return None
    return ":".join(hexa[i:i + 2] for i in range(0, len(hexa), 2))


def buscar_usuario(con, codigo):
    return con.execute("SELECT * FROM usuarios WHERE codigo_hash = ?", (hash_codigo(codigo),)).fetchone()


def buscar_por_tag(con, tag):
    return con.execute("SELECT * FROM usuarios WHERE tag_rfid = ?", (tag,)).fetchone()


def validar(con, codigo=None, tag=None):
    """RF02: credencial cadastrada, usuário ativo e horário permitido.
    Devolve (usuario, motivo). motivo == 'ok' quando o acesso é liberado."""
    if tag is not None:
        tag = normalizar_tag(tag)
        usuario = buscar_por_tag(con, tag) if tag else None
        if usuario is None:
            return None, "tag_desconhecida"
    else:
        codigo = str(codigo or "")
        usuario = buscar_usuario(con, codigo) if codigo_valido(codigo) else None
        if usuario is None:
            return None, "codigo_invalido"
    if not usuario["ativo"]:
        return usuario, "usuario_inativo"
    if not dentro_do_horario(con):
        return usuario, "fora_do_horario"
    return usuario, "ok"


def registrar_acesso(con, usuario, motivo, credencial):
    liberado = motivo == "ok"
    registrar_evento(
        con, "acesso", "liberado" if liberado else "negado",
        usuario["id"] if usuario else None,
        None if liberado else motivo,
        credencial,
    )
    return liberado


# ---------- Gravação ----------

def registrar_evento(con, tipo, resultado=None, usuario_id=None, detalhe=None, credencial=None):
    with con:
        con.execute(
            "INSERT INTO eventos (data_hora, tipo, resultado, usuario_id, detalhe, credencial) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (data_hora(), tipo, resultado, usuario_id, detalhe, credencial),
        )


def registrar_telemetria(con, dados):
    with con:
        con.execute(
            "INSERT INTO telemetria (data_hora, porta, alarme, presenca, rssi, uptime_s) VALUES (?, ?, ?, ?, ?, ?)",
            (
                data_hora(),
                dados.get("porta"),
                dados.get("alarme"),
                dados.get("presenca"),
                dados.get("rssi"),
                dados.get("uptime_s"),
            ),
        )


# ---------- Configurações ----------

def ler_config(con, chave):
    linha = con.execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
    return linha["valor"] if linha else None


def gravar_config(con, chave, valor):
    with con:
        con.execute(
            "INSERT INTO configuracoes (chave, valor) VALUES (?, ?) "
            "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
            (chave, valor),
        )


def hora_valida(hora):
    return re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hora or "") is not None


def dentro_do_horario(con, momento=None):
    inicio = ler_config(con, "hora_inicio")
    fim = ler_config(con, "hora_fim")
    hora = (momento or agora()).strftime("%H:%M")
    if inicio <= fim:
        return inicio <= hora < fim
    # horário que passa da meia-noite, ex.: 22:00 até 06:00
    return hora >= inicio or hora < fim
