"""
Gera uma base FICTÍCIA de títulos a receber, no mesmo formato de um
consolidado diário exportado de ERP (CSV separado por ponto e vírgula,
datas dd/mm/aaaa, valores com vírgula decimal).

Nenhum dado é real: empresas, clientes, documentos e valores são criados
aqui com uma semente fixa, para que o resultado seja sempre o mesmo.

Uso:
    python -m app.gerar_dados                 # grava data/titulos.csv
    python -m app.gerar_dados --clientes 800  # base menor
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


def gerar(n_clientes: int = 1500, dias_historico: int = 240, corte_vencimento: int = 100,
          data_ref: date | None = None, semente: int = 42) -> pd.DataFrame:
    """Devolve um DataFrame com as colunas do consolidado, já como texto formatado."""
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
        "risco": np.where(rng.random(n_clientes) < 0.12, rng.beta(2, 6, n_clientes), 0.002),
    })
    clientes.loc[rng.random(n_clientes) < 0.02, "DS_REGIAO"] = "NAO ATRIBUIDO"

    linhas: list[dict] = []
    nr_doc = 300_000
    pesos = np.array([p for _, p in CONDICOES])
    pesos = pesos / pesos.sum()

    for cli in clientes.itertuples(index=False):
        n_vendas = rng.poisson(cli.freq_mes * dias_historico / 30)
        for _ in range(n_vendas):
            nr_doc += 1
            empresa = int(rng.choice(EMPRESAS))
            emissao = inicio + timedelta(days=int(rng.integers(0, dias_historico + 1)))
            if emissao > data_ref:
                continue
            valor = round(float(cli.ticket * rng.lognormal(0, 0.5)), 2)
            dias = CONDICOES[rng.choice(len(CONDICOES), p=pesos)][0]
            tipo = "CT" if dias == [0] or rng.random() < 0.45 else "BO"
            local = int(rng.choice(LOCAIS_CARTEIRA if tipo == "CT" else LOCAIS_BOLETO))
            letra = rng.choice(list("ABEN"))

            # entrada em parte das vendas parceladas
            entrada = 0.0
            if len(dias) > 2 and rng.random() < 0.08:
                entrada = round(valor * 0.2, 2)
                linhas.append(_titulo(empresa, emissao, nr_doc, "BO", 30303,
                                      f"BO-{letra}{nr_doc}-EN", emissao, entrada, cli,
                                      "Q" if emissao <= data_ref else "A"))

            # parte das vendas foi renegociada: a proposta original fica como S (substituída)
            renegociada = 1 < len(dias) <= 6 and rng.random() < 0.06
            if renegociada:
                for i, d in enumerate(dias, 1):
                    linhas.append(_titulo(empresa, emissao, nr_doc, "CT", 2,
                                          f"CT-{letra}{nr_doc:08d}-{i:02d}", emissao + timedelta(days=d),
                                          round((valor - entrada) / len(dias), 2), cli, "S"))
                dias = [d + 30 * k for k, d in enumerate(dias)]  # acordo real, mais longo

            cancelada = rng.random() < 0.02
            parcela = round((valor - entrada) / len(dias), 2)
            for i, d in enumerate(dias, 1):
                venc = emissao + timedelta(days=d)
                sufixo = "UN" if len(dias) == 1 else f"{i:02d}"
                prefixo = f"BO-{letra}{nr_doc}" if tipo == "BO" else f"CT-{letra}{nr_doc:08d}"
                if cancelada:
                    status = "C"
                elif venc > data_ref:
                    status = "A"
                else:
                    status = "A" if rng.random() < cli.risco else "Q"
                linhas.append(_titulo(empresa, emissao, nr_doc, tipo, local, f"{prefixo}-{sufixo}",
                                      venc, parcela, cli, status))

    # lançamentos que não são venda (documentos MOV)
    for codigo, nome in PSEUDO_CLIENTES:
        for _ in range(int(rng.integers(15, 40))):
            nr_doc += 1
            emissao = inicio + timedelta(days=int(rng.integers(0, dias_historico + 1)))
            fake = type("C", (), {"NM_RAZAOSOC": nome, "CD_ENTIDADE": codigo, "DS_REGIAO": None})
            valor = round(float(rng.lognormal(1.0, 1.5)) * (5000 if codigo == 900004 else 1), 2)
            linhas.append(_titulo(11, emissao, f"MOV{nr_doc:09d}", "CT", 1, f"CT-MOV{nr_doc:09d}",
                                  emissao, valor, fake, "Q"))

    df = pd.DataFrame(linhas, columns=COLUNAS + ["_venc"])
    # o consolidado só traz títulos que vencem a partir de uma data de corte
    df = df[df["_venc"] >= data_ref - timedelta(days=corte_vencimento)].drop(columns="_venc")
    return df.sample(frac=1, random_state=semente).reset_index(drop=True)


def _titulo(empresa, emissao, doc, tipo, local, titulo, venc, valor, cli, status) -> dict:
    return {
        "CD_EMPRESA": str(empresa),
        "DT_EMISSAO": emissao.strftime("%d/%m/%Y"),
        "NR_DOCUMENTO": str(doc),
        "TP_TITULO": tipo,
        "CD_LOCCOBR": str(local),
        "NR_TITULO": titulo,
        "DT_VENCIMENTO": venc.strftime("%d/%m/%Y"),
        "VR_TITULO": f"{valor:.2f}".replace(".", ","),
        "NM_RAZAOSOC": cli.NM_RAZAOSOC,
        "CD_ENTIDADE": str(cli.CD_ENTIDADE),
        "FG_STATUS": status,
        "DS_REGIAO": cli.DS_REGIAO or "",
        "_venc": venc,
    }


def dia_anterior(df: pd.DataFrame, semente: int = 42) -> tuple[pd.DataFrame, date]:
    """Simula o arquivo que o ERP teria gerado no dia anterior, a partir do de hoje.

    - as vendas emitidas no último dia ainda não existiam;
    - alguns títulos que hoje constam como quitados (Q) ainda estavam em aberto (foram pagos hoje).
    O arquivo resultante tem como data de referência o dia de venda anterior.
    """
    rng = np.random.default_rng(semente + 1)
    emissao = pd.to_datetime(df["DT_EMISSAO"], format="%d/%m/%Y")
    venc = pd.to_datetime(df["DT_VENCIMENTO"], format="%d/%m/%Y")
    ultimo = emissao.max()
    ontem = df[emissao < ultimo].copy()
    e, v = emissao[emissao < ultimo], venc[emissao < ultimo]
    pagos_hoje = ((ontem["FG_STATUS"] == "Q") & (v < ultimo) & (v >= ultimo - pd.Timedelta(days=60))
                  & ~ontem["NR_TITULO"].str.endswith("-EN") & ~ontem["NR_DOCUMENTO"].str.startswith("MOV")
                  & (rng.random(len(ontem)) < 0.03))
    ontem.loc[pagos_hoje, "FG_STATUS"] = "A"
    return ontem, e.max().date()


def main() -> None:
    p = argparse.ArgumentParser(description="Gera a base fictícia de títulos a receber.")
    p.add_argument("--clientes", type=int, default=1500)
    p.add_argument("--saida", type=Path, default=Path(__file__).resolve().parents[2] / "data" / "titulos.csv")
    p.add_argument("--semente", type=int, default=42)
    p.add_argument("--sem-historico", action="store_true",
                   help="não cria o arquivo fictício do dia anterior em data/historico/")
    a = p.parse_args()
    df = gerar(n_clientes=a.clientes, semente=a.semente)
    a.saida.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.saida, sep=";", index=False, encoding="cp1252")
    print(f"{len(df):,} títulos gravados em {a.saida}".replace(",", "."))
    if not a.sem_historico:
        ontem, data_ontem = dia_anterior(df, a.semente)
        pasta = a.saida.parent / "historico"
        pasta.mkdir(exist_ok=True)
        destino = pasta / f"titulos_{data_ontem.isoformat()}.csv"
        ontem.to_csv(destino, sep=";", index=False, encoding="cp1252")
        print(f"Dia anterior fictício ({data_ontem:%d/%m/%Y}) gravado em {destino}")


if __name__ == "__main__":
    main()
