"""
Série histórica: o que aconteceu dia a dia, montado a partir das cópias diárias.

O CSV do ERP não tem data de pagamento. Mas como guardamos uma cópia por dia,
dá para descobrir: o título estava em aberto (A) numa cópia e quitado (Q) na
seguinte, então foi pago entre as duas. Comparando cada cópia com a anterior,
montamos uma tabela de EVENTOS (pagou, cancelou, foi renegociado, sumiu do
arquivo) que alimenta a curva de recuperação, o modelo de risco e os insights.

As métricas diárias usam sempre os parâmetros PADRÃO das regras. Se o usuário
mexer na lateral do painel, a linha de base histórica continua comparável.
"""
from __future__ import annotations

import hashlib
import pickle
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import regras
from .regras import Parametros

FAIXAS = ["A vencer", "1 a 30", "31 a 60", "61 a 90", "Mais de 90"]
_LIMITES = [-np.inf, 0, 30, 60, 90, np.inf]  # DIAS_ATRASO <= 0 = ainda não venceu


def faixa_atraso(dias: pd.Series) -> pd.Series:
    """Faixa de atraso de cada título em aberto (mesmas faixas da matriz de migração)."""
    return pd.cut(dias, _LIMITES, labels=FAIXAS, right=True).astype(str)


def chave(df: pd.DataFrame) -> pd.Series:
    """Empresa + título identifica uma parcela (o mesmo número pode existir em duas filiais)."""
    return df["CD_EMPRESA"] + "|" + df["NR_TITULO"]


_PRIORIDADE_STATUS = {"A": 0, "Q": 1, "C": 2, "S": 3}


def sem_repetidos(base: pd.DataFrame, colunas: list[str] | None = None) -> pd.DataFrame:
    """Uma linha por empresa + título.

    Numa renegociação, a parcela antiga (S) e a do acordo novo podem ter o mesmo número.
    Fica a que vale: em aberto ou quitada antes de cancelada ou substituída.
    """
    colunas = colunas or ["CD_EMPRESA", "NR_TITULO"]
    ordem = base["FG_STATUS"].map(_PRIORIDADE_STATUS).fillna(9)
    return base.assign(_O=ordem).sort_values("_O", kind="stable").drop_duplicates(colunas).drop(columns="_O")


@dataclass
class Serie:
    datas: list[date]
    metricas: pd.DataFrame        # uma linha por dia (índice = data)
    eventos: pd.DataFrame         # um título que estava em aberto e mudou de situação
    primeira: pd.DataFrame        # como cada título apareceu pela primeira vez
    cliente_dia: pd.DataFrame     # vencido e em aberto por cliente e dia

    @property
    def dias(self) -> int:
        return len(self.datas)

    def pagamentos(self) -> pd.DataFrame:
        return self.eventos[self.eventos["PARA"] == "Q"]


def _metricas_do_dia(base: pd.DataFrame, ref: date, p: Parametros) -> dict:
    abertos = base[base["FG_STATUS"] == p.status_aberto]
    venc = abertos[abertos["DIAS_ATRASO"] >= p.dias_inadimplente]
    bol = regras.boletos(base, p)
    car = regras.carteiras(base, p)
    proximos = abertos[(abertos["DIAS_ATRASO"] < 0) & (abertos["DIAS_ATRASO"] >= -7)]
    faixas = abertos.groupby(faixa_atraso(abertos["DIAS_ATRASO"]))["VR_TITULO"].sum()
    return {
        "linhas": len(base),
        "valor_arquivo": float(base["VR_TITULO"].sum()),
        "em_aberto": float(abertos["VR_TITULO"].sum()),
        "vencido": float(venc["VR_TITULO"].sum()),
        "vencido_qtd": len(venc),
        "inadimplentes": int(venc["CD_ENTIDADE"].nunique()),
        "boletos_qtd": len(bol), "boletos_valor": float(bol["VR_TITULO"].sum()),
        "carteiras_qtd": len(car), "carteiras_valor": float(car["VR_TITULO"].sum()),
        "liberacao_qtd": len(regras.liberacao(base, ref, p)),
        "prazo_qtd": len(regras.prazo_medio(base, ref, p)),
        "a_vencer_7d": float(proximos["VR_TITULO"].sum()),
        **{f"faixa_{f}": float(faixas.get(f, 0.0)) for f in FAIXAS},
    }


_COLS_ESTADO = ["K", "CD_EMPRESA", "NR_TITULO", "NR_DOCUMENTO", "TP_TITULO", "CD_ENTIDADE",
                "DT_VENCIMENTO", "VR_TITULO", "FG_STATUS"]


def _resumir_copia(caminho: Path, p: Parametros) -> tuple[date, dict, pd.DataFrame, pd.DataFrame]:
    """O que a série precisa de uma cópia: data, métricas, situação de cada título e saldo por cliente."""
    base, ref = regras.carregar_base(caminho, p.exclusoes)
    m = _metricas_do_dia(base, ref, p)
    base = sem_repetidos(base)
    base["K"] = chave(base)
    estado = base[_COLS_ESTADO].set_index("K", drop=False)
    abertos = base[base["FG_STATUS"] == p.status_aberto]
    g = abertos.assign(V=abertos["VR_TITULO"].where(abertos["DIAS_ATRASO"] >= p.dias_inadimplente, 0.0))
    g = g.groupby("CD_ENTIDADE").agg(em_aberto=("VR_TITULO", "sum"), vencido=("V", "sum")).reset_index()
    return ref, m, estado, g


