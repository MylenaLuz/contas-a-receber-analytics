"""
API do painel. A base é lida do CSV UMA vez e fica em memória; cada pedido
só aplica as regras com os parâmetros recebidos. É isso que deixa o painel
rápido: mudar uma regra não relê nem reprocessa o arquivo.

Rodar:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import (configuracao, exportar, fila, historico, insights, previsao, qualidade, recuperacao, regras, risco, serie,
               tratativas, variacao)
from .regras import Parametros

DADOS = Path(__file__).resolve().parents[2] / "data"
CAMINHO_CSV = Path(os.getenv("CAMINHO_CSV", DADOS / "titulos.csv"))
PASTA_HISTORICO = Path(os.getenv("PASTA_HISTORICO", DADOS / "historico"))
TRATATIVAS_DB = Path(os.getenv("TRATATIVAS_DB", DADOS / "tratativas.db"))
# códigos de "clientes" que são lançamentos financeiros (rendimentos, juros, transferências, holding)
EXCLUSOES = frozenset(os.getenv("EXCLUSOES", "900001,900002,900003,900004").split(","))

app = FastAPI(title="Contas a Receber · Conferências diárias", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["*"], expose_headers=["Content-Disposition"])


# ---------------------------------------------------------------- carga e cache

@lru_cache(maxsize=1)
def _base_em_cache(caminho: str, mtime: float):
    """Carrega a base e guarda a cópia do dia. Refeito sozinho quando o arquivo muda (outro mtime)."""
    base, data_ref = regras.carregar_base(caminho, EXCLUSOES)
    historico.guardar(Path(caminho), data_ref, PASTA_HISTORICO)
    return base, data_ref


@lru_cache(maxsize=6)
def _anterior_em_cache(caminho: str, mtime: float):
    return regras.carregar_base(caminho, EXCLUSOES)


def base_atual():
    if not CAMINHO_CSV.exists():
        raise HTTPException(503, f"Arquivo não encontrado: {CAMINHO_CSV.name}. Rode: python -m app.gerar_dados")
    return _base_em_cache(str(CAMINHO_CSV), CAMINHO_CSV.stat().st_mtime)


def base_anterior(data_ref):
    """A base do dia anterior, ou None se ainda não há cópia guardada."""
    achada = historico.anterior(PASTA_HISTORICO, data_ref)
    if not achada:
        return None
    _, caminho = achada
    return _anterior_em_cache(str(caminho), caminho.stat().st_mtime)


def parametros(
    dias_boleto: int = Query(10, ge=0, le=365),
    dias_carteira: int = Query(5, ge=0, le=365),
    dias_inadimplente: int = Query(1, ge=0, le=365),
    janela_vendas: int = Query(90, ge=1, le=3650),
    prazo_limite: int = Query(75, ge=0, le=3650),
    janela_prazo: int = Query(15, ge=1, le=3650),
) -> Parametros:
    return Parametros(dias_boleto=dias_boleto, dias_carteira=dias_carteira,
                      dias_inadimplente=dias_inadimplente, janela_vendas=janela_vendas,
                      prazo_limite=prazo_limite, janela_prazo=janela_prazo, exclusoes=EXCLUSOES)


# ---------------------------------------------------------------- listas

LISTAS = {
    "boletos": lambda base, ref, p: regras.boletos(base, p),
    "carteiras": lambda base, ref, p: regras.carteiras(base, p),
    "liberacao": regras.liberacao,
    "prazo_medio": regras.prazo_medio,
    "inadimplentes": lambda base, ref, p: regras.inadimplentes(base, p),
}
TITULOS = {"boletos": "Boletos vencidos", "carteiras": "Carteiras em aberto", "liberacao": "Liberação inadimplentes",
           "prazo_medio": "Prazo médio", "inadimplentes": "Inadimplentes"}


@lru_cache(maxsize=256)
def _lista_anterior(nome: str, caminho: str, mtime: float, p: Parametros):
    """A mesma lista calculada sobre o arquivo de ontem (fica em cache por parâmetros)."""
    base, ref = _anterior_em_cache(caminho, mtime)
    return LISTAS[nome](base, ref, p)


def calcular(nome: str, dados, p: Parametros) -> tuple[pd.DataFrame, str | None]:
    """A lista de hoje com a coluna NOVO e a data com que foi comparada."""
    base, data_ref = dados
    hoje = LISTAS[nome](base, data_ref, p)
    achada = historico.anterior(PASTA_HISTORICO, data_ref)
    if not achada:
        return regras.marcar_novos(hoje, None, nome), None
    data_ant, caminho = achada
    ontem = _lista_anterior(nome, str(caminho), caminho.stat().st_mtime, p)
    return regras.marcar_novos(hoje, ontem[regras.CHAVES[nome]], nome), data_ant.isoformat()


def _validar(nome: str):
    if nome not in LISTAS:
        raise HTTPException(404, f"Lista desconhecida: {nome}")


# ---------------------------------------------------------------- endpoints

@app.get("/api/resumo")
def resumo(p: Parametros = Depends(parametros), dados=Depends(base_atual)):
    """Tudo o que o painel mostra: cartões, gráficos e o status dos dados."""
    inicio = time.perf_counter()
    base, data_ref = dados
    listas = {}
    comparado = None
    for nome in ("boletos", "carteiras", "liberacao", "prazo_medio"):
        listas[nome], comparado = calcular(nome, dados, p)
    tem = comparado is not None
    return {
        "dados": {"data_referencia": data_ref.isoformat(), "status": regras.status_dados(data_ref),
                  "titulos_na_base": int(len(base)), "comparado_com": comparado},
        "cartoes": {
            "boletos": regras.cartao(listas["boletos"], com_anterior=tem),
            "carteiras": regras.cartao(listas["carteiras"], com_anterior=tem),
            "liberacao": regras.cartao(listas["liberacao"], com_anterior=tem),
            "prazo_medio": regras.cartao(listas["prazo_medio"], "VALOR_TOTAL", com_anterior=tem),
        },
        "faixas_boletos": regras.faixas_boletos(listas["boletos"]),
        "top_devedores": regras.top_devedores(regras.inadimplentes(base, p)),
        "ms": round((time.perf_counter() - inicio) * 1000, 1),
    }


@app.get("/api/lista/{nome}")
def lista(nome: str, limite: int = Query(500, ge=1, le=5000), so_novos: bool = False,
          p: Parametros = Depends(parametros), dados=Depends(base_atual)):
    """As linhas de uma conferência, para a tabela de detalhe."""
    _validar(nome)
    df, comparado = calcular(nome, dados, p)
    novos = int(df["NOVO"].sum()) if comparado else None
    if so_novos:
        df = df[df["NOVO"]]
    total = len(df)
    df = df.head(limite).copy()
    for col in df.columns:  # datas e categorias viram texto para o JSON
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].dt.strftime("%Y-%m-%d")
        elif isinstance(df[col].dtype, pd.CategoricalDtype):
            df[col] = df[col].astype(str)
    df = df.drop(columns=[c for c in ("ENTRADA", "PRAZO_DIAS") if c in df.columns]).round(2)
    return {"total": total, "novos": novos, "comparado_com": comparado, "linhas": df.to_dict(orient="records")}


@app.get("/api/exportar/{nome}")
def exportar_lista(nome: str, so_novos: bool = False, p: Parametros = Depends(parametros),
                   dados=Depends(base_atual)):
    """A lista inteira (sem limite de linhas) em Excel."""
    _validar(nome)
    df, comparado = calcular(nome, dados, p)
    if so_novos:
        df = df[df["NOVO"]]
    arquivo = exportar.para_xlsx(df, nome, TITULOS[nome], com_novos=comparado is not None)
    nome_arquivo = f"{nome}{'_novos' if so_novos else ''}_{dados[1].isoformat()}.xlsx"
    return Response(arquivo, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'})


@app.get("/api/cliente/{codigo}")
def cliente(codigo: str, p: Parametros = Depends(parametros), dados=Depends(base_atual)):
    """Página do cliente: em aberto, vencido, compras e em quais conferências ele aparece."""
    base, data_ref = dados
    ficha = regras.ficha_cliente(base, data_ref, codigo, p)
    if ficha is None:
        raise HTTPException(404, "Cliente não encontrado na base")
    ficha["nas_listas"] = [nome for nome in ("boletos", "carteiras", "liberacao", "prazo_medio")
                           if (LISTAS[nome](base, data_ref, p)["CD_ENTIDADE"] == codigo).any()]
    a = analise()
    ficha["historico"] = serie.historico_cliente(a.serie, codigo)
    if codigo in a.scores.index:
        sc = a.scores.loc[codigo]
        ficha["score"] = {"prob": round(float(sc["prob"]), 4), "nota": sc["nota"], "motivos": list(sc["motivos"])}
    else:
        ficha["score"] = None
    t, prom, resumo_t = _tratativas(a)
    ficha["tratativas"] = tratativas.lista_cliente(t, prom, codigo)
    taxa = resumo_t["taxa_cumprimento"].get(codigo) if codigo in resumo_t.index else None
    ficha["taxa_promessas"] = None if taxa is None or pd.isna(taxa) else float(taxa)
    return ficha


@app.get("/api/saude")
def saude():
    """O painel consulta isto a cada minuto: se `versao` mudou, chegou arquivo novo do ERP."""
    if not CAMINHO_CSV.exists():
        return {"ok": False, "versao": None, "data_referencia": None}
    st = CAMINHO_CSV.stat()
    _, data_ref = base_atual()
    return {"ok": True, "versao": f"{st.st_mtime_ns}-{st.st_size}", "data_referencia": data_ref.isoformat()}


# ================================================================ análises (v2)
#
# Tudo o que depende do histórico é calculado UMA vez por versão do arquivo, com os
# parâmetros PADRÃO (a régua histórica não muda quando alguém mexe na lateral), e
# fica em cache até o ERP gravar um arquivo novo.

@dataclass
class Analise:
    base: pd.DataFrame
    ref: date
    serie: serie.Serie
    anterior: tuple[pd.DataFrame, date] | None
    rec: recuperacao.Recuperacao
    modelo: risco.Modelo
    scores: pd.DataFrame
    qualidade: dict
    migracao: dict | None
    previsoes: dict
    copias: dict


def _copias_ate(data_ref: date) -> dict[date, Path]:
    return {d: c for d, c in historico._copias(PASTA_HISTORICO).items() if d <= data_ref}


def _assinatura(copias: dict[date, Path]) -> tuple:
    return tuple((d, str(c), c.stat().st_mtime_ns) for d, c in sorted(copias.items()))


@lru_cache(maxsize=1)
def _serie_em_cache(assinatura: tuple) -> serie.Serie:
    copias = [(d, Path(c)) for d, c, _ in assinatura]
    return serie.montar(copias, EXCLUSOES, PASTA_HISTORICO / ".serie")


def _base_da_copia(caminho: Path):
    return _anterior_em_cache(str(caminho), caminho.stat().st_mtime)


@lru_cache(maxsize=1)
def _analise_em_cache(caminho: str, mtime: float, assinatura: tuple) -> Analise:
    base, ref = _base_em_cache(caminho, mtime)
    s = _serie_em_cache(assinatura)
    copias = {d: Path(c) for d, c, _ in assinatura}
    p0 = Parametros(exclusoes=EXCLUSOES)
    anteriores = [d for d in s.datas if d < ref]
    anterior = _base_da_copia(copias[anteriores[-1]]) if anteriores else None

    rec = recuperacao.Recuperacao(s, ref)
    # o modelo aprende com o que aconteceu desde uma cópia de ~30 dias atrás (ou a mais antiga, se tiver 3+ semanas)
    candidatas = [d for d in anteriores if (ref - d).days >= 30] or [d for d in anteriores if (ref - d).days >= 21]
    if candidatas:
        b0, r0 = _base_da_copia(copias[candidatas[-1]])
        modelo = risco.treinar(b0, r0, base, ref, p0)
    else:
        modelo = risco.treinar(base.iloc[0:0], ref, base, ref, p0)  # sem histórico: pesos padrão
    scores = risco.pontuar_clientes(modelo, base, ref, p0)
    q = qualidade.verificar(base, ref, anterior, s.metricas["linhas"])
    mig = variacao.migracao(anterior[0], base, p0) if anterior else None
    return Analise(base, ref, s, anterior, rec, modelo, scores, q, mig, {}, copias)


def analise() -> Analise:
    base_atual()  # garante que a cópia de hoje foi guardada no histórico
    caminho = str(CAMINHO_CSV)
    mtime = CAMINHO_CSV.stat().st_mtime
    _, ref = _base_em_cache(caminho, mtime)
    return _analise_em_cache(caminho, mtime, _assinatura(_copias_ate(ref)))


def _previsao(a: Analise, horizonte: int) -> dict:
    if horizonte not in a.previsoes:
        a.previsoes[horizonte] = previsao.prever(a.base, a.ref, Parametros(exclusoes=EXCLUSOES), a.modelo, a.rec,
                                                 horizonte)
    return a.previsoes[horizonte]


def _tratativas(a: Analise) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(todas, promessas avaliadas, resumo por cliente). Lido a cada pedido: muda quando alguém registra."""
    t = tratativas.todas(TRATATIVAS_DB)
    prom = tratativas.avaliar_promessas(t, a.serie.pagamentos(), a.ref)
    return t, prom, tratativas.por_cliente(t, prom, a.ref)


