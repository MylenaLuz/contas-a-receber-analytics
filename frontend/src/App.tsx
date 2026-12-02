import { useCallback, useEffect, useRef, useState } from "react";
import {
  buscarInsights, buscarLista, buscarQualidade, buscarResumo, buscarSaude, PARAMETROS_PADRAO, urlExportar,
  type Acao, type Insights, type Lista, type NomeCartao, type NomeLista, type Pagina, type Parametros,
  type Qualidade as TQualidade, type Resumo,
} from "./api";
import { Assistente } from "./components/Assistente";
import { Cartoes } from "./components/Cartoes";
import { Controles } from "./components/Controles";
import { FichaCliente } from "./components/FichaCliente";
import { Graficos } from "./components/Graficos";
import { PorQueMudou } from "./components/PorQueMudou";
import { TabelaDetalhe } from "./components/TabelaDetalhe";
import { fmtData, fmtInteiro } from "./formato";
import { Cobranca } from "./paginas/Cobranca";
import { Envio } from "./paginas/Envio";
import { Previsao } from "./paginas/Previsao";
import { Qualidade } from "./paginas/Qualidade";
import { Tendencias } from "./paginas/Tendencias";
import { useAtrasado } from "./useAtrasado";

const PAGINAS: { id: Pagina; rotulo: string }[] = [
  { id: "conferencias", rotulo: "Conferências" },
  { id: "cobranca", rotulo: "Cobrança" },
  { id: "tendencias", rotulo: "Tendências" },
  { id: "previsao", rotulo: "Previsão" },
  { id: "qualidade", rotulo: "Qualidade" },
  { id: "envio", rotulo: "Envio do relatório" },
];
const VERIFICAR_A_CADA_MS = 60_000;

