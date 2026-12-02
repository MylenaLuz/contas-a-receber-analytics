# Contas a Receber · Painel de conferências diárias

> **English summary.** A small accounts-receivable analytics app. A Python/pandas engine
> reads the daily receivables CSV exported by an ERP and applies the credit team's
> business rules (overdue bank slips, overdue in-house receivables, new sales to
> delinquent customers, long payment terms). A FastAPI service exposes the results and a
> React dashboard lets the user change every rule, see what is new since the previous
> day's file, open a per-customer page and export any list to Excel, with the numbers
> recalculate in well under a second. It replaces a spreadsheet + Power Query workflow that took
> minutes to refresh. On top of that, a **statistical (not generative) assistant** turns the
> daily file history into insights: robust z-score anomalies, Mann-Kendall trends, a
> Kaplan-Meier recovery curve, a logistic-regression risk score validated on future data,
> a cash-in forecast with an 80% band, a prioritized collection queue with promise
> tracking, roll-rate matrix, file quality checks and a daily e-mail/Teams digest.
> **All data is synthetic**, produced by a seeded generator that mimics the shape of the real file.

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

## Inteligência do dia

O ERP não exporta data de pagamento. Mas, como o painel guarda **uma cópia do arquivo por
dia**, dá para descobrir: o título estava em aberto numa cópia e quitado na seguinte, então
foi pago entre as duas. Comparando as cópias, o painel monta uma série histórica de eventos
(pagou, cancelou, renegociou, sumiu) e tira dela tudo o que vem abaixo. **Não há IA
generativa**: todo número vem de uma conta que dá para mostrar e testar.

![Assistente](docs/assistente.png)

| Recurso | Onde | Como funciona |
|---|---|---|
| **Analista do dia** (pop-up) | canto da tela | 11 detectores, cada um devolve uma frase pronta com o número que a sustenta. Ordena por relevância e mostra os 8 primeiros. Abre sozinho uma vez por arquivo novo e marca o que é novo desde a última vez que você olhou. |
| **Dia fora do normal** | assistente | z-score **robusto** (mediana e MAD) contra os últimos 20 dias úteis; na segunda-feira, contra as últimas segundas, porque ela acumula o fim de semana. |
| **Tendência** | assistente | teste de **Mann-Kendall** (é tendência ou oscilação?) + inclinação de Sen, sobre os últimos 10 dias. |
| **Por que mudou?** | link em cada cartão | ponte ontem → hoje: o que entrou (título novo, passou do limite) e o que saiu (pago, cancelado, renegociado, sumiu do arquivo). A soma sempre fecha com o cartão; há teste para isso. |
| **Matriz de migração** | Tendências | *roll rate*: onde está hoje o dinheiro que estava em cada faixa de atraso ontem, há uma semana ou há um mês. |
| **Curva de recuperação** | Tendências | **Kaplan-Meier** ponderado por valor, com censura (o que ainda está aberto não é "não pago") e entrada tardia (títulos que já estavam atrasados na primeira cópia). |
| **Mapa por região** | Tendências | cartograma em grade das UFs com % do valor em aberto que está vencido. |
| **Score de risco A–E** | ficha e fila | **regressão logística** escrita em numpy (sem caixa-preta): aprende com o que aconteceu nos últimos ~30 dias e é medida em clientes que não viu no treino (AUC ≈ 0,85 nos dados fictícios). Mostra o que mais pesou para cada cliente. |
| **Previsão de caixa** | Previsão | o que vence × chance de pagar + o que deve voltar dos vencidos pela curva de recuperação; faixa de 80% por 4.000 simulações. |
| **Fila de cobrança** | Cobrança | ordena clientes por `valor vencido × (1 − chance de pagar sozinho em 7 dias) × chance de ainda recuperar em 90`. Quem tem promessa pendente sai da fila; promessa quebrada volta com peso maior. |
| **Contatos e promessas** | ficha e fila | ligação, e-mail, promessa (data e valor), negociação. Ficam num SQLite. A situação da promessa (pendente, cumprida, quebrada) **não é digitada**: é calculada cruzando a promessa com os pagamentos detectados. |
| **Qualidade do arquivo** | Qualidade | títulos repetidos, títulos que sumiram, variação de linhas fora do normal, valores zerados, data do arquivo. Com erro, aparece uma faixa vermelha no topo. |
| **Resumo por e-mail / Teams** | aba *Envio do relatório* + `python -m app.notificar` | quem recebe é escolhido na tela (salvo no banco, nada fixo no código), com prévia e botão "Enviar agora". O agendado usa a mesma lista; `--so-alertas` avisa só alertas graves ainda não enviados no dia. Senha e servidor ficam só em variáveis de ambiente. |
| **Atualização ao vivo** | todo o painel | o front consulta `/api/saude` a cada minuto; quando o ERP grava um arquivo novo, tudo é recalculado e o assistente reabre com "arquivo atualizado às HH:MM". |

<table><tr>
<td><img src="docs/cobranca.png" alt="Fila de cobrança"></td>
<td><img src="docs/previsao.png" alt="Previsão de caixa"></td>
</tr><tr>
<td><img src="docs/tendencias.png" alt="Tendências"></td>
<td><img src="docs/por-que-mudou.png" alt="Por que mudou"></td>
</tr></table>

## Arquitetura

