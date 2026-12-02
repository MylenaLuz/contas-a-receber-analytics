"""Testes das análises estatísticas com casos pequenos, onde a resposta certa é conhecida."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app import insights, qualidade, recuperacao, regras, risco, serie, tratativas, variacao
from app.regras import Parametros

COLS = ["CD_EMPRESA", "DT_EMISSAO", "NR_DOCUMENTO", "TP_TITULO", "CD_LOCCOBR", "NR_TITULO",
        "DT_VENCIMENTO", "VR_TITULO", "NM_RAZAOSOC", "CD_ENTIDADE", "FG_STATUS", "DS_REGIAO"]


def titulo(n, emissao, venc, valor=100.0, status="A", cliente="1"):
    return ["11", emissao, str(n), "BO", "1", f"BO-{n}-UN", venc, f"{valor:.2f}".replace(".", ","),
            f"CLIENTE {cliente}", cliente, status, "SP"]


@pytest.fixture
def copias(tmp_path):
    """Três dias: o título 1 é pago no dia 2; o 2 vence no dia 2 e continua aberto; o 3 é cancelado no dia 3."""
    dias = {
        date(2026, 11, 23): [titulo(1, "23/11/2026", "10/11/2026", 100), titulo(2, "23/11/2026", "24/11/2026", 50),
                             titulo(3, "23/11/2026", "01/11/2026", 30)],
        date(2026, 11, 24): [titulo(1, "24/11/2026", "10/11/2026", 100, "Q"), titulo(2, "24/11/2026", "23/11/2026", 50),
                             titulo(3, "24/11/2026", "01/11/2026", 30)],
        date(2026, 11, 25): [titulo(1, "25/11/2026", "10/11/2026", 100, "Q"), titulo(2, "25/11/2026", "23/11/2026", 50),
                             titulo(3, "25/11/2026", "01/11/2026", 30, "C")],
    }
    out = []
    for d, linhas in dias.items():
        caminho = tmp_path / f"titulos_{d.isoformat()}.csv"
        pd.DataFrame(linhas, columns=COLS).to_csv(caminho, sep=";", index=False, encoding="cp1252")
        out.append((d, caminho))
    return out


# ---------------------------------------------------------------- série

def test_serie_descobre_pagamentos_comparando_copias(copias, tmp_path):
    s = serie.montar(copias, pasta_cache=tmp_path / "cache")
    ev = s.eventos.set_index("NR_TITULO")
    assert ev.loc["BO-1-UN", "PARA"] == "Q" and ev.loc["BO-1-UN", "DATA"] == date(2026, 11, 24)
    assert ev.loc["BO-3-UN", "PARA"] == "C"
    assert "BO-2-UN" not in ev.index
    assert s.metricas.loc[date(2026, 11, 24), "recebido"] == pytest.approx(100)
    assert s.metricas.loc[date(2026, 11, 24), "virou_vencido"] == pytest.approx(50)  # o título 2 venceu
    # a segunda leitura vem do cache e dá o mesmo resultado
    assert serie.montar(copias, pasta_cache=tmp_path / "cache").eventos.equals(s.eventos)


def test_sem_repetidos_fica_com_a_parcela_que_vale():
    df = pd.DataFrame({"CD_EMPRESA": ["1", "1"], "NR_TITULO": ["T", "T"], "FG_STATUS": ["S", "A"]})
    assert serie.sem_repetidos(df)["FG_STATUS"].tolist() == ["A"]


# ---------------------------------------------------------------- curva de recuperação

def _dur(entrada, saida, pago, valor=100.0):
    return pd.DataFrame({"ENTRADA": entrada, "SAIDA": saida, "PAGO": pago, "VR_TITULO": valor})


def test_kaplan_meier_com_censura(monkeypatch):
    monkeypatch.setattr(recuperacao, "MIN_EM_RISCO", 1)
    # 4 títulos: pagos nos dias 2 e 4; um censurado (ainda aberto) no dia 3; um aberto até o dia 10
    km = recuperacao.kaplan_meier(_dur([0, 0, 0, 0], [2, 3, 4, 10], [True, False, True, False]), 10)
    s = km.set_index("dia")["em_aberto"]
    assert s[1] == pytest.approx(1.0)
    assert s[2] == pytest.approx(0.75)                 # 1 de 4 pagou
    assert s[4] == pytest.approx(0.75 * (1 - 1 / 2))   # no dia 4 só 2 estavam sob observação
    assert s[10] == pytest.approx(s[4])


def test_kaplan_meier_entrada_tardia(monkeypatch):
    monkeypatch.setattr(recuperacao, "MIN_EM_RISCO", 1)
    # o título que entrou com 5 dias de atraso não conta como "em risco" nos dias 1 a 5
    km = recuperacao.kaplan_meier(_dur([0, 5], [3, 8], [True, True]), 8).set_index("dia")["em_aberto"]
    assert km[3] == pytest.approx(0.0)  # no dia 3, só o primeiro estava em observação, e pagou


def test_kaplan_meier_pondera_por_valor(monkeypatch):
    monkeypatch.setattr(recuperacao, "MIN_EM_RISCO", 1)
    km = recuperacao.kaplan_meier(_dur([0, 0], [2, 9], [True, False], [900.0, 100.0]), 9).set_index("dia")
    assert km.loc[2, "em_aberto"] == pytest.approx(0.1)  # 90% do VALOR voltou no dia 2


# ---------------------------------------------------------------- regressão logística

def test_logistica_aprende_o_sinal_e_auc():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(4000, 2))
    y = (rng.random(4000) < 1 / (1 + np.exp(-(-1 + 2 * X[:, 0] - 1 * X[:, 1])))).astype(float)
    w = risco.ajustar_logistica(X, y, l2=0.01)
    assert w[1] == pytest.approx(2, abs=0.25) and w[2] == pytest.approx(-1, abs=0.2)
    assert risco.auc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    assert risco.auc(np.array([0, 1, 0, 1]), np.array([0.5, 0.5, 0.5, 0.5])) == 0.5


def test_nota_por_faixa_de_probabilidade():
    assert [risco.nota(p) for p in (0.01, 0.1, 0.2, 0.4, 0.9)] == list("ABCDE")


# ---------------------------------------------------------------- estatística dos insights

def test_mann_kendall_detecta_tendencia_e_ignora_ruido():
    _, p, incl = insights.mann_kendall(np.arange(10) * 5.0 + np.array([0, 1, -1, 0, 2, -2, 1, 0, -1, 1]))
    assert p < 0.01 and incl == pytest.approx(5, abs=1)
    _, p, _ = insights.mann_kendall(np.array([5, 3, 6, 4, 5, 3, 6, 4, 5, 4.0]))
    assert p > 0.2


def test_z_robusto_nao_se_deixa_levar_por_um_dia_extremo():
    normal = np.array([100, 105, 95, 102, 98, 101, 99, 1000.0])  # um dia absurdo no passado
    assert insights.z_robusto(normal, 300) > 10
    assert abs(insights.z_robusto(normal, 101)) < 1


def test_dia_fora_do_normal_dispara():
    datas = pd.bdate_range("2026-10-01", periods=15).date
    m = pd.DataFrame({"virou_vencido": [1000.0] * 14 + [9000.0], "recebido": [5000.0] * 15},
                     index=pd.Index(datas))
    m.iloc[:, :] += np.tile(np.array([[0, 0], [50, 80], [-50, -80]]), (5, 1))
    achou = insights.dia_fora_do_normal(m, datas[-1])
    assert [i["id"] for i in achou] == ["anomalia:virou_vencido"]
    assert achou[0]["severidade"] == "alta"


def test_brl():
    assert insights.brl(950) == "R$ 950"
    assert insights.brl(12_340) == "R$ 12,3 mil"
    assert insights.brl(-1_250_000) == "−R$ 1,2 mi"


# ---------------------------------------------------------------- ponte e migração

def _base(linhas, tmp_path, nome):
    caminho = tmp_path / nome
    pd.DataFrame(linhas, columns=COLS).to_csv(caminho, sep=";", index=False, encoding="cp1252")
    return regras.carregar_base(caminho)


def test_ponte_explica_cada_movimento(tmp_path):
    b0, r0 = _base([titulo(1, "24/11/2026", "01/11/2026", 100), titulo(2, "24/11/2026", "02/11/2026", 40),
                    titulo(3, "24/11/2026", "20/11/2026", 70)], tmp_path, "a.csv")
    b1, r1 = _base([titulo(1, "25/11/2026", "01/11/2026", 100, "Q"), titulo(3, "25/11/2026", "20/11/2026", 70),
                    titulo(4, "25/11/2026", "01/11/2026", 25)], tmp_path, "b.csv")
    p = Parametros(dias_boleto=4)
    pt = variacao.ponte(regras.boletos(b1, p), regras.boletos(b0, p), b1, b0, ["CD_EMPRESA", "NR_TITULO"])
    passos = {x["motivo"]: x["valor"] for x in pt["passos"]}
    # 3 passou de 4 para 5 dias; 4 é novo; 1 foi pago; 2 sumiu do arquivo
    assert passos == {"passou": 70, "novo": 25, "Q": -100, "SUMIU": -40}
    assert pt["ontem"]["valor"] + sum(passos.values()) == pytest.approx(pt["hoje"]["valor"])


def test_migracao(tmp_path):
    b0, _ = _base([titulo(1, "24/11/2026", "20/11/2026", 100), titulo(2, "24/11/2026", "01/12/2026", 50)],
                  tmp_path, "a.csv")
    b1, _ = _base([titulo(1, "29/12/2026", "20/11/2026", 100), titulo(2, "29/12/2026", "01/12/2026", 50, "Q")],
                  tmp_path, "b.csv")
    m = variacao.migracao(b0, b1, Parametros())
    linhas = {l["de"]: {d["destino"]: d["valor"] for d in l["para"] if d["valor"]} for l in m["linhas"]}
    assert linhas["1 a 30"] == {"31 a 60": 100}
    assert linhas["A vencer"] == {"Pago": 50}
    assert m["piorou"] == 100 and m["pago"] == 50


# ---------------------------------------------------------------- qualidade

def test_qualidade_acusa_repetidos_e_sumicos(tmp_path):
    ontem = _base([titulo(i, "24/11/2026", "20/12/2026") for i in range(1, 101)], tmp_path, "a.csv")
    linhas = [titulo(i, "25/11/2026", "20/12/2026") for i in range(1, 51)]
    hoje, ref = _base(linhas + linhas[:3], tmp_path, "b.csv")
    q = qualidade.verificar(hoje, ref, ontem, hoje=date(2026, 11, 26))
    st = {c["id"]: c["status"] for c in q["checks"]}
    assert st["duplicados"] == "erro" and st["sumiram"] == "erro" and st["linhas"] == "erro"
    assert q["status"] == "erro"


# ---------------------------------------------------------------- tratativas e promessas

def test_promessas_cumprida_quebrada_pendente(tmp_path):
    db = tmp_path / "t.db"
    tratativas.registrar(db, "1", "promessa", data_promessa=date(2026, 11, 20), valor_promessa=100,
                         criado_em=date(2026, 11, 16))
    tratativas.registrar(db, "2", "promessa", data_promessa=date(2026, 11, 20), valor_promessa=100,
                         criado_em=date(2026, 11, 16))
    tratativas.registrar(db, "3", "promessa", data_promessa=date(2026, 11, 30), valor_promessa=100,
                         criado_em=date(2026, 11, 24))
    pagamentos = pd.DataFrame({"CD_ENTIDADE": ["1", "2"], "DATA": [date(2026, 11, 21), date(2026, 11, 26)],
                               "VR_TITULO": [95.0, 100.0]})
    prom = tratativas.avaliar_promessas(tratativas.todas(db), pagamentos, date(2026, 11, 25))
    sit = dict(zip(prom["cd_entidade"], prom["situacao"]))
    assert sit == {"1": "cumprida", "2": "quebrada", "3": "pendente"}  # o 2 pagou, mas depois do prazo
    resumo = tratativas.por_cliente(tratativas.todas(db), prom, date(2026, 11, 25))
    assert bool(resumo.loc["2", "promessa_quebrada"]) and resumo.loc["3", "promessa_pendente"] == "2026-11-30"
    with pytest.raises(ValueError):
        tratativas.registrar(db, "1", "promessa")
