// Tipos e chamadas à API Python (backend/app/main.py).

export type Parametros = {
  dias_boleto: number;
  dias_carteira: number;
  dias_inadimplente: number;
  janela_vendas: number;
  prazo_limite: number;
  janela_prazo: number;
};

export const PARAMETROS_PADRAO: Parametros = {
  dias_boleto: 10,
  dias_carteira: 5,
  dias_inadimplente: 1,
  janela_vendas: 90,
  prazo_limite: 75,
  janela_prazo: 15,
};

/** `novos` é null quando ainda não existe o arquivo do dia anterior para comparar. */
export type Cartao = { quantidade: number; clientes: number; valor: number; novos: number | null };
export type NomeLista = "boletos" | "carteiras" | "liberacao" | "prazo_medio" | "inadimplentes";
export type NomeCartao = Exclude<NomeLista, "inadimplentes">;

export type Resumo = {
  dados: {
    data_referencia: string;
    status: "em dia" | "desatualizado";
    titulos_na_base: number;
    comparado_com: string | null;
  };
  cartoes: Record<NomeCartao, Cartao>;
  faixas_boletos: { faixa: string; quantidade: number; valor: number }[];
  top_devedores: { codigo: string; cliente: string; valor: number; titulos: number; maior_atraso: number }[];
  ms: number;
};

export type Linha = Record<string, string | number | boolean | null>;
export type Lista = { total: number; novos: number | null; comparado_com: string | null; linhas: Linha[] };

export type TituloCliente = {
  empresa: string; titulo: string; tipo: string; emissao: string; vencimento: string;
  atraso: number; valor: number; vencido: boolean;
};
export type Ficha = {
  cliente: { codigo: string; nome: string; regiao: string };
  resumo: {
    em_aberto: number; vencido: number; a_vencer: number; titulos_vencidos: number;
    maior_atraso: number; comprado_janela: number; ultima_compra: string;
  };
  abertos: TituloCliente[];
  compras: { empresa: string; documento: string; emissao: string; parcelas: number; valor: number; situacao: string }[];
  nas_listas: NomeCartao[];
};

function query(p: Parametros, extra: Record<string, string> = {}) {
  const q = new URLSearchParams({ ...extra });
  Object.entries(p).forEach(([k, v]) => q.set(k, String(v)));
  return q.toString();
}

async function pegar<T>(url: string, sinal?: AbortSignal): Promise<T> {
  const r = await fetch(url, { signal: sinal });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Erro ${r.status}`);
  return r.json() as Promise<T>;
}

export const buscarResumo = (p: Parametros, sinal?: AbortSignal) =>
  pegar<Resumo>(`/api/resumo?${query(p)}`, sinal);

export const buscarLista = (nome: NomeLista, p: Parametros, soNovos: boolean, sinal?: AbortSignal) =>
  pegar<Lista>(`/api/lista/${nome}?${query(p, { limite: "500", so_novos: String(soNovos) })}`, sinal);

export const buscarCliente = (codigo: string, p: Parametros, sinal?: AbortSignal) =>
  pegar<FichaV2>(`/api/cliente/${encodeURIComponent(codigo)}?${query(p)}`, sinal);

/** Endereço do .xlsx: o navegador baixa direto, com a lista inteira. */
export const urlExportar = (nome: NomeLista, p: Parametros, soNovos: boolean) =>
  `/api/exportar/${nome}?${query(p, { so_novos: String(soNovos) })}`;

// ================================================================ v2: análises

async function enviar<T>(url: string, metodo: "POST" | "DELETE", corpo?: unknown): Promise<T> {
  const r = await fetch(url, {
    method: metodo,
    headers: corpo ? { "Content-Type": "application/json" } : undefined,
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Erro ${r.status}`);
  return (r.status === 204 ? null : r.json()) as Promise<T>;
}

export type Saude = { ok: boolean; versao: string | null; data_referencia: string | null };
export const buscarSaude = () => pegar<Saude>("/api/saude");

export type Severidade = "alta" | "media" | "baixa" | "positiva";
export type Pagina = "conferencias" | "cobranca" | "tendencias" | "previsao" | "qualidade" | "envio";
export type Acao =
  | { tipo: "lista"; lista: NomeLista; so_novos?: boolean }
  | { tipo: "cliente"; codigo: string }
  | { tipo: "aba"; aba: Pagina };
export type Insight = {
  id: string; tipo: string; severidade: Severidade; titulo: string; texto: string;
  valor: number | null; acao: Acao | null; score: number;
};
export type Insights = {
  data_referencia: string; dias_de_historico: number; aprendendo: boolean;
  insights: Insight[]; total_detectado: number;
};
export const buscarInsights = (p: Parametros, sinal?: AbortSignal) =>
  pegar<Insights>(`/api/insights?${query(p)}`, sinal);

export type Passo = { motivo: string; rotulo: string; quantidade: number; valor: number };
export type Variacao = {
  lista: string; data: string; comparado_com: string;
  ontem: { quantidade: number; valor: number }; hoje: { quantidade: number; valor: number };
  passos: Passo[]; entraram: number; sairam: number;
};
export const buscarVariacao = (nome: string, p: Parametros, sinal?: AbortSignal) =>
  pegar<Variacao>(`/api/variacao/${nome}?${query(p)}`, sinal);

