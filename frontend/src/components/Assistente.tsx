import { useEffect, useMemo, useState } from "react";
import type { Acao, Insights, Severidade } from "../api";
import { fmtData } from "../formato";

/** Ícone + rótulo, para a severidade nunca depender só da cor. */
export const SEVERIDADE: Record<Severidade, { icone: string; rotulo: string }> = {
  alta: { icone: "!", rotulo: "Atenção" },
  media: { icone: "▲", rotulo: "Acompanhar" },
  baixa: { icone: "i", rotulo: "Informativo" },
  positiva: { icone: "✓", rotulo: "Boa notícia" },
};

const lerLocal = (chave: string) => {
  try { return localStorage.getItem(chave); } catch { return null; }
};
const gravarLocal = (chave: string, valor: string) => {
  try { localStorage.setItem(chave, valor); } catch { /* navegador sem armazenamento: só não lembra */ }
};

type Props = {
  dados: Insights | null;
  versao: string | null;
  atualizadoEm: Date | null; // preenchido quando chegou arquivo novo com o painel aberto
  aoAcao: (a: Acao) => void;
};

/** O "assistente": painel flutuante com os principais acontecimentos do dia.
 *  Abre sozinho uma vez por arquivo do ERP; depois fica minimizado até a pessoa abrir. */
export function Assistente({ dados, versao, atualizadoEm, aoAcao }: Props) {
  const [aberto, setAberto] = useState(false);
  const chaveIds = dados ? `assistente:ids:${dados.data_referencia}` : null;
  const [vistos, setVistos] = useState<Set<string>>(new Set());

  // abre sozinho quando a versão do arquivo é nova para este navegador
  useEffect(() => {
    if (!versao || !dados) return;
    if (lerLocal("assistente:versao") !== versao) {
      setAberto(true);
      gravarLocal("assistente:versao", versao);
    }
  }, [versao, dados]);

  useEffect(() => {
    if (!chaveIds) return;
    setVistos(new Set(JSON.parse(lerLocal(chaveIds) ?? "[]") as string[]));
  }, [chaveIds]);

  // ao fechar, o que estava na tela passa a contar como visto
  const fechar = () => {
    setAberto(false);
    if (chaveIds && dados) {
      const todos = new Set([...vistos, ...dados.insights.map((i) => i.id)]);
      setVistos(todos);
      gravarLocal(chaveIds, JSON.stringify([...todos]));
    }
  };

  const novos = useMemo(() => (dados?.insights ?? []).filter((i) => !vistos.has(i.id)), [dados, vistos]);
  const contador = novos.filter((i) => i.severidade === "alta" || i.severidade === "media").length;

  if (!dados) return null;

  if (!aberto) {
    return (
      <button className="assistente-bolha" onClick={() => setAberto(true)}
              aria-label={`Abrir o resumo do dia${contador ? `: ${contador} destaques novos` : ""}`}>
        <Avatar />
        {contador > 0 && <span className="assistente-contador">{contador}</span>}
      </button>
    );
  }

  return (
    <aside className="assistente" role="dialog" aria-label="Resumo do dia">
      <header className="assistente-topo">
        <Avatar />
        <div className="assistente-quem">
          <strong>Analista do dia</strong>
          <span>
            {atualizadoEm
              ? `Arquivo atualizado às ${atualizadoEm.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`
              : `Dados de ${fmtData(dados.data_referencia)}`}
          </span>
        </div>
        <button className="assistente-fechar" onClick={fechar} aria-label="Minimizar">–</button>
      </header>

      <div className="assistente-corpo">
        {dados.aprendendo && (
          <p className="assistente-aviso">
            Ainda aprendendo o padrão: com {dados.dias_de_historico} dia(s) de histórico, os alertas de "dia fora do
            normal" e tendência ficam desligados até juntar 8 dias.
          </p>
        )}
        {dados.insights.length === 0 && <p className="assistente-vazio">Nada fora do normal hoje.</p>}
        <ol className="assistente-lista">
          {dados.insights.map((i) => (
            <li key={i.id} className={`insight sev-${i.severidade}`}>
              <span className="insight-icone" aria-hidden>{SEVERIDADE[i.severidade].icone}</span>
              <div className="insight-texto">
                <span className="insight-titulo">
                  {i.titulo}
                  <span className="sr-only"> ({SEVERIDADE[i.severidade].rotulo})</span>
                  {!vistos.has(i.id) && <span className="insight-novo">novo</span>}
                </span>
                <p>{i.texto}</p>
                {i.acao && (
                  <button className="insight-acao" onClick={() => aoAcao(i.acao!)}>
                    {i.acao.tipo === "cliente" ? "Abrir cliente" : i.acao.tipo === "lista" ? "Ver a lista" : "Ver detalhes"} →
                  </button>
                )}
              </div>
            </li>
          ))}
        </ol>
      </div>
      <footer className="assistente-rodape">
        Estatística sobre {dados.dias_de_historico} dias de histórico, sem IA generativa: cada frase vem de uma conta.
      </footer>
    </aside>
  );
}

function Avatar() {
  return (
    <svg className="avatar" viewBox="0 0 40 40" aria-hidden>
      <circle cx="20" cy="20" r="19" fill="#0E3A4F" stroke="#38BDF8" strokeWidth="1.5" />
      <polyline points="9,25 15,19 20,22 26,13 31,16" fill="none" stroke="#7DD3FC" strokeWidth="2.4"
                strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="26" cy="13" r="2.6" fill="#F5A524" />
    </svg>
  );
}
