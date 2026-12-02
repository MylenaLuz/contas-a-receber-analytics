import { useEffect, useState } from "react";
import { buscarVariacao, type Parametros, type Variacao } from "../api";
import { fmtDiaMes, fmtInteiro, fmtMoeda } from "../formato";

type Props = { nome: string; titulo: string; p: Parametros; aoFechar: () => void };

/** "Por que este número mudou?": ponte em cascata de ontem até hoje. A soma sempre fecha. */
export function PorQueMudou({ nome, titulo, p, aoFechar }: Props) {
  const [v, setV] = useState<Variacao | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    const c = new AbortController();
    buscarVariacao(nome, p, c.signal).then(setV).catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => c.abort();
  }, [nome, p]);

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [aoFechar]);

  // posições da cascata: cada passo começa onde o anterior terminou
  const degraus: { rotulo: string; valor: number; ini: number; fim: number; tipo: "total" | "sobe" | "desce"; qtd?: number }[] = [];
  if (v) {
    let acc = v.ontem.valor;
    degraus.push({ rotulo: `Ontem (${fmtDiaMes(v.comparado_com)})`, valor: acc, ini: 0, fim: acc, tipo: "total", qtd: v.ontem.quantidade });
    for (const s of v.passos) {
      degraus.push({ rotulo: s.rotulo, valor: s.valor, ini: acc, fim: acc + s.valor, tipo: s.valor >= 0 ? "sobe" : "desce", qtd: s.quantidade });
      acc += s.valor;
    }
    degraus.push({ rotulo: `Hoje (${fmtDiaMes(v.data)})`, valor: v.hoje.valor, ini: 0, fim: v.hoje.valor, tipo: "total", qtd: v.hoje.quantidade });
  }
  const max = Math.max(1, ...degraus.map((d) => Math.max(d.ini, d.fim)));

  return (
    <div className="modal-fundo" onClick={aoFechar}>
      <section className="modal" role="dialog" aria-label={`Por que ${titulo} mudou`} onClick={(e) => e.stopPropagation()}>
        <button className="ficha-fechar" onClick={aoFechar} aria-label="Fechar">×</button>
        <h2>Por que mudou?</h2>
        <p className="modal-sub">{titulo}: de ontem para hoje, o que entrou e o que saiu da lista.</p>
        {erro && <p className="erro">{erro}</p>}
        {!v && !erro && <p className="carregando">Calculando…</p>}
        {v && (
          <>
            <div className="cascata" role="table" aria-label="Ponte de ontem para hoje">
              {degraus.map((d, i) => {
                const esq = (Math.min(d.ini, d.fim) / max) * 100;
                const larg = Math.max(0.6, (Math.abs(d.fim - d.ini) / max) * 100);
                return (
                  <div key={i} className="cascata-linha" role="row">
                    <span className="cascata-rotulo" role="cell">
                      {d.rotulo}
                      {d.qtd ? <span className="cascata-qtd"> · {fmtInteiro(d.qtd)}</span> : null}
                    </span>
                    <span className="cascata-trilho" role="cell" title={fmtMoeda(d.valor)}>
                      <span className={`cascata-barra ${d.tipo}`} style={{ left: `${esq}%`, width: `${larg}%` }} />
                    </span>
                    <span className={`cascata-valor ${d.tipo}`} role="cell">
                      {d.tipo === "total" ? fmtMoeda(d.valor) : `${d.valor >= 0 ? "+" : "−"} ${fmtMoeda(Math.abs(d.valor))}`}
                    </span>
                  </div>
                );
              })}
            </div>
            <p className="modal-nota">
              {fmtInteiro(v.entraram)} entraram e {fmtInteiro(v.sairam)} saíram. "Passou a se enquadrar" = já estava no
              arquivo de ontem, mas hoje atingiu o limite da regra (por exemplo, completou os dias de atraso).
            </p>
          </>
        )}
      </section>
    </div>
  );
}
