"""Gera o .xlsx de uma lista, já formatado para o financeiro usar (filtro, R$, datas)."""
from __future__ import annotations

from io import BytesIO

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# coluna técnica → (rótulo, formato). Mesmas colunas que a tela mostra, na mesma ordem.
_T = "texto"
COLUNAS = {
    "boletos": [("NM_RAZAOSOC", "Cliente", _T), ("CD_ENTIDADE", "Código", _T), ("DS_REGIAO", "Região", _T),
                ("CD_EMPRESA", "Empresa", _T), ("NR_TITULO", "Título", _T), ("DT_EMISSAO", "Emissão", "data"),
                ("DT_VENCIMENTO", "Vencimento", "data"), ("DIAS_ATRASO", "Atraso (dias)", "int"),
                ("FAIXA", "Faixa", _T), ("VR_TITULO", "Valor", "moeda")],
    "carteiras": [("NM_RAZAOSOC", "Cliente", _T), ("CD_ENTIDADE", "Código", _T), ("DS_REGIAO", "Região", _T),
                  ("CD_EMPRESA", "Empresa", _T), ("NR_TITULO", "Título", _T), ("DT_EMISSAO", "Emissão", "data"),
                  ("DT_VENCIMENTO", "Vencimento", "data"), ("DIAS_ATRASO", "Atraso (dias)", "int"),
                  ("VR_TITULO", "Valor", "moeda")],
    "liberacao": [("NM_RAZAOSOC", "Cliente", _T), ("CD_ENTIDADE", "Código", _T), ("CD_EMPRESA", "Empresa", _T),
                  ("NR_DOCUMENTO", "Documento", _T), ("NR_TITULO", "Título", _T), ("DT_EMISSAO", "Venda em", "data"),
                  ("VR_TITULO", "Valor", "moeda"), ("TITULOS_VENCIDOS", "Títulos vencidos", "int"),
                  ("VALOR_VENCIDO", "Valor vencido", "moeda"), ("MAIOR_ATRASO", "Maior atraso", "int")],
    "prazo_medio": [("NM_RAZAOSOC", "Cliente", _T), ("CD_ENTIDADE", "Código", _T), ("CD_EMPRESA", "Empresa", _T),
                    ("NR_DOCUMENTO", "Documento", _T), ("EMISSAO", "Venda em", "data"),
                    ("PARCELAS", "Parcelas", "int"), ("PRIMEIRO_VENC", "1º vencimento", "data"),
                    ("ULTIMO_VENC", "Último vencimento", "data"), ("VALOR_ENTRADA", "Entrada", "moeda"),
                    ("VALOR_TOTAL", "Valor total", "moeda"), ("PRAZO_MEDIO", "Prazo médio (dias)", "int")],
    "inadimplentes": [("NM_RAZAOSOC", "Cliente", _T), ("CD_ENTIDADE", "Código", _T), ("DS_REGIAO", "Região", _T),
                      ("TITULOS_VENCIDOS", "Títulos vencidos", "int"), ("VALOR_VENCIDO", "Valor vencido", "moeda"),
                      ("MAIOR_ATRASO", "Maior atraso", "int")],
}
FORMATOS = {"data": "DD/MM/YYYY", "moeda": '"R$" #,##0.00', "int": "0"}
LARGURA = {"Cliente": 42, "Título": 18, "Documento": 14}


def para_xlsx(df: pd.DataFrame, nome: str, titulo_aba: str, com_novos: bool) -> bytes:
    cols = COLUNAS[nome]
    saida = pd.DataFrame({rotulo: df[c] for c, rotulo, _ in cols})
    for c, rotulo, fmt in cols:
        if fmt == "data":
            saida[rotulo] = pd.to_datetime(saida[rotulo]).dt.date
        elif fmt == _T:
            saida[rotulo] = saida[rotulo].astype(str)
    formatos = [fmt for *_, fmt in cols]
    if com_novos:
        saida.insert(0, "Novo hoje", df["NOVO"].map({True: "Sim", False: ""}).values)
        formatos.insert(0, _T)

    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        saida.to_excel(w, index=False, sheet_name=titulo_aba[:31])
        ws = w.sheets[titulo_aba[:31]]
        cabecalho = PatternFill("solid", start_color="1F3A5F")
        for i, (rotulo, fmt) in enumerate(zip(saida.columns, formatos), start=1):
            cel = ws.cell(row=1, column=i)
            cel.font, cel.fill = Font(bold=True, color="FFFFFF"), cabecalho
            cel.alignment = Alignment(vertical="center")
            letra = get_column_letter(i)
            ws.column_dimensions[letra].width = LARGURA.get(rotulo, max(12, len(rotulo) + 3))
            if fmt in FORMATOS:
                for (c,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                    c.number_format = FORMATOS[fmt]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    return buf.getvalue()