# ---------------------------------------------------------------- insights do dia

def insights_do_dia(p: Parametros, maximo: int = 8) -> dict:
    a = analise()
    _, prom, _ = _tratativas(a)
    nomes = a.base.drop_duplicates("CD_ENTIDADE").set_index("CD_ENTIDADE")
    ctx = {
        "hoje": a.ref, "datas": a.serie.datas, "metricas": a.serie.metricas, "eventos": a.serie.eventos,
        "cliente_dia": a.serie.cliente_dia, "base": a.base, "inadimplentes": regras.inadimplentes(a.base, p),
        "scores": a.scores, "qualidade": a.qualidade, "migracao": a.migracao, "previsao": _previsao(a, 7),
        "promessas": prom, "nomes": nomes["NM_RAZAOSOC"], "regiao": nomes["DS_REGIAO"],
        "anterior": a.anterior[1] if a.anterior else None,
    }
    return insights.gerar(ctx, maximo)


@app.get("/api/insights")
def api_insights(maximo: int = Query(8, ge=1, le=30), p: Parametros = Depends(parametros)):
    """Os principais acontecimentos do dia, já em frase, ordenados por relevância."""
    return insights_do_dia(p, maximo)


# ---------------------------------------------------------------- por que mudou

PONTES = {**LISTAS, "vencidos": lambda base, ref, p: regras.vencidos(base, p)}
CHAVES_PONTE = {**regras.CHAVES, "vencidos": ["CD_EMPRESA", "NR_TITULO"]}


