"""
Registro do que foi feito com cada cliente: ligação, e-mail, promessa de pagamento, negociação.

Fica num SQLite (um arquivo, sem servidor), porque o CSV do ERP é só leitura e é
sobrescrito todo dia. A situação de uma promessa não é digitada por ninguém: ela é
calculada cruzando a promessa com os pagamentos que a série histórica detectou.

- pendente: a data prometida ainda não chegou;
- cumprida: entre o registro e a data prometida (+ 2 dias de tolerância) o cliente
  pagou pelo menos 90% do valor prometido;
- quebrada: a data passou e não houve esse pagamento. Volta para a fila de cobrança.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

TIPOS = {
    "ligacao": "Ligação",
    "email": "E-mail / WhatsApp",
    "promessa": "Promessa de pagamento",
    "negociacao": "Em negociação",
    "liberacao": "Liberação autorizada",
    "outro": "Outro",
}
TOLERANCIA = 2  # dias depois da data prometida
CUMPRIU = 0.9   # pagou ao menos 90% do prometido

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS tratativas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cd_entidade TEXT NOT NULL,
    tipo TEXT NOT NULL,
    observacao TEXT NOT NULL DEFAULT '',
    responsavel TEXT NOT NULL DEFAULT '',
    data_promessa TEXT,
    valor_promessa REAL,
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tratativas_cliente ON tratativas (cd_entidade);
"""


def _conectar(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.executescript(_ESQUEMA)
    return con


def registrar(caminho: Path, cd_entidade: str, tipo: str, observacao: str = "", responsavel: str = "",
              data_promessa: date | None = None, valor_promessa: float | None = None,
              criado_em: date | datetime | None = None) -> dict:
    if tipo not in TIPOS:
        raise ValueError(f"tipo desconhecido: {tipo}")
    if tipo == "promessa" and data_promessa is None:
        raise ValueError("promessa precisa da data prometida")
    criado_em = criado_em or datetime.now()
    if not isinstance(criado_em, datetime):
        criado_em = datetime.combine(criado_em, datetime.min.time())
    criado = criado_em.isoformat(timespec="seconds")
    with closing(_conectar(caminho)) as con, con:
        cur = con.execute(
            "INSERT INTO tratativas (cd_entidade, tipo, observacao, responsavel, data_promessa, valor_promessa,"
            " criado_em) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cd_entidade, tipo, observacao.strip(), responsavel.strip(),
             data_promessa.isoformat() if data_promessa else None, valor_promessa, criado))
        return dict(con.execute("SELECT * FROM tratativas WHERE id = ?", (cur.lastrowid,)).fetchone())


def apagar(caminho: Path, id_: int) -> bool:
    with closing(_conectar(caminho)) as con, con:
        return con.execute("DELETE FROM tratativas WHERE id = ?", (id_,)).rowcount > 0


def todas(caminho: Path) -> pd.DataFrame:
    with closing(_conectar(caminho)) as con:
        df = pd.read_sql_query("SELECT * FROM tratativas ORDER BY criado_em DESC, id DESC", con)
    df["cd_entidade"] = df["cd_entidade"].astype(str)
    return df


# ---------------------------------------------------------------- situação das promessas

def avaliar_promessas(trat: pd.DataFrame, pagamentos: pd.DataFrame, hoje: date) -> pd.DataFrame:
    """Coluna `situacao` (pendente/cumprida/quebrada) e `pago` para cada promessa.

    `pagamentos` = eventos A→Q da série: CD_ENTIDADE, DATA, VR_TITULO.
    """
    prom = trat[trat["tipo"] == "promessa"].copy()
    if prom.empty:
        return prom.assign(situacao=pd.Series(dtype=str), pago=pd.Series(dtype=float))
    pg = pagamentos.assign(DATA=pd.to_datetime(pagamentos["DATA"]))
    situacoes, pagos = [], []
    for r in prom.itertuples(index=False):
        inicio = pd.Timestamp(r.criado_em[:10])
        limite = pd.Timestamp(r.data_promessa) + pd.Timedelta(days=TOLERANCIA)
        pago = float(pg.loc[(pg["CD_ENTIDADE"] == r.cd_entidade) & (pg["DATA"] >= inicio)
                            & (pg["DATA"] <= limite), "VR_TITULO"].sum())
        alvo = r.valor_promessa if r.valor_promessa and r.valor_promessa > 0 else np.inf
        if pago >= CUMPRIU * alvo or (alvo == np.inf and pago > 0):
            situacoes.append("cumprida")
        elif pd.Timestamp(hoje) <= limite:
            situacoes.append("pendente")
        else:
            situacoes.append("quebrada")
        pagos.append(round(pago, 2))
    return prom.assign(situacao=situacoes, pago=pagos)


