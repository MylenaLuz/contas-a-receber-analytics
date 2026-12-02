"""
"Por que este número mudou?" e a matriz de migração entre faixas de atraso.

Ponte (bridge) de uma lista entre ontem e hoje:
    ontem + entradas − saídas ± mudança de valor = hoje
Cada entrada e saída é explicada pelo que aconteceu com o título no arquivo:
pago, cancelado, sumiu do arquivo, passou do limite de dias... A soma sempre bate
com o total do cartão; um teste garante isso.

Matriz de migração (roll rate): para todo o dinheiro que estava em aberto numa data,
onde ele está hoje? Ainda na mesma faixa, numa faixa pior, ou foi pago.
"""
from __future__ import annotations

import pandas as pd

from .regras import Parametros
from .serie import FAIXAS, faixa_atraso, sem_repetidos

ROTULOS_ENTRADA = {
    "novo": "Título novo no arquivo",
    "passou": "Passou a se enquadrar na regra",
}
ROTULOS_SAIDA = {
    "Q": "Pago",
    "C": "Cancelado",
    "S": "Renegociado (substituído)",
    "SUMIU": "Saiu do arquivo",
    "regra": "Deixou de se enquadrar na regra",
}


def _k(df: pd.DataFrame, chave: list[str]) -> pd.Series:
    k = df[chave[0]].astype(str)
    for c in chave[1:]:
        k = k + "|" + df[c].astype(str)
    return k


def ponte(hoje: pd.DataFrame, ontem: pd.DataFrame, base_hoje: pd.DataFrame, base_ontem: pd.DataFrame,
          chave: list[str], coluna_valor: str = "VR_TITULO") -> dict:
    """Explica a diferença de valor (e de quantidade) da lista entre ontem e hoje."""
    h = hoje.assign(_K=_k(hoje, chave).to_numpy()).drop_duplicates("_K").set_index("_K")
    o = ontem.assign(_K=_k(ontem, chave).to_numpy()).drop_duplicates("_K").set_index("_K")
    no_arquivo_ontem = set(_k(base_ontem, chave))
    bh = sem_repetidos(base_hoje, chave)
    status_hoje = bh.assign(_K=_k(bh, chave).to_numpy()).set_index("_K")["FG_STATUS"]

    entraram = h.loc[h.index.difference(o.index)]
    sairam = o.loc[o.index.difference(h.index)]
    ficaram = h.index.intersection(o.index)

    motivo_ent = pd.Series(["passou" if k in no_arquivo_ontem else "novo" for k in entraram.index],
                           index=entraram.index, dtype=object)
    motivo_sai = status_hoje.reindex(sairam.index).fillna("SUMIU")
    motivo_sai = motivo_sai.where(motivo_sai.isin(["Q", "C", "S", "SUMIU"]), "regra")

    def bloco(df, motivos, rotulos, sinal):
        out = []
        for m, rot in rotulos.items():
            sel = df[motivos == m]
            if len(sel):
                out.append({"motivo": m, "rotulo": rot, "quantidade": int(len(sel)),
                            "valor": round(sinal * float(sel[coluna_valor].sum()), 2)})
        return out

    delta_valor = float(h.loc[ficaram, coluna_valor].sum() - o.loc[ficaram, coluna_valor].sum())
    passos = bloco(entraram, motivo_ent, ROTULOS_ENTRADA, +1) + bloco(sairam, motivo_sai, ROTULOS_SAIDA, -1)
    if abs(delta_valor) >= 0.01:
        passos.append({"motivo": "valor", "rotulo": "Mudança de valor de títulos que continuam",
                       "quantidade": 0, "valor": round(delta_valor, 2)})
    return {
        "ontem": {"quantidade": int(len(o)), "valor": round(float(o[coluna_valor].sum()), 2)},
        "hoje": {"quantidade": int(len(h)), "valor": round(float(h[coluna_valor].sum()), 2)},
        "passos": passos,
        "entraram": int(len(entraram)), "sairam": int(len(sairam)),
    }


DESTINOS = FAIXAS + ["Pago", "Cancelado/renegociado", "Saiu do arquivo"]


def migracao(base_antes: pd.DataFrame, base_hoje: pd.DataFrame, p: Parametros) -> dict:
    """Matriz faixa de antes → situação de hoje, em valor, do que estava em aberto antes."""
    chave = ["CD_EMPRESA", "NR_TITULO"]
    a = sem_repetidos(base_antes)
    a = a[a["FG_STATUS"] == p.status_aberto]
    h = sem_repetidos(base_hoje).set_index(chave)
    a = a.assign(DE=faixa_atraso(a["DIAS_ATRASO"]).to_numpy())
    idx = pd.MultiIndex.from_frame(a[chave])
    status = h["FG_STATUS"].reindex(idx).to_numpy()
    atraso = h["DIAS_ATRASO"].reindex(idx)
    para = faixa_atraso(atraso).to_numpy().astype(object)
    para[pd.isna(status)] = "Saiu do arquivo"
    para[status == "Q"] = "Pago"
    para[pd.Series(status).isin(["C", "S"]).to_numpy()] = "Cancelado/renegociado"
    a = a.assign(PARA=para)
    m = a.pivot_table(index="DE", columns="PARA", values="VR_TITULO", aggfunc="sum", fill_value=0.0)
    m = m.reindex(index=FAIXAS, columns=DESTINOS, fill_value=0.0)
    ordem = {f: i for i, f in enumerate(FAIXAS)}
    piorou = sum(float(m.loc[de, para]) for de in FAIXAS for para in FAIXAS if ordem[para] > ordem[de])
    linhas = []
    for de in FAIXAS:
        total = float(m.loc[de].sum())
        linhas.append({"de": de, "total": round(total, 2),
                       "para": [{"destino": para, "valor": round(float(m.loc[de, para]), 2),
                                 "pct": round(float(m.loc[de, para]) / total, 4) if total else 0.0}
                                for para in DESTINOS]})
    return {"faixas": FAIXAS, "destinos": DESTINOS, "linhas": linhas,
            "piorou": round(piorou, 2), "pago": round(float(m["Pago"].sum()), 2),
            "total": round(float(m.to_numpy().sum()), 2)}
