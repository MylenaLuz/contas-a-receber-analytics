"""
Resumo diário por e-mail e/ou Microsoft Teams: o painel indo até as pessoas.

Usa exatamente os mesmos insights do painel. Pensado para rodar agendado logo depois
que o ERP grava o arquivo (cron no Linux, Agendador de Tarefas no Windows):

    python -m app.notificar --previa resumo.html     # só gera o HTML para conferir
    python -m app.notificar --email --teams          # envia
    python -m app.notificar --teams --so-alertas     # a cada hora: só se houver alerta grave novo

Configuração por variáveis de ambiente (nada fica no código):

    SMTP_HOST, SMTP_PORTA (587), SMTP_USUARIO, SMTP_SENHA, EMAIL_DE
    EMAIL_PARA         só se ninguém foi escolhido no painel (tela "Envio do relatório")
    TEAMS_WEBHOOK      URL do webhook de entrada do canal (Workflows / Incoming Webhook)
    PAINEL_URL         endereço do painel, para o link no fim da mensagem

Com --so-alertas, guarda em data/alertas_enviados.txt o que já foi avisado, para não
mandar o mesmo alerta duas vezes no dia.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import smtplib
import sys
import urllib.request
from email.message import EmailMessage
from pathlib import Path

from . import configuracao, main
from .regras import Parametros

ICONE = {"alta": "🔴", "media": "🟠", "baixa": "🔵", "positiva": "🟢"}
COR = {"alta": "#DC2626", "media": "#D97706", "baixa": "#2563EB", "positiva": "#059669"}


def texto(resumo: dict, url: str | None) -> str:
    linhas = [f"Contas a Receber · resumo de {resumo['data_referencia'][8:10]}/{resumo['data_referencia'][5:7]}", ""]
    for i in resumo["insights"]:
        linhas.append(f"{ICONE[i['severidade']]} {i['titulo']}: {i['texto']}")
    if not resumo["insights"]:
        linhas.append("Nada fora do normal hoje.")
    if url:
        linhas += ["", f"Painel: {url}"]
    return "\n".join(linhas)


def pagina(resumo: dict, url: str | None) -> str:
    itens = "".join(
        f'<tr><td style="padding:10px 12px;border-left:4px solid {COR[i["severidade"]]};background:#F8FAFC">'
        f'<div style="font:600 14px system-ui,sans-serif;color:#0F172A">{html.escape(i["titulo"])}</div>'
        f'<div style="font:14px/1.5 system-ui,sans-serif;color:#334155">{html.escape(i["texto"])}</div></td></tr>'
        f'<tr><td style="height:8px"></td></tr>'
        for i in resumo["insights"]) or '<tr><td style="font:14px system-ui">Nada fora do normal hoje.</td></tr>'
    link = (f'<p style="font:14px system-ui,sans-serif"><a href="{html.escape(url)}">Abrir o painel</a></p>'
            if url else "")
    d = resumo["data_referencia"]
    return (f'<!doctype html><html><body style="margin:0;padding:24px;background:#fff">'
            f'<h2 style="font:700 18px system-ui,sans-serif;color:#0F172A;margin:0 0 4px">Contas a Receber</h2>'
            f'<p style="font:13px system-ui,sans-serif;color:#64748B;margin:0 0 16px">Resumo do dia · dados de '
            f'{d[8:10]}/{d[5:7]}/{d[:4]}</p><table cellspacing="0" cellpadding="0" style="width:100%;max-width:640px">'
            f'{itens}</table>{link}</body></html>')


def cartao_teams(resumo: dict, url: str | None) -> dict:
    """Adaptive Card: o formato aceito pelos webhooks de Workflows do Teams."""
    corpo = [{"type": "TextBlock", "size": "Large", "weight": "Bolder", "text": "Contas a Receber · resumo do dia"}]
    for i in resumo["insights"]:
        corpo.append({"type": "TextBlock", "wrap": True,
                      "text": f"{ICONE[i['severidade']]} **{i['titulo']}**: {i['texto']}"})
    acoes = [{"type": "Action.OpenUrl", "title": "Abrir o painel", "url": url}] if url else []
    return {"type": "message", "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive",
        "content": {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
                    "version": "1.4", "body": corpo, "actions": acoes}}]}


def enviar_email(resumo: dict, url: str | None, para: list[str]) -> None:
    host = os.environ.get("SMTP_HOST")
    if not host:
        raise RuntimeError("Servidor de e-mail não configurado (variável SMTP_HOST)")
    if not para:
        raise RuntimeError("Nenhum destinatário escolhido")
    msg = EmailMessage()
    msg["Subject"] = f"Contas a Receber · {len(resumo['insights'])} destaques do dia"
    msg["From"] = os.getenv("EMAIL_DE", os.getenv("SMTP_USUARIO", "painel@localhost"))
    msg["To"] = ", ".join(para)
    msg.set_content(texto(resumo, url))
    msg.add_alternative(pagina(resumo, url), subtype="html")
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORTA", "587")), timeout=30) as s:
        s.starttls()
        if os.getenv("SMTP_USUARIO"):
            s.login(os.environ["SMTP_USUARIO"], os.environ["SMTP_SENHA"])
        s.send_message(msg)


def enviar_teams(resumo: dict, url: str | None) -> None:
    if not os.getenv("TEAMS_WEBHOOK"):
        raise RuntimeError("Teams não configurado (variável TEAMS_WEBHOOK)")
    req = urllib.request.Request(os.environ["TEAMS_WEBHOOK"], data=json.dumps(cartao_teams(resumo, url)).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()


def so_alertas_novos(resumo: dict, registro: Path) -> dict:
    """Mantém só os alertas graves que ainda não foram avisados hoje, e anota os que vão sair agora."""
    dia = resumo["data_referencia"]
    ja = set()
    if registro.exists():
        ja = {l.split("\t", 1)[1] for l in registro.read_text().splitlines() if l.startswith(dia + "\t")}
    novos = [i for i in resumo["insights"] if i["severidade"] == "alta" and i["id"] not in ja]
    if novos:
        registro.parent.mkdir(parents=True, exist_ok=True)
        with registro.open("a") as f:
            f.writelines(f"{dia}\t{i['id']}\n" for i in novos)
    return {**resumo, "insights": novos}


def main_cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Envia o resumo diário do painel por e-mail e/ou Teams.")
    ap.add_argument("--email", action="store_true")
    ap.add_argument("--teams", action="store_true")
    ap.add_argument("--previa", type=Path, help="grava o HTML do e-mail neste arquivo (não envia nada)")
    ap.add_argument("--so-alertas", action="store_true",
                    help="só alertas graves ainda não avisados hoje (padrão: o que foi escolhido no painel)")
    ap.add_argument("--para", help="e-mails separados por vírgula (padrão: os escolhidos no painel)")
    ap.add_argument("--maximo", type=int, default=6)
    a = ap.parse_args(argv)

    resumo = main.insights_do_dia(Parametros(exclusoes=main.EXCLUSOES), a.maximo)
    if a.so_alertas or configuracao.ler(main.TRATATIVAS_DB)["so_alertas"]:
        resumo = so_alertas_novos(resumo, main.DADOS / "alertas_enviados.txt")
        if not resumo["insights"]:
            print("Nenhum alerta novo.")
            return 0
    url = os.getenv("PAINEL_URL")
    print(texto(resumo, url))
    if a.previa:
        a.previa.write_text(pagina(resumo, url), encoding="utf-8")
        print(f"\nPrévia gravada em {a.previa}")
    if a.email:
        para = configuracao.validar_emails(a.para.split(",")) if a.para else configuracao.destinatarios(main.TRATATIVAS_DB)
        enviar_email(resumo, url, para)
        print(f"E-mail enviado para {', '.join(para)}.")
    if a.teams:
        enviar_teams(resumo, url)
        print("Mensagem enviada ao Teams.")
    return 0


if __name__ == "__main__":
    sys.exit(main_cli())
