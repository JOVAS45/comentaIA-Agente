import { useCallback, useEffect, useRef, useState } from "react";
import { abrirLive, api } from "../api.js";
import { CLASES, metaDe } from "../clases.js";

const PROMPT_DEFAULT =
  "Analiza los comentarios recientes del live y dime a quién responder primero, qué objeciones hay y qué decir en cámara";

const CHIPS_LIVE = [
  { etiqueta: "Análisis completo", prompt: PROMPT_DEFAULT },
  { etiqueta: "Solo oportunidades", prompt: "Solo prioriza las oportunidades de compra del live para responder primero" },
  { etiqueta: "Dudas y objeciones", prompt: "Identifica las principales dudas y objeciones que están saliendo en el live" },
];

const TIENE_LETRAS = /[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]/;

export default function Live({ onTerminarSesion }) {
  const [usuario, setUsuario] = useState("");
  const [estado, setEstado] = useState("inactivo"); // inactivo | conectando | vivo | error
  const [mensaje, setMensaje] = useState("");
  const [comentarios, setComentarios] = useState([]);
  const [filtro, setFiltro] = useState("todas");
  const [inicio, setInicio] = useState(null);
  const [alerta, setAlerta] = useState(null);

  // Estado del Copiloto Agente IA en vivo
  const [autoAgente, setAutoAgente] = useState(true);
  const [promptLive, setPromptLive] = useState(PROMPT_DEFAULT);
  const [agenteCargando, setAgenteCargando] = useState(false);
  const [agenteRes, setAgenteRes] = useState(null);
  const [agenteError, setAgenteError] = useState("");
  const [ultimaActualizacion, setUltimaActualizacion] = useState(null);
  const [copiado, setCopiado] = useState(null);

  const wsRef = useRef(null);
  const cargandoRef = useRef(false);
  const solicitudActiva = useRef(null);
  const ultimoConteoRef = useRef(0);
  const ultimoTiempoRef = useRef(0);

  useEffect(() => () => {
    wsRef.current?.close();
    solicitudActiva.current?.abort();
  }, []);

  // Alerta de ráfaga (8+ comentarios de una clase accionable en 60s)
  useEffect(() => {
    if (estado !== "vivo") return;
    const ahora = Date.now();
    const ventana = comentarios.filter((c) => ahora - c.timestamp < 60_000);
    const porClase = {};
    for (const c of ventana) porClase[c.clase] = (porClase[c.clase] || 0) + 1;
    const [top] = Object.entries(porClase).sort((a, b) => b[1] - a[1]);
    if (top && top[1] >= 8 && top[0] !== "Otros") {
      setAlerta(`${top[1]} ${metaDe(top[0]).etiqueta.toLowerCase()}s en el último minuto`);
    } else {
      setAlerta(null);
    }
  }, [comentarios, estado]);

  const ejecutarAgente = useCallback(async (listaComentarios, consulta) => {
    if (cargandoRef.current) return;
    const textosValidos = listaComentarios
      .map((c) => c.texto)
      .filter((t) => t && TIENE_LETRAS.test(t))
      .slice(0, 45);

    if (textosValidos.length === 0) {
      setAgenteError("Todavía no hay comentarios con texto válido en el live para analizar.");
      return;
    }

    cargandoRef.current = true;
    const controller = new AbortController();
    solicitudActiva.current = controller;
    setAgenteCargando(true);
    setAgenteError("");
    ultimoConteoRef.current = listaComentarios.length;

    try {
      const res = await api.agenteChat(consulta || PROMPT_DEFAULT, textosValidos, controller.signal);
      if (solicitudActiva.current !== controller) return;
      setAgenteRes(res);
      setUltimaActualizacion(new Date().toLocaleTimeString());
      if (res.status === "error") {
        setAgenteError(res.summary || "Error al ejecutar el agente.");
      }
    } catch (e) {
      if (solicitudActiva.current !== controller) return;
      if (e.name !== "AbortError") setAgenteError(e.message);
    } finally {
      if (solicitudActiva.current === controller) {
        solicitudActiva.current = null;
        ultimoTiempoRef.current = Date.now();
        cargandoRef.current = false;
        setAgenteCargando(false);
      }
    }
  }, []);

  const cancelarAgente = () => {
    const controller = solicitudActiva.current;
    if (!controller) return;
    solicitudActiva.current = null;
    controller.abort();
    cargandoRef.current = false;
    ultimoConteoRef.current = comentarios.length;
    ultimoTiempoRef.current = Date.now();
    setAgenteCargando(false);
    setAutoAgente(false);
    setAgenteError("Análisis cancelado. Auto-IA pausada; puedes iniciar otro análisis.");
  };

  // Auto-análisis periódico en vivo mientras entran comentarios reales de TikTok
  useEffect(() => {
    if (estado !== "vivo" || !autoAgente || cargandoRef.current) return;
    const nuevos = comentarios.length - ultimoConteoRef.current;
    const umbral = ultimoConteoRef.current === 0 ? 5 : 8;
    const tiempoTranscurrido = Date.now() - ultimoTiempoRef.current;
    if (nuevos >= umbral && tiempoTranscurrido >= 18_000) {
      const hayTexto = comentarios.some((c) => TIENE_LETRAS.test(c.texto || ""));
      if (hayTexto) {
        ejecutarAgente(comentarios, promptLive);
      }
    }
  }, [comentarios, estado, autoAgente, promptLive, ejecutarAgente]);

  const conectar = async () => {
    if (!usuario.trim()) {
      setMensaje("Pegá el link de tu live o tu @usuario.");
      return;
    }
    setMensaje("");
    setComentarios([]);
    setAgenteRes(null);
    setAgenteError("");
    setUltimaActualizacion(null);
    ultimoConteoRef.current = 0;
    ultimoTiempoRef.current = 0;
    setEstado("conectando");
    setInicio(Date.now());

    try {
      const entrada = usuario.trim();
      const identificador = /^https?:\/\//i.test(entrada)
        ? (await api.resolverLive(entrada)).usuario
        : entrada.replace(/^@/, "");
      setUsuario(identificador);
      const ws = abrirLive(identificador);
      wsRef.current = ws;

      ws.onmessage = (evento) => {
        let data;
        try { data = JSON.parse(evento.data); } catch { return; }
        if (data.tipo === "conectado") setEstado("vivo");
        else if (data.tipo === "comentario") {
          setComentarios((prev) => [{ ...data, timestamp: Date.now() }, ...prev].slice(0, 500));
        } else if (data.tipo === "desconectado") {
          setEstado("inactivo");
          setMensaje(data.razon || "Live terminado.");
        } else if (data.tipo === "error") {
          setEstado("error");
          setMensaje(data.mensaje || "Error del servidor.");
        }
      };
      ws.onerror = () => { setEstado("error"); setMensaje("No se pudo conectar al servidor."); };
      ws.onclose = () => {
        setEstado((prev) => (prev === "conectando" ? "inactivo" : prev));
      };
    } catch (e) {
      setEstado("error");
      setMensaje(e.message);
    }
  };

  const terminar = () => {
    try { wsRef.current?.send(JSON.stringify({ accion: "detener" })); } catch {}
    wsRef.current?.close();
    solicitudActiva.current?.abort();
    solicitudActiva.current = null;
    cargandoRef.current = false;
    const resumen = {
      usuario: usuario.replace(/^@/, ""),
      iniciada: inicio,
      terminada: Date.now(),
      comentarios: [...comentarios].reverse(),
      agente: agenteRes,
    };
    setEstado("inactivo");
    onTerminarSesion?.(resumen);
  };

  const copiar = (texto, idx) => {
    navigator.clipboard?.writeText(texto);
    setCopiado(idx);
    setTimeout(() => setCopiado(null), 1500);
  };

  const autorDe = (texto) => comentarios.find((c) => c.texto === texto)?.autor;

  const contadores = CLASES.reduce((acc, c) => {
    acc[c] = comentarios.filter((x) => x.clase === c).length;
    return acc;
  }, {});

  const visibles = filtro === "todas" ? comentarios : comentarios.filter((c) => c.clase === filtro);
  const pedidos = comentarios.filter((c) => c.clase === "Pedido");

  return (
    <div className="stack">
      <header className="row-entre">
        <div>
          <h1 className="titulo-grande">Live + Copiloto IA</h1>
          <p className="subtexto">
            Clasificación ML en tiempo real y análisis comercial continuo con Gemini sobre el chat del live.
          </p>
        </div>
        {estado === "vivo" && (
          <span className="live-badge">
            <span className="punto-estado vivo" style={{ marginRight: 0 }} /> EN VIVO
          </span>
        )}
      </header>

      <div className="card">
        <div className="row">
          <input
            type="text"
            placeholder="@usuario de TikTok o link del live"
            value={usuario}
            onChange={(e) => setUsuario(e.target.value)}
            disabled={estado === "vivo" || estado === "conectando"}
            style={{ flex: 1, minWidth: 240 }}
          />
          {estado === "vivo"
            ? <button className="boton-primario" onClick={terminar}>Terminar análisis</button>
            : <button className="boton-primario" onClick={conectar} disabled={estado === "conectando"}>
                {estado === "conectando" ? "Conectando…" : "Empezar a analizar"}
              </button>}
        </div>
        {mensaje && <div className={estado === "error" ? "error" : "subtexto"} style={{ marginTop: 10 }}>{mensaje}</div>}
        {alerta && <div className="alerta">⚡ {alerta}</div>}
      </div>

      {estado === "vivo" || comentarios.length > 0 ? (
        <>
          <div className="grid grid-5">
            {CLASES.map((c) => {
              const m = metaDe(c);
              return (
                <div key={c} className="contador-clase" style={{ borderColor: m.color }}>
                  <div className="numero" style={{ color: m.color }}>{contadores[c]}</div>
                  <div className="nombre">{m.icono} {m.etiqueta}</div>
                </div>
              );
            })}
          </div>

          <div className="grid-cockpit">
            {/* Columna izquierda: ML en tiempo real */}
            <div className="stack">
              <div className="card">
                <div className="row-entre" style={{ marginBottom: 10 }}>
                  <h2>Bandeja ML en tiempo real</h2>
                  <span className="chico tenue">{comentarios.length} comentarios</span>
                </div>
                <div className="row" style={{ marginBottom: 12 }}>
                  <button className={`chip ${filtro === "todas" ? "activo" : ""}`} onClick={() => setFiltro("todas")}>
                    Todas ({comentarios.length})
                  </button>
                  {CLASES.map((c) => (
                    <button
                      key={c}
                      className="chip"
                      onClick={() => setFiltro(c)}
                      style={filtro === c ? { borderColor: metaDe(c).color, color: metaDe(c).color } : {}}
                    >
                      {metaDe(c).icono} {metaDe(c).etiqueta} ({contadores[c]})
                    </button>
                  ))}
                </div>
                <div className="feed">
                  {visibles.length === 0 && <p className="tenue">Esperando comentarios…</p>}
                  {visibles.map((c, i) => {
                    const m = metaDe(c.clase);
                    return (
                      <div key={i} className="feed-item" style={{ borderLeftColor: m.color }}>
                        <div style={{ flex: 1 }}>
                          {c.autor && <div className="autor">@{c.autor}</div>}
                          <div className="texto">{c.texto}</div>
                          <div className="meta">
                            <span style={{ color: m.color, fontWeight: 600 }}>{m.icono} {m.etiqueta}</span>
                            {" · "}
                            <span>{Math.round(c.probabilidad * 100)}%</span>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <section className="destacado-pedidos">
                <h3>🛒 Pedidos detectados por ML ({pedidos.length})</h3>
                {pedidos.length === 0 && <p className="tenue chico">Todavía no hay pedidos.</p>}
                {pedidos.slice(0, 8).map((p, i) => (
                  <div key={i} className="feed-item" style={{ borderLeftColor: metaDe("Pedido").color, marginBottom: 6 }}>
                    <div style={{ flex: 1 }}>
                      {p.autor && <div className="autor">@{p.autor}</div>}
                      <div className="texto">{p.texto}</div>
                    </div>
                  </div>
                ))}
              </section>
            </div>

            {/* Columna derecha: Agente IA funcionando en vivo */}
            <div className="card card-ia stack">
              <div className="row-entre">
                <div>
                  <h2>🤖 Copiloto Agente IA (en vivo)</h2>
                  <p className="chico tenue">
                    Analiza automáticamente la ventana del live usando las predicciones reales del ML + Gemini.
                  </p>
                </div>
                <button
                  className={`chip ${autoAgente ? "activo" : ""}`}
                  onClick={() => setAutoAgente((v) => !v)}
                  title="Analiza automáticamente cada 8 comentarios nuevos (~18s)"
                >
                  {autoAgente ? "⚡ Auto-IA activo" : "⏸ Auto-IA pausado"}
                </button>
              </div>

              <div className="row">
                {CHIPS_LIVE.map((ch) => (
                  <button
                    key={ch.etiqueta}
                    className="chip"
                    onClick={() => {
                      setPromptLive(ch.prompt);
                      ejecutarAgente(comentarios, ch.prompt);
                    }}
                    disabled={agenteCargando || comentarios.length === 0}
                  >
                    {ch.etiqueta}
                  </button>
                ))}
              </div>

              <div className="row">
                <input
                  type="text"
                  value={promptLive}
                  onChange={(e) => setPromptLive(e.target.value)}
                  placeholder="Preguntale al agente sobre el chat actual…"
                  style={{ flex: 1, minWidth: 200 }}
                />
                <button
                  className="boton-ia"
                  onClick={() => ejecutarAgente(comentarios, promptLive)}
                  disabled={agenteCargando || comentarios.length === 0}
                >
                  Analizar Live ahora
                </button>
                {agenteCargando && (
                  <button className="chip" onClick={cancelarAgente}>
                    Cancelar análisis
                  </button>
                )}
              </div>

              {ultimaActualizacion && (
                <div className="row-entre chico tenue">
                  <span>Último análisis del live: {ultimaActualizacion}</span>
                  {agenteRes?.route && <span className="mono">ruta: {agenteRes.route}</span>}
                </div>
              )}

              {agenteError && <div className="error">{agenteError}</div>}

              {!agenteRes && !agenteCargando && !agenteError && (
                <div className="card pad-chico" style={{ background: "rgba(23,29,49,0.55)" }}>
                  <p className="chico tenue">
                    {autoAgente
                      ? "En cuanto lleguen al menos 5 comentarios con texto, el agente generará automáticamente el primer diagnóstico comercial en vivo (o presioná «Analizar Live ahora»)."
                      : "Presioná «Analizar Live ahora» cuando quieras consultar al agente sobre los comentarios capturados."}
                  </p>
                </div>
              )}

              {agenteRes && agenteRes.status === "success" && (
                <div className="stack" style={{ gap: 12 }}>
                  <div className="card pad-chico" style={{ background: "rgba(23,29,49,0.75)" }}>
                    <div className="chico" style={{ lineHeight: 1.5 }}>{agenteRes.summary}</div>
                  </div>

                  {agenteRes.opportunities?.length > 0 && (
                    <div>
                      <h3>Top oportunidades del live</h3>
                      <div className="stack" style={{ gap: 8 }}>
                        {agenteRes.opportunities.slice(0, 5).map((o, idx) => {
                          const m = metaDe(o.clase);
                          const autor = autorDe(o.texto);
                          return (
                            <div key={idx} className="card pad-chico" style={{ background: "rgba(23,29,49,0.7)" }}>
                              <div className="row-entre">
                                <span className="chico">
                                  {autor && <strong style={{ color: "var(--acento2)" }}>@{autor} </strong>}
                                  “{o.texto}”
                                </span>
                                <span className={`score-pill ${o.score >= 70 ? "alto" : ""}`}>S={o.score}</span>
                              </div>
                              <div className="row-entre chico tenue" style={{ marginTop: 4 }}>
                                <span style={{ color: m.color }}>{m.icono} {m.etiqueta} ({Math.round(o.probabilidad * 100)}%)</span>
                                <span>I:{o.intent_score} U:{o.urgency_score} C:{o.confidence_score}</span>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {agenteRes.objections?.length > 0 && (
                    <div>
                      <h3>Objeciones activas</h3>
                      <div className="stack" style={{ gap: 6 }}>
                        {agenteRes.objections.map((obj, idx) => (
                          <div key={idx} className="card pad-chico" style={{ borderColor: "rgba(245,158,11,0.4)" }}>
                            <strong className="chico" style={{ color: "var(--advertencia)" }}>
                              ⚠️ {obj.category} ({obj.count})
                            </strong>
                            <div className="chico tenue">{obj.examples.join(" · ")}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {agenteRes.recommendations?.length > 0 && (
                    <div>
                      <h3>Qué responder en cámara / chat</h3>
                      <div className="stack" style={{ gap: 8 }}>
                        {agenteRes.recommendations.slice(0, 4).map((rec, idx) => (
                          <div key={idx} className="card pad-chico" style={{ background: "rgba(23,29,49,0.75)" }}>
                            <div className="chico"><strong>Acción:</strong> {rec.action}</div>
                            {rec.suggested_reply && (
                              <div className="row-entre" style={{ marginTop: 6, padding: "6px 8px", background: "var(--superficie-solida)", borderRadius: 8 }}>
                                <span className="chico">💬 {rec.suggested_reply}</span>
                                <button className="chip" onClick={() => copiar(rec.suggested_reply, idx)}>
                                  {copiado === idx ? "✓" : "Copiar"}
                                </button>
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <details>
                    <summary>Traza en vivo (Planning + Tool Use)</summary>
                    <div className="chico" style={{ marginTop: 8 }}>
                      <p className="tenue">{agenteRes.execution?.planning_reasoning}</p>
                      <p className="mono chico" style={{ color: "var(--acento2)" }}>
                        {(agenteRes.execution?.tools_executed || []).map((t) => `${t.tool} (${t.status})`).join(" → ")}
                      </p>
                    </div>
                  </details>
                </div>
              )}
            </div>
          </div>
        </>
      ) : (
        <div className="card" style={{ textAlign: "center", padding: 44 }}>
          <p className="tenue">Pegá el link de un live o ingresá el @usuario que está transmitiendo para activar la clasificación ML y el Copiloto IA en tiempo real.</p>
        </div>
      )}
    </div>
  );
}
