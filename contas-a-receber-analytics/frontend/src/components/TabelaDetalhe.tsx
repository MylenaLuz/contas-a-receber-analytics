import { useMemo, useState } from "react";
import type { Lista, NomeLista } from "../api";
import { fmtData, fmtDiaMes, fmtInteiro, fmtMoeda } from "../formato";

type Coluna = { chave: string; rotulo: string; tipo?: "moeda" | "data" | "numero" };

// Colunas mostradas em cada lista, com rótulos legíveis (os nomes técnicos vêm do ERP).
const COLUNAS: Record<NomeLista, Coluna[]> = {
  boletos: [
    { chave: "NM_RAZAOSOC", rotulo: "Cliente" }, { chave: "DS_REGIAO", rotulo: "Região" },
    { chave: "NR_TITULO", rotulo: "Título" }, { chave: "DT_VENCIMENTO", rotulo: "Vencimento", tipo: "data" },
    { chave: "DIAS_ATRASO", rotulo: "Atraso (dias)", tipo: "numero" }, { chave: "FAIXA", rotulo: "Faixa" },
    { chave: "VR_TITULO", rotulo: "Valor", tipo: "moeda" },
  ],
  carteiras: [
    { chave: "NM_RAZAOSOC", rotulo: "Cliente" }, { chave: "DS_REGIAO", rotulo: "Região" },
    { chave: "NR_TITULO", rotulo: "Título" }, { chave: "DT_VENCIMENTO", rotulo: "Vencimento", tipo: "data" },
    { chave: "DIAS_ATRASO", rotulo: "Atraso (dias)", tipo: "numero" }, { chave: "VR_TITULO", rotulo: "Valor", tipo: "moeda" },
  ],
  liberacao: [
    { chave: "NM_RAZAOSOC", rotulo: "Cliente" }, { chave: "DT_EMISSAO", rotulo: "Venda em", tipo: "data" },
    { chave: "NR_TITULO", rotulo: "Título" }, { chave: "VR_TITULO", rotulo: "Valor", tipo: "moeda" },
    { chave: "TITULOS_VENCIDOS", rotulo: "Títulos vencidos", tipo: "numero" },
    { chave: "VALOR_VENCIDO", rotulo: "Valor vencido", tipo: "moeda" },
    { chave: "MAIOR_ATRASO", rotulo: "Maior atraso", tipo: "numero" },
  ],
  prazo_medio: [
    { chave: "NM_RAZAOSOC", rotulo: "Cliente" }, { chave: "NR_DOCUMENTO", rotulo: "Documento" },
    { chave: "EMISSAO", rotulo: "Venda em", tipo: "data" }, { chave: "PARCELAS", rotulo: "Parcelas", tipo: "numero" },
    { chave: "VALOR_ENTRADA", rotulo: "Entrada", tipo: "moeda" }, { chave: "VALOR_TOTAL", rotulo: "Valor total", tipo: "moeda" },
    { chave: "PRAZO_MEDIO", rotulo: "Prazo médio (dias)", tipo: "numero" },
  ],
  inadimplentes: [
    { chave: "NM_RAZAOSOC", rotulo: "Cliente" }, { chave: "DS_REGIAO", rotulo: "Região" },
    { chave: "TITULOS_VENCIDOS", rotulo: "Títulos vencidos", tipo: "numero" },
    { chave: "VALOR_VENCIDO", rotulo: "Valor vencido", tipo: "moeda" },
    { chave: "MAIOR_ATRASO", rotulo: "Maior atraso", tipo: "numero" },
  ],
};

const ABAS: { nome: NomeLista; rotulo: string }[] = [
  { nome: "boletos", rotulo: "Boletos" },
  { nome: "carteiras", rotulo: "Carteiras" },
  { nome: "liberacao", rotulo: "Liberação" },
  { nome: "prazo_medio", rotulo: "Prazo médio" },
  { nome: "inadimplentes", rotulo: "Inadimplentes" },
];