```mermaid
flowchart LR
    ERP[(ERP)] -- exportação diária --> CSV[titulos.csv]
    GEN[gerar_dados.py<br/>dados fictícios] -. substitui no portfólio .-> CSV
    CSV --> R[regras.py<br/>pandas]
    CSV -- cópia diária --> H[(historico/)]
    H --> S[serie.py<br/>eventos dia a dia]
    S --> M[insights · risco · recuperação<br/>previsão · fila · qualidade]
    R --> API[main.py<br/>FastAPI]
    M --> API
    DB[(tratativas.db<br/>SQLite)] <--> API
    API --> N[notificar.py<br/>e-mail / Teams]
    API -- JSON --> UI[React + Recharts]
    UI -- parâmetros --> API
```

```
backend/
  app/gerar_dados.py   gera o CSV fictício (mesmo layout do arquivo real)
  app/regras.py        todas as regras de negócio, sem nada de web
  app/historico.py     guarda a cópia diária do CSV e acha a do dia anterior
  app/exportar.py      monta o .xlsx formatado
  app/serie.py         série histórica: compara as cópias e descobre pagamentos
  app/insights.py      os detectores do "Analista do dia" (z-score robusto, Mann-Kendall...)
  app/recuperacao.py   curva de recuperação (Kaplan-Meier)
  app/risco.py         score de risco (regressão logística com validação temporal)
  app/previsao.py      previsão de entrada de caixa com faixa de 80%
  app/variacao.py      "por que mudou?" e matriz de migração
  app/fila.py          fila de cobrança priorizada
  app/tratativas.py    contatos e promessas (SQLite)
  app/qualidade.py     checagem do arquivo do dia
  app/notificar.py     resumo diário por e-mail / Teams
  app/main.py          API (ver /docs)
  tests/               55 testes (casos pequenos feitos à mão + API sobre base fictícia)
frontend/
  src/App.tsx          navegação, atualização ao vivo e estado global
  src/components/      Controles, Cartoes, Graficos, TabelaDetalhe, FichaCliente,
                       Assistente, PorQueMudou, Tratativas
  src/paginas/         Cobranca, Tendencias, Previsao, Qualidade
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
python -m app.gerar_dados                           # cria data/titulos.csv (~40 mil títulos),
                                                    # 30 dias úteis de histórico em data/historico/
                                                    # e tratativas de exemplo em data/tratativas.db
uvicorn app.main:app --reload                       # http://127.0.0.1:8000/docs

# 2. frontend (outro terminal)
cd frontend
npm install
npm run dev                                         # http://localhost:5173
```

Testes: `cd backend && pytest`.

A primeira chamada depois de gerar os dados leva alguns segundos (a série histórica é
montada a partir das 30 cópias). Cada cópia é resumida uma vez só e o resumo fica em
`data/historico/.serie/`; depois disso, tudo responde em milissegundos.

Resumo diário (prévia em HTML, sem enviar nada):

```bash
cd backend && python -m app.notificar --previa resumo.html
```

### Configuração (variáveis de ambiente)

| Variável | Padrão | Para quê |
|---|---|---|
| `CAMINHO_CSV` | `data/titulos.csv` | O arquivo exportado pelo ERP (pode ser um caminho de rede) |
| `PASTA_HISTORICO` | `data/historico` | Onde ficam as cópias diárias |
| `EXCLUSOES` | `900001,...` | Códigos de cliente que nunca entram nas listas (lançamentos financeiros) |
| `TRATATIVAS_DB` | `data/tratativas.db` | Banco SQLite dos contatos e promessas |
| `SMTP_HOST` | — | Servidor de e-mail (ex.: `smtp.office365.com`, `smtp.gmail.com`). Sem ele, o envio por e-mail fica desligado |
| `SMTP_PORTA` | `587` | Porta do servidor (STARTTLS) |
| `SMTP_USUARIO`, `SMTP_SENHA` | — | Login da conta que envia (no Gmail/Microsoft 365, use uma *senha de app*) |
| `EMAIL_DE` | `SMTP_USUARIO` | Remetente que aparece no e-mail |
| `EMAIL_PARA` | — | Só um reserva: **os destinatários são escolhidos no painel**, na aba *Envio do relatório* |
| `TEAMS_WEBHOOK` | — | Webhook do canal do Teams (`notificar --teams`) |
| `PAINEL_URL` | — | Link para o painel no fim do resumo |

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
- **Estatística em vez de IA generativa.** Um texto gerado por LLM sobre valores em R$ pode
  inventar números; aqui cada frase é um template preenchido por uma conta testada. Isso
  também deixa tudo offline e sem custo por uso.
- **A régua histórica usa sempre as regras padrão.** Se alguém muda "10 dias" para "15" na
  lateral, as comparações com o passado continuam valendo. As listas do dia seguem a lateral.
- **Validação temporal no score.** O modelo aprende com variáveis de ~30 dias atrás e o que
  aconteceu depois; medir com os dados de hoje superestimaria a qualidade (vazamento).
- **Modelos simples e explicáveis.** Regressão logística e Kaplan-Meier, escritos com numpy,
  sem scikit-learn: dá para mostrar por que um cliente é "D".
- **Dados fictícios.** O gerador monta um "mundo" com a data real de pagamento de cada
  parcela e tira uma foto por dia, que é o arquivo que o ERP teria exportado. Usa semente
  fixa e nomes inventados, e planta um evento para a demonstração: um bom cliente grande
  que parou de pagar nos últimos dias e comprou de novo no último.

## Possíveis próximos passos

- Login, para o responsável da tratativa vir do usuário e não de um campo de texto.
- Data de pagamento real (se o ERP exportar), no lugar da inferida pelas cópias diárias.
- Recalibrar o score com mais meses de histórico e comparar com um modelo de árvores.
- Trocar pandas por Polars/DuckDB se o arquivo passar de alguns milhões de linhas.

## Licença

MIT
