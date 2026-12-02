import { useEffect, useState } from "react";
import { buscarEnvio, enviarAgora, salvarEnvio, type ConfigEnvio } from "../api";

const EMAIL = /^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

/** Quem recebe o resumo diário. Salvo no banco do painel: nada fica fixo no código. */
export function Envio() {
  const [cfg, setCfg] = useState<ConfigEnvio | null>(null);
  const [lista, setLista] = useState<string[]>([]);
  const [soAlertas, setSoAlertas] = useState(false);
  const [novo, setNovo] = useState("");
  const [msg, setMsg] = useState<{ tipo: "ok" | "erro"; texto: string } | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [previa, setPrevia] = useState(false);

  useEffect(() => {
    buscarEnvio().then((c) => { setCfg(c); setLista(c.destinatarios); setSoAlertas(c.so_alertas); })
      .catch((e) => setMsg({ tipo: "erro", texto: e.message }));
  }, []);

  const mudou = cfg !== null && (JSON.stringify(lista) !== JSON.stringify(cfg.destinatarios) || soAlertas !== cfg.so_alertas);

  const adicionar = (e: React.FormEvent) => {
    e.preventDefault();
    const novos = novo.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean);
    const ruins = novos.filter((x) => !EMAIL.test(x));
    if (ruins.length) { setMsg({ tipo: "erro", texto: `E-mail inválido: ${ruins.join(", ")}` }); return; }
    const atuais = new Set(lista.map((x) => x.toLowerCase()));
    setLista([...lista, ...novos.filter((x) => !atuais.has(x.toLowerCase()))]);
    setNovo("");
    setMsg(null);
  };

  const salvar = async () => {
    setOcupado(true);
    try {
      const c = await salvarEnvio({ destinatarios: lista, so_alertas: soAlertas });
      setCfg(c); setLista(c.destinatarios);
      setMsg({ tipo: "ok", texto: "Destinatários salvos." });
    } catch (e) { setMsg({ tipo: "erro", texto: (e as Error).message }); } finally { setOcupado(false); }
  };

  const testar = async (canal: "email" | "teams") => {
    setOcupado(true);
    try {
      const r = await enviarAgora(canal, canal === "email" ? lista : undefined);
      setMsg({ tipo: "ok", texto: canal === "email" ? `Enviado para ${r.para.join(", ")}.` : "Enviado ao Teams." });
    } catch (e) { setMsg({ tipo: "erro", texto: (e as Error).message }); } finally { setOcupado(false); }
  };

  if (!cfg) return msg ? <p className="erro">{msg.texto}</p> : <p className="carregando">Carregando…</p>;
  return (
    <div className="pagina">
      <section className="painel">
        <h2>Envio do relatório diário</h2>
        <p className="painel-sub">
          Escolha quem recebe o resumo do dia por e-mail. O envio agendado (<code>python -m app.notificar --email</code>)
          usa esta lista.
        </p>

        <form className="envio-novo" onSubmit={adicionar}>
          <input type="text" value={novo} onChange={(e) => setNovo(e.target.value)}
                 placeholder="nome@empresa.com.br (dá para colar vários, separados por vírgula)"
                 aria-label="E-mail para receber o relatório" />
          <button className="botao" type="submit" disabled={!novo.trim()}>Adicionar</button>
        </form>

        <ul className="envio-lista">
          {lista.map((e) => (
            <li key={e}>
              <span>{e}</span>
              <button className="trat-apagar" aria-label={`Remover ${e}`} onClick={() => setLista(lista.filter((x) => x !== e))}>×</button>
            </li>
          ))}
          {lista.length === 0 && <li className="vazio-texto">Ninguém escolhido ainda.</li>}
        </ul>

        <label className="so-novos envio-opcao">
          <input type="checkbox" checked={soAlertas} onChange={(e) => setSoAlertas(e.target.checked)} />
          No envio agendado, mandar só quando houver alerta grave novo
        </label>

        <div className="form-acoes envio-acoes">
          <button className="botao-sec" onClick={() => setPrevia(!previa)}>{previa ? "Fechar prévia" : "Ver prévia do e-mail"}</button>
          <button className="botao-sec" disabled={ocupado || lista.length === 0 || !cfg.canais.email}
                  title={cfg.canais.email ? "" : "Servidor de e-mail não configurado"} onClick={() => testar("email")}>
            Enviar agora
          </button>
          {cfg.canais.teams && <button className="botao-sec" disabled={ocupado} onClick={() => testar("teams")}>Enviar ao Teams</button>}
          <button className="botao" disabled={!mudou || ocupado} onClick={salvar}>Salvar</button>
        </div>
        {msg && <p className={msg.tipo === "erro" ? "erro" : "envio-ok"}>{msg.texto}</p>}
        {previa && <iframe className="envio-previa" src="/api/envio/previa" title="Prévia do e-mail" />}
      </section>

      <section className="painel">
        <h2>Canais no servidor</h2>
        <ul className="checks">
          <li className={`check q-${cfg.canais.email ? "ok" : "alerta"}`}>
            <span className="check-icone">{cfg.canais.email ? "✓" : "▲"}</span>
            <div><strong>E-mail</strong>
              <p>{cfg.canais.email ? "Servidor SMTP configurado." : "Falta configurar o servidor SMTP (variáveis SMTP_* no servidor da API)."}</p></div>
          </li>
          <li className={`check q-${cfg.canais.teams ? "ok" : "alerta"}`}>
            <span className="check-icone">{cfg.canais.teams ? "✓" : "▲"}</span>
            <div><strong>Microsoft Teams</strong>
              <p>{cfg.canais.teams ? "Webhook configurado." : "Opcional: variável TEAMS_WEBHOOK."}</p></div>
          </li>
        </ul>
        <p className="modal-nota">Senha e servidor ficam só em variáveis de ambiente: não aparecem aqui nem vão para o banco.</p>
      </section>
    </div>
  );
}
