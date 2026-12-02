"""Testes com bases pequenas montadas à mão, onde a resposta certa é conhecida."""
from datetime import date

import pandas as pd
import pytest

from app import regras
from app.regras import Parametros

REF = date(2026, 11, 25)
COLS = ["CD_EMPRESA", "DT_EMISSAO", "NR_DOCUMENTO", "TP_TITULO", "CD_LOCCOBR", "NR_TITULO",
        "DT_VENCIMENTO", "VR_TITULO", "NM_RAZAOSOC", "CD_ENTIDADE", "FG_STATUS", "DS_REGIAO"]


def titulo(doc, n, emissao, venc, valor=100.0, tipo="BO", status="A", cliente="1", sufixo=None):
    return ["11", emissao, doc, tipo, "1", f"{tipo}-{doc}-{sufixo or f'{n:02d}'}", venc,
            f"{valor:.2f}".replace(".", ","), f"CLIENTE {cliente}", cliente, status, "SP"]


@pytest.fixture
def carregar(tmp_path):
    def _carregar(linhas, exclusoes=frozenset()):
        caminho = tmp_path / "base.csv"
        pd.DataFrame(linhas, columns=COLS).to_csv(caminho, sep=";", index=False, encoding="cp1252")
        return regras.carregar_base(caminho, exclusoes)
    return _carregar


def test_data_de_referencia_e_dias_de_atraso(carregar):
    base, ref = carregar([
        titulo("1", 1, "20/11/2026", "14/11/2026"),
        titulo("2", 1, "25/11/2026", "05/12/2026"),
    ])
    assert ref == REF  # maior emissão do arquivo
    assert sorted(base["DIAS_ATRASO"]) == [-10, 11]  # negativo = ainda vai vencer


def test_boleto_entra_so_com_mais_de_10_dias(carregar):
    base, _ = carregar([
        titulo("1", 1, "25/11/2026", "15/11/2026"),             # 10 dias: não entra (> e não >=)
        titulo("2", 1, "25/11/2026", "14/11/2026"),             # 11 dias: entra
        titulo("3", 1, "25/11/2026", "01/11/2026", status="Q"),  # pago: não entra
        titulo("4", 1, "25/11/2026", "01/11/2026", tipo="CT"),   # carteira: não entra
    ])
    assert list(regras.boletos(base, Parametros())["NR_DOCUMENTO"]) == ["2"]


def test_inadimplente_com_1_dia_de_atraso(carregar):
    base, _ = carregar([
        titulo("1", 1, "25/11/2026", "24/11/2026", valor=50, cliente="7"),
        titulo("2", 1, "25/11/2026", "20/11/2026", valor=30, cliente="7"),
        titulo("3", 1, "25/11/2026", "25/11/2026", cliente="8"),  # vence hoje: não está atrasado
    ])
    inad = regras.inadimplentes(base, Parametros())
    assert list(inad["CD_ENTIDADE"]) == ["7"]
    assert inad.loc[0, "TITULOS_VENCIDOS"] == 2
    assert inad.loc[0, "VALOR_VENCIDO"] == pytest.approx(80)
    assert inad.loc[0, "MAIOR_ATRASO"] == 5


def test_liberacao_so_traz_vendas_de_quem_deve(carregar):
    base, ref = carregar([
        titulo("1", 1, "01/10/2026", "01/11/2026", cliente="7"),             # dívida do cliente 7
        titulo("2", 1, "25/11/2026", "25/12/2026", cliente="7"),             # venda nova do 7: entra
        titulo("3", 1, "25/11/2026", "25/12/2026", cliente="8", status="Q"),  # cliente em dia: não entra
    ])
    lib = regras.liberacao(base, ref, Parametros())
    assert set(lib["NR_DOCUMENTO"]) == {"1", "2"}
    assert set(lib["CD_ENTIDADE"]) == {"7"}


def test_prazo_medio_30_60_90_da_60(carregar):
    base, ref = carregar([
        titulo("9", 1, "20/11/2026", "20/12/2026"),
        titulo("9", 2, "20/11/2026", "19/01/2027"),
        titulo("9", 3, "20/11/2026", "18/02/2027"),
    ])
    pm = regras.prazo_medio(base, ref, Parametros(prazo_limite=0))
    assert pm.loc[0, "PRAZO_MEDIO"] == 60
    assert pm.loc[0, "PARCELAS"] == 3


