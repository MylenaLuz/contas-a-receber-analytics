"""Testes da API sobre a base fictícia gerada com a semente padrão."""
import pytest
from io import BytesIO

import openpyxl
from fastapi.testclient import TestClient

from app import gerar_dados, main


@pytest.fixture(scope="module")
def cliente(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("dados")
    caminho = pasta / "titulos.csv"
    df = gerar_dados.gerar(n_clientes=300)
    df.to_csv(caminho, sep=";", index=False, encoding="cp1252")
    ontem, data_ontem = gerar_dados.dia_anterior(df)
    (pasta / "historico").mkdir()
    ontem.to_csv(pasta / "historico" / f"titulos_{data_ontem.isoformat()}.csv", sep=";", index=False,
                 encoding="cp1252")
    main.CAMINHO_CSV, main.PASTA_HISTORICO = caminho, pasta / "historico"
    for f in (main._base_em_cache, main._anterior_em_cache, main._lista_anterior):
        f.cache_clear()
    return TestClient(main.app)


def test_resumo_traz_os_quatro_cartoes(cliente):
    r = cliente.get("/api/resumo")
    assert r.status_code == 200
    corpo = r.json()
    assert set(corpo["cartoes"]) == {"boletos", "carteiras", "liberacao", "prazo_medio"}
    assert corpo["dados"]["status"] in {"em dia", "desatualizado"}


def test_aumentar_o_limite_nunca_aumenta_a_lista(cliente):
    com_10 = cliente.get("/api/resumo", params={"dias_boleto": 10}).json()["cartoes"]["boletos"]["quantidade"]
    com_30 = cliente.get("/api/resumo", params={"dias_boleto": 30}).json()["cartoes"]["boletos"]["quantidade"]
    assert com_30 <= com_10


def test_lista_bate_com_o_cartao(cliente):
    cartao = cliente.get("/api/resumo").json()["cartoes"]["carteiras"]["quantidade"]
    assert cliente.get("/api/lista/carteiras").json()["total"] == cartao


def test_exclusoes_nao_aparecem(cliente):
    linhas = cliente.get("/api/lista/liberacao", params={"limite": 5000}).json()["linhas"]
    assert not {l["CD_ENTIDADE"] for l in linhas} & main.EXCLUSOES


def test_lista_desconhecida(cliente):
    assert cliente.get("/api/lista/xpto").status_code == 404


# ---------------------------------------------------------------- novos desde ontem

def test_compara_com_o_dia_anterior(cliente):
    dados = cliente.get("/api/resumo").json()["dados"]
    assert dados["comparado_com"] is not None and dados["comparado_com"] < dados["data_referencia"]


def test_so_novos_bate_com_o_contador(cliente):
    cartao = cliente.get("/api/resumo").json()["cartoes"]["liberacao"]
    lista = cliente.get("/api/lista/liberacao", params={"so_novos": True, "limite": 5000}).json()
    assert lista["total"] == cartao["novos"] <= cartao["quantidade"]
    assert all(l["NOVO"] for l in lista["linhas"])


def test_cada_dia_guarda_sua_copia(cliente):
    cliente.get("/api/resumo")
    datas = sorted(p.name for p in main.PASTA_HISTORICO.iterdir())
    assert len(datas) == 2  # o dia anterior e o de hoje, guardado ao carregar


# ---------------------------------------------------------------- cliente

def test_ficha_do_maior_devedor(cliente):
    top = cliente.get("/api/resumo").json()["top_devedores"][0]
    ficha = cliente.get(f"/api/cliente/{top['codigo']}").json()
    assert ficha["cliente"]["nome"] == top["cliente"]
    assert ficha["resumo"]["vencido"] == top["valor"]
    assert ficha["resumo"]["em_aberto"] >= ficha["resumo"]["vencido"]
    assert round(sum(t["valor"] for t in ficha["abertos"]), 2) == ficha["resumo"]["em_aberto"]
    assert "liberacao" in ficha["nas_listas"] or ficha["resumo"]["comprado_janela"] == 0


def test_cliente_inexistente(cliente):
    assert cliente.get("/api/cliente/000").status_code == 404


# ---------------------------------------------------------------- exportar

def test_exportar_traz_a_lista_inteira(cliente):
    total = cliente.get("/api/lista/boletos").json()["total"]
    r = cliente.get("/api/exportar/boletos")
    assert r.status_code == 200 and "boletos_" in r.headers["content-disposition"]
    ws = openpyxl.load_workbook(BytesIO(r.content)).active
    assert ws.max_row - 1 == total
    cab = [c.value for c in ws[1]]
    assert cab[0] == "Novo hoje" and "Valor" in cab
    assert ws.cell(row=2, column=cab.index("Valor") + 1).number_format == '"R$" #,##0.00'
