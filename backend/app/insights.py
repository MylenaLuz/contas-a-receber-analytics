"""
Insights do dia: o "assistente" do painel. Estatística, não IA generativa.

Cada detector olha uma coisa (um dia fora do normal, uma tendência, um cliente que
piorou...) e, se achar algo, devolve um insight com uma frase pronta, o número que a
sustenta e o que clicar para ver o detalhe. Os insights são ordenados por `score`
(0 a 100) e o painel mostra os primeiros.

Técnicas usadas:
- dia fora do normal: z-score robusto (mediana e MAD, que não se deixam levar por um
  dia extremo do passado), comparando com o mesmo dia da semana quando há dados;
- tendência: teste de Mann-Kendall (há tendência ou é oscilação?) + inclinação de Sen;
- concentração: participação dos maiores devedores e índice HHI;
- o resto (migração entre faixas, promessas, previsão) vem dos outros módulos.

As frases são templates: nenhum número é inventado, todos vêm de uma conta.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

MIN_DIAS = 8          # abaixo disso, os detectores que dependem de histórico ficam quietos
JANELA = 20           # dias usados como "normal"
_PESO = {"alta": 70, "media": 45, "baixa": 20, "positiva": 30}


def brl(v: float) -> str:
    """R$ curto para frase: R$ 950 · R$ 12,3 mil · R$ 1,2 mi."""
    a = abs(v)
    if a >= 1e6:
        s = f"R$ {a / 1e6:.1f} mi"
    elif a >= 1e3:
        s = f"R$ {a / 1e3:.1f} mil"
    else:
        s = f"R$ {a:.0f}"
    return ("−" if v < 0 else "") + s.replace(".", ",")


def _dm(d: date | str) -> str:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d:%d/%m}"


def insight(id_, tipo, severidade, titulo, texto, valor=None, acao=None, forca: float = 0.5) -> dict:
    """`forca` (0 a 1) ordena insights da mesma severidade."""
    return {"id": id_, "tipo": tipo, "severidade": severidade, "titulo": titulo, "texto": texto,
            "valor": None if valor is None else round(float(valor), 2), "acao": acao,
            "score": round(_PESO[severidade] + 30 * max(0.0, min(1.0, forca)), 1)}


# ---------------------------------------------------------------- estatística

def z_robusto(historico: np.ndarray, valor: float) -> float:
    h = np.asarray(historico, dtype=float)
    h = h[~np.isnan(h)]
    if len(h) < 5:
        return 0.0
    med = np.median(h)
    mad = 1.4826 * np.median(np.abs(h - med))
    escala = mad if mad > 0 else (np.std(h) or 1.0)
    return float((valor - med) / escala)


def mann_kendall(y: np.ndarray) -> tuple[float, float, float]:
    """(S, p-valor bicaudal, inclinação de Sen por dia). Sem empates tratados: série de valores em R$."""
    y = np.asarray(y, dtype=float)
    n = len(y)
    if n < 4:
        return 0.0, 1.0, 0.0
    i, j = np.triu_indices(n, 1)
    dif = y[j] - y[i]
    s = float(np.sign(dif).sum())
    var = n * (n - 1) * (2 * n + 5) / 18
    z = (s - np.sign(s)) / math.sqrt(var) if s else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    inclinacao = float(np.median(dif / (j - i)))
    return s, p, inclinacao


# ---------------------------------------------------------------- detectores

def _ultimos(m: pd.DataFrame, coluna: str, hoje: date) -> tuple[float, np.ndarray, str]:
    """Valor de hoje e a régua do normal (mesmo dia da semana se der, senão os últimos dias)."""
    serie = m[coluna].dropna()
    if hoje not in serie.index:
        return float("nan"), np.array([]), ""
    valor = float(serie.loc[hoje])
    antes = serie[serie.index < hoje].iloc[-JANELA:]
    mesmo_dia = antes[[d.weekday() == hoje.weekday() for d in antes.index]]
    if hoje.weekday() == 0 and len(mesmo_dia) >= 3:  # segunda acumula o fim de semana
        return valor, mesmo_dia.to_numpy(), "das últimas segundas-feiras"
    return valor, antes.to_numpy(), f"dos últimos {len(antes)} dias úteis"


def dia_fora_do_normal(m: pd.DataFrame, hoje: date) -> list[dict]:
    out = []
    v, h, regua = _ultimos(m, "virou_vencido", hoje)
    if len(h) >= MIN_DIAS - 1 or (regua.startswith("das") and len(h) >= 3):
        z = z_robusto(h, v)
        if z >= 3:
            vezes = v / np.median(h) if np.median(h) > 0 else float("inf")
            out.append(insight("anomalia:virou_vencido", "anomalia", "alta" if z >= 5 else "media",
                               "Dia fora do normal",
                               f"Venceram sem pagamento {brl(v)} hoje, {vezes:.1f}× o normal ".replace(".", ",")
                               + f"{regua} (mediana {brl(np.median(h))})."
                               if math.isfinite(vezes) else f"Venceram sem pagamento {brl(v)} hoje.",
                               v, {"tipo": "lista", "lista": "boletos", "so_novos": True}, z / 8))
    v, h, regua = _ultimos(m, "recebido", hoje)
    if len(h) >= MIN_DIAS - 1 or (regua.startswith("das") and len(h) >= 3):
        z = z_robusto(h, v)
        med = float(np.median(h))
        if z <= -2.5:
            out.append(insight("anomalia:recebido_baixo", "anomalia", "media", "Recebimento abaixo do normal",
                               f"Entraram {brl(v)} desde o último arquivo, contra {brl(med)} normalmente {regua}. "
                               "Pode ser atraso de baixa bancária.", v, {"tipo": "aba", "aba": "tendencias"},
                               -z / 6))
        elif z >= 2.5:
            out.append(insight("anomalia:recebido_alto", "anomalia", "positiva", "Dia forte de recebimento",
                               f"Entraram {brl(v)} desde o último arquivo, acima do normal {regua} ({brl(med)}).",
                               v, {"tipo": "aba", "aba": "tendencias"}, z / 6))
    return out


def tendencia(m: pd.DataFrame, hoje: date) -> list[dict]:
    y = m.loc[m.index <= hoje, "vencido"].iloc[-10:]
    if len(y) < MIN_DIAS:
        return []
    s, p, incl = mann_kendall(y.to_numpy())
    variacao = float(y.iloc[-1] - y.iloc[0])
    rel = variacao / y.iloc[0] if y.iloc[0] else 0.0
    sobe = np.diff(y.to_numpy()) > 0
    seguidos = 0
    for v in sobe[::-1]:
        if not v:
            break
        seguidos += 1
    if p < 0.05 and abs(rel) >= 0.05:
        if variacao > 0:
            texto = (f"O total vencido subiu {brl(variacao)} ({rel:+.0%}) nos últimos {len(y)} dias úteis, "
                     f"cerca de {brl(incl)} por dia. Não é oscilação: a tendência é estatisticamente clara.")
            return [insight("tendencia:vencido", "tendencia", "alta" if rel > 0.15 else "media",
                            "Inadimplência em alta", texto, variacao, {"tipo": "aba", "aba": "tendencias"},
                            abs(rel) * 3)]
        texto = (f"O total vencido caiu {brl(-variacao)} ({rel:+.0%}) nos últimos {len(y)} dias úteis. "
                 "A queda é consistente, não um dia isolado.")
        return [insight("tendencia:vencido", "tendencia", "positiva", "Inadimplência em queda", texto, variacao,
                        {"tipo": "aba", "aba": "tendencias"}, abs(rel) * 3)]
    if seguidos >= 5:
        return [insight("tendencia:seguidos", "tendencia", "media", "Vencido sobe há dias",
                        f"O total vencido subiu {seguidos} dias úteis seguidos.", variacao,
                        {"tipo": "aba", "aba": "tendencias"}, seguidos / 10)]
    return []


def migracao_piorou(mig: dict | None, vencido_total: float) -> list[dict]:
    if not mig:
        return []
    piores = []
    for linha in mig["linhas"]:
        if linha["de"] == "A vencer":
            continue  # vencer é o normal de todo dia; o que importa é quem já estava atrasado e piorou
        for dest in linha["para"]:
            if dest["destino"] in mig["faixas"] and mig["faixas"].index(dest["destino"]) > mig["faixas"].index(linha["de"]):
                piores.append((dest["valor"], linha["de"], dest["destino"]))
    piores = [x for x in piores if x[0] > 0]
    if not piores:
        return []
    valor, de, para = max(piores)
    total = sum(x[0] for x in piores)
    rel = total / vencido_total if vencido_total else 0
    if rel < 0.03:
        return []
    return [insight("migracao:piorou", "migracao", "media" if rel < 0.15 else "alta", "Atrasos envelheceram",
                    f"{brl(total)} passaram para uma faixa de atraso pior desde ontem; o maior movimento foi "
                    f"de {brl(valor)} da faixa {de} para {para} dias.", total, {"tipo": "aba", "aba": "tendencias"},
                    rel * 4)]


def concentracao(inad: pd.DataFrame) -> list[dict]:
    if len(inad) < 5:
        return []
    total = float(inad["VALOR_VENCIDO"].sum())
    top3 = inad.head(3)
    part = float(top3["VALOR_VENCIDO"].sum()) / total if total else 0
    hhi = float(((inad["VALOR_VENCIDO"] / total) ** 2).sum()) if total else 0
    if part < 0.25:
        return []
    nomes = ", ".join(n.title() for n in top3["NM_RAZAOSOC"])
    return [insight("concentracao:top3", "concentracao", "media" if part >= 0.4 else "baixa",
                    "Dívida concentrada",
                    f"3 clientes respondem por {part:.0%} do vencido ({nomes.rstrip('.')}). "
                    f"Índice de concentração (HHI) = {hhi:.3f}".replace(".", ",") + ".",
                    float(top3["VALOR_VENCIDO"].sum()),
                    {"tipo": "cliente", "codigo": str(top3.iloc[0]["CD_ENTIDADE"])}, part)]


def clientes_que_pioraram(cliente_dia: pd.DataFrame, datas: list[date], hoje: date, nomes: pd.Series,
                          vencido_total: float, n: int = 2) -> list[dict]:
    antes = [d for d in datas if d < hoje]
    if len(antes) < 3:
        return []
    ref = antes[-5] if len(antes) >= 5 else antes[0]
    a = cliente_dia[cliente_dia["data"] == ref].set_index("CD_ENTIDADE")["vencido"]
    h = cliente_dia[cliente_dia["data"] == hoje].set_index("CD_ENTIDADE")["vencido"]
    delta = h.subtract(a, fill_value=0).sort_values(ascending=False)
    minimo = max(3000.0, 0.02 * vencido_total)
    out = []
    for cod, d in delta.head(n).items():
        if d < minimo:
            break
        nome = str(nomes.get(cod, cod)).title()
        de = float(a.get(cod, 0.0))
        texto = (f"{nome} passou de {brl(de)} para {brl(float(h.get(cod, 0)))} vencidos desde {_dm(ref)}."
                 if de > 0 else f"{nome} não devia nada em {_dm(ref)} e hoje tem {brl(float(h.get(cod, 0)))} vencidos.")
        out.append(insight(f"cliente_piorou:{cod}", "cliente", "alta" if d >= 3 * minimo else "media",
                           "Cliente piorou", texto, d, {"tipo": "cliente", "codigo": str(cod)},
                           d / (vencido_total or 1) * 10))
    return out


def venda_para_devedor(base: pd.DataFrame, ref: date, inad: pd.DataFrame, scores: pd.DataFrame | None,
                       minimo: float = 5000.0) -> list[dict]:
    hoje = base[(base["DT_EMISSAO"] == pd.Timestamp(ref)) & ~base["FG_STATUS"].isin(["C", "S"])]
    if hoje.empty or inad.empty:
        return []
    vendas = hoje.groupby(["CD_ENTIDADE", "NM_RAZAOSOC"], as_index=False)["VR_TITULO"].sum()
    v = vendas.merge(inad[["CD_ENTIDADE", "VALOR_VENCIDO", "MAIOR_ATRASO"]], on="CD_ENTIDADE")
    if scores is not None:
        v["nota"] = v["CD_ENTIDADE"].map(scores["nota"])
    else:
        v["nota"] = None
    v = v[(v["VALOR_VENCIDO"] >= minimo) | v["nota"].isin(["D", "E"])]
    out = []
    for r in v.sort_values("VALOR_VENCIDO", ascending=False).head(2).itertuples(index=False):
        nota = f" (score {r.nota})" if r.nota else ""
        out.append(insight(f"liberacao:{r.CD_ENTIDADE}", "liberacao", "alta", "Venda para cliente devedor",
                           f"Venda de {brl(r.VR_TITULO)} emitida hoje para {r.NM_RAZAOSOC.title()}{nota}, "
                           f"que tem {brl(r.VALOR_VENCIDO)} vencidos e atraso de até {int(r.MAIOR_ATRASO)} dias.",
                           r.VR_TITULO, {"tipo": "cliente", "codigo": str(r.CD_ENTIDADE)},
                           min(1.0, r.VALOR_VENCIDO / 50_000)))
    return out


def recuperado(eventos: pd.DataFrame, hoje: date, anterior: date | None) -> list[dict]:
    if anterior is None or eventos.empty:
        return []
    e = eventos[(eventos["DATA"] == hoje) & (eventos["PARA"] == "Q")]
    e = e[e["DT_VENCIMENTO"] < pd.Timestamp(anterior)]  # já estava vencido no arquivo anterior
    if e.empty:
        return []
    total = float(e["VR_TITULO"].sum())
    clientes = e["CD_ENTIDADE"].nunique()
    return [insight("recuperado:dia", "recuperado", "positiva", "Dinheiro recuperado",
                    f"{brl(total)} de títulos que estavam vencidos foram pagos desde {_dm(anterior)} "
                    f"({len(e)} títulos de {clientes} clientes).", total, None, min(1.0, total / 50_000))]


def promessas(prom: pd.DataFrame, hoje: date, nomes: pd.Series) -> list[dict]:
    if prom is None or prom.empty:
        return []
    out = []
    limite = pd.to_datetime(prom["data_promessa"]) + pd.Timedelta(days=2)
    recem_quebradas = prom[(prom["situacao"] == "quebrada") & (limite >= pd.Timestamp(hoje) - pd.Timedelta(days=3))]
    if len(recem_quebradas):
        valor = float(recem_quebradas["valor_promessa"].fillna(0).sum())
        nomes_ = ", ".join(str(nomes.get(c, c)).title().rstrip(".") for c in recem_quebradas["cd_entidade"].head(3))
        out.append(insight("promessas:quebradas", "promessa", "media", "Promessas quebradas",
                           f"{len(recem_quebradas)} promessa(s) de pagamento venceram sem o pagamento "
                           f"({brl(valor)}): {nomes_}. Já voltaram para a fila de cobrança.", valor,
                           {"tipo": "aba", "aba": "cobranca"}, len(recem_quebradas) / 5))
    vencem = prom[(prom["situacao"] == "pendente") & (pd.to_datetime(prom["data_promessa"]) <= pd.Timestamp(hoje)
                                                      + pd.Timedelta(days=1))]
    if len(vencem):
        out.append(insight("promessas:vencem", "promessa", "baixa", "Promessas vencendo",
                           f"{len(vencem)} promessa(s) vencem até amanhã, somando "
                           f"{brl(float(vencem['valor_promessa'].fillna(0).sum()))}.",
                           None, {"tipo": "aba", "aba": "cobranca"}, len(vencem) / 5))
    decididas = prom[prom["situacao"] != "pendente"]
    if len(decididas) >= 5:
        taxa = float((decididas["situacao"] == "cumprida").mean())
        out.append(insight("promessas:taxa", "promessa", "baixa" if taxa >= 0.5 else "media",
                           "Promessas cumpridas",
                           f"{taxa:.0%} das promessas de pagamento já decididas foram cumpridas "
                           f"({len(decididas)} promessas).", None, {"tipo": "aba", "aba": "cobranca"},
                           (1 - taxa) / 2))
    return out


def previsao_semana(prev: dict | None) -> list[dict]:
    if not prev or prev["a_vencer"]["nominal"] <= 0:
        return []
    nominal, esperado = prev["a_vencer"]["nominal"], prev["total_esperado"]
    ate = date.fromisoformat(prev["por_dia"][-1]["data"])
    p10, p90 = prev["faixa_80"]
    gap = 1 - prev["a_vencer"]["esperado"] / nominal
    return [insight("previsao:semana", "previsao", "media" if gap > 0.15 else "baixa", "Caixa da semana",
                    f"Vencem {brl(nominal)} até {_dm(ate)}. Somando o que deve voltar dos vencidos, a previsão de "
                    f"entrada é {brl(esperado)} (entre {brl(p10)} e {brl(p90)}, com 80% de chance).",
                    esperado, {"tipo": "aba", "aba": "previsao"}, gap * 2)]


def qualidade_arquivo(q: dict | None) -> list[dict]:
    if not q or q["status"] == "ok":
        return []
    ruins = [c for c in q["checks"] if c["status"] != "ok"]
    sev = "alta" if q["status"] == "erro" else "media"
    return [insight("qualidade:arquivo", "qualidade", sev, "Confira o arquivo de hoje",
                    "; ".join(f"{c['titulo']}: {c['detalhe']}" for c in ruins[:2]) + ".",
                    None, {"tipo": "aba", "aba": "qualidade"}, 1.0 if sev == "alta" else 0.6)]


def regioes(cliente_dia: pd.DataFrame, datas: list[date], hoje: date, regiao: pd.Series) -> list[dict]:
    antes = [d for d in datas if d < hoje]
    if len(antes) < 5:
        return []
    ref = antes[-5]
    cd = cliente_dia[cliente_dia["data"].isin([ref, hoje])].copy()
    cd["regiao"] = cd["CD_ENTIDADE"].map(regiao)
    t = cd.pivot_table(index="regiao", columns="data", values="vencido", aggfunc="sum", fill_value=0.0)
    if ref not in t or hoje not in t:
        return []
    delta = (t[hoje] - t[ref]).sort_values(ascending=False)
    if delta.empty:
        return []
    reg, d = delta.index[0], float(delta.iloc[0])
    base = float(t.loc[reg, ref])
    rel = d / base if base else 1.0
    if d < 10_000 or rel < 0.2:
        return []
    return [insight(f"regiao:{reg}", "regiao", "media", f"Região {reg} piorou",
                    f"O vencido da região {reg} subiu {brl(d)} ({rel:+.0%}) desde {_dm(ref)}.", d,
                    {"tipo": "aba", "aba": "tendencias"}, rel)]


# ---------------------------------------------------------------- juntando tudo

def gerar(ctx: dict, maximo: int = 8) -> dict:
    """`ctx` traz o que cada detector precisa (ver main.contexto_insights). Detector que falha não derruba os outros."""
    m, hoje = ctx["metricas"], ctx["hoje"]
    detectores = [
        lambda: qualidade_arquivo(ctx.get("qualidade")),
        lambda: venda_para_devedor(ctx["base"], hoje, ctx["inadimplentes"], ctx.get("scores")),
        lambda: dia_fora_do_normal(m, hoje),
        lambda: tendencia(m, hoje),
        lambda: clientes_que_pioraram(ctx["cliente_dia"], ctx["datas"], hoje, ctx["nomes"],
                                      float(ctx["inadimplentes"]["VALOR_VENCIDO"].sum())),
        lambda: migracao_piorou(ctx.get("migracao"), float(ctx["inadimplentes"]["VALOR_VENCIDO"].sum())),
        lambda: concentracao(ctx["inadimplentes"]),
        lambda: regioes(ctx["cliente_dia"], ctx["datas"], hoje, ctx["regiao"]),
        lambda: promessas(ctx.get("promessas"), hoje, ctx["nomes"]),
        lambda: recuperado(ctx["eventos"], hoje, ctx.get("anterior")),
        lambda: previsao_semana(ctx.get("previsao")),
    ]
    todos, falhas = [], []
    for det in detectores:
        try:
            todos.extend(det())
        except Exception as e:  # noqa: BLE001 - um detector com problema não pode apagar o resumo inteiro
            falhas.append(repr(e))
    todos.sort(key=lambda i: i["score"], reverse=True)
    dias = len([d for d in ctx["datas"] if d <= hoje])
    return {
        "data_referencia": hoje.isoformat(),
        "dias_de_historico": dias,
        "aprendendo": dias < MIN_DIAS,
        "insights": todos[:maximo],
        "total_detectado": len(todos),
        "falhas": falhas,
    }

