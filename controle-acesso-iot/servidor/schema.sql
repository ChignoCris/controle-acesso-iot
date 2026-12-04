-- Banco do sistema de controle de acesso (SQLite)

CREATE TABLE IF NOT EXISTS usuarios (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    nome        TEXT    NOT NULL,
    codigo_hash TEXT    UNIQUE,        -- RNF02: nunca o código em texto puro
    tag_rfid    TEXT,                  -- UID da tag RFID vinculada (ex.: 04:A3:2B:91)
    ativo       INTEGER NOT NULL DEFAULT 1,
    criado_em   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS eventos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    data_hora  TEXT    NOT NULL,
    tipo       TEXT    NOT NULL,   -- acesso, presenca, alarme_disparado, comando, dispositivo...
    resultado  TEXT,               -- liberado, negado, fora_do_horario, enviado...
    usuario_id INTEGER REFERENCES usuarios(id),
    detalhe    TEXT,
    credencial TEXT                -- teclado, tag 04:A3:2B:91 ou painel web
);
CREATE INDEX IF NOT EXISTS idx_eventos_data ON eventos(data_hora);

-- Leituras periódicas enviadas pelo ESP32 no tópico /status
CREATE TABLE IF NOT EXISTS telemetria (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    data_hora TEXT    NOT NULL,
    porta     TEXT,
    alarme    INTEGER,
    presenca  INTEGER,
    rssi      INTEGER,
    uptime_s  INTEGER
);
CREATE INDEX IF NOT EXISTS idx_telemetria_data ON telemetria(data_hora);

CREATE TABLE IF NOT EXISTS configuracoes (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES ('hora_inicio', '07:00');
INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES ('hora_fim', '19:00');

-- RNF05: o histórico de eventos não pode ser alterado nem apagado
CREATE TRIGGER IF NOT EXISTS eventos_sem_update
BEFORE UPDATE ON eventos
BEGIN
    SELECT RAISE(ABORT, 'eventos nao podem ser alterados');
END;

CREATE TRIGGER IF NOT EXISTS eventos_sem_delete
BEFORE DELETE ON eventos
BEGIN
    SELECT RAISE(ABORT, 'eventos nao podem ser apagados');
END;