def por_cliente(trat: pd.DataFrame, promessas: pd.DataFrame, hoje: date) -> pd.DataFrame:
    """Resumo por cliente: último contato, promessa em aberto e taxa de promessas cumpridas."""
    if trat.empty:
        return pd.DataFrame(columns=["ultimo_contato", "ultimo_tipo", "promessa_pendente", "promessa_quebrada",
                                     "promessas", "cumpridas", "taxa_cumprimento"])
    ult = trat.sort_values("criado_em").groupby("cd_entidade").last()
    out = pd.DataFrame({"ultimo_contato": ult["criado_em"].str[:10], "ultimo_tipo": ult["tipo"]})
    if not promessas.empty:
        g = promessas.groupby("cd_entidade")
        out["promessas"] = g.size()
        out["cumpridas"] = g["situacao"].apply(lambda s: int((s == "cumprida").sum()))
        decididas = g["situacao"].apply(lambda s: int((s != "pendente").sum()))
        out["taxa_cumprimento"] = (out["cumpridas"] / decididas.replace(0, np.nan)).round(3)
        pend = promessas[promessas["situacao"] == "pendente"].sort_values("data_promessa")
        out["promessa_pendente"] = pend.groupby("cd_entidade")["data_promessa"].first()
        # a última promessa do cliente foi quebrada (e não há outra pendente)
        ultima = promessas.sort_values("criado_em").groupby("cd_entidade")["situacao"].last()
        out["promessa_quebrada"] = ultima.eq("quebrada")
    for c, v in (("promessas", 0), ("cumpridas", 0), ("promessa_quebrada", False)):
        out[c] = out[c].fillna(v) if c in out else v
    for c in ("taxa_cumprimento", "promessa_pendente"):
        if c not in out:
            out[c] = None
    return out


def lista_cliente(trat: pd.DataFrame, promessas: pd.DataFrame, codigo: str) -> list[dict]:
    t = trat[trat["cd_entidade"] == codigo]
    sit = promessas.set_index("id")[["situacao", "pago"]] if not promessas.empty else pd.DataFrame()
    out = []
    for r in t.itertuples(index=False):
        item = {"id": int(r.id), "tipo": r.tipo, "tipo_rotulo": TIPOS.get(r.tipo, r.tipo),
                "observacao": r.observacao, "responsavel": r.responsavel, "criado_em": r.criado_em,
                "data_promessa": None if pd.isna(r.data_promessa) else r.data_promessa,
                "valor_promessa": None if pd.isna(r.valor_promessa) else float(r.valor_promessa)}
        if r.id in sit.index:
            item["situacao"], item["pago"] = sit.loc[r.id, "situacao"], float(sit.loc[r.id, "pago"])
        out.append(item)
    return out


# ---------------------------------------------------------------- exemplos para a demonstração

def semear_exemplos(caminho: Path, mundo: pd.DataFrame, hoje: date, semente: int = 42) -> int:
    """Cria tratativas fictícias para clientes que estavam devendo nas últimas semanas.

    As promessas são registradas sem saber o resultado: o painel decide sozinho se foram
    cumpridas olhando os pagamentos do histórico, como faria com dados reais.
    """
    rng = np.random.default_rng(semente + 7)
    with closing(_conectar(caminho)) as con, con:  # só as tratativas: a configuração de envio fica
        con.execute("DELETE FROM tratativas")
    abertos = mundo[(mundo["_FIXO"] == "") & (mundo["DT_VENCIMENTO"] < pd.Timestamp(hoje) - pd.Timedelta(days=10))
                    & (mundo["DT_VENCIMENTO"] > pd.Timestamp(hoje) - pd.Timedelta(days=60))
                    & (mundo["_PAGTO"].isna() | (mundo["_PAGTO"] > mundo["DT_VENCIMENTO"] + pd.Timedelta(days=7)))]
    devedores = abertos.groupby("CD_ENTIDADE")["VR_TITULO"].sum().sort_values(ascending=False)
    escolhidos = devedores.head(40).index.tolist()
    nomes = ["Ana", "Bruno", "Carla"]
    n = 0
    for cod in escolhidos:
        dia = hoje - timedelta(days=int(rng.integers(3, 28)))
        while dia.weekday() >= 5:
            dia -= timedelta(days=1)
        quem = str(rng.choice(nomes))
        registrar(caminho, str(cod), "ligacao", "Cliente atendeu, pediu segunda via.", quem,
                  criado_em=datetime.combine(dia, datetime.min.time()).replace(hour=9))
        n += 1
        if rng.random() < 0.8:
            valor = round(float(devedores[cod]) * float(rng.choice([0.5, 1.0, 1.0])), 2)
            promessa = dia + timedelta(days=int(rng.integers(2, 9)))
            registrar(caminho, str(cod), "promessa", "Prometeu pagar por PIX.", quem, promessa, valor,
                      criado_em=datetime.combine(dia, datetime.min.time()).replace(hour=10))
            n += 1
    return n
