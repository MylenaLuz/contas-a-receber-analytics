import { useCallback, useEffect, useState } from "react";
import {
  buscarLista, buscarResumo, PARAMETROS_PADRAO, urlExportar,
  type Lista, type NomeLista, type Parametros, type Resumo,
} from "./api";
import { Cartoes } from "./components/Cartoes";
import { Controles } from "./components/Controles";
import { FichaCliente } from "./components/FichaCliente";
import { Graficos } from "./components/Graficos";
import { TabelaDetalhe } from "./components/TabelaDetalhe";
import { fmtData, fmtInteiro } from "./formato";
import { useAtrasado } from "./useAtrasado";

export default function App() {
  const [parametros, setParametros] = useState<Parametros>(PARAMETROS_PADRAO);
  const p = useAtrasado(parametros); // só chama a API quando o usuário para de mexer
  const [resumo, setResumo] = useState<Resumo | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [aba, setAba] = useState<NomeLista>("boletos");
  const [soNovos, setSoNovos] = useState(false);
  const [lista, setLista] = useState<Lista | null>(null);
  const [carregandoLista, setCarregandoLista] = useState(false);
  const [cliente, setCliente] = useState<string | null>(null);
  const fecharCliente = useCallback(() => setCliente(null), []);

  // resumo: refeito sempre que uma regra muda
  useEffect(() => {
    const controle = new AbortController();
    buscarResumo(p, controle.signal)
      .then((r) => { setResumo(r); setErro(null); })
      .catch((e) => e.name !== "AbortError" && setErro(e.message));
    return () => controle.abort(); // cancela o pedido anterior se outro já foi feito
  }, [p]);

  // lista de detalhe: refeita quando a regra, a aba ou o filtro de novos muda
  useEffect(() => {
    const controle = new AbortController();
    setCarregandoLista(true);
    buscarLista(aba, p, soNovos, controle.signal)
      .then(setLista)
      .catch((e) => e.name !== "AbortError" && setErro(e.message))
      .finally(() => !controle.signal.aborted && setCarregandoLista(false));
    return () => controle.abort();
  }, [aba, p, soNovos]);

  const selecionar = (nome: NomeLista, novos = false) => {
    setAba(nome);
    setSoNovos(novos);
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

      {erro && <p className="erro">Não foi possível falar com a API: {erro}</p>}

      <div className="corpo">
        <Controles valores={parametros} aoMudar={setParametros} />
        <main className="conteudo">
          {resumo ? (
            <>
              <Cartoes resumo={resumo} p={p} selecionada={aba} aoSelecionar={selecionar} />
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

      {cliente && <FichaCliente codigo={cliente} p={p} aoFechar={fecharCliente} />}
    </div>
  );
}
