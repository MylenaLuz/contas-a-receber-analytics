"""
Cópia diária do CSV, para poder comparar "hoje" com o dia anterior.

O ERP sobrescreve sempre o mesmo arquivo. Então, toda vez que a API carrega um
arquivo novo, ela guarda uma cópia com a data de referência no nome:

    data/historico/titulos_2026-11-25.csv

O "dia anterior" é a cópia mais recente com data MENOR que a do arquivo atual
(na segunda-feira, isso é a sexta). Só os últimos `MANTER` dias ficam guardados.
"""
from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path

MANTER = 60
_NOME = re.compile(r"titulos_(\d{4}-\d{2}-\d{2})\.csv$")


def _copias(pasta: Path) -> dict[date, Path]:
    if not pasta.exists():
        return {}
    achadas = {}
    for arq in pasta.iterdir():
        m = _NOME.match(arq.name)
        if m:
            achadas[date.fromisoformat(m[1])] = arq
    return achadas


def guardar(csv: Path, data_ref: date, pasta: Path) -> Path:
    """Guarda a cópia do dia (se ainda não existir) e apaga as mais antigas que `MANTER`."""
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"titulos_{data_ref.isoformat()}.csv"
    if not destino.exists():
        shutil.copy2(csv, destino)
    copias = sorted(_copias(pasta).items())
    for _, antiga in copias[:-MANTER]:
        antiga.unlink(missing_ok=True)
    return destino


def anterior(pasta: Path, data_ref: date) -> tuple[date, Path] | None:
    """A cópia mais recente de antes de `data_ref`, ou None se ainda não houver."""
    antes = [(d, p) for d, p in _copias(pasta).items() if d < data_ref]
    return max(antes) if antes else None