@app.get("/api/variacao/{nome}")
def api_variacao(nome: str, p: Parametros = Depends(parametros)):
    """Ponte de ontem para hoje: o que entrou, o que saiu e por quê. A soma bate com o cartão."""
    if nome not in PONTES or nome == "inadimplentes":
        raise HTTPException(404, f"Sem explicação de variação para: {nome}")
    a = analise()
    if a.anterior is None:
        raise HTTPException(409, "Ainda não há arquivo do dia anterior para comparar")
    b0, r0 = a.anterior
    hoje = PONTES[nome](a.base, a.ref, p)
    ontem = PONTES[nome](b0, r0, p)
    coluna = "VALOR_TOTAL" if nome == "prazo_medio" else "VR_TITULO"
    out = variacao.ponte(hoje, ontem, a.base, b0, CHAVES_PONTE[nome], coluna)
    return {"lista": nome, "data": a.ref.isoformat(), "comparado_com": r0.isoformat(), **out}


# ---------------------------------------------------------------- tendências

@app.get("/api/serie")
def api_serie():
    """Métricas de cada dia do histórico (com os parâmetros padrão)."""
    a = analise()
    return {"dias": serie.serie_metricas(a.serie)}


@app.get("/api/migracao")
def api_migracao(dias: int = Query(1, ge=1, le=60)):
    """Matriz de migração: onde está hoje o dinheiro que estava em aberto `dias` dias úteis atrás."""
    a = analise()
    anteriores = [d for d in a.serie.datas if d < a.ref]
    if not anteriores:
        raise HTTPException(409, "Ainda não há histórico para comparar")
    d = anteriores[-min(dias, len(anteriores))]
    b, r = _base_da_copia(a.copias[d])
    return {"de": r.isoformat(), "ate": a.ref.isoformat(), **variacao.migracao(b, a.base, Parametros())}


