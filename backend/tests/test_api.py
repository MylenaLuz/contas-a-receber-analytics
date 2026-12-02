"""Testes da API sobre a base fictícia gerada com a semente padrão."""
import pytest
from io import BytesIO

import openpyxl
from fastapi.testclient import TestClient

from app import gerar_dados, main

DIAS_HISTORICO = 12


@pytest.fixture(scope="module")
def cliente(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("dados")
    caminho = pasta / "titulos.csv"
    mundo = gerar_dados.gerar_mundo(n_clientes=300)
    hoje = mundo["DT_EMISSAO"].max().date()
    gerar_dados.gravar(gerar_dados.foto(mundo, hoje), caminho)
    gerar_dados.gravar_historico(mundo, pasta / "historico", DIAS_HISTORICO)
    main.CAMINHO_CSV, main.PASTA_HISTORICO = caminho, pasta / "historico"
    main.TRATATIVAS_DB = pasta / "tratativas.db"
    for f in (main._base_em_cache, main._anterior_em_cache, main._lista_anterior, main._serie_em_cache,
              main._analise_em_cache):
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
    datas = sorted(p.name for p in main.PASTA_HISTORICO.glob("titulos_*.csv"))
    assert len(datas) == DIAS_HISTORICO + 1  # o histórico e o de hoje, guardado ao carregar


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


# ---------------------------------------------------------------- análises (v2)

def test_saude_traz_versao_do_arquivo(cliente):
    s = cliente.get("/api/saude").json()
    assert s["ok"] and s["versao"] and s["data_referencia"]


def test_insights_do_dia(cliente):
    r = cliente.get("/api/insights").json()
    assert r["falhas"] == []
    assert r["dias_de_historico"] == DIAS_HISTORICO + 1 and not r["aprendendo"]
    scores = [i["score"] for i in r["insights"]]
    assert scores == sorted(scores, reverse=True)
    assert len({i["id"] for i in r["insights"]}) == len(r["insights"])  # id estável e único
    for i in r["insights"]:
        assert i["severidade"] in {"alta", "media", "baixa", "positiva"} and i["texto"]


def test_cliente_plantado_aparece_nos_insights(cliente):
    """O gerador planta um bom cliente que parou de pagar e comprou no último dia."""
    ids = [i["id"] for i in cliente.get("/api/insights", params={"maximo": 30}).json()["insights"]]
    assert any(i.startswith("liberacao:") for i in ids)


def test_ponte_bate_com_o_cartao(cliente):
    resumo = cliente.get("/api/resumo").json()["cartoes"]
    for nome in ("boletos", "carteiras", "liberacao", "prazo_medio"):
        v = cliente.get(f"/api/variacao/{nome}").json()
        assert v["hoje"]["valor"] == pytest.approx(resumo[nome]["valor"], abs=0.01)
        soma = v["ontem"]["valor"] + sum(p["valor"] for p in v["passos"])
        assert soma == pytest.approx(v["hoje"]["valor"], abs=0.05)
        assert v["entraram"] == resumo[nome]["novos"]


def test_ponte_do_total_vencido(cliente):
    v = cliente.get("/api/variacao/vencidos").json()
    assert v["ontem"]["valor"] + sum(p["valor"] for p in v["passos"]) == pytest.approx(v["hoje"]["valor"], abs=0.05)
    assert cliente.get("/api/variacao/xpto").status_code == 404


def test_serie_tem_um_ponto_por_dia(cliente):
    dias = cliente.get("/api/serie").json()["dias"]
    assert len(dias) == DIAS_HISTORICO + 1
    assert dias[0]["recebido"] is None and dias[-1]["recebido"] is not None


def test_migracao_soma_o_que_estava_em_aberto(cliente):
    m = cliente.get("/api/migracao", params={"dias": 5}).json()
    assert m["de"] < m["ate"]
    assert sum(l["total"] for l in m["linhas"]) == pytest.approx(m["total"], abs=0.1)
    for l in m["linhas"]:
        if l["total"]:
            assert sum(d["pct"] for d in l["para"]) == pytest.approx(1, abs=0.01)


def test_curva_de_recuperacao_cresce(cliente):
    c = cliente.get("/api/recuperacao").json()
    rec = [p["recuperado"] for p in c["pontos"]]
    assert rec and rec == sorted(rec) and 0 <= rec[-1] <= 1


def test_previsao_menor_que_o_nominal(cliente):
    p = cliente.get("/api/previsao", params={"horizonte": 14}).json()
    assert len(p["por_dia"]) == 14
    assert p["a_vencer"]["esperado"] <= p["a_vencer"]["nominal"]
    assert p["faixa_80"][0] <= p["total_esperado"] <= p["faixa_80"][1] + 0.01


def test_modelo_informa_a_qualidade(cliente):
    m = cliente.get("/api/modelo").json()
    assert sum(n["clientes"] for n in m["notas"]) > 0
    assert "treinado" in m


def test_regioes(cliente):
    r = cliente.get("/api/regioes").json()["regioes"]
    total = cliente.get("/api/lista/inadimplentes", params={"limite": 5000}).json()["linhas"]
    assert sum(x["vencido"] for x in r) == pytest.approx(sum(l["VALOR_VENCIDO"] for l in total), abs=0.1)


def test_qualidade(cliente):
    q = cliente.get("/api/qualidade").json()
    assert q["status"] in {"ok", "alerta", "erro"}
    assert {c["id"] for c in q["checks"]} >= {"data", "duplicados", "linhas", "sumiram"}


def test_tratativa_tira_cliente_da_fila_e_aparece_na_ficha(cliente):
    fila = cliente.get("/api/fila").json()
    primeiro = fila["fila"][0]["codigo"]
    r = cliente.post("/api/tratativas", json={"cd_entidade": primeiro, "tipo": "promessa",
                                              "data_promessa": "2099-01-10", "valor_promessa": 100})
    assert r.status_code == 201
    depois = cliente.get("/api/fila").json()
    assert primeiro not in [f["codigo"] for f in depois["fila"]]
    assert primeiro in [f["codigo"] for f in depois["aguardando"]]
    ficha = cliente.get(f"/api/cliente/{primeiro}").json()
    assert ficha["tratativas"][0]["situacao"] == "pendente"
    assert len(ficha["historico"]) == DIAS_HISTORICO + 1 and ficha["score"]["nota"] in "ABCDE"
    assert cliente.delete(f"/api/tratativas/{r.json()['id']}").status_code == 204
    assert cliente.delete(f"/api/tratativas/{r.json()['id']}").status_code == 404


def test_promessa_sem_data_e_recusada(cliente):
    assert cliente.post("/api/tratativas", json={"cd_entidade": "1", "tipo": "promessa"}).status_code == 422
    assert cliente.post("/api/tratativas", json={"cd_entidade": "1", "tipo": "xpto"}).status_code == 422


def test_resumo_por_email_e_teams(cliente, tmp_path):
    from app import notificar
    previa = tmp_path / "resumo.html"
    assert notificar.main_cli(["--previa", str(previa)]) == 0
    assert "Contas a Receber" in previa.read_text(encoding="utf-8")
    resumo = main.insights_do_dia(main.Parametros(exclusoes=main.EXCLUSOES))
    card = notificar.cartao_teams(resumo, "http://painel")
    assert card["attachments"][0]["content"]["type"] == "AdaptiveCard"


# ---------------------------------------------------------------- envio do relatório

def test_destinatarios_escolhidos_no_painel(cliente, monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    r = cliente.put("/api/envio", json={"destinatarios": [" a@empresa.com.br", "A@empresa.com.br", "b@x.com"],
                                        "so_alertas": False})
    assert r.status_code == 200 and r.json()["destinatarios"] == ["a@empresa.com.br", "b@x.com"]
    assert cliente.get("/api/envio").json()["canais"] == {"email": False, "teams": False}
    assert cliente.put("/api/envio", json={"destinatarios": ["nao-e-email"]}).status_code == 422
    assert "Contas a Receber" in cliente.get("/api/envio/previa").text
    # sem servidor configurado, o envio explica o que falta em vez de quebrar
    r = cliente.post("/api/envio/agora", json={"canal": "email"})
    assert r.status_code == 409 and "SMTP_HOST" in r.json()["detail"]


def test_envio_usa_os_escolhidos(cliente, monkeypatch):
    from app import notificar
    enviados = {}
    monkeypatch.setenv("SMTP_HOST", "smtp.exemplo")
    monkeypatch.setattr(notificar, "enviar_email", lambda resumo, url, para: enviados.update(para=para))
    cliente.put("/api/envio", json={"destinatarios": ["c@empresa.com.br"]})
    r = cliente.post("/api/envio/agora", json={"canal": "email"})
    assert r.status_code == 200 and enviados["para"] == ["c@empresa.com.br"]
    cliente.post("/api/envio/agora", json={"canal": "email", "destinatarios": ["d@empresa.com.br"]})
    assert enviados["para"] == ["d@empresa.com.br"]
