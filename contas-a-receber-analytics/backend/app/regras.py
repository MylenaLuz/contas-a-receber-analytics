"""
Regras de negócio do relatório diário do Contas a Receber.

Cada função recebe a base já tratada (ver `carregar_base`) e os parâmetros,
e devolve um DataFrame. São as mesmas regras que antes eram consultas do
Power Query, agora em pandas: rodam em milissegundos, então mudar um
parâmetro atualiza o painel na hora.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class Parametros:
    """Equivalente à aba Config. Todos ajustáveis pelo painel."""
    status_aberto: str = "A"
    status_ignorados: tuple[str, ...] = ("C", "S")
    dias_boleto: int = 10
    dias_carteira: int = 5
    dias_inadimplente: int = 1
    janela_vendas: int = 90
    prazo_limite: int = 75
    janela_prazo: int = 15
    exclusoes: frozenset[str] = field(default_factory=frozenset)


# ---------------------------------------------------------------- carga

def carregar_base(caminho: str | Path, exclusoes: frozenset[str] = frozenset()) -> tuple[pd.DataFrame, date]:
    """Lê o CSV, converte os tipos, tira as entidades excluídas e calcula os dias de atraso.

    A data de referência é a maior data de emissão do próprio arquivo, e não a data de hoje:
    assim os atrasos valem para o dia em que o arquivo foi gerado.
    """
    df = pd.read_csv(caminho, sep=";", dtype=str, encoding="cp1252", keep_default_na=False)
    df["DT_EMISSAO"] = pd.to_datetime(df["DT_EMISSAO"], format="%d/%m/%Y")
    df["DT_VENCIMENTO"] = pd.to_datetime(df["DT_VENCIMENTO"], format="%d/%m/%Y")
    df["VR_TITULO"] = df["VR_TITULO"].str.replace(".", "", regex=False).str.replace(",", ".").astype(float)
    df["DS_REGIAO"] = df["DS_REGIAO"].replace("", "SEM REGIAO")
    if exclusoes:
        df = df[~df["CD_ENTIDADE"].isin(exclusoes)]
    data_ref = df["DT_EMISSAO"].max().date()
    df["DIAS_ATRASO"] = (pd.Timestamp(data_ref) - df["DT_VENCIMENTO"]).dt.days
    return df.reset_index(drop=True), data_ref


def status_dados(data_ref: date, hoje: date | None = None) -> str:
    """'em dia' se os dados são do dia útil anterior (ou mais novos). Na segunda, vale a sexta."""
    hoje = hoje or date.today()
    anterior = hoje - timedelta(days=1)
    while anterior.weekday() >= 5:
        anterior -= timedelta(days=1)
    return "em dia" if data_ref >= anterior else "desatualizado"


# ---------------------------------------------------------------- conferências

def boletos(base: pd.DataFrame, p: Parametros) -> pd.DataFrame:
    """Boletos em aberto vencidos há mais de `dias_boleto` dias, com faixa de atraso."""
    df = base[(base["TP_TITULO"] == "BO") & (base["FG_STATUS"] == p.status_aberto)
              & (base["DIAS_ATRASO"] > p.dias_boleto)].copy()
    df["FAIXA"] = pd.cut(df["DIAS_ATRASO"], [-1, 30, 60, 90, float("inf")],
                         labels=["Até 30 dias", "31 a 60 dias", "61 a 90 dias", "Mais de 90 dias"])
    return df.sort_values("DIAS_ATRASO", ascending=False)


def carteiras(base: pd.DataFrame, p: Parametros) -> pd.DataFrame:
    """Carteiras em aberto vencidas há mais de `dias_carteira` dias."""
    df = base[(base["TP_TITULO"] == "CT") & (base["FG_STATUS"] == p.status_aberto)
              & (base["DIAS_ATRASO"] > p.dias_carteira)]
    return df.sort_values("DIAS_ATRASO", ascending=False)


def vencidos(base: pd.DataFrame, p: Parametros) -> pd.DataFrame:
    """Todos os títulos em aberto com pelo menos `dias_inadimplente` dias de atraso."""
    df = base[(base["FG_STATUS"] == p.status_aberto) & (base["DIAS_ATRASO"] >= p.dias_inadimplente)]
    return df.sort_values("DIAS_ATRASO", ascending=False)


def inadimplentes(base: pd.DataFrame, p: Parametros) -> pd.DataFrame:
    """Um cliente por linha: quantos títulos vencidos, quanto deve e o maior atraso."""
    v = vencidos(base, p)
    df = (v.groupby(["CD_ENTIDADE", "NM_RAZAOSOC", "DS_REGIAO"], as_index=False)
            .agg(TITULOS_VENCIDOS=("NR_TITULO", "size"), VALOR_VENCIDO=("VR_TITULO", "sum"),
                 MAIOR_ATRASO=("DIAS_ATRASO", "max")))
    return df.sort_values("VALOR_VENCIDO", ascending=False).reset_index(drop=True)


def liberacao(base: pd.DataFrame, data_ref: date, p: Parametros) -> pd.DataFrame:
    """Vendas dos últimos `janela_vendas` dias para clientes que estão devendo."""
    ref = pd.Timestamp(data_ref)
    df = base[~base["FG_STATUS"].isin(p.status_ignorados)
              & (base["DT_EMISSAO"] >= ref - pd.Timedelta(days=p.janela_vendas))
              & (base["DT_EMISSAO"] <= ref)]
    divida = inadimplentes(base, p)[["CD_ENTIDADE", "TITULOS_VENCIDOS", "VALOR_VENCIDO", "MAIOR_ATRASO"]]
    df = df.merge(divida, on="CD_ENTIDADE", how="inner")  # inner: só quem está na lista de devedores
    return df.sort_values(["VALOR_VENCIDO", "DT_EMISSAO"], ascending=False)


def prazo_medio(base: pd.DataFrame, data_ref: date, p: Parametros) -> pd.DataFrame:
    """Vendas recentes cujo prazo médio passa do limite.

    - Ignora a proposta substituída (S): vale o acordo real do mesmo documento.
    - A entrada (título -EN ou que vence no dia da compra) não entra na média.
    - Prazo médio = média dos dias entre a compra e o vencimento de cada parcela.
    """
    ref = pd.Timestamp(data_ref)
    df = base[~base["FG_STATUS"].isin(p.status_ignorados)].copy()
    df["ENTRADA"] = df["NR_TITULO"].str.endswith("-EN") | (df["DT_VENCIMENTO"] <= df["DT_EMISSAO"])
    df["PRAZO_DIAS"] = (df["DT_VENCIMENTO"] - df["DT_EMISSAO"]).dt.days
    df["VALOR_ENTRADA"] = df["VR_TITULO"].where(df["ENTRADA"], 0.0)
    parc = df[~df["ENTRADA"]]

    chave = ["CD_EMPRESA", "NR_DOCUMENTO", "CD_ENTIDADE", "NM_RAZAOSOC", "DS_REGIAO"]
    geral = df.groupby(chave, as_index=False).agg(
        EMISSAO=("DT_EMISSAO", "max"), VALOR_TOTAL=("VR_TITULO", "sum"), VALOR_ENTRADA=("VALOR_ENTRADA", "sum"))
    parcelas = parc.groupby(chave, as_index=False).agg(
        PARCELAS=("NR_TITULO", "size"), PRIMEIRO_VENC=("DT_VENCIMENTO", "min"),
        ULTIMO_VENC=("DT_VENCIMENTO", "max"), PRAZO_MEDIO=("PRAZO_DIAS", "mean"))
    out = geral.merge(parcelas, on=chave, how="inner")  # venda só à vista não tem prazo médio
    out = out[(out["PRAZO_MEDIO"] > p.prazo_limite)
              & (out["EMISSAO"] >= ref - pd.Timedelta(days=p.janela_prazo)) & (out["EMISSAO"] <= ref)]
    out["PRAZO_MEDIO"] = out["PRAZO_MEDIO"].round(0).astype(int)
    return out.sort_values("PRAZO_MEDIO", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------- novos desde ontem

# o que identifica uma linha em cada lista (para saber se ela já estava lá ontem)
CHAVES = {
    "boletos": ["CD_EMPRESA", "NR_TITULO"],
    "carteiras": ["CD_EMPRESA", "NR_TITULO"],
    "liberacao": ["CD_EMPRESA", "NR_TITULO"],
    "prazo_medio": ["CD_EMPRESA", "NR_DOCUMENTO"],
    "inadimplentes": ["CD_ENTIDADE"],
}


def marcar_novos(atual: pd.DataFrame, anterior: pd.DataFrame | None, nome: str) -> pd.DataFrame:
    """Coluna NOVO = a linha está na lista de hoje e não estava na do dia anterior.

    Ontem é calculado com as MESMAS regras sobre o arquivo de ontem. Então "novo"
    inclui tanto uma venda nova quanto um boleto antigo que hoje passou do limite.
    Sem arquivo de ontem, ninguém é marcado.
    """
    atual = atual.copy()
    if anterior is None:
        atual["NOVO"] = False
        return atual
    chave = CHAVES[nome]
    ja_estavam = pd.MultiIndex.from_frame(anterior[chave])
    atual["NOVO"] = ~pd.MultiIndex.from_frame(atual[chave]).isin(ja_estavam)
    return atual


# ---------------------------------------------------------------- página do cliente

def ficha_cliente(base: pd.DataFrame, data_ref: date, codigo: str, p: Parametros) -> dict | None:
    """Tudo sobre um cliente: o que está em aberto, o que venceu e o que comprou."""
    df = base[base["CD_ENTIDADE"] == codigo]
    if df.empty:
        return None
    ref = pd.Timestamp(data_ref)
    validos = df[~df["FG_STATUS"].isin(p.status_ignorados)]
    abertos = validos[validos["FG_STATUS"] == p.status_aberto].sort_values("DT_VENCIMENTO")
    vencidos_ = abertos[abertos["DIAS_ATRASO"] >= p.dias_inadimplente]
    a_vencer = abertos[abertos["DIAS_ATRASO"] < p.dias_inadimplente]
    recentes = validos[validos["DT_EMISSAO"] >= ref - pd.Timedelta(days=p.janela_vendas)]

    compras = (df.groupby(["CD_EMPRESA", "NR_DOCUMENTO"], as_index=False)
                 .agg(EMISSAO=("DT_EMISSAO", "max"), PARCELAS=("NR_TITULO", "size"),
                      VALOR=("VR_TITULO", "sum"), STATUS=("FG_STATUS", lambda s: "".join(sorted(set(s))))))
    # uma venda renegociada tem as parcelas S (antigas) e as novas: conta só as válidas
    validas = (validos.groupby(["CD_EMPRESA", "NR_DOCUMENTO"], as_index=False)
                      .agg(PARCELAS=("NR_TITULO", "size"), VALOR=("VR_TITULO", "sum")))
    compras = compras.drop(columns=["PARCELAS", "VALOR"]).merge(validas, on=["CD_EMPRESA", "NR_DOCUMENTO"], how="left")
    compras["SITUACAO"] = compras["STATUS"].map(_situacao_venda)
    compras = compras.fillna({"PARCELAS": 0, "VALOR": 0}).sort_values("EMISSAO", ascending=False).head(30)

    def linhas_titulos(t: pd.DataFrame) -> list[dict]:
        return [{"empresa": r.CD_EMPRESA, "titulo": r.NR_TITULO, "tipo": r.TP_TITULO,
                 "emissao": r.DT_EMISSAO.date().isoformat(), "vencimento": r.DT_VENCIMENTO.date().isoformat(),
                 "atraso": int(r.DIAS_ATRASO), "valor": round(float(r.VR_TITULO), 2),
                 "vencido": bool(r.DIAS_ATRASO >= p.dias_inadimplente)}
                for r in t.itertuples(index=False)]

    primeira = df.iloc[0]
    return {
        "cliente": {"codigo": codigo, "nome": primeira["NM_RAZAOSOC"], "regiao": primeira["DS_REGIAO"]},
        "resumo": {
            "em_aberto": round(float(abertos["VR_TITULO"].sum()), 2),
            "vencido": round(float(vencidos_["VR_TITULO"].sum()), 2),
            "a_vencer": round(float(a_vencer["VR_TITULO"].sum()), 2),
            "titulos_vencidos": int(len(vencidos_)),
            "maior_atraso": int(vencidos_["DIAS_ATRASO"].max()) if len(vencidos_) else 0,
            "comprado_janela": round(float(recentes["VR_TITULO"].sum()), 2),
            "ultima_compra": df["DT_EMISSAO"].max().date().isoformat(),
        },
        "abertos": linhas_titulos(abertos),
        "compras": [{"empresa": r.CD_EMPRESA, "documento": r.NR_DOCUMENTO, "emissao": r.EMISSAO.date().isoformat(),
                     "parcelas": int(r.PARCELAS), "valor": round(float(r.VALOR), 2), "situacao": r.SITUACAO}
                    for r in compras.itertuples(index=False)],
    }


def _situacao_venda(status: str) -> str:
    s = set(status) - {"S"}
    if not s or s == {"C"}:
        return "Cancelada"
    if "A" in s:
        return "Em aberto"
    return "Quitada"


# ---------------------------------------------------------------- resumos para o painel

def cartao(df: pd.DataFrame, coluna_valor: str = "VR_TITULO", com_anterior: bool = False) -> dict:
    """Quantidade, clientes sem repetir, valor total e quantos são novos desde ontem."""
    return {
        "quantidade": int(len(df)),
        "clientes": int(df["CD_ENTIDADE"].nunique()),
        "valor": round(float(df[coluna_valor].sum()), 2),
        "novos": int(df["NOVO"].sum()) if com_anterior and "NOVO" in df else None,
    }


def faixas_boletos(df_boletos: pd.DataFrame) -> list[dict]:
    g = (df_boletos.groupby("FAIXA", observed=False)["VR_TITULO"]
         .agg(qtd="size", total="sum").reset_index())
    return [{"faixa": str(r.FAIXA), "quantidade": int(r.qtd), "valor": round(float(r.total), 2)}
            for r in g.itertuples(index=False)]


def top_devedores(df_inad: pd.DataFrame, n: int = 10) -> list[dict]:
    return [{"codigo": r.CD_ENTIDADE, "cliente": r.NM_RAZAOSOC, "valor": round(float(r.VALOR_VENCIDO), 2),
             "titulos": int(r.TITULOS_VENCIDOS), "maior_atraso": int(r.MAIOR_ATRASO)}
            for r in df_inad.head(n).itertuples(index=False)]