@app.get("/api/recuperacao")
def api_recuperacao():
    """Curva de recuperação (Kaplan-Meier, ponderada por valor)."""
    a = analise()
    return recuperacao.curva(a.serie, a.ref)


@app.get("/api/regioes")
def api_regioes(p: Parametros = Depends(parametros)):
    """Vencido, em aberto e % de inadimplência por região, com a variação em 5 dias úteis."""
    a = analise()
    abertos = a.base[a.base["FG_STATUS"] == p.status_aberto]
    venc = abertos[abertos["DIAS_ATRASO"] >= p.dias_inadimplente]
    g = pd.DataFrame({
        "em_aberto": abertos.groupby("DS_REGIAO")["VR_TITULO"].sum(),
        "vencido": venc.groupby("DS_REGIAO")["VR_TITULO"].sum(),
        "clientes_inadimplentes": venc.groupby("DS_REGIAO")["CD_ENTIDADE"].nunique(),
    }).fillna(0)
    anteriores = [d for d in a.serie.datas if d < a.ref]
    variacao_5d = {}
    if len(anteriores) >= 5:
        ref5 = anteriores[-5]
        regiao = a.base.drop_duplicates("CD_ENTIDADE").set_index("CD_ENTIDADE")["DS_REGIAO"]
        cd = a.serie.cliente_dia[a.serie.cliente_dia["data"] == ref5]
        antes = cd.groupby(cd["CD_ENTIDADE"].map(regiao))["vencido"].sum()
        variacao_5d = {r: float(g.loc[r, "vencido"] - antes.get(r, 0.0)) for r in g.index}
    return {"regioes": [
        {"regiao": r, "em_aberto": round(float(x.em_aberto), 2), "vencido": round(float(x.vencido), 2),
         "inadimplencia": round(float(x.vencido / x.em_aberto), 4) if x.em_aberto else 0.0,
         "clientes_inadimplentes": int(x.clientes_inadimplentes),
         "variacao_5d": round(variacao_5d[r], 2) if r in variacao_5d else None}
        for r, x in g.sort_values("vencido", ascending=False).iterrows()]}


