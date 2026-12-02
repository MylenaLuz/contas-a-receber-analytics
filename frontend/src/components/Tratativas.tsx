import { useState } from "react";
import {
  apagarTratativa, registrarTratativa, TIPOS_TRATATIVA, type TipoTratativa, type Tratativa,
} from "../api";
import { fmtData, fmtMoeda } from "../formato";

const lerNome = () => { try { return localStorage.getItem("responsavel") ?? ""; } catch { return ""; } };
const gravarNome = (n: string) => { try { localStorage.setItem("responsavel", n); } catch { /* sem armazenamento */ } };

const hojeMais = (dias: number) => {
  const d = new Date();
  d.setDate(d.getDate() + dias);
  return d.toISOString().slice(0, 10);
};

type FormProps = { codigo: string; valorSugerido?: number; aoSalvar: () => void; aoCancelar?: () => void };

/** Registrar o que foi feito com o cliente. A situação da promessa é calculada pelo sistema depois. */
export function FormTratativa({ codigo, valorSugerido, aoSalvar, aoCancelar }: FormProps) {
  const [tipo, setTipo] = useState<TipoTratativa>("ligacao");
  const [obs, setObs] = useState("");
  const [quem, setQuem] = useState(lerNome);
  const [data, setData] = useState(hojeMais(3));
  const [valor, setValor] = useState(valorSugerido ? valorSugerido.toFixed(2) : "");
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  const salvar = async (e: React.FormEvent) => {
    e.preventDefault();
    setSalvando(true);
    setErro(null);
    try {
      gravarNome(quem);
      await registrarTratativa({
        cd_entidade: codigo, tipo, observacao: obs, responsavel: quem,
        data_promessa: tipo === "promessa" ? data : null,
        valor_promessa: tipo === "promessa" && valor ? Number(valor.replace(",", ".")) : null,
      });
      setObs("");
      aoSalvar();
    } catch (err) {
      setErro((err as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  return (
    <form className="form-tratativa" onSubmit={salvar}>
      <div className="form-linha">
        <label>
          <span>O que foi feito</span>
          <select value={tipo} onChange={(e) => setTipo(e.target.value as TipoTratativa)}>
            {Object.entries(TIPOS_TRATATIVA).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>
          <span>Responsável</span>
          <input value={quem} onChange={(e) => setQuem(e.target.value)} placeholder="seu nome" maxLength={80} />
        </label>
      </div>
      {tipo === "promessa" && (
        <div className="form-linha">
          <label>
            <span>Prometeu pagar até</span>
            <input type="date" required value={data} onChange={(e) => setData(e.target.value)} />
          </label>
          <label>
            <span>Valor prometido (R$)</span>
            <input inputMode="decimal" value={valor} onChange={(e) => setValor(e.target.value)} placeholder="opcional" />
          </label>
        </div>
      )}
      <label>
        <span>Observação</span>
        <textarea value={obs} onChange={(e) => setObs(e.target.value)} rows={2} maxLength={1000}
                  placeholder="ex.: falou com o financeiro, pediu boleto atualizado" />
      </label>
      {erro && <p className="erro">{erro}</p>}
      <div className="form-acoes">
        {aoCancelar && <button type="button" className="botao-sec" onClick={aoCancelar}>Cancelar</button>}
        <button type="submit" className="botao" disabled={salvando}>{salvando ? "Salvando…" : "Registrar"}</button>
      </div>
    </form>
  );
}

const SITUACAO: Record<string, string> = { pendente: "pendente", cumprida: "cumprida ✓", quebrada: "quebrada ✕" };

export function ListaTratativas({ itens, aoMudar }: { itens: Tratativa[]; aoMudar: () => void }) {
  if (itens.length === 0) return <p className="vazio-texto">Nenhum contato registrado ainda.</p>;
  return (
    <ul className="lista-tratativas">
      {itens.map((t) => (
        <li key={t.id}>
          <div className="trat-cabeca">
            <strong>{t.tipo_rotulo}</strong>
            {t.situacao && <span className={`trat-situacao s-${t.situacao}`}>{SITUACAO[t.situacao]}</span>}
            <span className="trat-quando">{fmtData(t.criado_em.slice(0, 10))}{t.responsavel ? ` · ${t.responsavel}` : ""}</span>
            <button className="trat-apagar" title="Apagar registro" aria-label="Apagar registro"
                    onClick={async () => { if (confirm("Apagar este registro?")) { await apagarTratativa(t.id); aoMudar(); } }}>
              ×
            </button>
          </div>
          {t.tipo === "promessa" && (
            <div className="trat-promessa">
              Até {t.data_promessa ? fmtData(t.data_promessa) : "—"}
              {t.valor_promessa ? ` · ${fmtMoeda(t.valor_promessa)}` : ""}
              {t.pago ? ` · pago no período: ${fmtMoeda(t.pago)}` : ""}
            </div>
          )}
          {t.observacao && <p>{t.observacao}</p>}
        </li>
      ))}
    </ul>
  );
}
