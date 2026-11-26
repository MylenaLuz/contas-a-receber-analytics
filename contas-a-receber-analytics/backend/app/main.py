"""
API do painel. A base é lida do CSV UMA vez e fica em memória; cada pedido
só aplica as regras com os parâmetros recebidos. É isso que deixa o painel
rápido: mudar uma regra não relê nem reprocessa o arquivo.

Rodar:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import os
import time
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from . import exportar, historico, regras
from .regras import Parametros

DADOS = Path(__file__).resolve().parents[2] / "data"
CAMINHO_CSV = Path(os.getenv("CAMINHO_CSV", DADOS / "titulos.csv"))
PASTA_HISTORICO = Path(os.getenv("PASTA_HISTORICO", DADOS / "historico"))
# códigos de "clientes" que são lançamentos financeiros (rendimentos, juros, transferências, holding)
EXCLUSOES = frozenset(os.getenv("EXCLUSOES", "900001,900002,900003,900004").split(","))

app = FastAPI(title="Contas a Receber · Conferências diárias", version="1.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["GET"],
                   allow_headers=["*"], expose_headers=["Content-Disposition"])


# ---------------------------------------------------------------- carga e cache

@lru_cache(maxsize=1)
def _base_em_cache(caminho: str, mtime: float):
    """Carrega a base e guarda a cópia do dia. Refeito sozinho quando o arquivo muda (outro mtime)."""
    base, data_ref = regras.carregar_base(caminho, EXCLUSOES)
    historico.guardar(Path(caminho), data_ref, PASTA_HISTORICO)
    return base, data_ref


@lru_cache(maxsize=2)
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
    return LISTAS[nome](base, ref, p)[regras.CHAVES[nome]]


def calcular(nome: str, dados, p: Parametros) -> tuple[pd.DataFrame, str | None]:
    """A lista de hoje com a coluna NOVO e a data com que foi comparada."""
    base, data_ref = dados
    hoje = LISTAS[nome](base, data_ref, p)
    achada = historico.anterior(PASTA_HISTORICO, data_ref)
    if not achada:
        return regras.marcar_novos(hoje, None, nome), None
    data_ant, caminho = achada
    ontem = _lista_anterior(nome, str(caminho), caminho.stat().st_mtime, p)
    return regras.marcar_novos(hoje, ontem, nome), data_ant.isoformat()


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
    return ficha


@app.get("/api/saude")
def saude():
    return {"ok": CAMINHO_CSV.exists()}