# ---------------------------------------------------------------- previsão e risco

@app.get("/api/previsao")
def api_previsao(horizonte: int = Query(7, ge=1, le=60)):
    """Quanto deve entrar de caixa nos próximos `horizonte` dias, com faixa de 80%."""
    return _previsao(analise(), horizonte)


@app.get("/api/modelo")
def api_modelo():
    """Como o score de risco foi treinado e quão bom ele é (AUC no grupo de teste)."""
    a = analise()
    dist = a.scores["nota"].value_counts().reindex(["A", "B", "C", "D", "E"], fill_value=0)
    return {**a.modelo.info, "treinado": a.modelo.treinado, "variaveis": risco.VARIAVEIS,
            "notas": [{"nota": n, "clientes": int(c)} for n, c in dist.items()],
            "limites": [{"nota": n, "ate": lim} for lim, n in risco.NOTAS]}


# ---------------------------------------------------------------- cobrança

@app.get("/api/fila")
def api_fila(limite: int = Query(40, ge=1, le=500), p: Parametros = Depends(parametros)):
    """Fila de cobrança do dia, do cliente mais importante para o menos."""
    a = analise()
    _, _, resumo_t = _tratativas(a)
    return {"data": a.ref.isoformat(), **fila.montar(a.base, a.ref, p, a.rec, a.scores, resumo_t, limite)}