def _resumir_com_cache(caminho: Path, p: Parametros, pasta_cache: Path | None):
    """Cada cópia é resumida uma vez só e o resumo fica em disco: as cópias antigas não mudam."""
    if pasta_cache is None:
        return _resumir_copia(caminho, p)
    st = caminho.stat()
    assinatura = hashlib.sha1(f"{caminho.name}|{st.st_mtime_ns}|{st.st_size}|{sorted(p.exclusoes)}|v2".encode())
    arq = pasta_cache / f"{caminho.stem}.{assinatura.hexdigest()[:12]}.pkl"
    if arq.exists():
        with open(arq, "rb") as f:  # arquivo gerado por este mesmo programa
            return pickle.load(f)
    resumo = _resumir_copia(caminho, p)
    pasta_cache.mkdir(parents=True, exist_ok=True)
    for velho in pasta_cache.glob(f"{caminho.stem}.*.pkl"):
        velho.unlink(missing_ok=True)
    with open(arq, "wb") as f:
        pickle.dump(resumo, f)
    return resumo


def montar(copias: list[tuple[date, Path]], exclusoes: frozenset[str] = frozenset(),
           pasta_cache: Path | None = None) -> Serie:
    """Lê as cópias em ordem e monta a série. `copias` = [(data, caminho)], de qualquer ordem."""
    p = Parametros(exclusoes=exclusoes)
    if pasta_cache is not None and pasta_cache.exists():  # resumos de cópias que já foram apagadas
        vivas = {Path(c).stem for _, c in copias}
        for arq in pasta_cache.glob("*.pkl"):
            if arq.name.split(".")[0] not in vivas:
                arq.unlink(missing_ok=True)
    linhas_metricas, eventos, primeiras, por_cliente = [], [], [], []
    anterior: pd.DataFrame | None = None
    datas: list[date] = []
    for _, caminho in sorted(copias):
        ref, m, estado, g = _resumir_com_cache(Path(caminho), p, pasta_cache)
        m = dict(m)
        datas.append(ref)
        if anterior is None:
            primeiras.append(estado.assign(PRIMEIRA=ref))
            m["recebido"] = m["virou_vencido"] = np.nan
        else:
            novos = estado.index.difference(anterior.index)
            primeiras.append(estado.loc[novos].assign(PRIMEIRA=ref))
            # o que estava em aberto ontem e hoje não está mais em aberto
            aberto_ontem = anterior[anterior["FG_STATUS"] == p.status_aberto]
            hoje_status = estado["FG_STATUS"].reindex(aberto_ontem.index).fillna("SUMIU")
            mudou = aberto_ontem[hoje_status != p.status_aberto].copy()
            mudou["DE"] = "A"
            mudou["PARA"] = hoje_status[mudou.index]
            mudou["DATA"] = ref
            eventos.append(mudou)
            m["recebido"] = float(mudou.loc[mudou["PARA"] == "Q", "VR_TITULO"].sum())
            # virou vencido hoje: está vencido hoje e não estava vencido (ou não existia) ontem
            venc_hoje = estado[(estado["FG_STATUS"] == p.status_aberto)
                               & ((pd.Timestamp(ref) - estado["DT_VENCIMENTO"]).dt.days >= p.dias_inadimplente)]
            atraso_ontem = (pd.Timestamp(datas[-2]) - anterior["DT_VENCIMENTO"]).dt.days
            venc_ontem = anterior.index[(anterior["FG_STATUS"] == p.status_aberto)
                                        & (atraso_ontem >= p.dias_inadimplente)]
            m["virou_vencido"] = float(venc_hoje.loc[venc_hoje.index.difference(venc_ontem), "VR_TITULO"].sum())
        linhas_metricas.append({"data": ref, **m})
        por_cliente.append(g.assign(data=ref))
        anterior = estado

    vazio_ev = pd.DataFrame(columns=_COLS_ESTADO + ["DE", "PARA", "DATA"])
    return Serie(
        datas=datas,
        metricas=pd.DataFrame(linhas_metricas).set_index("data"),
        eventos=(pd.concat(eventos) if eventos else vazio_ev).reset_index(drop=True),
        primeira=pd.concat(primeiras).reset_index(drop=True),
        cliente_dia=pd.concat(por_cliente).reset_index(drop=True),
    )


# ---------------------------------------------------------------- leituras prontas

def historico_cliente(s: Serie, codigo: str) -> list[dict]:
    """Vencido e em aberto do cliente em cada dia da série (zero nos dias em que não devia nada)."""
    c = s.cliente_dia[s.cliente_dia["CD_ENTIDADE"] == codigo].set_index("data")
    out = []
    for d in s.datas:
        linha = c.loc[d] if d in c.index else None
        out.append({"data": d.isoformat(),
                    "vencido": round(float(linha["vencido"]), 2) if linha is not None else 0.0,
                    "em_aberto": round(float(linha["em_aberto"]), 2) if linha is not None else 0.0})
    return out


def serie_metricas(s: Serie) -> list[dict]:
    """As métricas diárias prontas para o gráfico de evolução."""
    m = s.metricas.reset_index()
    m["data"] = m["data"].map(lambda d: d.isoformat())
    return [{k: (None if isinstance(v, float) and np.isnan(v) else (round(v, 2) if isinstance(v, float) else v))
             for k, v in linha.items()} for linha in m.to_dict(orient="records")]
