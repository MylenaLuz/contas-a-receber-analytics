import type { NomeCartao, NomeLista, Parametros, Resumo } from "../api";
import { fmtInteiro, fmtMoeda } from "../formato";

type Props = {
  resumo: Resumo;
  p: Parametros;
  selecionada: NomeLista;
  aoSelecionar: (n: NomeLista, soNovos?: boolean) => void;
  aoExplicar: (n: NomeCartao, titulo: string) => void;
};

export function Cartoes({ resumo, p, selecionada, aoSelecionar, aoExplicar }: Props) {
  const itens: { nome: NomeCartao; titulo: string; unidade: string }[] = [
    { nome: "boletos", titulo: `Boletos vencidos +${p.dias_boleto} dias`, unidade: "boletos" },
    { nome: "carteiras", titulo: `Carteiras em aberto +${p.dias_carteira} dias`, unidade: "carteiras" },
    { nome: "liberacao", titulo: "Liberação p/ inadimplentes", unidade: "títulos" },
    { nome: "prazo_medio", titulo: `Prazo médio acima de ${p.prazo_limite} dias`, unidade: "vendas" },
  ];
  return (
    <div className="cartoes">
      {itens.map((it) => {
        const c = resumo.cartoes[it.nome];
        return (
          <div key={it.nome} className={`cartao cartao-${it.nome} ${selecionada === it.nome ? "ativo" : ""}`}>
            <button className="cartao-corpo" onClick={() => aoSelecionar(it.nome)} aria-pressed={selecionada === it.nome}>
              <span className="cartao-titulo">{it.titulo}</span>
              <span className="cartao-numero">{fmtInteiro(c.quantidade)}</span>
              <span className="cartao-sub">
                {it.unidade} · {fmtInteiro(c.clientes)} clientes
              </span>
              <span className="cartao-valor">{fmtMoeda(c.valor)}</span>
            </button>
            {c.novos !== null && (
              <div className="cartao-rodape">
              <button
                className={`novos ${c.novos === 0 ? "zero" : ""}`}
                disabled={c.novos === 0}
                onClick={() => aoSelecionar(it.nome, true)}
                title="Ver só o que entrou nesta lista desde o dia anterior"
              >
                {c.novos === 0 ? "nenhum novo hoje" : `+${fmtInteiro(c.novos)} novos hoje`}
              </button>
              <button className="explicar" onClick={() => aoExplicar(it.nome, it.titulo)}
                      title="O que entrou e o que saiu desde o dia anterior">
                por que mudou?
              </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