class NovaTratativa(BaseModel):
    cd_entidade: str = Field(min_length=1, max_length=20)
    tipo: Literal["ligacao", "email", "promessa", "negociacao", "liberacao", "outro"]
    observacao: str = Field("", max_length=1000)
    responsavel: str = Field("", max_length=80)
    data_promessa: date | None = None
    valor_promessa: float | None = Field(None, ge=0)


@app.get("/api/tratativas/{codigo}")
def api_tratativas_cliente(codigo: str):
    a = analise()
    t, prom, _ = _tratativas(a)
    return {"tratativas": tratativas.lista_cliente(t, prom, codigo), "tipos": tratativas.TIPOS}


@app.post("/api/tratativas", status_code=201)
def api_registrar(nova: NovaTratativa):
    try:
        return tratativas.registrar(TRATATIVAS_DB, nova.cd_entidade, nova.tipo, nova.observacao, nova.responsavel,
                                    nova.data_promessa, nova.valor_promessa)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.delete("/api/tratativas/{id_}", status_code=204)
def api_apagar(id_: int):
    if not tratativas.apagar(TRATATIVAS_DB, id_):
        raise HTTPException(404, "Tratativa não encontrada")
    return Response(status_code=204)


# ---------------------------------------------------------------- qualidade

@app.get("/api/qualidade")
def api_qualidade():
    """Verificações do arquivo de hoje (repetidos, sumiços, variação de linhas...)."""
    a = analise()
    return {"data": a.ref.isoformat(), **a.qualidade}


# ---------------------------------------------------------------- envio do relatório

class ConfigEnvio(BaseModel):
    destinatarios: list[str] = Field(default_factory=list, max_length=configuracao.MAX_DESTINATARIOS)
    so_alertas: bool = False


class PedidoEnvio(BaseModel):
    canal: Literal["email", "teams"] = "email"
    destinatarios: list[str] | None = None  # vazio = os salvos


@app.get("/api/envio")
def api_envio():
    """Destinatários escolhidos e quais canais o servidor tem configurados (sem nenhum segredo)."""
    return {**configuracao.ler(TRATATIVAS_DB), "canais": configuracao.canais()}


@app.put("/api/envio")
def api_salvar_envio(c: ConfigEnvio):
    try:
        return {**configuracao.salvar(TRATATIVAS_DB, c.destinatarios, c.so_alertas), "canais": configuracao.canais()}
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/envio/previa")
def api_previa():
    """O e-mail exatamente como vai sair (HTML)."""
    from . import notificar
    resumo = insights_do_dia(Parametros(exclusoes=EXCLUSOES), 6)
    return Response(notificar.pagina(resumo, os.getenv("PAINEL_URL")), media_type="text/html")


@app.post("/api/envio/agora")
def api_enviar_agora(pedido: PedidoEnvio):
    """Envia o resumo do dia agora, pelo canal escolhido."""
    from . import notificar
    try:
        para = (configuracao.validar_emails(pedido.destinatarios) if pedido.destinatarios
                else configuracao.destinatarios(TRATATIVAS_DB))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    resumo = insights_do_dia(Parametros(exclusoes=EXCLUSOES), 6)
    try:
        if pedido.canal == "email":
            notificar.enviar_email(resumo, os.getenv("PAINEL_URL"), para)
        else:
            notificar.enviar_teams(resumo, os.getenv("PAINEL_URL"))
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    except Exception as e:  # noqa: BLE001 - erro do servidor de e-mail/Teams volta legível para a tela
        raise HTTPException(502, f"Falha ao enviar: {e}") from e
    return {"enviado": True, "canal": pedido.canal, "para": para if pedido.canal == "email" else []}
