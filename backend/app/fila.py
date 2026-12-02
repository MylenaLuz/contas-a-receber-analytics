"""
Fila de cobrança do dia: quem ligar primeiro.

Em vez de revisar centenas de títulos, a fila ordena os clientes por

    prioridade = Σ valor vencido × (1 − P(pagar sozinho em 7 dias)) × P(ainda ser recuperado em 90 dias)

- o primeiro fator tira o peso de quem acabou de vencer e costuma pagar sozinho;
- o segundo tira o peso do que já está tão velho que a chance de voltar é baixa
  (esses aparecem marcados como candidatos a cobrança externa).
As duas probabilidades vêm da curva de recuperação, pelo atraso de cada título.

Quem tem promessa pendente ou foi contatado nos últimos 2 dias sai da fila (fica em
"aguardando"). Promessa quebrada volta para a fila com prioridade 50% maior.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from .recuperacao import Recuperacao
from .regras import Parametros

PESO_PROMESSA_QUEBRADA = 1.5
DIAS_SEM_INSISTIR = 2


def montar(base: pd.DataFrame, ref: date, p: Parametros, rec: Recuperacao, scores: pd.DataFrame | None,
           resumo_trat: pd.DataFrame, limite: int = 40) -> dict:
    venc = base[(base["FG_STATUS"] == p.status_aberto) & (base["DIAS_ATRASO"] >= p.dias_inadimplente)].copy()
    if venc.empty:
        return {"fila": [], "aguardando": [], "total_clientes": 0}
    atraso = venc["DIAS_ATRASO"].to_numpy()
    venc["P7"] = rec.prob_pagar(atraso, 7)
    venc["P90"] = rec.prob_pagar(atraso, 90)
    venc["PRIOR"] = venc["VR_TITULO"] * (1 - venc["P7"]) * venc["P90"]
    venc["REC30"] = venc["VR_TITULO"] * rec.prob_pagar(atraso, 30)
    g = venc.groupby(["CD_ENTIDADE", "NM_RAZAOSOC", "DS_REGIAO"], as_index=False).agg(
        vencido=("VR_TITULO", "sum"), titulos=("VR_TITULO", "size"), maior_atraso=("DIAS_ATRASO", "max"),
        menor_atraso=("DIAS_ATRASO", "min"), prioridade=("PRIOR", "sum"), recuperavel_30d=("REC30", "sum"),
        p90=("P90", "min"))

    t = resumo_trat.reindex(g["CD_ENTIDADE"])
    t.index = g.index
    quebrada = t["promessa_quebrada"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    g["prioridade"] = g["prioridade"] * np.where(quebrada, PESO_PROMESSA_QUEBRADA, 1.0)
    dias_desde = (pd.Timestamp(ref) - pd.to_datetime(t["ultimo_contato"])).dt.days
    recente = dias_desde.lt(DIAS_SEM_INSISTIR).fillna(False).to_numpy(dtype=bool)
    pendente = t["promessa_pendente"].notna().to_numpy()

    out_fila, out_aguardando = [], []
    for i in g.sort_values("prioridade", ascending=False).index:
        r = g.loc[i]
        motivos = []
        if quebrada[i]:
            motivos.append("promessa quebrada")
        if r.menor_atraso <= 7 and r.maior_atraso <= 7:
            motivos.append("começou a atrasar esta semana")
        if r.maior_atraso > 90 and r.p90 < 0.15:
            motivos.append("avaliar cobrança externa")
        nota = None
        if scores is not None and r.CD_ENTIDADE in scores.index:
            nota = scores.loc[r.CD_ENTIDADE, "nota"]
        item = {
            "codigo": r.CD_ENTIDADE, "cliente": r.NM_RAZAOSOC, "regiao": r.DS_REGIAO,
            "vencido": round(float(r.vencido), 2), "titulos": int(r.titulos), "maior_atraso": int(r.maior_atraso),
            "prioridade": round(float(r.prioridade), 2), "recuperavel_30d": round(float(r.recuperavel_30d), 2),
            "nota": nota, "motivos": motivos,
            "ultimo_contato": None if pd.isna(t.loc[i, "ultimo_contato"]) else t.loc[i, "ultimo_contato"],
            "promessa_pendente": None if not pendente[i] else t.loc[i, "promessa_pendente"],
            "taxa_cumprimento": None if pd.isna(t.loc[i, "taxa_cumprimento"]) else
            float(t.loc[i, "taxa_cumprimento"]),
        }
        if pendente[i]:
            item["situacao"] = "aguardando promessa"
            out_aguardando.append(item)
        elif recente[i]:
            item["situacao"] = "contatado recentemente"
            out_aguardando.append(item)
        else:
            item["situacao"] = "cobrar"
            out_fila.append(item)
    return {"fila": out_fila[:limite], "aguardando": out_aguardando, "total_clientes": int(len(g)),
            "total_na_fila": len(out_fila)}
