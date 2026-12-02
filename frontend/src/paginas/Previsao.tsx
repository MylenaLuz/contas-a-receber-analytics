import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { buscarModelo, buscarPrevisao, type Modelo, type Previsao as TPrevisao } from "../api";
import { CORES, EIXO, GRADE, TOOLTIP } from "../components/graficoTema";
import { fmtData, fmtDiaMes, fmtInteiro, fmtMoeda, fmtMoedaCurta, fmtEixoMoeda } from "../formato";

type Props = { versao: string | null; aoAbrirCliente: (c: string) => void };

export function Previsao({ versao, aoAbrirCliente }: Props) {
  const [horizonte, setHorizonte] = useState(7);
  const [prev, setPrev] = useState<TPrevisao | null>(null);
  const [modelo, setModelo] = useState<Modelo | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    const c = new AbortController();
    buscarPrevisao(horizonte, c.signal).then(setPrev).catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => c.abort();
  }, [horizonte, versao]);
  useEffect(() => {
    const c = new AbortController();
    buscarModelo(c.signal).then(setModelo).catch(() => undefined);
    return () => c.abort();
  }, [versao]);

  if (erro) return <p className="erro">{erro}</p>;
  return (
    <div className="pagina">
      <section className="painel">
        <div className="painel-topo">
          <div>
            <h2>Previsão de entrada de caixa</h2>
            <p className="painel-sub">
              Não é o que vence: é o que deve entrar de verdade, pelo comportamento de cada cliente.
            </p>
          </div>
          <div className="seletor" role="group" aria-label="Horizonte">
            {[7, 14, 30].map((h) => (
              <button key={h} className={horizonte === h ? "ativo" : ""} onClick={() => setHorizonte(h)}>{h} dias</button>
            ))}
          </div>
        </div>
        {!prev ? <p className="carregando">Calculando…</p> : (
          <>
            <div className="numeros-previsao">
              <div className="numero destaque-azul">
                <span className="numero-rotulo">Deve entrar em {prev.horizonte} dias</span>
                <span className="numero-valor">{fmtMoeda(prev.total_esperado)}</span>
                <span className="numero-sub">80% de chance de ficar entre {fmtMoedaCurta(prev.faixa_80[0])} e {fmtMoedaCurta(prev.faixa_80[1])}</span>
              </div>
              <div className="numero">
                <span className="numero-rotulo">Vence no período</span>
                <span className="numero-valor">{fmtMoeda(prev.a_vencer.nominal)}</span>
                <span className="numero-sub">{fmtInteiro(prev.a_vencer.titulos)} títulos · devem entrar {fmtMoedaCurta(prev.a_vencer.esperado)} ({Math.round((prev.a_vencer.esperado / Math.max(prev.a_vencer.nominal, 1)) * 100)}%)</span>
              </div>
              <div className="numero">
                <span className="numero-rotulo">Recuperação de vencidos</span>
                <span className="numero-valor">{fmtMoeda(prev.recuperacao_vencidos.esperado)}</span>
                <span className="numero-sub">de {fmtMoedaCurta(prev.recuperacao_vencidos.nominal)} vencidos hoje, pela curva de recuperação</span>
              </div>
            </div>
            <h3>Por dia de vencimento (R$)</h3>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={prev.por_dia} margin={{ top: 8, right: 16, left: 4, bottom: 0 }} barGap={2}>
                <CartesianGrid vertical={false} stroke={GRADE} />
                <XAxis dataKey="data" tickFormatter={fmtDiaMes} tick={EIXO} axisLine={false} tickLine={false} minTickGap={16} />
                <YAxis tickFormatter={(v) => fmtEixoMoeda(Number(v))} tick={EIXO} axisLine={false} tickLine={false} width={72} />
                <Tooltip formatter={(v) => fmtMoeda(Number(v))} labelFormatter={(l) => fmtData(String(l))} {...TOOLTIP}
                         cursor={{ fill: "#ffffff0d" }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="nominal" name="Vence" fill={CORES[1]} radius={[4, 4, 0, 0]} />
                <Bar dataKey="esperado" name="Deve entrar" fill={CORES[0]} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
            <p className="modal-nota">
              A faixa vem de 4.000 simulações de quais títulos são pagos. Supõe títulos independentes; com clientes grandes
              concentrando muitos títulos, a incerteza real é um pouco maior.
            </p>
          </>
        )}
      </section>

      <div className="duas-colunas">
        {prev && (
          <section className="painel">
            <h2>Onde está o risco do período</h2>
            <p className="painel-sub">Clientes com mais valor a vencer que provavelmente vai atrasar.</p>
            <table className="tabela-mini">
              <thead><tr><th>Cliente</th><th className="num">Vence</th><th className="num">Em risco</th></tr></thead>
              <tbody>
                {prev.maiores_riscos.map((r) => (
                  <tr key={r.codigo}>
                    <td><button className="link-cliente" onClick={() => aoAbrirCliente(r.codigo)}>{r.cliente}</button></td>
                    <td className="num">{fmtMoeda(r.valor)}</td>
                    <td className="num">{fmtMoeda(r.em_risco)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
        {modelo && <SobreModelo m={modelo} />}
      </div>
    </div>
  );
}

function SobreModelo({ m }: { m: Modelo }) {
  const maxClientes = Math.max(1, ...m.notas.map((n) => n.clientes));
  const pesos = Object.entries(m.pesos ?? {}).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  const maxPeso = Math.max(0.01, ...pesos.map(([, v]) => Math.abs(v)));
  return (
    <section className="painel">
      <h2>Como o score de risco funciona</h2>
      <p className="painel-sub">
        Regressão logística: a chance de um título continuar em aberto 15 dias depois de vencer.
        {m.treinado
          ? ` Aprendeu com o que aconteceu desde ${fmtData(m.treinado_em!)} (${fmtInteiro(m.amostras)} títulos).`
          : ` ${m.motivo ?? "Sem histórico suficiente"}.`}
      </p>
      {m.treinado && m.auc_teste !== undefined && (
        <p className="painel-resumo">
          Qualidade em clientes que o modelo não viu: <strong>AUC {m.auc_teste.toFixed(2).replace(".", ",")}</strong>{" "}
          (0,5 = sorteio; 1 = acerta sempre) · atraso real na amostra: {((m.taxa_atraso_real ?? 0) * 100).toFixed(1).replace(".", ",")}%
        </p>
      )}
      <div className="duas-colunas-mini">
        <div>
          <h3>Clientes por nota</h3>
          {m.notas.map((n, i) => (
            <div key={n.nota} className="barra-h">
              <span className={`nota nota-${n.nota}`}>{n.nota}</span>
              <span className="barra-h-trilho"><span style={{ width: `${(n.clientes / maxClientes) * 100}%` }} /></span>
              <span className="barra-h-valor">{fmtInteiro(n.clientes)}</span>
              <span className="sr-only">até {Math.round(m.limites[i].ate * 100)}% de chance</span>
            </div>
          ))}
          <p className="modal-nota">A &lt; 5% · B &lt; 15% · C &lt; 30% · D &lt; 50% · E ≥ 50%</p>
        </div>
        {pesos.length > 0 && (
          <div>
            <h3>O que mais pesa</h3>
            {pesos.map(([k, v]) => (
              <div key={k} className="barra-h" title={`peso ${v.toFixed(2)} (variável padronizada)`}>
                <span className="barra-h-rotulo">{m.variaveis[k]}</span>
                <span className="barra-h-trilho divergente">
                  <span className={v >= 0 ? "sobe" : "desce"}
                        style={{ width: `${(Math.abs(v) / maxPeso) * 50}%`, [v >= 0 ? "left" : "right"]: "50%" }} />
                </span>
                <span className="barra-h-valor">{v >= 0 ? "↑ risco" : "↓ risco"}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
