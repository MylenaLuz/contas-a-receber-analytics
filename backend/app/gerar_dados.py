"""
Gera uma base FICTÍCIA de títulos a receber, no mesmo formato de um
consolidado diário exportado de ERP (CSV separado por ponto e vírgula,
datas dd/mm/aaaa, valores com vírgula decimal).

Nenhum dado é real: empresas, clientes, documentos e valores são criados
aqui com uma semente fixa, para que o resultado seja sempre o mesmo.

O gerador monta primeiro um "mundo": todas as vendas, parcelas e a data em que
cada parcela foi (ou vai ser) paga de verdade. Depois tira uma "foto" desse mundo
em cada dia, que é o arquivo que o ERP teria exportado naquele dia. Assim as
cópias diárias do histórico são coerentes entre si: um título aparece em aberto
num dia e quitado no dia em que foi pago, como na vida real.

Uso:
    python -m app.gerar_dados                 # data/titulos.csv + 30 dias úteis em data/historico/
    python -m app.gerar_dados --clientes 800  # base menor
    python -m app.gerar_dados --dias 10       # menos histórico
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

COLUNAS = [
    "CD_EMPRESA", "DT_EMISSAO", "NR_DOCUMENTO", "TP_TITULO", "CD_LOCCOBR",
    "NR_TITULO", "DT_VENCIMENTO", "VR_TITULO", "NM_RAZAOSOC", "CD_ENTIDADE",
    "FG_STATUS", "DS_REGIAO",
]

EMPRESAS = [11, 14, 21, 61, 141, 151, 171, 191]
REGIOES = ["SP", "RJ", "PR", "GO", "MG", "RS", "DF", "SC", "BA", "PE"]
PESO_REGIOES = [0.27, 0.16, 0.15, 0.14, 0.09, 0.06, 0.06, 0.04, 0.02, 0.01]

# códigos de banco fictícios para boletos; carteira usa 1 (dinheiro), 2, 3 (depósito/PIX) e 4 (cheque)
LOCAIS_BOLETO = [10101, 20202, 30303, 40404]
LOCAIS_CARTEIRA = [1, 2, 3, 3, 3, 4]

# condições de pagamento: dias de cada parcela após a compra (0 = à vista)
CONDICOES = [
    ([0], 0.20),
    ([28], 0.05),
    ([30], 0.04),
    ([30, 60, 90], 0.22),
    ([30, 60], 0.07),
    ([30, 60, 90, 120], 0.08),
    ([30, 45, 60], 0.06),
    ([28, 56, 84], 0.05),
    ([28, 42, 56], 0.05),
    ([28, 42, 56, 70], 0.03),
    ([14, 28], 0.03),
    ([30, 60, 90, 120, 150], 0.03),
    (list(range(30, 30 * 13, 30)), 0.02),   # 12 parcelas mensais
    (list(range(34, 34 + 30 * 18, 30)), 0.01),  # 18 parcelas mensais (equipamento)
]

PREFIXOS = ["Gráfica", "Estamparia", "Sinalização", "Comunicação Visual", "Print", "Adesivos",
            "Rótulos", "Brindes", "Studio", "Fachadas", "Letreiros", "Serigrafia"]
NOMES = ["Alfa", "Horizonte", "Prisma", "Nova Era", "Coral", "Arte Viva", "Cores do Sul",
         "Linha Reta", "Tríade", "Vértice", "Atlas", "Aurora", "Basalto", "Cobalto", "Delta",
         "Esfera", "Faro", "Grafite", "Íris", "Jade", "Âmbar", "Lótus", "Magenta", "Nimbus",
         "Ômega", "Pixel", "Quartzo", "Rubi", "Safira", "Turquesa", "Ultra", "Vetor", "Zênite"]
SUFIXOS = ["LTDA", "LTDA", "LTDA", "ME", "EIRELI", "S.A."]

# "clientes" que na verdade são lançamentos financeiros: a análise exclui pelo código
PSEUDO_CLIENTES = [
    (900001, "RENDIMENTO BRUTO APLICACAO FINANCEIRA"),
    (900002, "JUROS RECEBIDOS // PRORROGACOES"),
    (900003, "CREDITO - TRANSFERENCIA ENTRADA"),
    (900004, "HOLDING PARTICIPACOES DOS SOCIOS"),
]


def _nome_cliente(rng: np.random.Generator, usados: set[str]) -> str:
    while True:
        nome = f"{rng.choice(PREFIXOS)} {rng.choice(NOMES)} {rng.choice(SUFIXOS)}".upper()
        if nome not in usados or rng.random() < 0.01:  # poucos homônimos, como na vida real
            usados.add(nome)
            return nome


def _dias_uteis_antes(d: date, n: int = 1) -> date:
    while n:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def gerar_mundo(n_clientes: int = 1500, dias_historico: int = 240, data_ref: date | None = None,
                semente: int = 42) -> pd.DataFrame:
    """Todas as parcelas, com a data real de pagamento de cada uma (`_PAGTO`, NaT = nunca paga).

    `data_ref` é o último dia do mundo (o "hoje" da demonstração). A coluna `_FIXO` guarda os
    status que não dependem do dia: C (cancelado) e S (substituído); vazio = depende do pagamento.
    """
    rng = np.random.default_rng(semente)
    data_ref = data_ref or _dias_uteis_antes(date.today())
    inicio = data_ref - timedelta(days=dias_historico)

    usados: set[str] = set()
    clientes = pd.DataFrame({
        "CD_ENTIDADE": rng.choice(np.arange(10_000, 99_999), n_clientes, replace=False),
        "NM_RAZAOSOC": [_nome_cliente(rng, usados) for _ in range(n_clientes)],
        "DS_REGIAO": rng.choice(REGIOES, n_clientes, p=PESO_REGIOES),
        # compras por mês: muitos clientes ocasionais, poucos muito frequentes
        "freq_mes": np.clip(rng.lognormal(0.0, 1.0, n_clientes), 0.1, 25),
        # ticket típico do cliente
        "ticket": np.clip(rng.lognormal(7.0, 0.9, n_clientes), 80, 60_000),
        # chance de atrasar uma parcela: a maioria quase nunca atrasa, uma minoria atrasa muito
        "risco": np.where(rng.random(n_clientes) < 0.14, rng.beta(2, 4, n_clientes), 0.004),
    })
    clientes.loc[rng.random(n_clientes) < 0.02, "DS_REGIAO"] = "NAO ATRIBUIDO"
    # evento plantado para a demonstração: um bom cliente grande que parou de pagar nos últimos dias
    bom = clientes[clientes["risco"] < 0.01]
    plantado = int(bom.loc[(bom["ticket"] * bom["freq_mes"]).idxmax(), "CD_ENTIDADE"])
    calote_desde = pd.Timestamp(data_ref - timedelta(days=12))

    linhas: list[dict] = []
    nr_doc = [300_000]
    pesos = np.array([p for _, p in CONDICOES])
    pesos = pesos / pesos.sum()

    def pagamento(cli, venc: date) -> date | None:
        if cli.CD_ENTIDADE == plantado and pd.Timestamp(venc) >= calote_desde:
            return None
        if rng.random() < cli.risco:  # atrasa: parte nunca paga, o resto paga semanas depois
            if rng.random() < 0.45:
                return None
            return venc + timedelta(days=int(np.clip(rng.lognormal(3.0, 0.8), 1, 200)))
        return venc + timedelta(days=int(rng.integers(-6, 4)))  # em dia (alguns pagam antes)

    def vender(cli, emissao: date, valor: float, dias: list[int]) -> None:
        nr_doc[0] += 1
        doc = nr_doc[0]
        empresa = int(rng.choice(EMPRESAS))
        tipo = "CT" if dias == [0] or rng.random() < 0.45 else "BO"
        local = int(rng.choice(LOCAIS_CARTEIRA if tipo == "CT" else LOCAIS_BOLETO))
        letra = rng.choice(list("ABEN"))

        # entrada em parte das vendas parceladas (paga no ato)
        entrada = 0.0
        if len(dias) > 2 and rng.random() < 0.08:
            entrada = round(valor * 0.2, 2)
            linhas.append(_titulo(empresa, emissao, doc, "BO", 30303, f"BO-{letra}{doc}-EN", emissao,
                                  entrada, cli, "", emissao))

        # parte das vendas foi renegociada: a proposta original fica como S (substituída)
        if 1 < len(dias) <= 6 and rng.random() < 0.06:
            for i, d in enumerate(dias, 1):
                linhas.append(_titulo(empresa, emissao, doc, "CT", 2, f"CT-{letra}{doc:08d}-{i:02d}",
                                      emissao + timedelta(days=d), round((valor - entrada) / len(dias), 2),
                                      cli, "S", None))
            dias = [d + 30 * k for k, d in enumerate(dias)]  # acordo real, mais longo

        cancelada = rng.random() < 0.02
        parcela = round((valor - entrada) / len(dias), 2)
        for i, d in enumerate(dias, 1):
            venc = emissao + timedelta(days=d)
            sufixo = "UN" if len(dias) == 1 else f"{i:02d}"
            prefixo = f"BO-{letra}{doc}" if tipo == "BO" else f"CT-{letra}{doc:08d}"
            if cancelada:
                fixo, pago = "C", None
            elif d == 0:
                fixo, pago = "", emissao  # à vista
            else:
                fixo, pago = "", pagamento(cli, venc)
            linhas.append(_titulo(empresa, emissao, doc, tipo, local, f"{prefixo}-{sufixo}", venc, parcela,
                                  cli, fixo, pago))

    def condicao() -> list[int]:
        return CONDICOES[rng.choice(len(CONDICOES), p=pesos)][0]

    for cli in clientes.itertuples(index=False):
        for _ in range(rng.poisson(cli.freq_mes * dias_historico / 30)):
            emissao = inicio + timedelta(days=int(rng.integers(0, dias_historico + 1)))
            vender(cli, emissao, round(float(cli.ticket * rng.lognormal(0, 0.5)), 2), condicao())
        if cli.CD_ENTIDADE == plantado:  # e ainda comprou de novo no último dia
            vender(cli, data_ref, round(float(cli.ticket * 1.5), 2), [30, 60, 90])

    # lançamentos que não são venda (documentos MOV)
    for codigo, nome in PSEUDO_CLIENTES:
        for _ in range(int(rng.integers(15, 40))):
            nr_doc[0] += 1
            emissao = inicio + timedelta(days=int(rng.integers(0, dias_historico + 1)))
            fake = type("C", (), {"NM_RAZAOSOC": nome, "CD_ENTIDADE": codigo, "DS_REGIAO": None})
            valor = round(float(rng.lognormal(1.0, 1.5)) * (5000 if codigo == 900004 else 1), 2)
            linhas.append(_titulo(11, emissao, f"MOV{nr_doc[0]:09d}", "CT", 1, f"CT-MOV{nr_doc[0]:09d}",
                                  emissao, valor, fake, "", emissao))

    mundo = pd.DataFrame(linhas)
    for c in ("DT_EMISSAO", "DT_VENCIMENTO", "_PAGTO"):
        mundo[c] = pd.to_datetime(mundo[c])
    mundo = mundo[mundo["DT_EMISSAO"] <= pd.Timestamp(data_ref)].copy()
    # o texto de cada coluna é formatado uma vez só; cada foto só decide o status
    mundo["_TXT_EMISSAO"] = mundo["DT_EMISSAO"].dt.strftime("%d/%m/%Y")
    mundo["_TXT_VENC"] = mundo["DT_VENCIMENTO"].dt.strftime("%d/%m/%Y")
    mundo["_TXT_VALOR"] = mundo["VR_TITULO"].map(lambda v: f"{v:.2f}".replace(".", ","))
    return mundo.sample(frac=1, random_state=semente).reset_index(drop=True)


def foto(mundo: pd.DataFrame, dia: date, corte_vencimento: int = 100) -> pd.DataFrame:
    """O arquivo que o ERP exportaria no fim do `dia`, já como texto (mesmo layout do real).

    Só entram as vendas emitidas até o dia e os títulos que vencem a partir da data de corte.
    """
    d = pd.Timestamp(dia)
    m = mundo[(mundo["DT_EMISSAO"] <= d) & (mundo["DT_VENCIMENTO"] >= d - pd.Timedelta(days=corte_vencimento))]
    pago = m["_PAGTO"].notna() & (m["_PAGTO"] <= d)
    status = np.where(m["_FIXO"] != "", m["_FIXO"], np.where(pago, "Q", "A"))
    return pd.DataFrame({
        "CD_EMPRESA": m["CD_EMPRESA"],
        "DT_EMISSAO": m["_TXT_EMISSAO"],
        "NR_DOCUMENTO": m["NR_DOCUMENTO"],
        "TP_TITULO": m["TP_TITULO"],
        "CD_LOCCOBR": m["CD_LOCCOBR"],
        "NR_TITULO": m["NR_TITULO"],
        "DT_VENCIMENTO": m["_TXT_VENC"],
        "VR_TITULO": m["_TXT_VALOR"],
        "NM_RAZAOSOC": m["NM_RAZAOSOC"],
        "CD_ENTIDADE": m["CD_ENTIDADE"],
        "FG_STATUS": status,
        "DS_REGIAO": m["DS_REGIAO"],
    }, columns=COLUNAS).reset_index(drop=True)


def dias_uteis(data_ref: date, n: int) -> list[date]:
    """Os `n` dias úteis anteriores a `data_ref`, do mais antigo para o mais novo."""
    dias, d = [], data_ref
    for _ in range(n):
        d = _dias_uteis_antes(d)
        dias.append(d)
    return dias[::-1]


def gerar(n_clientes: int = 1500, dias_historico: int = 240, corte_vencimento: int = 100,
          data_ref: date | None = None, semente: int = 42) -> pd.DataFrame:
    """O arquivo do último dia (o "hoje" da demonstração)."""
    mundo = gerar_mundo(n_clientes, dias_historico, data_ref, semente)
    return foto(mundo, mundo["DT_EMISSAO"].max().date(), corte_vencimento)


def _titulo(empresa, emissao, doc, tipo, local, titulo, venc, valor, cli, fixo, pagto) -> dict:
    return {
        "CD_EMPRESA": str(empresa),
        "DT_EMISSAO": emissao,
        "NR_DOCUMENTO": str(doc),
        "TP_TITULO": tipo,
        "CD_LOCCOBR": str(local),
        "NR_TITULO": titulo,
        "DT_VENCIMENTO": venc,
        "VR_TITULO": valor,
        "NM_RAZAOSOC": cli.NM_RAZAOSOC,
        "CD_ENTIDADE": str(cli.CD_ENTIDADE),
        "DS_REGIAO": cli.DS_REGIAO or "",
        "_FIXO": fixo,
        "_PAGTO": pagto,
    }


def gravar(df: pd.DataFrame, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(caminho, sep=";", index=False, encoding="cp1252")


def gravar_historico(mundo: pd.DataFrame, pasta: Path, n_dias: int, corte_vencimento: int = 100) -> list[date]:
    """Grava as fotos dos `n_dias` dias úteis anteriores ao último dia do mundo."""
    hoje = mundo["DT_EMISSAO"].max().date()
    dias = dias_uteis(hoje, n_dias)
    for d in dias:
        gravar(foto(mundo, d, corte_vencimento), pasta / f"titulos_{d.isoformat()}.csv")
    return dias


def main() -> None:
    p = argparse.ArgumentParser(description="Gera a base fictícia de títulos a receber.")
    p.add_argument("--clientes", type=int, default=1500)
    p.add_argument("--saida", type=Path, default=Path(__file__).resolve().parents[2] / "data" / "titulos.csv")
    p.add_argument("--semente", type=int, default=42)
    p.add_argument("--dias", type=int, default=30, help="dias úteis de histórico em data/historico/ (0 = nenhum)")
    p.add_argument("--sem-tratativas", action="store_true", help="não cria as tratativas de exemplo")
    a = p.parse_args()
    mundo = gerar_mundo(n_clientes=a.clientes, semente=a.semente)
    hoje = mundo["DT_EMISSAO"].max().date()
    atual = foto(mundo, hoje)
    gravar(atual, a.saida)
    print(f"{len(atual):,} títulos gravados em {a.saida} (dados de {hoje:%d/%m/%Y})".replace(",", "."))
    pasta = a.saida.parent / "historico"
    if a.dias:
        for antiga in pasta.glob("titulos_*.csv"):  # histórico de outra geração não combinaria com este
            antiga.unlink()
        dias = gravar_historico(mundo, pasta, a.dias)
        print(f"{len(dias)} dias de histórico ({dias[0]:%d/%m} a {dias[-1]:%d/%m}) em {pasta}")
    if not a.sem_tratativas:
        from . import tratativas
        n = tratativas.semear_exemplos(a.saida.parent / "tratativas.db", mundo, hoje, a.semente)
        print(f"{n} tratativas de exemplo em {a.saida.parent / 'tratativas.db'}")


if __name__ == "__main__":
    main()
