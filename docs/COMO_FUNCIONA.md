# Como funciona, arquivo por arquivo

Guia para entender (e conseguir explicar numa entrevista) cada parte do projeto.

## A ideia em uma frase

O Python lê o CSV, aplica as regras e devolve números; o React só desenha esses números e
manda de volta os parâmetros que o usuário mexeu.

```
React (tela)  ──  "dias_boleto=15"  ──▶  FastAPI  ──▶  regras.py  ──▶  CSV em memória
             ◀──  JSON com cartões, gráficos e listas  ──┘
```

## backend/app/gerar_dados.py — os dados fictícios

Cria um `titulos.csv` com a mesma cara do arquivo real, mas com tudo inventado.

- `semente=42`: o gerador é aleatório, mas sempre gera **o mesmo arquivo**. Isso faz os
  testes e os prints do README baterem.
- Cada cliente recebe uma frequência de compra, um ticket médio e um **risco** (chance de
  atrasar). 86% dos clientes quase nunca atrasam; 14% têm risco variado.
- Cada venda escolhe uma condição de pagamento (à vista, 30/60/90, 12x...). Algumas têm
  entrada (`-EN`), algumas são canceladas (`C`) e algumas são renegociadas (as parcelas
  antigas viram `S` e nascem parcelas novas).
- `gerar_mundo()` sorteia a **data real de pagamento** de cada parcela: quem não atrasa paga
  entre 6 dias antes e 3 depois do vencimento; quem atrasa paga semanas depois ou nunca.
- `foto(mundo, dia)` devolve o arquivo que o ERP teria exportado naquele dia: só as vendas
  já emitidas, e cada parcela `Q` se já foi paga até o dia, senão `A`.
- O `main()` grava a foto de hoje e as dos 30 dias úteis anteriores em `data/historico/`,
  então o histórico é coerente: um título aparece em aberto e vira quitado no dia em que foi
  pago, como aconteceria de verdade.
- Evento plantado: o melhor cliente "bom pagador" para de pagar o que vence nos últimos 12
  dias e ainda compra no último dia. Serve para a demonstração ter algo a detectar.
- Também cria tratativas de exemplo (ligações e promessas) em `data/tratativas.db`.

Rodar: `python -m app.gerar_dados --clientes 1500 --dias 30`.

## backend/app/regras.py — o coração

É o equivalente às consultas do Power Query, uma função por consulta.

| Função | O que faz | Equivalente na planilha |
|---|---|---|
| `carregar_base` | Lê o CSV, converte datas e valores, tira exclusões, calcula `DIAS_ATRASO` | consulta base |
| `boletos` | `BO` + aberto + atraso > N, com faixa de atraso | aba Boletos |
| `carteiras` | `CT` + aberto + atraso > N | aba Carteiras |
| `vencidos` | qualquer título aberto com atraso ≥ N | aba Vencidos |
| `inadimplentes` | `vencidos` agrupado por cliente | aba Inadimplentes |
| `liberacao` | vendas recentes **cruzadas** (inner join) com inadimplentes | aba Liberação |
| `prazo_medio` | média dos dias entre emissão e cada parcela, por venda | aba Prazo Médio |
| `status_dados` | compara a data do arquivo com o último dia útil | selo "Dados em dia" |

`Parametros` é uma `dataclass` com os valores padrão — é a antiga aba **Config**.

Funções que vieram depois:
- `marcar_novos`: compara a lista de hoje com a de ontem pela **chave** de cada lista
  (empresa + título nas listas de títulos; empresa + documento no prazo médio). O que não
  estava ontem ganha `NOVO = True`. Empresa entra na chave porque o mesmo número de título
  pode existir em duas filiais.
- `ficha_cliente`: junta tudo de um cliente. Ignora as parcelas `S` (renegociadas) para não
  contar a dívida duas vezes.

## backend/app/historico.py — a memória do dia anterior

O ERP sempre grava por cima do mesmo arquivo, então sem isso não teria como saber o que é
novo. Toda vez que a API carrega um CSV, `guardar()` copia ele para
`data/historico/titulos_2026-11-25.csv` (com a data de referência no nome) e apaga cópias com
mais de 60 dias. `anterior()` acha a cópia mais recente com data menor que a de hoje.

## backend/app/exportar.py — o Excel

Pega a lista, troca os nomes técnicos por rótulos ("VR_TITULO" → "Valor"), e usa `openpyxl`
para formatar: cabeçalho colorido e congelado, filtro, datas `dd/mm/aaaa` e valores em R$.

Conceitos de pandas usados (bons para citar):
- **filtro booleano**: `df[(df.TP_TITULO == "BO") & (df.DIAS_ATRASO > 10)]`
- **groupby + agg**: total vencido e maior atraso por cliente
- **merge** (join): cruzar vendas recentes com a lista de inadimplentes
- **pd.cut**: separar atrasos em faixas (até 30, 31–60...)