export default function App() {
  const [parametros, setParametros] = useState<Parametros>(PARAMETROS_PADRAO);
  const p = useAtrasado(parametros); // só chama a API quando o usuário para de mexer
  const [pagina, setPagina] = useState<Pagina>("conferencias");
  const [resumo, setResumo] = useState<Resumo | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [aba, setAba] = useState<NomeLista>("boletos");
  const [soNovos, setSoNovos] = useState(false);
  const [lista, setLista] = useState<Lista | null>(null);
  const [carregandoLista, setCarregandoLista] = useState(false);
  const [cliente, setCliente] = useState<string | null>(null);
  const [explicar, setExplicar] = useState<{ nome: NomeCartao; titulo: string } | null>(null);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [qualidade, setQualidade] = useState<TQualidade | null>(null);
  const fecharCliente = useCallback(() => setCliente(null), []);
  const fecharExplicar = useCallback(() => setExplicar(null), []);

  // versão do arquivo do ERP: quando muda, tudo é buscado de novo e o assistente reabre
  const [versao, setVersao] = useState<string | null>(null);
  const [atualizadoEm, setAtualizadoEm] = useState<Date | null>(null);
  const versaoAtual = useRef<string | null>(null);
  useEffect(() => {
    const verificar = () =>
      buscarSaude().then((s) => {
        if (!s.versao || s.versao === versaoAtual.current) return;
        if (versaoAtual.current !== null) setAtualizadoEm(new Date()); // chegou arquivo com o painel aberto
        versaoAtual.current = s.versao;
        setVersao(s.versao);
      }).catch(() => undefined);
    verificar();
    const t = setInterval(verificar, VERIFICAR_A_CADA_MS);
    return () => clearInterval(t);
  }, []);

  // resumo: refeito sempre que uma regra muda ou chega arquivo novo
  useEffect(() => {
    if (!versao) return;
    const controle = new AbortController();
    buscarResumo(p, controle.signal)
      .then((r) => { setResumo(r); setErro(null); })
      .catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => controle.abort();
  }, [p, versao]);

  // insights do assistente: atualizam junto com as regras, sem reabrir o painel
  useEffect(() => {
    if (!versao) return;
    const controle = new AbortController();
    buscarInsights(p, controle.signal).then(setInsights).catch(() => undefined);
    return () => controle.abort();
  }, [p, versao]);

  useEffect(() => {
    if (!versao) return;
    const controle = new AbortController();
    buscarQualidade(controle.signal).then(setQualidade).catch(() => undefined);
    return () => controle.abort();
  }, [versao]);

  // lista de detalhe: refeita quando a regra, a aba ou o filtro de novos muda
  useEffect(() => {
    if (!versao) return;
    const controle = new AbortController();
    setCarregandoLista(true);
    buscarLista(aba, p, soNovos, controle.signal)
      .then(setLista)
      .catch((e) => e.name !== "AbortError" && setErro(e.message))
      .finally(() => !controle.signal.aborted && setCarregandoLista(false));
    return () => controle.abort();
  }, [aba, p, soNovos, versao]);

  const selecionar = (nome: NomeLista, novos = false) => {
    setAba(nome);
    setSoNovos(novos);
  };

  const executar = (a: Acao) => {
    if (a.tipo === "cliente") setCliente(a.codigo);
    else if (a.tipo === "aba") setPagina(a.aba);
    else {
      setPagina("conferencias");
      selecionar(a.lista, Boolean(a.so_novos && resumo?.dados.comparado_com));
      setTimeout(() => document.querySelector(".detalhe")?.scrollIntoView({ behavior: "smooth" }), 50);
    }
  };

  return (
    <div className="app">
      <header className="topo">
        <div>
          <h1>Contas a Receber · Conferências diárias</h1>
          <p className="subtitulo">Dados fictícios gerados para demonstração</p>
        </div>
        {resumo && (
          <div className="topo-dados">
            <span className="topo-rotulo">Dados de</span>
            <span className="topo-data">{fmtData(resumo.dados.data_referencia)}</span>
            <span className={`selo ${resumo.dados.status === "em dia" ? "ok" : "alerta"}`}>
              {resumo.dados.status === "em dia" ? "● Dados em dia" : "● Dados desatualizados"}
            </span>
            <span className="topo-comparacao">
              {resumo.dados.comparado_com
                ? `"Novos" = comparado com ${fmtData(resumo.dados.comparado_com)}`
                : "Sem arquivo do dia anterior para comparar"}
            </span>
          </div>
        )}
      </header>

      <nav className="navegacao" aria-label="Seções do painel">
        {PAGINAS.map((pg) => (
          <button key={pg.id} className={pagina === pg.id ? "ativa" : ""} aria-current={pagina === pg.id ? "page" : undefined}
                  onClick={() => setPagina(pg.id)}>
            {pg.rotulo}
            {pg.id === "qualidade" && qualidade && qualidade.status !== "ok" &&
              <span className={`nav-alerta q-${qualidade.status}`} aria-label="há avisos">●</span>}
          </button>
        ))}
      </nav>

      {erro && <p className="erro">Não foi possível falar com a API: {erro}</p>}
      {qualidade?.status === "erro" && pagina !== "qualidade" && (
        <button className="faixa-alerta" onClick={() => setPagina("qualidade")}>
          ✕ O arquivo de hoje tem problemas de qualidade. Confira antes de usar os números →
        </button>
      )}

      {pagina === "conferencias" && (
        <div className="corpo">
          <Controles valores={parametros} aoMudar={setParametros} />
          <main className="conteudo">
            {resumo ? (
              <>
                <Cartoes resumo={resumo} p={p} selecionada={aba} aoSelecionar={selecionar}
                         aoExplicar={(nome, titulo) => setExplicar({ nome, titulo })} />
                <Graficos resumo={resumo} aoAbrirCliente={setCliente} />
                <TabelaDetalhe
                  nome={aba}
                  lista={lista}
                  carregando={carregandoLista}
                  soNovos={soNovos}
                  urlExcel={urlExportar(aba, p, soNovos)}
                  aoSelecionar={(n) => selecionar(n, soNovos)}
                  aoMudarSoNovos={setSoNovos}
                  aoAbrirCliente={setCliente}
                />
                <p className="rodape">
                  {fmtInteiro(resumo.dados.titulos_na_base)} títulos na base · regras recalculadas em {Math.round(resumo.ms)} ms
                </p>
              </>
            ) : (
              !erro && <p className="carregando">Carregando…</p>
            )}
          </main>
        </div>
      )}
      {pagina === "cobranca" && <Cobranca p={p} versao={versao} aoAbrirCliente={setCliente} />}
      {pagina === "tendencias" && <Tendencias p={p} versao={versao} />}
      {pagina === "previsao" && <Previsao versao={versao} aoAbrirCliente={setCliente} />}
      {pagina === "qualidade" && <Qualidade q={qualidade} />}
      {pagina === "envio" && <Envio />}

      {cliente && <FichaCliente codigo={cliente} p={p} aoFechar={fecharCliente} />}
      {explicar && <PorQueMudou nome={explicar.nome} titulo={explicar.titulo} p={p} aoFechar={fecharExplicar} />}
      <Assistente dados={insights} versao={versao} atualizadoEm={atualizadoEm} aoAcao={executar} />
    </div>
  );
}
