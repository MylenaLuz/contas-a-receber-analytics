"""
Score de risco: a chance de um título ainda estar em aberto 15 dias depois de vencer.

Modelo: regressão logística, escrita aqui mesmo com numpy (Newton-Raphson com
regularização L2). Foi escolhida de propósito no lugar de algo mais "potente":
- cada variável tem um peso que dá para mostrar e explicar ("o que mais pesou");
- com alguns milhares de títulos, ela é tão boa quanto modelos mais complexos;
- não precisa de nenhuma biblioteca de machine learning.

Treino sem olhar o futuro (validação temporal):
- tiramos as variáveis do cliente da cópia de ~30 dias atrás (t0);
- o alvo é o que aconteceu DEPOIS: dos títulos que ainda iam vencer em t0, quais
  continuavam em aberto hoje, com 15 dias ou mais de atraso;
- 25% dos clientes ficam de fora do treino e servem para medir a qualidade (AUC).
Para pontuar hoje, as mesmas variáveis são calculadas sobre o arquivo de hoje.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from .regras import Parametros
from .serie import sem_repetidos

DIAS_ALVO = 15  # "atrasou" = ainda aberto com 15+ dias de atraso

VARIAVEIS = {
    "taxa_atraso": "parcelas vencidas que ainda estão em aberto",
    "log_vencido": "valor vencido hoje",
    "maior_atraso": "maior atraso atual",
    "log_relacao": "quantidade de compras (relacionamento)",
    "sem_historico": "cliente sem parcelas vencidas no histórico",
    "boleto": "título em boleto (e não carteira)",
    "log_valor": "valor do título",
    "prazo": "prazo do título",
}
NOTAS = [(0.05, "A"), (0.15, "B"), (0.30, "C"), (0.50, "D"), (1.01, "E")]


def nota(prob: float) -> str:
    return next(n for limite, n in NOTAS if prob < limite)


# ---------------------------------------------------------------- variáveis

def variaveis_cliente(base: pd.DataFrame, ref: date, p: Parametros) -> pd.DataFrame:
    """Uma linha por cliente com o comportamento visível no arquivo do dia `ref`."""
    validos = base[~base["FG_STATUS"].isin(p.status_ignorados)]
    ja_venceram = validos[validos["DIAS_ATRASO"] >= p.dias_inadimplente]
    abertos = validos[validos["FG_STATUS"] == p.status_aberto]
    venc_abertos = abertos[abertos["DIAS_ATRASO"] >= p.dias_inadimplente]
    g = pd.DataFrame(index=pd.Index(validos["CD_ENTIDADE"].unique(), name="CD_ENTIDADE"))
    g["n_venceram"] = ja_venceram.groupby("CD_ENTIDADE").size()
    g["n_abertos_venc"] = venc_abertos.groupby("CD_ENTIDADE").size()
    g["vencido"] = venc_abertos.groupby("CD_ENTIDADE")["VR_TITULO"].sum()
    g["maior"] = venc_abertos.groupby("CD_ENTIDADE")["DIAS_ATRASO"].max()
    g["compras"] = validos.groupby("CD_ENTIDADE")["NR_DOCUMENTO"].nunique()
    g = g.fillna(0)
    return pd.DataFrame({
        "taxa_atraso": np.where(g["n_venceram"] > 0, g["n_abertos_venc"] / g["n_venceram"].clip(lower=1), 0.0),
        "log_vencido": np.log1p(g["vencido"]),
        "maior_atraso": g["maior"].clip(upper=120) / 30,
        "log_relacao": np.log1p(g["compras"]),
        "sem_historico": (g["n_venceram"] == 0).astype(float),
        "_vencido": g["vencido"], "_maior": g["maior"], "_n_venceram": g["n_venceram"],
        "_n_abertos_venc": g["n_abertos_venc"],
    }, index=g.index)


def variaveis_titulo(titulos: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "boleto": (titulos["TP_TITULO"] == "BO").astype(float),
        "log_valor": np.log1p(titulos["VR_TITULO"]),
        "prazo": ((titulos["DT_VENCIMENTO"] - titulos["DT_EMISSAO"]).dt.days.clip(lower=0, upper=400)) / 30,
    }, index=titulos.index)


def _matriz(titulos: pd.DataFrame, cli: pd.DataFrame) -> pd.DataFrame:
    c = cli.reindex(titulos["CD_ENTIDADE"]).fillna({"taxa_atraso": 0, "log_vencido": 0, "maior_atraso": 0,
                                                     "log_relacao": 0, "sem_historico": 1})
    c.index = titulos.index
    return pd.concat([c[[k for k in VARIAVEIS if k in c]], variaveis_titulo(titulos)], axis=1)[list(VARIAVEIS)]


# ---------------------------------------------------------------- regressão logística

def _sigmoide(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def ajustar_logistica(X: np.ndarray, y: np.ndarray, l2: float = 1.0, iteracoes: int = 50) -> np.ndarray:
    """Newton-Raphson (IRLS). Devolve [intercepto, pesos...]. O intercepto não é regularizado."""
    X1 = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(X1.shape[1])
    reg = np.eye(X1.shape[1]) * l2
    reg[0, 0] = 0
    for _ in range(iteracoes):
        prob = _sigmoide(X1 @ w)
        grad = X1.T @ (prob - y) + reg @ w
        hess = (X1 * (prob * (1 - prob))[:, None]).T @ X1 + reg
        passo = np.linalg.solve(hess, grad)
        w -= passo
        if np.abs(passo).max() < 1e-8:
            break
    return w


def auc(y: np.ndarray, score: np.ndarray) -> float:
    """Área sob a curva ROC pela fórmula dos postos (Mann-Whitney). 0,5 = sorteio; 1 = perfeito."""
    y = np.asarray(y).astype(bool)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    postos = pd.Series(score).rank().to_numpy()
    return float((postos[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


@dataclass
class Modelo:
    pesos: np.ndarray
    media: np.ndarray
    desvio: np.ndarray
    treinado: bool
    info: dict = field(default_factory=dict)

    def prob(self, X: pd.DataFrame) -> np.ndarray:
        z = (X[list(VARIAVEIS)].to_numpy(dtype=float) - self.media) / self.desvio
        return _sigmoide(self.pesos[0] + z @ self.pesos[1:])

    def contribuicoes(self, X: pd.DataFrame) -> pd.DataFrame:
        """Quanto cada variável empurra a chance para cima (+) ou para baixo (−), na escala log-odds."""
        z = (X[list(VARIAVEIS)].to_numpy(dtype=float) - self.media) / self.desvio
        return pd.DataFrame(z * self.pesos[1:], columns=list(VARIAVEIS), index=X.index)


# sem histórico suficiente para treinar: pesos de bom senso (mesmo formato, mesma explicação)
_PESOS_PADRAO = np.array([-2.6, 1.2, 0.5, 0.6, -0.2, -0.4, 0.1, 0.1, 0.1])
_MEDIA_PADRAO = np.array([0.1, 1.0, 0.2, 1.5, 0.5, 0.5, 7.0, 1.5])
_DESVIO_PADRAO = np.array([0.2, 3.0, 0.5, 1.0, 0.5, 0.5, 1.0, 1.0])


def treinar(base_t0: pd.DataFrame, ref_t0: date, base_hoje: pd.DataFrame, ref_hoje: date,
            p: Parametros) -> Modelo:
    hoje = pd.Timestamp(ref_hoje)
    abertos_t0 = base_t0[(base_t0["FG_STATUS"] == p.status_aberto) & (base_t0["DIAS_ATRASO"] < 0)]
    alvo_ate = hoje - pd.Timedelta(days=DIAS_ALVO)
    pop = abertos_t0[abertos_t0["DT_VENCIMENTO"] <= alvo_ate].copy()
    agora = sem_repetidos(base_hoje)
    agora = agora.assign(K=agora["CD_EMPRESA"] + "|" + agora["NR_TITULO"])
    status_hoje = (pop["CD_EMPRESA"] + "|" + pop["NR_TITULO"]).map(agora.set_index("K")["FG_STATUS"])
    pop = pop[status_hoje.isin([p.status_aberto, "Q"]).to_numpy()]
    y = (status_hoje[status_hoje.isin([p.status_aberto, "Q"])] == p.status_aberto).to_numpy(dtype=float)

    if len(pop) < 300 or y.sum() < 20 or (1 - y).sum() < 20:
        return Modelo(_PESOS_PADRAO, _MEDIA_PADRAO, _DESVIO_PADRAO, False,
                      {"motivo": "histórico curto: usando pesos padrão", "amostras": int(len(pop))})

    X = _matriz(pop, variaveis_cliente(base_t0, ref_t0, p))
    media, desvio = X.mean().to_numpy(), X.std().replace(0, 1).to_numpy()
    Z = (X.to_numpy() - media) / desvio
    teste = pop["CD_ENTIDADE"].map(lambda c: zlib.crc32(c.encode()) % 4 == 0).to_numpy()
    w_treino = ajustar_logistica(Z[~teste], y[~teste])
    score_teste = _sigmoide(w_treino[0] + Z[teste] @ w_treino[1:])
    w = ajustar_logistica(Z, y)
    pesos = {k: round(float(v), 3) for k, v in zip(VARIAVEIS, w[1:])}
    return Modelo(w, media, desvio, True, {
        "treinado_em": ref_t0.isoformat(), "avaliado_em": ref_hoje.isoformat(), "amostras": int(len(pop)),
        "taxa_atraso_real": round(float(y.mean()), 4), "auc_teste": round(auc(y[teste], score_teste), 3),
        "amostras_teste": int(teste.sum()), "pesos": pesos,
    })


# ---------------------------------------------------------------- pontuar hoje

def _motivo(var: str, linha: pd.Series) -> str:
    if var == "taxa_atraso":
        return f"{linha['taxa_atraso']:.0%} das parcelas que já venceram estão em aberto"
    if var == "log_vencido":
        return f"R$ {linha['_vencido']:,.0f} vencidos".replace(",", ".")
    if var == "maior_atraso":
        return f"maior atraso de {int(linha['_maior'])} dias"
    if var == "log_relacao":
        return "poucas compras (relacionamento curto)"
    if var == "sem_historico":
        return "sem histórico de pagamento"
    return VARIAVEIS[var]


def pontuar_clientes(modelo: Modelo, base: pd.DataFrame, ref: date, p: Parametros) -> pd.DataFrame:
    """Score de cada cliente: a chance de uma compra típica dele atrasar 15+ dias. Com motivos."""
    cli = variaveis_cliente(base, ref, p)
    validos = base[~base["FG_STATUS"].isin(p.status_ignorados)]
    tit = variaveis_titulo(validos).assign(CD_ENTIDADE=validos["CD_ENTIDADE"]).groupby("CD_ENTIDADE").median()
    X = cli.join(tit, how="left").fillna({"boleto": 0.5, "log_valor": float(tit["log_valor"].median()),
                                         "prazo": float(tit["prazo"].median())})
    prob = modelo.prob(X)
    contrib = modelo.contribuicoes(X)[["taxa_atraso", "log_vencido", "maior_atraso", "log_relacao", "sem_historico"]]
    out = pd.DataFrame({"prob": prob}, index=X.index)
    out["nota"] = [nota(v) for v in prob]
    motivos = []
    for cod, linha in contrib.iterrows():
        top = [v for v, c in linha.sort_values(ascending=False).items() if c > 0.15][:2]
        motivos.append([_motivo(v, X.loc[cod]) for v in top])
    out["motivos"] = motivos
    return out


def pontuar_titulos(modelo: Modelo, base: pd.DataFrame, ref: date, p: Parametros,
                    titulos: pd.DataFrame) -> np.ndarray:
    """Chance de cada título (ainda a vencer) ficar 15+ dias em atraso."""
    if titulos.empty:
        return np.array([])
    return modelo.prob(_matriz(titulos, variaveis_cliente(base, ref, p)))
