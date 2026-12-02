import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Resumo } from "../api";
import { fmtMoeda, fmtMoedaCurta } from "../formato";

const EIXO = { fill: "#9AA8BF", fontSize: 12 };

// rótulo do eixo em uma linha só (o padrão do Recharts quebra nomes longos)
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function NomeCliente({ x, y, payload }: any) {
  return (
    <text x={x} y={y} dy={4} textAnchor="end" fill={EIXO.fill} fontSize={EIXO.fontSize}>
      {payload?.value}
    </text>
  );
}

export function Graficos({ resumo, aoAbrirCliente }: { resumo: Resumo; aoAbrirCliente: (codigo: string) => void }) {
  const top = resumo.top_devedores.map((d) => ({ ...d, nome: d.cliente.length > 22 ? d.cliente.slice(0, 21) + "…" : d.cliente }));
  return (
    <div className="graficos">
      <section className="grafico">
        <h3>Boletos vencidos por faixa de atraso</h3>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={resumo.faixas_boletos} margin={{ top: 24, right: 8, left: 8, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="#1E2A44" />
            <XAxis dataKey="faixa" tick={EIXO} axisLine={false} tickLine={false} />
            <YAxis hide />
            <Tooltip formatter={(v) => fmtMoeda(Number(v))} cursor={{ fill: "#ffffff0d" }}
                     contentStyle={{ background: "#0F1A30", border: "1px solid #24345A" }} />
            <Bar dataKey="valor" name="Valor" fill="#F5A524" radius={[4, 4, 0, 0]}>
              <LabelList dataKey="valor" position="top" formatter={(v) => fmtMoedaCurta(Number(v))}
                         fill="#E6EDF7" fontSize={12} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </section>
      <section className="grafico">
        <h3>Maiores valores vencidos por cliente <span className="dica">clique para abrir</span></h3>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={top} layout="vertical" margin={{ top: 0, right: 84, left: 8, bottom: 0 }}>
            <XAxis type="number" hide domain={[0, (max: number) => max * 1.3]} />
            <YAxis type="category" dataKey="nome" width={175} tick={NomeCliente} interval={0} axisLine={false} tickLine={false} />
            <Tooltip formatter={(v) => fmtMoeda(Number(v))} cursor={{ fill: "#ffffff0d" }}
                     contentStyle={{ background: "#0F1A30", border: "1px solid #24345A" }} />
            <Bar dataKey="valor" name="Valor vencido" fill="#EF5B5B" radius={[0, 4, 4, 0]} cursor="pointer"
                 onClick={(d) => { const c = (d as { payload?: { codigo?: string } }).payload?.codigo; if (c) aoAbrirCliente(c); }}>
              <LabelList dataKey="valor" position="right" formatter={(v) => fmtMoedaCurta(Number(v))}
                         fill="#E6EDF7" fontSize={12} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </section>
    </div>
  );
}
