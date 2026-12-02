import type { Qualidade as TQualidade } from "../api";
import { fmtData } from "../formato";

const ICONE = { ok: "✓", alerta: "▲", erro: "✕" };
const ROTULO = { ok: "Tudo certo", alerta: "Atenção", erro: "Problema" };

/** Checagem do arquivo do ERP antes de confiar nos números do dia. */
export function Qualidade({ q }: { q: TQualidade | null }) {
  if (!q) return <p className="carregando">Verificando o arquivo…</p>;
  return (
    <div className="pagina">
      <section className="painel">
        <h2>Qualidade do arquivo de {fmtData(q.data)}</h2>
        <p className="painel-sub">
          Comparações automáticas do arquivo de hoje com ele mesmo e com o de ontem. Um arquivo pela metade ou duplicado
          gera um painel "certo" sobre dados errados.
        </p>
        <p className={`qualidade-geral q-${q.status}`}>
          <span aria-hidden>{ICONE[q.status]}</span> {ROTULO[q.status]}
        </p>
        <ul className="checks">
          {q.checks.map((c) => (
            <li key={c.id} className={`check q-${c.status}`}>
              <span className="check-icone" aria-label={ROTULO[c.status]}>{ICONE[c.status]}</span>
              <div>
                <strong>{c.titulo}</strong>
                <p>{c.detalhe}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
