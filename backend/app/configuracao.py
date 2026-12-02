"""
Configuração do envio do relatório, editável pelo painel (nada fixo no código).

Fica no mesmo SQLite das tratativas, numa tabela chave → valor (JSON):
- destinatarios: lista de e-mails que recebem o resumo diário;
- so_alertas: se o envio agendado manda só alertas graves.

O que é SEGREDO (servidor SMTP, usuário, senha, webhook do Teams) continua em variável
de ambiente: não aparece na tela, não vai para o banco e não volta pela API.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MAX_DESTINATARIOS = 50
PADRAO = {"destinatarios": [], "so_alertas": False}


def _conectar(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE IF NOT EXISTS configuracoes (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
    return con


def validar_emails(emails: list[str]) -> list[str]:
    """Limpa, tira repetidos (sem diferenciar maiúsculas) e recusa endereços inválidos."""
    limpos, vistos, ruins = [], set(), []
    for e in emails:
        e = e.strip()
        if not e:
            continue
        if not _EMAIL.match(e):
            ruins.append(e)
        elif e.lower() not in vistos:
            vistos.add(e.lower())
            limpos.append(e)
    if ruins:
        raise ValueError(f"E-mail inválido: {', '.join(ruins)}")
    if len(limpos) > MAX_DESTINATARIOS:
        raise ValueError(f"No máximo {MAX_DESTINATARIOS} destinatários")
    return limpos


def ler(caminho: Path) -> dict:
    with closing(_conectar(caminho)) as con:
        linhas = dict(con.execute("SELECT chave, valor FROM configuracoes").fetchall())
    return {k: json.loads(linhas[k]) if k in linhas else v for k, v in PADRAO.items()}


def salvar(caminho: Path, destinatarios: list[str] | None = None, so_alertas: bool | None = None) -> dict:
    novos = {}
    if destinatarios is not None:
        novos["destinatarios"] = validar_emails(destinatarios)
    if so_alertas is not None:
        novos["so_alertas"] = bool(so_alertas)
    with closing(_conectar(caminho)) as con, con:
        con.executemany("INSERT INTO configuracoes (chave, valor) VALUES (?, ?) "
                        "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
                        [(k, json.dumps(v)) for k, v in novos.items()])
    return ler(caminho)


def destinatarios(caminho: Path) -> list[str]:
    """Quem recebe o resumo: o que foi escolhido no painel; se nada foi escolhido, EMAIL_PARA."""
    escolhidos = ler(caminho)["destinatarios"]
    if escolhidos:
        return escolhidos
    return validar_emails(os.getenv("EMAIL_PARA", "").split(","))


def canais() -> dict:
    """O que está configurado no servidor (só sim/não; nunca o valor)."""
    return {"email": bool(os.getenv("SMTP_HOST")), "teams": bool(os.getenv("TEAMS_WEBHOOK"))}