function formatar(valor: string | number | boolean | null, tipo?: Coluna["tipo"]) {
  if (valor === null || valor === "") return "—";
  if (tipo === "moeda") return fmtMoeda(Number(valor));
  if (tipo === "data") return fmtData(String(valor));
  if (tipo === "numero") return fmtInteiro(Number(valor));
  return String(valor);
}

type Props = {
  nome: NomeLista;
  lista: Lista | null;
  carregando: boolean;
  soNovos: boolean;
  urlExcel: string;
  aoSelecionar: (n: NomeLista) => void;
  aoMudarSoNovos: (v: boolean) => void;
  aoAbrirCliente: (codigo: string) => void;
};

export function TabelaDetalhe({ nome, lista, carregando, soNovos, urlExcel, aoSelecionar, aoMudarSoNovos, aoAbrirCliente }: Props) {
  const [busca, setBusca] = useState("");
  const colunas = COLUNAS[nome];
  const comparado = lista?.comparado_com ?? null;
  const linhas = useMemo(() => {
    const termo = busca.trim().toUpperCase();
    const todas = lista?.linhas ?? [];
    return termo ? todas.filter((l) => String(l.NM_RAZAOSOC ?? "").includes(termo)) : todas;
  }, [lista, busca]);

  return (
    <section className="detalhe">
      <div className="detalhe-topo">
        <div className="abas" role="tablist">
          {ABAS.map((a) => (
            <button key={a.nome} role="tab" aria-selected={a.nome === nome}
                    className={a.nome === nome ? "aba ativa" : "aba"} onClick={() => aoSelecionar(a.nome)}>
              {a.rotulo}
            </button>
          ))}
        </div>
        <div className="detalhe-acoes">
          {comparado && (
            <label className="so-novos">
              <input type="checkbox" checked={soNovos} onChange={(e) => aoMudarSoNovos(e.target.checked)} />
              Só novos desde {fmtDiaMes(comparado)}
            </label>
          )}
          <input className="busca" placeholder="Buscar cliente…" value={busca} onChange={(e) => setBusca(e.target.value)} />
          <a className="exportar" href={urlExcel} download>
            Exportar Excel
          </a>
        </div>
      </div>
      <p className="detalhe-info">
        {carregando ? "Atualizando…" : lista
          ? `${fmtInteiro(lista.total)} linhas${lista.novos ? ` · ${fmtInteiro(lista.novos)} novas desde ${fmtDiaMes(comparado!)}` : ""}${lista.total > lista.linhas.length ? ` · mostrando as ${fmtInteiro(lista.linhas.length)} primeiras (o Excel traz todas)` : ""}`
          : ""}
      </p>
      <div className="tabela-rolagem">
        <table>
          <thead>
            <tr>
              {comparado && <th className="col-novo" aria-label="Novo" />}
              {colunas.map((c) => <th key={c.chave} className={c.tipo ? "num" : ""}>{c.rotulo}</th>)}
            </tr>
          </thead>
          <tbody>
            {linhas.map((l, i) => (
              <tr key={i} className={l.NOVO ? "linha-nova" : ""}>
                {comparado && <td className="col-novo">{l.NOVO ? <span className="selo-novo">NOVO</span> : null}</td>}
                {colunas.map((c) => (
                  <td key={c.chave} className={c.tipo ? "num" : ""}>
                    {c.chave === "NM_RAZAOSOC" ? (
                      <button className="link-cliente" onClick={() => aoAbrirCliente(String(l.CD_ENTIDADE))}>
                        {String(l.NM_RAZAOSOC)}
                      </button>
                    ) : formatar(l[c.chave], c.tipo)}
                  </td>
                ))}
              </tr>
            ))}
            {!carregando && linhas.length === 0 && (
              <tr><td colSpan={colunas.length + 1} className="vazio">Nenhuma linha com as regras atuais.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
