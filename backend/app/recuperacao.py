"""
Curva de recuperação: de cada R$ 100 que vencem e não são pagos, quanto volta e em quanto tempo.

É uma análise de sobrevivência (estimador de Kaplan-Meier), a mesma técnica usada para
medir tempo até um evento em medicina e engenharia. Aqui o "evento" é o pagamento e o
tempo é contado em dias desde o vencimento.

Dois cuidados que uma conta simples ("% pagos") não teria:
- Censura: um título que venceu há 10 dias e continua aberto não é "não pago"; só não
  sabemos ainda. Ele conta enquanto está sob observação e depois sai da conta.
- Entrada tardia: um título que já estava com 40 dias de atraso na primeira cópia do
  histórico só entra na conta a partir do dia 40 (não sabemos o que houve antes).

A curva é ponderada por valor: mostra reais, não quantidade de títulos.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from .serie import Serie

HORIZONTE = 120      # até quantos dias de atraso a curva vai
MIN_EM_RISCO = 15    # com menos títulos que isso sob observação, a curva para (pouca informação)


def duracoes(s: Serie, hoje: date, dias_inadimplente: int = 1) -> pd.DataFrame:
    """Uma linha por título que ficou vencido sob observação: entrada, saída e se foi pago."""
    prim = s.primeira[s.primeira["FG_STATUS"] == "A"].set_index("K")
    ev = s.eventos.drop_duplicates("K").set_index("K")
    df = prim[["DT_VENCIMENTO", "VR_TITULO", "PRIMEIRA", "CD_ENTIDADE"]].join(ev[["DATA", "PARA"]], how="left")
    venc = df["DT_VENCIMENTO"]
    entrada = (pd.to_datetime(df["PRIMEIRA"]) - venc).dt.days.clip(lower=0)
    fim = pd.to_datetime(df["DATA"]).fillna(pd.Timestamp(hoje))
    saida = (fim - venc).dt.days
    df = df.assign(ENTRADA=entrada, SAIDA=saida, PAGO=df["PARA"].eq("Q"))
    # pago em dia (ou antes) não entra: a curva é sobre o que venceu sem pagamento
    df = df[df["SAIDA"] >= dias_inadimplente]
    return df[df["SAIDA"] > df["ENTRADA"]]


def kaplan_meier(d: pd.DataFrame, horizonte: int = HORIZONTE) -> pd.DataFrame:
    """S(t) = fração do valor vencido que AINDA está em aberto t dias depois do vencimento."""
    t = np.arange(1, horizonte + 1)
    entrada, saida = d["ENTRADA"].to_numpy(), d["SAIDA"].to_numpy()
    peso, pago = d["VR_TITULO"].to_numpy(), d["PAGO"].to_numpy()
    # em risco no dia t: entrou antes de t e ainda não tinha saído
    em_risco = (entrada[None, :] < t[:, None]) & (saida[None, :] >= t[:, None])
    n_valor = (em_risco * peso).sum(axis=1)
    n_titulos = em_risco.sum(axis=1)
    pagos = ((saida[None, :] == t[:, None]) & pago[None, :]) * peso
    d_valor = pagos.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        risco_dia = np.where(n_valor > 0, d_valor / n_valor, 0.0)
    sobrevive = np.cumprod(1 - risco_dia)
    curva = pd.DataFrame({"dia": t, "em_aberto": sobrevive, "titulos_em_risco": n_titulos})
    ok = curva["titulos_em_risco"] >= MIN_EM_RISCO
    if not ok.any():
        return curva.iloc[0:0]
    return curva.iloc[: int(np.argmin(ok.to_numpy())) if not ok.all() else len(curva)]


def curva(s: Serie, hoje: date) -> dict:
    """Curva pronta para o painel, com os marcos de 7, 15, 30 e 60 dias."""
    d = duracoes(s, hoje)
    km = kaplan_meier(d)
    if km.empty:
        return {"pontos": [], "marcos": [], "titulos": int(len(d)), "dias_observados": s.dias}
    pontos = [{"dia": 0, "recuperado": 0.0}] + [
        {"dia": int(r.dia), "recuperado": round(float(1 - r.em_aberto), 4)} for r in km.itertuples()]
    marcos = [{"dia": m, "recuperado": round(float(1 - km.loc[km["dia"] == m, "em_aberto"].iloc[0]), 4)}
              for m in (7, 15, 30, 60, 90) if m in set(km["dia"])]
    return {"pontos": pontos, "marcos": marcos, "titulos": int(len(d)), "dias_observados": s.dias}


class Recuperacao:
    """Probabilidade de um título vencido ser pago nos próximos `h` dias, dado o atraso atual."""

    def __init__(self, s: Serie, hoje: date):
        km = kaplan_meier(duracoes(s, hoje))
        self.ok = not km.empty
        self._s = np.concatenate([[1.0], km["em_aberto"].to_numpy()]) if self.ok else np.array([1.0])
        # depois do fim da curva, supõe o mesmo ritmo médio dos últimos 15 dias observados
        if self.ok and len(self._s) > 16:
            self._taxa_final = max(1 - (self._s[-1] / self._s[-16]) ** (1 / 15), 0.001)
        else:
            self._taxa_final = 0.01

    def _S(self, t: np.ndarray) -> np.ndarray:
        t = np.maximum(np.asarray(t, dtype=float), 0)
        ultimo = len(self._s) - 1
        dentro = self._s[np.minimum(t, ultimo).astype(int)]
        alem = np.maximum(t - ultimo, 0)
        return dentro * (1 - self._taxa_final) ** alem

    def prob_pagar(self, atraso, horizonte: int = 30) -> np.ndarray:
        """P(pagar até `atraso + horizonte` | ainda aberto com `atraso` dias)."""
        atraso = np.asarray(atraso, dtype=float)
        s0 = self._S(atraso)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(s0 > 0, 1 - self._S(atraso + horizonte) / s0, 0.0)
