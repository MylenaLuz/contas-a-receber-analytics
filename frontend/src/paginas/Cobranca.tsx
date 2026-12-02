import { Fragment, useEffect, useState } from "react";
import { buscarFila, type Fila, type ItemFila, type Parametros } from "../api";
import { FormTratativa } from "../components/Tratativas";
import { fmtData, fmtInteiro, fmtMoeda } from "../formato";

type Props = { p: Parametros; versao: string | null; aoAbrirCliente: (c: string) => void };

/** Fila de cobrança do dia: quem ligar primeiro, e o registro do que foi feito. */
export function Cobranca({ p, versao, aoAbrirCliente }: Props) {
  const [fila, setFila] = useState<Fila | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [aberto, setAberto] = useState<string | null>(null);
  const [recarga, setRecarga] = useState(0);
  const [verAguardando, setVerAguardando] = useState(false);

  useEffect(() => {
    const c = new AbortController();
    buscarFila(p, c.signal).then(setFila).catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => c.abort();
  }, [p, versao, recarga]);

  if (erro) return <p className="erro">{erro}</p>;
  if (!fila) return <p className="carregando">Montando a fila…</p>;

  const linha = (f: ItemFila, i: number | null) => (
    <Fragment key={f.codigo}>
      <tr className={aberto === f.codigo ? "linha-aberta" : ""}>
        {i !== null && <td className="num fila-pos">{i + 1}</td>}
        <td>
          <button className="link-cliente" onClick={() => aoAbrirCliente(f.codigo)}>{f.cliente}</button>
          <div className="chips">
            {f.motivos.map((m) => <span key={m} className={`chip ${m.includes("quebrada") ? "chip-alerta" : ""}`}>{m}</span>)}
            {f.promessa_pendente && <span className="chip">promessa até {fmtData(f.promessa_pendente)}</span>}
          </div>
        </td>
        <td>{f.regiao}</td>
        <td className="num">{fmtMoeda(f.vencido)}</td>
        <td className="num">{f.maior_atraso} dias</td>
        <td className="num" title="Quanto deve voltar em 30 dias, pela curva de recuperação">{fmtMoeda(f.recuperavel_30d)}</td>
        <td>{f.nota ? <span className={`nota nota-${f.nota}`}>{f.nota}</span> : "—"}</td>
        <td>{f.ultimo_contato ? fmtData(f.ultimo_contato) : "nunca"}
          {f.taxa_cumprimento !== null && <div className="dica-tabela">cumpre {Math.round(f.taxa_cumprimento * 100)}%</div>}
        </td>
        <td>
          <button className="botao-sec" onClick={() => setAberto(aberto === f.codigo ? null : f.codigo)}>
            {aberto === f.codigo ? "Fechar" : "Registrar"}
          </button>
        </td>
      </tr>
      {aberto === f.codigo && (
        <tr className="linha-form">
          <td colSpan={i !== null ? 9 : 8}>
            <FormTratativa codigo={f.codigo} valorSugerido={f.vencido} aoCancelar={() => setAberto(null)}
                           aoSalvar={() => { setAberto(null); setRecarga((n) => n + 1); }} />
          </td>
        </tr>
      )}
    </Fragment>
  );

  const cabecalho = (comPos: boolean) => (
    <thead>
      <tr>
        {comPos && <th className="num">#</th>}
        <th>Cliente</th><th>Região</th><th className="num">Vencido</th><th className="num">Maior atraso</th>
        <th className="num">Deve voltar em 30d</th><th>Score</th><th>Último contato</th><th />
      </tr>
    </thead>
  );

  return (
    <div className="pagina">
      <section className="painel">
        <div className="painel-topo">
          <div>
            <h2>Fila de cobrança de hoje</h2>
            <p className="painel-sub">
              {fmtInteiro(fila.total_na_fila)} clientes para contatar, em ordem de prioridade. Prioridade = valor vencido que
              provavelmente não entra sozinho esta semana × chance de ainda ser recuperado. Promessa quebrada pesa 50% a mais.
            </p>
          </div>
        </div>
        <div className="tabela-rolagem tabela-alta">
          <table>
            {cabecalho(true)}
            <tbody>
              {fila.fila.map((f, i) => linha(f, i))}
              {fila.fila.length === 0 && <tr><td colSpan={9} className="vazio">Ninguém para cobrar hoje.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="painel">
        <button className="painel-dobra" onClick={() => setVerAguardando(!verAguardando)} aria-expanded={verAguardando}>
          {verAguardando ? "▾" : "▸"} Aguardando ({fmtInteiro(fila.aguardando.length)}): promessa pendente ou contato nos
          últimos 2 dias
        </button>
        {verAguardando && (
          <div className="tabela-rolagem">
            <table>
              {cabecalho(false)}
              <tbody>{fila.aguardando.map((f) => linha(f, null))}</tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
