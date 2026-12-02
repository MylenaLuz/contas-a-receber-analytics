"""
Previsão de entrada de caixa: quanto deve entrar de verdade nos próximos dias.

Duas partes, cada uma com o seu modelo:
- títulos que ainda vão vencer: valor × chance de serem pagos (1 − score de risco);
- títulos já vencidos: valor × chance de serem recuperados no período, pela curva
  de recuperação (Kaplan-Meier), dado o atraso que cada um já tem.

A faixa (p10–p90) vem de simulação: sorteamos 4.000 vezes quais títulos são pagos e
olhamos a distribuição do total. Supõe que os títulos são independentes entre si,
o que subestima um pouco a incerteza quando um cliente grande concentra muitos títulos.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from . import risco
from .recuperacao import Recuperacao
from .regras import Parametros

SIMULACOES = 4000


def _faixa(valores: np.ndarray, probs: np.ndarray, semente: int = 7) -> tuple[float, float]:
    if len(valores) == 0:
        return 0.0, 0.0
    rng = np.random.default_rng(semente)
    totais = np.zeros(SIMULACOES)
    for ini in range(0, len(valores), 2000):  # em blocos, para não estourar memória
        v, pr = valores[ini:ini + 2000], probs[ini:ini + 2000]
        totais += (rng.random((SIMULACOES, len(v))) < pr) @ v
    return float(np.percentile(totais, 10)), float(np.percentile(totais, 90))


def prever(base: pd.DataFrame, ref: date, p: Parametros, modelo: risco.Modelo, rec: Recuperacao,
           horizonte: int = 7) -> dict:
    hoje = pd.Timestamp(ref)
    abertos = base[base["FG_STATUS"] == p.status_aberto]
    a_vencer = abertos[(abertos["DT_VENCIMENTO"] > hoje)
                       & (abertos["DT_VENCIMENTO"] <= hoje + pd.Timedelta(days=horizonte))].copy()
    a_vencer["P"] = 1 - risco.pontuar_titulos(modelo, base, ref, p, a_vencer)
    vencidos = abertos[abertos["DIAS_ATRASO"] >= p.dias_inadimplente].copy()
    vencidos["P"] = rec.prob_pagar(vencidos["DIAS_ATRASO"].to_numpy(), horizonte) if len(vencidos) else []

    v = np.concatenate([a_vencer["VR_TITULO"].to_numpy(), vencidos["VR_TITULO"].to_numpy()])
    pr = np.concatenate([a_vencer["P"].to_numpy(), vencidos["P"].to_numpy()]).astype(float)
    p10, p90 = _faixa(v, pr)

    por_dia = (a_vencer.assign(ESPERADO=a_vencer["VR_TITULO"] * a_vencer["P"])
               .groupby(a_vencer["DT_VENCIMENTO"].dt.date)
               .agg(nominal=("VR_TITULO", "sum"), esperado=("ESPERADO", "sum"), titulos=("VR_TITULO", "size")))
    dias = []
    for i in range(1, horizonte + 1):
        d = (hoje + pd.Timedelta(days=i)).date()
        linha = por_dia.loc[d] if d in por_dia.index else None
        dias.append({"data": d.isoformat(),
                     "nominal": round(float(linha["nominal"]), 2) if linha is not None else 0.0,
                     "esperado": round(float(linha["esperado"]), 2) if linha is not None else 0.0,
                     "titulos": int(linha["titulos"]) if linha is not None else 0})

    # quem mais pesa na diferença entre o que vence e o que deve entrar
    a_vencer["EM_RISCO"] = a_vencer["VR_TITULO"] * (1 - a_vencer["P"])
    em_risco = (a_vencer.groupby(["CD_ENTIDADE", "NM_RAZAOSOC"], as_index=False)
                .agg(valor=("VR_TITULO", "sum"), em_risco=("EM_RISCO", "sum"))
                .sort_values("em_risco", ascending=False).head(8))
    esperado_av = float((a_vencer["VR_TITULO"] * a_vencer["P"]).sum())
    esperado_vc = float((vencidos["VR_TITULO"] * vencidos["P"]).sum()) if len(vencidos) else 0.0
    return {
        "horizonte": horizonte,
        "a_vencer": {"nominal": round(float(a_vencer["VR_TITULO"].sum()), 2), "esperado": round(esperado_av, 2),
                     "titulos": int(len(a_vencer))},
        "recuperacao_vencidos": {"nominal": round(float(vencidos["VR_TITULO"].sum()), 2),
                                 "esperado": round(esperado_vc, 2), "titulos": int(len(vencidos))},
        "total_esperado": round(esperado_av + esperado_vc, 2),
        "faixa_80": [round(p10, 2), round(p90, 2)],
        "por_dia": dias,
        "maiores_riscos": [{"codigo": r.CD_ENTIDADE, "cliente": r.NM_RAZAOSOC, "valor": round(float(r.valor), 2),
                            "em_risco": round(float(r.em_risco), 2)} for r in em_risco.itertuples(index=False)],
        "modelo": modelo.info | {"treinado": modelo.treinado},
    }
