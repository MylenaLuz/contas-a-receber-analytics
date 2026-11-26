import { PARAMETROS_PADRAO, type Parametros } from "../api";

// Cada controle é uma regra que antes ficava na aba Config da planilha.
const CAMPOS: { chave: keyof Parametros; rotulo: string; ajuda: string; max: number }[] = [
  { chave: "dias_boleto", rotulo: "Boleto vencido há mais de", ajuda: "dias", max: 120 },
  { chave: "dias_carteira", rotulo: "Carteira vencida há mais de", ajuda: "dias", max: 120 },
  { chave: "dias_inadimplente", rotulo: "Inadimplente a partir de", ajuda: "dias de atraso", max: 60 },
  { chave: "janela_vendas", rotulo: "Liberação: vendas dos últimos", ajuda: "dias", max: 240 },
  { chave: "prazo_limite", rotulo: "Prazo médio acima de", ajuda: "dias", max: 300 },
  { chave: "janela_prazo", rotulo: "Prazo médio: vendas dos últimos", ajuda: "dias", max: 240 },
];

type Props = { valores: Parametros; aoMudar: (p: Parametros) => void };

export function Controles({ valores, aoMudar }: Props) {
  const mudou = CAMPOS.some((c) => valores[c.chave] !== PARAMETROS_PADRAO[c.chave]);
  return (
    <aside className="controles">
      <h2>Regras</h2>
      {CAMPOS.map((c) => (
        <label key={c.chave} className="controle">
          <span className="controle-rotulo">{c.rotulo}</span>
          <div className="controle-linha">
            <input
              type="range"
              min={c.chave.startsWith("janela") ? 1 : 0}
              max={c.max}
              value={valores[c.chave]}
              onChange={(e) => aoMudar({ ...valores, [c.chave]: Number(e.target.value) })}
            />
            <input
              type="number"
              className="controle-numero"
              min={0}
              value={valores[c.chave]}
              onChange={(e) => aoMudar({ ...valores, [c.chave]: Math.max(0, Number(e.target.value)) })}
            />
          </div>
          <span className="controle-ajuda">{c.ajuda}</span>
        </label>
      ))}
      <button className="restaurar" disabled={!mudou} onClick={() => aoMudar(PARAMETROS_PADRAO)}>
        Voltar ao padrão
      </button>
    </aside>
  );
}