## backend/app/main.py — a API

- Usa **FastAPI**. Cada função com `@app.get(...)` vira um endereço.
- `_lista_anterior` guarda as listas de ontem por combinação de parâmetros, para o "novos"
  não deixar o painel lento.
- `_base_em_cache` guarda o CSV lido em memória (e é aqui que a cópia do dia é salva). A chave do cache é a data de modificação
  do arquivo: se alguém salvar um CSV novo, ele é relido sozinho. **É isso que deixa o
  painel rápido** — o Power Query relia o arquivo a cada mudança.
- `parametros()` lê os números da URL (`?dias_boleto=15`) e recusa valores absurdos.
- Endereços:
  - `/api/resumo` → cartões, gráfico de faixas, top 10 devedores e o tempo de cálculo.
  - `/api/lista/boletos` (ou `carteiras`, `liberacao`, `prazo_medio`, `inadimplentes`) →
    as linhas da lista; com `?so_novos=true`, só as novas.
  - `/api/cliente/{codigo}` → a ficha do cliente.
  - `/api/exportar/{nome}` → o arquivo .xlsx da lista inteira.
  - `/docs` → documentação automática, dá para testar pelo navegador.

## As análises (v2) — o "assistente" estatístico

Tudo parte de uma ideia: **o ERP não exporta data de pagamento, mas as cópias diárias
revelam quando cada título foi pago**.

### serie.py — a série histórica
Lê as cópias em ordem e compara cada uma com a anterior. Todo título que estava `A` ontem e
hoje não está vira um **evento**: `Q` (pago), `C`, `S` ou `SUMIU`. Também guarda, por dia, as
métricas com os parâmetros **padrão** (vencido, recebido, o que virou vencido...) e o saldo
de cada cliente. Cada cópia é resumida uma vez e o resumo vai para `historico/.serie/`.

`sem_repetidos()`: numa renegociação, a parcela `S` e a do acordo novo podem ter o mesmo
número. Fica a que vale (`A`/`Q`).

### insights.py — o Analista do dia
Uma lista de detectores independentes; se um quebrar, os outros continuam.

| Detector | Técnica | Para entrevista |
|---|---|---|
| `dia_fora_do_normal` | z-score robusto | mediana e MAD não se deixam levar por um dia extremo do passado, ao contrário de média e desvio-padrão |
| `tendencia` | Mann-Kendall + inclinação de Sen | teste não paramétrico: não supõe distribuição normal, só pergunta "os valores tendem a subir?" |
| `concentracao` | participação dos 3 maiores e HHI | o mesmo índice que órgãos de concorrência usam para medir concentração de mercado |
| `clientes_que_pioraram`, `regioes` | variação em 5 dias úteis | |
| `migracao_piorou` | matriz de migração | |
| `venda_para_devedor` | cruza vendas de hoje com vencidos e score | controle interno |
| `promessas`, `recuperado`, `previsao_semana`, `qualidade_arquivo` | vêm dos outros módulos | |

Cada insight tem `id` estável (ex.: `cliente_piorou:65676`): é assim que o pop-up sabe o
que é novo para você.

### recuperacao.py — Kaplan-Meier
"De cada R$ 100 que vencem, quanto volta em N dias?" Uma conta ingênua (pagos ÷ vencidos)
erraria porque os títulos recentes ainda não tiveram tempo de ser pagos. O Kaplan-Meier
trata isso: a cada dia t, a chance de pagar é calculada **só entre os que ainda estão sob
observação** (censura) e o título que já chegou atrasado ao histórico só entra a partir do
atraso em que foi visto (entrada tardia). É ponderado por valor.

`Recuperacao.prob_pagar(atraso, h)` = chance de pagar nos próximos `h` dias, dado o atraso
atual. Alimenta a fila e a previsão.

### risco.py — score A–E
Regressão logística com Newton-Raphson e regularização L2, escrita com numpy.
- **Alvo**: o título continuava em aberto 15+ dias depois de vencer?
- **Sem vazamento**: as variáveis vêm da cópia de ~30 dias atrás; o alvo, do que aconteceu
  depois. 25% dos clientes ficam fora do treino para medir a AUC.
- **Variáveis**: % das parcelas vencidas ainda em aberto, valor vencido, maior atraso,
  quantidade de compras, boleto ou carteira, valor e prazo do título.
- **Motivos**: contribuição de cada variável (peso × valor padronizado) → "pesou: maior
  atraso de 63 dias".

### previsao.py — caixa
A vencer: `valor × (1 − score)`. Vencidos: `valor × prob_pagar(atraso, horizonte)`. Faixa de
80%: 4.000 simulações de Monte Carlo sorteando quem paga.