export type DiaSerie = {
  data: string; vencido: number; vencido_qtd: number; inadimplentes: number; em_aberto: number;
  recebido: number | null; virou_vencido: number | null; boletos_qtd: number; a_vencer_7d: number; linhas: number;
};
export const buscarSerie = (sinal?: AbortSignal) => pegar<{ dias: DiaSerie[] }>("/api/serie", sinal);

export type Migracao = {
  de: string; ate: string; faixas: string[]; destinos: string[];
  linhas: { de: string; total: number; para: { destino: string; valor: number; pct: number }[] }[];
  piorou: number; pago: number; total: number;
};
export const buscarMigracao = (dias: number, sinal?: AbortSignal) =>
  pegar<Migracao>(`/api/migracao?dias=${dias}`, sinal);

export type Curva = {
  pontos: { dia: number; recuperado: number }[]; marcos: { dia: number; recuperado: number }[];
  titulos: number; dias_observados: number;
};
export const buscarRecuperacao = (sinal?: AbortSignal) => pegar<Curva>("/api/recuperacao", sinal);

export type Regiao = {
  regiao: string; em_aberto: number; vencido: number; inadimplencia: number;
  clientes_inadimplentes: number; variacao_5d: number | null;
};
export const buscarRegioes = (p: Parametros, sinal?: AbortSignal) =>
  pegar<{ regioes: Regiao[] }>(`/api/regioes?${query(p)}`, sinal);

export type Previsao = {
  horizonte: number;
  a_vencer: { nominal: number; esperado: number; titulos: number };
  recuperacao_vencidos: { nominal: number; esperado: number; titulos: number };
  total_esperado: number; faixa_80: [number, number];
  por_dia: { data: string; nominal: number; esperado: number; titulos: number }[];
  maiores_riscos: { codigo: string; cliente: string; valor: number; em_risco: number }[];
};
export const buscarPrevisao = (horizonte: number, sinal?: AbortSignal) =>
  pegar<Previsao>(`/api/previsao?horizonte=${horizonte}`, sinal);

export type Modelo = {
  treinado: boolean; motivo?: string; treinado_em?: string; avaliado_em?: string; amostras: number;
  taxa_atraso_real?: number; auc_teste?: number; amostras_teste?: number;
  pesos?: Record<string, number>; variaveis: Record<string, string>;
  notas: { nota: string; clientes: number }[]; limites: { nota: string; ate: number }[];
};
export const buscarModelo = (sinal?: AbortSignal) => pegar<Modelo>("/api/modelo", sinal);

export type ItemFila = {
  codigo: string; cliente: string; regiao: string; vencido: number; titulos: number; maior_atraso: number;
  prioridade: number; recuperavel_30d: number; nota: string | null; motivos: string[];
  ultimo_contato: string | null; promessa_pendente: string | null; taxa_cumprimento: number | null; situacao: string;
};
export type Fila = { data: string; fila: ItemFila[]; aguardando: ItemFila[]; total_clientes: number; total_na_fila: number };
export const buscarFila = (p: Parametros, sinal?: AbortSignal) =>
  pegar<Fila>(`/api/fila?${query(p, { limite: "60" })}`, sinal);

export type TipoTratativa = "ligacao" | "email" | "promessa" | "negociacao" | "liberacao" | "outro";
export const TIPOS_TRATATIVA: Record<TipoTratativa, string> = {
  ligacao: "Ligação", email: "E-mail / WhatsApp", promessa: "Promessa de pagamento",
  negociacao: "Em negociação", liberacao: "Liberação autorizada", outro: "Outro",
};
export type Tratativa = {
  id: number; tipo: TipoTratativa; tipo_rotulo: string; observacao: string; responsavel: string; criado_em: string;
  data_promessa: string | null; valor_promessa: number | null; situacao?: "pendente" | "cumprida" | "quebrada"; pago?: number;
};
export type NovaTratativa = {
  cd_entidade: string; tipo: TipoTratativa; observacao: string; responsavel: string;
  data_promessa?: string | null; valor_promessa?: number | null;
};
export const registrarTratativa = (t: NovaTratativa) => enviar<Tratativa>("/api/tratativas", "POST", t);
export const apagarTratativa = (id: number) => enviar<null>(`/api/tratativas/${id}`, "DELETE");

export type Check = { id: string; titulo: string; status: "ok" | "alerta" | "erro"; detalhe: string };
export type Qualidade = { data: string; status: Check["status"]; checks: Check[] };
export const buscarQualidade = (sinal?: AbortSignal) => pegar<Qualidade>("/api/qualidade", sinal);

export type FichaV2 = Ficha & {
  historico: { data: string; vencido: number; em_aberto: number }[];
  score: { prob: number; nota: string; motivos: string[] } | null;
  tratativas: Tratativa[];
  taxa_promessas: number | null;
};

// ================================================================ envio do relatório
export type ConfigEnvio = { destinatarios: string[]; so_alertas: boolean; canais: { email: boolean; teams: boolean } };
export const buscarEnvio = () => pegar<ConfigEnvio>("/api/envio");
export const salvarEnvio = async (c: { destinatarios: string[]; so_alertas: boolean }) => {
  const r = await fetch("/api/envio", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(c) });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `Erro ${r.status}`);
  return r.json() as Promise<ConfigEnvio>;
};
export const enviarAgora = (canal: "email" | "teams", destinatarios?: string[]) =>
  enviar<{ enviado: boolean; para: string[] }>("/api/envio/agora", "POST", { canal, destinatarios: destinatarios ?? null });
