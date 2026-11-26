import { useEffect, useState } from "react";

/** Devolve `valor` só depois que ele parar de mudar por `ms` milissegundos.
 *  Evita uma chamada à API a cada tecla digitada num campo de número. */
export function useAtrasado<T>(valor: T, ms = 250): T {
  const [atrasado, setAtrasado] = useState(valor);
  useEffect(() => {
    const t = setTimeout(() => setAtrasado(valor), ms);
    return () => clearTimeout(t);
  }, [valor, ms]);
  return atrasado;
}
