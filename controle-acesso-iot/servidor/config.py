"""Configurações do servidor. Podem ser trocadas por variáveis de ambiente."""
import os

BROKER = os.getenv("BROKER", "broker.hivemq.com")
PORTA_BROKER = int(os.getenv("PORTA_BROKER", "1883"))

# Tem que ser igual ao PREFIXO do firmware (sketch.ino)
PREFIXO = os.getenv("PREFIXO", "cmsj10171/acesso/porta01")

ARQUIVO_BANCO = os.getenv("ARQUIVO_BANCO", "acesso.db")

# Chave usada para gerar o hash dos códigos (RNF02). Em uso real, trocar e não versionar.
SEGREDO = os.getenv("SEGREDO", "troque-este-segredo").encode()

FUSO = "America/Sao_Paulo"
