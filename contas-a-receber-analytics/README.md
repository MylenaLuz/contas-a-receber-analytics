# Contas a Receber · Painel de conferências diárias

> **English summary.** A small accounts-receivable analytics app. A Python/pandas engine
> reads the daily receivables CSV exported by an ERP and applies the credit team's
> business rules (overdue bank slips, overdue in-house receivables, new sales to
> delinquent customers, long payment terms). A FastAPI service exposes the results and a
> React dashboard lets the user change every rule, see what is new since the previous
> day's file, open a per-customer page and export any list to Excel, with the numbers
> recalculate in well under a second. It replaces a spreadsheet + Power Query workflow that took
> minutes to refresh. **All data is synthetic**, produced by a seeded generator that
> mimics the shape of the real file.

---

## O problema

O financeiro confere todo dia uma exportação do ERP com todos os títulos a receber. Antes,
isso era feito numa planilha com Power Query: funcionava, mas **cada mudança de regra
(ex.: "boletos vencidos há mais de 10 dias" → 15) relia o CSV inteiro pela rede e levava
minutos**.

Este projeto refaz o mesmo relatório como aplicação:

- o CSV é lido **uma vez** e fica em memória (relido só quando o arquivo muda);
- as regras são funções pandas pequenas e testadas;
- o painel recalcula tudo em menos de meio segundo a cada ajuste.

![Painel](docs/painel.png)

## O que o painel mostra

| Cartão | Regra (padrão) |
|---|---|
| **Boletos vencidos** | Título tipo `BO`, em aberto, vencido há **mais de 10 dias**. Separado por faixa de atraso. |
| **Carteiras em aberto** | Título tipo `CT` (cobrança interna), em aberto, vencido há **mais de 5 dias**. |
| **Liberação p/ inadimplentes** | Vendas dos **últimos 90 dias** para clientes que têm **qualquer título vencido** (≥ 1 dia). Serve para conferir quem liberou venda para cliente devedor. |
| **Prazo médio acima do limite** | Vendas cujo prazo médio das parcelas passa de **75 dias**, emitidas nos **últimos 15 dias**. |

Todos os números entre parênteses são ajustáveis na lateral do painel.

### Novos desde ontem

Cada cartão mostra quantas linhas **entraram na lista hoje**: clicando, a tabela filtra só
essas. Assim ninguém precisa revisar os mesmos 269 boletos todo dia.

Como o ERP sobrescreve sempre o mesmo CSV, a API guarda uma cópia por dia em
`data/historico/titulos_AAAA-MM-DD.csv` (os últimos 60 dias). "Ontem" é a cópia mais recente
anterior ao arquivo atual — na segunda-feira, a sexta. As listas de ontem são recalculadas
**com as mesmas regras**, então "novo" pega tanto uma venda nova quanto um boleto antigo que
hoje passou do limite de dias.

### Ficha do cliente

Clicar no nome de um cliente (em qualquer lista ou no gráfico de maiores devedores) abre um
painel com: em quais conferências ele aparece, quanto está vencido e a vencer, todos os
títulos em aberto e as últimas compras com a situação de cada uma.

![Ficha do cliente](docs/ficha-cliente.png)

### Exportar para Excel

Cada lista tem um botão **Exportar Excel**, que baixa **todas** as linhas (a tela mostra até
500) já com filtro, cabeçalho fixo, datas e valores em R$, e a coluna "Novo hoje".

## Arquitetura

```mermaid
flowchart LR
    ERP[(ERP)] -- exportação diária --> CSV[titulos.csv]
    GEN[gerar_dados.py<br/>dados fictícios] -. substitui no portfólio .-> CSV
    CSV --> R[regras.py<br/>pandas]
    R --> API[main.py<br/>FastAPI]
    API -- JSON --> UI[React + Recharts]
    UI -- parâmetros --> API
```

