import { useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  buscarMigracao, buscarRecuperacao, buscarRegioes, buscarSerie,
  type Curva, type DiaSerie, type Migracao, type Parametros, type Regiao,
} from "../api";
import { CORES, EIXO, GRADE, TOOLTIP } from "../components/graficoTema";
import { fmtData, fmtDiaMes, fmtInteiro, fmtMoeda, fmtMoedaCurta, fmtEixoMoeda } from "../formato";

const pct = (v: number, casas = 0) => `${(v * 100).toFixed(casas).replace(".", ",")}%`;

function useDados<T>(f: (s: AbortSignal) => Promise<T>, deps: unknown[]) {
  const [d, setD] = useState<T | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  useEffect(() => {
    const c = new AbortController();
    f(c.signal).then((x) => { setD(x); setErro(null); }).catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => c.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return [d, erro] as const;
}

type Props = { p: Parametros; versao: string | null };

export function Tendencias({ p, versao }: Props) {
  const [serie, erroSerie] = useDados((s) => buscarSerie(s), [versao]);
  const [dias, setDias] = useState(1);
  const [mig] = useDados((s) => buscarMigracao(dias, s), [dias, versao]);
  const [curva] = useDados((s) => buscarRecuperacao(s), [versao]);
  const [regioes] = useDados((s) => buscarRegioes(p, s), [p, versao]);

  if (erroSerie) return <p className="erro">{erroSerie}</p>;
  return (
    <div className="pagina">
      {serie && <Evolucao dias={serie.dias} />}
      <section className="painel">
        <div className="painel-topo">
          <div>
            <h2>Matriz de migração</h2>
            <p className="painel-sub">Onde está hoje o dinheiro que estava em aberto antes. Cada linha soma 100%.</p>
          </div>
          <div className="seletor" role="group" aria-label="Comparar com">
            {[[1, "Ontem"], [5, "1 semana"], [20, "1 mês"]].map(([d, r]) => (
              <button key={d} className={dias === d ? "ativo" : ""} onClick={() => setDias(Number(d))}>{r}</button>
            ))}
          </div>
        </div>
        {mig ? <MatrizMigracao m={mig} /> : <p className="carregando">Carregando…</p>}
      </section>
      <div className="duas-colunas">
        {curva && <CurvaRecuperacao c={curva} />}
        {regioes && <MapaRegioes regioes={regioes.regioes} />}
      </div>
    </div>
  );
}

function Evolucao({ dias }: { dias: DiaSerie[] }) {
  const fluxo = dias.filter((d) => d.recebido !== null);
  return (
    <div className="duas-colunas">
      <section className="painel">
        <h2>Total vencido, dia a dia (R$)</h2>
        <p className="painel-sub">Com as regras padrão, para os dias serem comparáveis entre si.</p>
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={dias} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke={GRADE} />
            <XAxis dataKey="data" tickFormatter={fmtDiaMes} tick={EIXO} axisLine={false} tickLine={false} minTickGap={28} />
            <YAxis tickFormatter={(v) => fmtEixoMoeda(Number(v))} tick={EIXO} axisLine={false} tickLine={false} width={72}
                   domain={["auto", "auto"]} />
            <Tooltip formatter={(v) => fmtMoeda(Number(v))} labelFormatter={(l) => fmtData(String(l))} {...TOOLTIP} />
            <Line dataKey="vencido" name="Vencido" stroke={CORES[0]} strokeWidth={2} dot={false} activeDot={{ r: 5 }} />
          </LineChart>
        </ResponsiveContainer>
      </section>
      <section className="painel">
        <h2>Entrou e venceu, por dia (R$)</h2>
        <p className="painel-sub">Pago desde o arquivo anterior × o que passou a ser vencido no dia.</p>
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={fluxo} margin={{ top: 8, right: 16, left: 4, bottom: 0 }} barGap={2}>
            <CartesianGrid vertical={false} stroke={GRADE} />
            <XAxis dataKey="data" tickFormatter={fmtDiaMes} tick={EIXO} axisLine={false} tickLine={false} minTickGap={28} />
            <YAxis tickFormatter={(v) => fmtEixoMoeda(Number(v))} tick={EIXO} axisLine={false} tickLine={false} width={72} />
            <Tooltip formatter={(v) => fmtMoeda(Number(v))} labelFormatter={(l) => fmtData(String(l))} {...TOOLTIP}
                     cursor={{ fill: "#ffffff0d" }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Bar dataKey="recebido" name="Recebido" fill={CORES[0]} radius={[4, 4, 0, 0]} />
            <Bar dataKey="virou_vencido" name="Virou vencido" fill={CORES[1]} radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </section>
    </div>
  );
}

function MatrizMigracao({ m }: { m: Migracao }) {
  return (
    <>
      <p className="painel-resumo">
        De {fmtData(m.de)} até {fmtData(m.ate)}: <strong>{fmtMoeda(m.pago)}</strong> foram pagos e{" "}
        <strong>{fmtMoeda(m.piorou)}</strong> passaram para uma faixa de atraso pior.
      </p>
      <div className="tabela-rolagem">
        <table className="matriz">
          <thead>
            <tr>
              <th>Estava em</th>
              <th className="num">Total</th>
              {m.destinos.map((d) => <th key={d} className="num">{d}</th>)}
            </tr>
          </thead>
          <tbody>
            {m.linhas.map((l) => (
              <tr key={l.de}>
                <th scope="row">{l.de}</th>
                <td className="num">{fmtMoedaCurta(l.total)}</td>
                {l.para.map((c) => {
                  const pior = m.faixas.includes(c.destino) && m.faixas.indexOf(c.destino) > m.faixas.indexOf(l.de);
                  return (
                    <td key={c.destino} className={`num celula ${pior && c.valor > 0 ? "pior" : ""}`}
                        style={{ background: c.pct > 0 ? `rgba(56, 189, 248, ${0.08 + c.pct * 0.6})` : undefined }}
                        title={`${l.de} → ${c.destino}: ${fmtMoeda(c.valor)} (${pct(c.pct, 1)})`}>
                      {c.valor > 0 ? pct(c.pct) : "·"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="modal-nota">Células com borda tracejada: dinheiro que envelheceu (foi para uma faixa de atraso pior).</p>
    </>
  );
}

function CurvaRecuperacao({ c }: { c: Curva }) {
  return (
    <section className="painel">
      <h2>Curva de recuperação</h2>
      <p className="painel-sub">
        De cada R$ 100 que vencem sem pagamento, quanto já voltou depois de N dias. Estimador de Kaplan-Meier sobre{" "}
        {fmtInteiro(c.titulos)} títulos, considerando os que ainda estão em aberto.
      </p>
      <div className="marcos">
        {c.marcos.map((m) => (
          <div key={m.dia} className="marco">
            <span className="marco-valor">{pct(m.recuperado)}</span>
            <span className="marco-rotulo">em {m.dia} dias</span>
          </div>
        ))}
      </div>
      <ResponsiveContainer width="100%" height={200}>
        <LineChart data={c.pontos} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={GRADE} />
          <XAxis dataKey="dia" type="number" domain={[0, "dataMax"]} tick={EIXO} axisLine={false} tickLine={false}
                 tickFormatter={(d) => `${d}d`} />
          <YAxis tickFormatter={(v) => pct(Number(v))} tick={EIXO} axisLine={false} tickLine={false} width={48} domain={[0, 1]} />
          <Tooltip formatter={(v) => pct(Number(v), 1)} labelFormatter={(d) => `${d} dias depois do vencimento`} {...TOOLTIP} />
          <Line dataKey="recuperado" name="Recuperado" stroke={CORES[0]} strokeWidth={2} dot={false} type="stepAfter" />
        </LineChart>
      </ResponsiveContainer>
    </section>
  );
}

// cartograma em grade: cada UF é um quadrado na posição aproximada do mapa
const GRADE_UF: Record<string, [number, number]> = {
  RR: [2, 0], AP: [3, 0],
  AM: [1, 1], PA: [2, 1], MA: [3, 1], CE: [4, 1], RN: [5, 1],
  AC: [0, 2], RO: [1, 2], TO: [2, 2], PI: [3, 2], PE: [4, 2], PB: [5, 2],
  MT: [1, 3], GO: [2, 3], BA: [3, 3], SE: [4, 3], AL: [5, 3],
  MS: [1, 4], DF: [2, 4], MG: [3, 4], ES: [4, 4],
  PR: [1, 5], SP: [2, 5], RJ: [3, 5],
  SC: [1, 6],
  RS: [1, 7],
};

function MapaRegioes({ regioes }: { regioes: Regiao[] }) {
  const porUf = Object.fromEntries(regioes.map((r) => [r.regiao, r]));
  const max = Math.max(0.0001, ...regioes.filter((r) => GRADE_UF[r.regiao]).map((r) => r.inadimplencia));
  const fora = regioes.filter((r) => !GRADE_UF[r.regiao]);
  return (
    <section className="painel">
      <h2>Inadimplência por região</h2>
      <p className="painel-sub">% do valor em aberto que está vencido. Mais escuro = maior. Passe o mouse para ver os valores.</p>
      <div className="mapa-e-legenda">
        <svg className="mapa-uf" viewBox="0 0 6 8" role="img" aria-label="Mapa de inadimplência por UF">
          {Object.entries(GRADE_UF).map(([uf, [x, y]]) => {
            const r = porUf[uf];
            const t = r ? r.inadimplencia / max : 0;
            return (
              <g key={uf}>
                <title>
                  {r ? `${uf}: ${pct(r.inadimplencia, 1)} vencido · ${fmtMoeda(r.vencido)} de ${fmtMoeda(r.em_aberto)}` : `${uf}: sem clientes`}
                </title>
                <rect x={x + 0.04} y={y + 0.04} width={0.92} height={0.92} rx={0.12}
                      fill={r ? `rgba(14, 165, 233, ${0.15 + t * 0.85})` : "#172238"} />
                <text x={x + 0.5} y={y + (r ? 0.45 : 0.58)} textAnchor="middle" className="mapa-uf-sigla">{uf}</text>
                {r && <text x={x + 0.5} y={y + 0.75} textAnchor="middle" className="mapa-uf-valor">{pct(r.inadimplencia, 1)}</text>}
              </g>
            );
          })}
        </svg>
        <table className="tabela-mini">
          <thead><tr><th>Região</th><th className="num">Vencido</th><th className="num">%</th><th className="num">5 dias</th></tr></thead>
          <tbody>
            {regioes.map((r) => (
              <tr key={r.regiao} className={fora.includes(r) ? "fora-mapa" : ""}>
                <td>{r.regiao}</td>
                <td className="num">{fmtMoedaCurta(r.vencido)}</td>
                <td className="num">{pct(r.inadimplencia, 1)}</td>
                <td className="num">{r.variacao_5d === null ? "—" : `${r.variacao_5d >= 0 ? "+" : "−"}${fmtMoedaCurta(Math.abs(r.variacao_5d))}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
