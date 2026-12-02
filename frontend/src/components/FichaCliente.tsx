import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { buscarCliente, type FichaV2, type NomeCartao, type Parametros } from "../api";
import { fmtData, fmtDiaMes, fmtEixoMoeda, fmtInteiro, fmtMoeda } from "../formato";
import { CORES, EIXO, GRADE, TOOLTIP } from "./graficoTema";
import { FormTratativa, ListaTratativas } from "./Tratativas";

const NOMES_LISTAS: Record<NomeCartao, string> = {
  boletos: "Boletos vencidos",
  carteiras: "Carteiras em aberto",
  liberacao: "Liberação p/ inadimplentes",
  prazo_medio: "Prazo médio acima do limite",
};

type Props = { codigo: string; p: Parametros; aoFechar: () => void };

/** Painel lateral com tudo sobre um cliente. Abre ao clicar no nome em qualquer lista. */
export function FichaCliente({ codigo, p, aoFechar }: Props) {
  const [ficha, setFicha] = useState<FichaV2 | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [recarga, setRecarga] = useState(0);
  const [registrando, setRegistrando] = useState(false);

  useEffect(() => {
    const controle = new AbortController();
    buscarCliente(codigo, p, controle.signal)
      .then(setFicha)
      .catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => controle.abort();
  }, [codigo, p, recarga]);
  useEffect(() => setFicha(null), [codigo]);

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [aoFechar]);

  return (
    <div className="ficha-fundo" onClick={aoFechar}>
      <aside className="ficha" role="dialog" aria-label="Ficha do cliente" onClick={(e) => e.stopPropagation()}>
        <button className="ficha-fechar" onClick={aoFechar} aria-label="Fechar">×</button>
        {erro && <p className="erro">{erro}</p>}
        {!ficha && !erro && <p className="carregando">Carregando…</p>}
        {ficha && (
          <>
            <header className="ficha-topo">
              <span className="topo-rotulo">Cliente {ficha.cliente.codigo} · {ficha.cliente.regiao}</span>
              <h2>{ficha.cliente.nome}</h2>
              {ficha.score && (
                <div className="ficha-score">
                  <span className={`nota nota-${ficha.score.nota}`} title="Chance de uma compra típica atrasar 15+ dias">
                    Score {ficha.score.nota}
                  </span>
                  <span className="ficha-score-texto">
                    {(ficha.score.prob * 100).toFixed(1).replace(".", ",")}% de chance de atrasar 15+ dias
                    {ficha.score.motivos.length > 0 && ` · pesou: ${ficha.score.motivos.join("; ")}`}
                  </span>
                </div>
              )}
              <div className="ficha-listas">
                {ficha.nas_listas.length === 0
                  ? <span className="etiqueta ok">Não aparece em nenhuma conferência</span>
                  : ficha.nas_listas.map((n) => <span key={n} className={`etiqueta lista-${n}`}>{NOMES_LISTAS[n]}</span>)}
              </div>
            </header>

            <div className="ficha-numeros">
              <Numero rotulo="Vencido" valor={fmtMoeda(ficha.resumo.vencido)} destaque={ficha.resumo.vencido > 0}
                      sub={`${fmtInteiro(ficha.resumo.titulos_vencidos)} títulos · maior atraso ${ficha.resumo.maior_atraso} dias`} />
              <Numero rotulo="A vencer" valor={fmtMoeda(ficha.resumo.a_vencer)} />
              <Numero rotulo={`Comprou nos últimos ${p.janela_vendas} dias`} valor={fmtMoeda(ficha.resumo.comprado_janela)}
                      sub={`última compra em ${fmtData(ficha.resumo.ultima_compra)}`} />
            </div>

            {ficha.historico.length > 1 && (
              <>
                <h3>Evolução nos últimos {ficha.historico.length} dias úteis (R$)</h3>
                <div className="ficha-grafico">
                  <ResponsiveContainer width="100%" height={180}>
                    <LineChart data={ficha.historico} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={GRADE} />
                      <XAxis dataKey="data" tickFormatter={fmtDiaMes} tick={EIXO} axisLine={false} tickLine={false} minTickGap={24} />
                      <YAxis tickFormatter={(v) => fmtEixoMoeda(Number(v))} tick={EIXO} axisLine={false} tickLine={false} width={70} />
                      <Tooltip formatter={(v) => fmtMoeda(Number(v))} labelFormatter={(l) => fmtData(String(l))} {...TOOLTIP} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Line dataKey="em_aberto" name="Em aberto" stroke={CORES[0]} strokeWidth={2} dot={false} />
                      <Line dataKey="vencido" name="Vencido" stroke={CORES[1]} strokeWidth={2} dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </>
            )}

            <div className="ficha-secao-topo">
              <h3>Contatos e promessas
                {ficha.taxa_promessas !== null &&
                  <span className="dica">cumpriu {Math.round(ficha.taxa_promessas * 100)}% das promessas</span>}
              </h3>
              {!registrando && <button className="botao" onClick={() => setRegistrando(true)}>+ Registrar contato</button>}
            </div>
            {registrando && (
              <FormTratativa codigo={codigo} valorSugerido={ficha.resumo.vencido || undefined}
                             aoCancelar={() => setRegistrando(false)}
                             aoSalvar={() => { setRegistrando(false); setRecarga((n) => n + 1); }} />
            )}
            <ListaTratativas itens={ficha.tratativas} aoMudar={() => setRecarga((n) => n + 1)} />

            <h3>Títulos em aberto ({fmtInteiro(ficha.abertos.length)})</h3>
            <div className="tabela-rolagem ficha-tabela">
              <table>
                <thead>
                  <tr><th>Título</th><th>Tipo</th><th>Vencimento</th><th className="num">Atraso</th><th className="num">Valor</th></tr>
                </thead>
                <tbody>
                  {ficha.abertos.map((t) => (
                    <tr key={t.empresa + t.titulo} className={t.vencido ? "vencido" : ""}>
                      <td>{t.titulo}</td>
                      <td>{t.tipo === "BO" ? "Boleto" : "Carteira"}</td>
                      <td>{fmtData(t.vencimento)}</td>
                      <td className="num">{t.vencido ? `${t.atraso} dias` : "—"}</td>
                      <td className="num">{fmtMoeda(t.valor)}</td>
                    </tr>
                  ))}
                  {ficha.abertos.length === 0 && <tr><td colSpan={5} className="vazio">Nada em aberto.</td></tr>}
                </tbody>
              </table>
            </div>

            <h3>Últimas compras</h3>
            <div className="tabela-rolagem ficha-tabela">
              <table>
                <thead>
                  <tr><th>Documento</th><th>Data</th><th className="num">Parcelas</th><th className="num">Valor</th><th>Situação</th></tr>
                </thead>
                <tbody>
                  {ficha.compras.map((c) => (
                    <tr key={c.empresa + c.documento}>
                      <td>{c.documento}</td>
                      <td>{fmtData(c.emissao)}</td>
                      <td className="num">{c.parcelas}</td>
                      <td className="num">{fmtMoeda(c.valor)}</td>
                      <td><span className={`situacao s-${c.situacao.replace(" ", "-").toLowerCase()}`}>{c.situacao}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </aside>
    </div>
  );
}

function Numero({ rotulo, valor, sub, destaque }: { rotulo: string; valor: string; sub?: string; destaque?: boolean }) {
  return (
    <div className={`numero ${destaque ? "destaque" : ""}`}>
      <span className="numero-rotulo">{rotulo}</span>
      <span className="numero-valor">{valor}</span>
      {sub && <span className="numero-sub">{sub}</span>}
    </div>
  );
}
