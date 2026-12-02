"""
Checagem do arquivo do dia antes de confiar nos números.

Uma exportação quebrada (pela metade, duplicada, de outro dia) gera um painel
"certo" sobre dados errados. Estas verificações comparam o arquivo de hoje com
ele mesmo e com o de ontem, e avisam antes que alguém decida em cima disso.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from . import regras

ORDEM = {"ok": 0, "alerta": 1, "erro": 2}


def _check(id_, titulo, status, detalhe):
    return {"id": id_, "titulo": titulo, "status": status, "detalhe": detalhe}


def _int(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def _pct(v: float) -> str:
    return f"{v:+.1%}".replace(".", ",")


def verificar(base: pd.DataFrame, ref: date, ontem: tuple[pd.DataFrame, date] | None,
              historico_linhas: pd.Series | None = None, hoje: date | None = None) -> dict:
    checks = []

    st = regras.status_dados(ref, hoje)
    checks.append(_check("data", "Data do arquivo", "ok" if st == "em dia" else "alerta",
                         f"Dados de {ref:%d/%m/%Y}" + ("" if st == "em dia" else ": não é do último dia útil")))

    chave = base["CD_EMPRESA"] + "|" + base["NR_TITULO"]
    # a parcela substituída (S) pode repetir o número da parcela do acordo novo: isso é normal
    validos = base["FG_STATUS"] != "S"
    dup = int(chave[validos].duplicated().sum())
    checks.append(_check("duplicados", "Títulos repetidos", "erro" if dup > 0.01 * len(base) else
                         "alerta" if dup else "ok",
                         f"{dup} linhas com empresa + título repetidos" if dup else "Nenhum título repetido"))

    ruins = int((base["VR_TITULO"] <= 0).sum())
    checks.append(_check("valores", "Valores zerados ou negativos", "alerta" if ruins else "ok",
                         f"{ruins} títulos com valor ≤ 0" if ruins else "Todos os valores são positivos"))

    sem_regiao = int((base["DS_REGIAO"].isin(["SEM REGIAO", "NAO ATRIBUIDO"])).sum())
    checks.append(_check("regiao", "Clientes sem região", "alerta" if sem_regiao > 0.05 * len(base) else "ok",
                         f"{sem_regiao} títulos ({sem_regiao / max(len(base), 1):.1%}) sem região definida"
                         .replace(".", ",")))

    if ontem is not None:
        b0, ref0 = ontem
        var = len(base) / max(len(b0), 1) - 1
        # o normal é variar pouco de um dia para o outro; usa o próprio histórico como régua
        limite = 0.05
        if historico_linhas is not None and len(historico_linhas) >= 8:
            mudancas = historico_linhas.pct_change().dropna().iloc[:-1]
            mad = float(np.median(np.abs(mudancas - mudancas.median())))
            limite = max(0.01, float(abs(mudancas.median())) + 6 * 1.4826 * mad)
        checks.append(_check("linhas", "Quantidade de linhas",
                             "erro" if abs(var) > 3 * limite else "alerta" if abs(var) > limite else "ok",
                             f"{_int(len(base))} linhas ({_pct(var)} vs {ref0:%d/%m})"))

        k0 = b0["CD_EMPRESA"] + "|" + b0["NR_TITULO"]
        corte = base["DT_VENCIMENTO"].min()
        sumiram = b0[~k0.isin(set(chave)) & (b0["DT_VENCIMENTO"] >= corte)]
        pct = len(sumiram) / max(len(b0), 1)
        checks.append(_check("sumiram", "Títulos que sumiram do arquivo",
                             "erro" if pct > 0.05 else "alerta" if pct > 0.005 else "ok",
                             f"{len(sumiram)} títulos de {ref0:%d/%m} não estão no arquivo de hoje"
                             + (f" (R$ {_int(sumiram['VR_TITULO'].sum())})" if len(sumiram) else "")))

        aberto0 = b0[b0["FG_STATUS"] == "A"]["VR_TITULO"].sum()
        aberto1 = base[base["FG_STATUS"] == "A"]["VR_TITULO"].sum()
        var_ab = aberto1 / aberto0 - 1 if aberto0 else 0.0
        checks.append(_check("em_aberto", "Total em aberto",
                             "alerta" if abs(var_ab) > 0.15 else "ok",
                             f"{_pct(var_ab)} em relação a {ref0:%d/%m}"))
    else:
        checks.append(_check("linhas", "Comparação com ontem", "alerta",
                             "Sem arquivo do dia anterior: não dá para comparar"))

    pior = max((c["status"] for c in checks), key=ORDEM.get)
    return {"status": pior, "checks": checks}
