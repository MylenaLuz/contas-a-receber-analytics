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
  atrasar). 88% dos clientes quase nunca atrasam; 12% têm risco variado.
- Cada venda escolhe uma condição de pagamento (à vista, 30/60/90, 12x...). Algumas têm
  entrada (`-EN`), algumas são canceladas (`C`) e algumas são renegociadas (as parcelas
  antigas viram `S` e nascem parcelas novas).
- Parcelas que já venceram ficam em aberto (`A`) com a probabilidade do risco do cliente;
  senão, quitadas (`Q`).

Rodar: `python -m app.gerar_dados --clientes 1500`.

`dia_anterior()` cria também o arquivo "de ontem" a partir do de hoje: tira as vendas do
último dia e volta alguns títulos quitados para "em aberto" (como se tivessem sido pagos hoje).
Assim a demonstração já mostra os "novos" sem precisar esperar um dia.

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

## backend/tests — por que confiar nos números

- `test_regras.py` monta CSVs **minúsculos à mão** (2–5 títulos) em que a resposta certa é
  óbvia, e confere. Exemplo: uma venda 30/60/90 tem que dar prazo médio 60; um boleto com
  exatamente 10 dias de atraso **não** entra na lista de "mais de 10".
- `test_api.py` gera uma base de 300 clientes e confere coerências: o cartão e a lista
  dão o mesmo total; subir o limite nunca aumenta a lista; códigos excluídos nunca
  aparecem.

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