### variacao.py — "por que mudou?" e migração
`ponte()`: `ontem + entradas − saídas ± mudança de valor = hoje`, com o motivo de cada linha.
`migracao()`: tabela "faixa de antes → situação de hoje".

### fila.py, tratativas.py, qualidade.py, notificar.py
- Fila: `valor × (1 − P(pagar em 7 dias)) × P(recuperar em 90 dias)`. Promessa pendente ou
  contato recente → "aguardando"; promessa quebrada → peso 1,5.
- Tratativas: SQLite (um arquivo, sem servidor). Promessa é **cumprida** se o cliente pagou
  90% do valor até a data + 2 dias, olhando os eventos de pagamento da série.
- Qualidade: compara o arquivo com ele mesmo e com o de ontem; o limite de "variação normal
  de linhas" vem do próprio histórico (MAD).
- Notificar: os mesmos insights em texto, HTML (e-mail) e Adaptive Card (Teams).

### main.py — endpoints novos
`/api/insights`, `/api/variacao/{lista}`, `/api/serie`, `/api/migracao?dias=`,
`/api/recuperacao`, `/api/regioes`, `/api/previsao?horizonte=`, `/api/modelo`, `/api/fila`,
`/api/tratativas` (GET/POST/DELETE), `/api/qualidade`, e `/api/saude` com a `versao` do
arquivo. Tudo o que depende do histórico é calculado uma vez por versão do arquivo
(`_analise_em_cache`).

## backend/tests — por que confiar nos números

- `test_regras.py` monta CSVs **minúsculos à mão** (2–5 títulos) em que a resposta certa é
  óbvia, e confere. Exemplo: uma venda 30/60/90 tem que dar prazo médio 60; um boleto com
  exatamente 10 dias de atraso **não** entra na lista de "mais de 10".
- `test_api.py` gera uma base de 300 clientes com 12 dias de histórico e confere
  coerências: o cartão e a lista dão o mesmo total; subir o limite nunca aumenta a lista;
  a ponte "por que mudou" sempre fecha com o cartão; registrar uma promessa tira o cliente
  da fila; o cliente plantado aparece nos insights.
- `test_analises.py` testa a estatística com casos em que a conta dá para fazer de cabeça:
  Kaplan-Meier com censura e entrada tardia, a logística recuperando pesos conhecidos,
  Mann-Kendall distinguindo tendência de ruído, promessas cumpridas/quebradas/pendentes.

Rodar: `pytest` dentro de `backend/`.

## frontend — a tela

| Arquivo | Papel |
|---|---|
| `api.ts` | Os tipos (formato do JSON) e as funções que chamam a API |
| `App.tsx` | Guarda o estado (parâmetros, aba escolhida) e busca os dados quando algo muda |
| `useAtrasado.ts` | Espera o usuário parar de mexer no controle (250 ms) antes de chamar a API |
| `components/Controles.tsx` | A lateral com as regras (slider + número) |
| `components/Cartoes.tsx` | Os 4 cartões; clicar abre a lista; "+N novos hoje" abre só as novas |
| `components/Graficos.tsx` | Gráficos de barras (Recharts) |
| `components/TabelaDetalhe.tsx` | Abas, "só novos", busca, botão Excel e a tabela (nome do cliente é clicável) |
| `components/FichaCliente.tsx` | Painel lateral do cliente; fecha com Esc ou clicando fora |
| `formato.ts` | Formatar R$, datas e números no padrão brasileiro |
| `components/Assistente.tsx` | O pop-up "Analista do dia": abre uma vez por arquivo, marca o que é novo (guardado no navegador) |
| `components/PorQueMudou.tsx` | A cascata ontem → hoje de cada cartão |
| `components/Tratativas.tsx` | Formulário e lista de contatos/promessas |
| `paginas/*.tsx` | Cobrança (fila), Tendências (evolução, migração, recuperação, mapa), Previsão, Qualidade |

A cada minuto o `App.tsx` consulta `/api/saude`; se a `versao` do arquivo mudou, todos os
efeitos que dependem dela buscam os dados de novo.

Detalhe técnico que vale mencionar: o `AbortController` em `App.tsx` cancela o pedido
anterior quando o usuário muda outro parâmetro, então uma resposta velha nunca sobrescreve
uma nova.

## Como apresentar o projeto

1. **Problema**: relatório diário de contas a receber em Excel/Power Query, lento para
   ajustar.
2. **Solução**: regras em pandas com testes, API e painel interativo; recalcula em menos de
   meio segundo. Além de reproduzir a planilha, mostra o que é novo desde ontem, tem ficha
   por cliente e exporta para Excel.
3. **Cuidados de negócio**: títulos substituídos e cancelados, entrada fora do prazo médio,
   data de referência do próprio arquivo.
4. **Dados**: fictícios, gerados com semente fixa para reproduzir o formato real sem expor
   nenhum cliente.
