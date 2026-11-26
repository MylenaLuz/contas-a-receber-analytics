const moeda = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const moedaCurta = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
const inteiro = new Intl.NumberFormat("pt-BR");

export const fmtMoeda = (v: number) => moeda.format(v);
export const fmtMoedaCurta = (v: number) => `R$ ${moedaCurta.format(v)}`;
export const fmtInteiro = (v: number) => inteiro.format(v);

/** "2026-11-25" → "25/11/2026" */
export const fmtData = (iso: string) => {
  const [a, m, d] = iso.split("-");
  return `${d}/${m}/${a}`;
};

/** "2026-11-25" → "25/11" */
export const fmtDiaMes = (iso: string) => fmtData(iso).slice(0, 5);