def test_prazo_medio_ignora_entrada_e_substituido(carregar):
    base, ref = carregar([
        titulo("9", 0, "20/11/2026", "20/11/2026", valor=500, sufixo="EN", status="Q"),  # entrada
        titulo("9", 1, "20/11/2026", "20/12/2026", tipo="CT", status="S"),               # proposta trocada
        titulo("9", 1, "20/11/2026", "19/01/2027"),                                     # acordo real: 60 dias
        titulo("9", 2, "20/11/2026", "20/03/2027"),                                     # acordo real: 120 dias
    ])
    pm = regras.prazo_medio(base, ref, Parametros(prazo_limite=0))
    assert pm.loc[0, "PRAZO_MEDIO"] == 90  # (60 + 120) / 2
    assert pm.loc[0, "PARCELAS"] == 2
    assert pm.loc[0, "VALOR_ENTRADA"] == pytest.approx(500)


def test_prazo_medio_respeita_janela_e_limite(carregar):
    base, ref = carregar([
        titulo("1", 1, "25/11/2026", "25/03/2027"),  # recente, 120 dias: entra
        titulo("2", 1, "01/10/2026", "01/03/2027"),  # 151 dias, mas fora dos 15 dias: não entra
        titulo("3", 1, "25/11/2026", "25/12/2026"),  # recente, 30 dias: abaixo de 75, não entra
    ])
    pm = regras.prazo_medio(base, ref, Parametros())
    assert list(pm["NR_DOCUMENTO"]) == ["1"]


def test_exclusoes_saem_de_tudo(carregar):
    base, _ = carregar([
        titulo("1", 1, "25/11/2026", "01/11/2026", cliente="900001"),
        titulo("2", 1, "25/11/2026", "01/11/2026", cliente="7"),
    ], exclusoes=frozenset({"900001"}))
    assert set(base["CD_ENTIDADE"]) == {"7"}


@pytest.mark.parametrize("hoje, esperado", [
    (date(2026, 11, 26), "em dia"),        # quinta: dia útil anterior é quarta, 25/11
    (date(2026, 11, 27), "desatualizado"),  # sexta: precisaria dos dados de quinta
])
def test_status_dos_dados(hoje, esperado):
    assert regras.status_dados(REF, hoje) == esperado


def test_status_na_segunda_aceita_sexta():
    assert regras.status_dados(date(2026, 11, 27), hoje=date(2026, 11, 30)) == "em dia"


# ---------------------------------------------------------------- novos desde ontem e histórico

def test_marcar_novos():
    hoje = pd.DataFrame({"CD_EMPRESA": ["1", "1", "2"], "NR_TITULO": ["A", "B", "A"]})
    ontem = pd.DataFrame({"CD_EMPRESA": ["1"], "NR_TITULO": ["A"]})
    # mesmo número de título em outra empresa é outro título
    assert regras.marcar_novos(hoje, ontem, "boletos")["NOVO"].tolist() == [False, True, True]
    assert not regras.marcar_novos(hoje, None, "boletos")["NOVO"].any()


def test_boleto_que_passou_do_limite_hoje_e_novo(tmp_path):
    from app import historico
    # vence 14/11: em 24/11 tem 10 dias (não entra), em 25/11 tem 11 (entra)
    ontem_csv = tmp_path / "ontem.csv"
    hoje_csv = tmp_path / "hoje.csv"
    for caminho, ref in ((ontem_csv, "24/11/2026"), (hoje_csv, "25/11/2026")):
        linhas = [titulo("1", 1, "01/10/2026", "14/11/2026"), titulo("9", 1, ref, "30/12/2026")]
        pd.DataFrame(linhas, columns=COLS).to_csv(caminho, sep=";", index=False, encoding="cp1252")
    b0, r0 = regras.carregar_base(ontem_csv)
    b1, r1 = regras.carregar_base(hoje_csv)
    p = regras.Parametros()
    marcado = regras.marcar_novos(regras.boletos(b1, p), regras.boletos(b0, p), "boletos")
    assert marcado["NOVO"].tolist() == [True]

    pasta = tmp_path / "hist"
    historico.guardar(ontem_csv, r0, pasta)
    historico.guardar(hoje_csv, r1, pasta)
    assert historico.anterior(pasta, r1)[0] == date(2026, 11, 24)
    assert historico.anterior(pasta, r0) is None


def test_ficha_ignora_parcelas_substituidas(carregar):
    base, ref = carregar([
        titulo("1", 1, "01/09/2026", "01/10/2026", 300, status="S"),
        titulo("1", 2, "01/09/2026", "01/11/2026", 150),
        titulo("1", 3, "01/09/2026", "01/12/2026", 150),
    ])
    ficha = regras.ficha_cliente(base, ref, "1", regras.Parametros())
    assert ficha["resumo"]["em_aberto"] == 300  # a parcela S não conta
    assert ficha["compras"][0]["parcelas"] == 2