```
backend/
  app/gerar_dados.py   gera o CSV fictício (mesmo layout do arquivo real)
  app/regras.py        todas as regras de negócio, sem nada de web
  app/historico.py     guarda a cópia diária do CSV e acha a do dia anterior
  app/exportar.py      monta o .xlsx formatado
  app/main.py          API: /api/resumo, /api/lista, /api/cliente, /api/exportar
  tests/               25 testes (regras com casos pequenos feitos à mão + API)
frontend/
  src/App.tsx          busca os dados e monta a tela
  src/components/      Controles, Cartoes, Graficos, TabelaDetalhe, FichaCliente
data/                  onde o CSV fica (não vai para o Git)
docs/COMO_FUNCIONA.md  explicação arquivo por arquivo
```

## Como rodar

Requisitos: Python 3.11+ e Node 20+.

```bash
# 1. backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.gerar_dados                           # cria data/titulos.csv (~40 mil títulos)
                                                    # e um "dia anterior" fictício em data/historico/
uvicorn app.main:app --reload                       # http://127.0.0.1:8000/docs

# 2. frontend (outro terminal)
cd frontend
npm install
npm run dev                                         # http://localhost:5173
```

Testes: `cd backend && pytest`.

### Configuração (variáveis de ambiente)

| Variável | Padrão | Para quê |
|---|---|---|
| `CAMINHO_CSV` | `data/titulos.csv` | O arquivo exportado pelo ERP (pode ser um caminho de rede) |
| `PASTA_HISTORICO` | `data/historico` | Onde ficam as cópias diárias |
| `EXCLUSOES` | `900001,...` | Códigos de cliente que nunca entram nas listas (lançamentos financeiros) |

## Formato do CSV

Separador `;`, datas `dd/mm/aaaa`, decimais com vírgula, codificação Windows-1252 — o
padrão de exportação de ERPs brasileiros.

| Coluna | Significado |
|---|---|
| `CD_EMPRESA` | Filial |
| `DT_EMISSAO` | Data da venda |
| `NR_DOCUMENTO` | Pedido/nota (agrupa as parcelas de uma venda) |
| `TP_TITULO` | `BO` boleto · `CT` carteira · `MOV` movimento financeiro |
| `CD_LOCCOBR` | Local de cobrança (banco) |
| `NR_TITULO` | Número da parcela (`-EN` no final = entrada) |
| `DT_VENCIMENTO` | Vencimento da parcela |
| `VR_TITULO` | Valor |
| `NM_RAZAOSOC`, `CD_ENTIDADE` | Cliente |
| `FG_STATUS` | `A` aberto · `Q` quitado · `C` cancelado · `S` substituído |
| `DS_REGIAO` | Região do vendedor |

## Decisões e por quê

- **Data de referência = maior data de emissão do arquivo**, não "hoje". Assim o relatório
  de um arquivo antigo continua correto, e um selo avisa quando o arquivo não é do último
  dia útil.
- **Status `C` e `S` são ignorados.** Cancelados não existem mais; substituídos foram
  renegociados e reaparecem com outro número — contar os dois duplicaria a dívida.
- **A entrada fica fora do prazo médio.** Uma venda "entrada + 30/60/90" tem prazo médio
  de 60 dias, não 45; a entrada à vista puxaria a média para baixo e esconderia prazos
  longos.
- **A janela do prazo médio é opcional.** Ela só limita a lista às vendas recentes (as que
  ainda dá tempo de revisar). Para olhar o histórico inteiro, basta aumentar o número.
- **Regras sem dependência de web.** `regras.py` não conhece FastAPI; dá para usar as
  mesmas funções num notebook ou num script agendado.
- **Dados fictícios.** O gerador usa semente fixa, nomes inventados e mistura de perfis de
  risco calibrada para ~10% dos clientes ficarem inadimplentes, como numa carteira real.

## Possíveis próximos passos

- Registro de tratamento: marcar cada linha como "cobrado", "em negociação" ou "liberação
  autorizada", com responsável e observação (precisa de banco de dados e login).
- Evolução: com as cópias diárias já guardadas, mostrar a inadimplência dia a dia.
- Trocar pandas por Polars/DuckDB se o arquivo passar de alguns milhões de linhas.

## Licença

MIT
