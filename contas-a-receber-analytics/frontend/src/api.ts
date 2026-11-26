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
  pegar<Ficha>(`/api/cliente/${encodeURIComponent(codigo)}?${query(p)}`, sinal);

/** Endereço do .xlsx: o navegador baixa direto, com a lista inteira. */
export const urlExportar = (nome: NomeLista, p: Parametros, soNovos: boolean) =>
  `/api/exportar/${nome}?${query(p, { so_novos: String(soNovos) })}`;
