import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { metaDe } from "../clases.js";

const PRESETS = [
  {
    etiqueta: "1. Análisis completo",
    mensaje: "Analiza estos comentarios y dime qué oportunidades de venta, objeciones y recomendaciones existen",
    comentarios: [
      "Quiero comprar 2 en talla M ya porfa!",
      "¿Cuánto cuesta y aceptan QR?",
      "¿Hacen envíos a Montero hoy?",
      "Se ve lindo pero está demasiado caro y no sé si es original",
      "Hola saludos desde Santa Cruz ❤️",
    ],
  },
  {
    etiqueta: "2. Solo oportunidades",
    mensaje: "Solo prioriza las oportunidades de compra para saber a quién responder primero",
    comentarios: [
      "Mío el negro talla L!!",
      "A cuánto sale?",
      "Aceptan transferencia?",
      "Jajaja qué buena transmisión",
    ],
  },
  {
    etiqueta: "3. Sin comentarios (pedir datos)",
    mensaje: "Analiza mis comentarios y dime qué mejorar",
    comentarios: [],
  },
  {
    etiqueta: "4. Fuera de alcance",
    mensaje: "¿Cuál es la capital de Francia y dame una receta de pasta?",
    comentarios: [],
  },
  {
    etiqueta: "5. Consultar documentación (RAG)",
    mensaje: "Según la documentación del proyecto, ¿qué patrones agénticos implementa el agente?",
    comentarios: [],
  },
];

const STATUS_META = {
  success: { texto: "Completado", color: "var(--exito)", bg: "#10b98122" },
  needs_info: { texto: "Falta información", color: "var(--advertencia)", bg: "#f59e0b22" },
  out_of_scope: { texto: "Fuera de alcance", color: "var(--acento2)", bg: "#00f2ea22" },
  error: { texto: "Error de ejecución", color: "var(--peligro)", bg: "#ef444422" },
};

export default function Agente({ sesion }) {
  const [estado, setEstado] = useState(null);
  const [mensaje, setMensaje] = useState(PRESETS[0].mensaje);
  const [textoComentarios, setTextoComentarios] = useState(PRESETS[0].comentarios.join("\n"));
  const [archivo, setArchivo] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [resultado, setResultado] = useState(null);
  const [logs, setLogs] = useState([]);
  const [error, setError] = useState("");
  const [copiado, setCopiado] = useState(null);
  const solicitudActiva = useRef(null);

  const cargarMeta = () => {
    api.agenteEstado().then(setEstado).catch(() => {});
    api.agenteLogs(8).then(setLogs).catch(() => {});
  };

  useEffect(() => {
    cargarMeta();
    return () => solicitudActiva.current?.abort();
  }, []);

  const ejecutar = async () => {
    const msg = mensaje.trim();
    if (!msg) {
      setError("Escribe una instrucción para el agente.");
      return;
    }
    setError("");
    const controller = new AbortController();
    solicitudActiva.current = controller;
    setCargando(true);
    setResultado(null);
    try {
      let res;
      if (archivo) {
        res = await api.agenteLote(archivo, msg, controller.signal);
      } else {
        const lista = textoComentarios
          .split(/\r?\n/)
          .map((l) => l.trim())
          .filter(Boolean);
        res = await api.agenteChat(msg, lista, controller.signal);
      }
      if (solicitudActiva.current !== controller) return;
      setResultado(res);
      api.agenteLogs(8).then(setLogs).catch(() => {});
    } catch (e) {
      if (solicitudActiva.current !== controller) return;
      setError(e.name === "AbortError" ? "Análisis cancelado. Puedes iniciar otro." : e.message);
    } finally {
      if (solicitudActiva.current === controller) {
        solicitudActiva.current = null;
        setCargando(false);
      }
    }
  };

  const cancelar = () => {
    const controller = solicitudActiva.current;
    if (!controller) return;
    solicitudActiva.current = null;
    controller.abort();
    setCargando(false);
    setError("Análisis cancelado. Puedes iniciar otro.");
  };

  const usarPreset = (p) => {
    setArchivo(null);
    setMensaje(p.mensaje);
    setTextoComentarios(p.comentarios.join("\n"));
    setError("");
  };

  const importarDelLive = () => {
    if (!sesion?.comentarios?.length) return;
    setArchivo(null);
    setTextoComentarios(sesion.comentarios.map((c) => c.texto).filter(Boolean).slice(0, 100).join("\n"));
  };

  const copiar = (texto, idx) => {
    navigator.clipboard?.writeText(texto);
    setCopiado(idx);
    setTimeout(() => setCopiado(null), 1500);
  };

  const totalLineas = textoComentarios.split(/\r?\n/).filter((l) => l.trim()).length;

  return (
    <div className="stack">
      <header className="row-entre">
        <div>
          <h1 className="titulo-grande">ComentaVentaAI Intelligence</h1>
          <p className="subtexto">
            Agente con <strong>Planning</strong> + <strong>Tool Use</strong> + <strong>RAG</strong> (Gemini + modelo real del 1.er parcial).
          </p>
        </div>
        {estado && (
          <div className="row">
            <span className="chip">
              <span className={`punto-estado ${estado.llm_configured ? "ok" : "off"}`} />
              Gemini: {estado.llm_configured ? estado.llm_model : "sin API key"}
            </span>
            <span className="chip">
              <span className={`punto-estado ${estado.classifier_loaded ? "ok" : "off"}`} />
              Clasificador ML: {estado.classifier_loaded ? "activo" : "desconectado"}
            </span>
          </div>
        )}
      </header>

      {estado && !estado.llm_configured && (
        <div className="alerta">
          Configurá <code>GEMINI_API_KEY</code> en tu archivo <code>.env</code> y reiniciá el servicio <code>api</code> para ejecutar decisiones con Gemini.
        </div>
      )}

      <div className="card stack">
        <div className="row">
          <span className="tenue chico">Casos rápidos:</span>
          {PRESETS.map((p) => (
            <button key={p.etiqueta} className="chip" onClick={() => usarPreset(p)} disabled={cargando}>
              {p.etiqueta}
            </button>
          ))}
          {sesion?.comentarios?.length > 0 && (
            <button className="chip" onClick={importarDelLive} disabled={cargando}>
              📡 Traer {sesion.comentarios.length} del último Live
            </button>
          )}
        </div>

        <div>
          <label className="chico tenue" htmlFor="agent-msg">Solicitud para el agente</label>
          <input
            id="agent-msg"
            type="text"
            value={mensaje}
            onChange={(e) => setMensaje(e.target.value)}
            placeholder="Ej: Analiza estos comentarios y dime qué oportunidades y objeciones hay…"
          />
        </div>

        <div>
          <div className="row-entre">
            <label className="chico tenue" htmlFor="agent-comments">
              Comentarios (uno por línea · {totalLineas} cargados)
            </label>
            <label className="chip" style={{ cursor: "pointer" }}>
              📂 {archivo ? `Archivo: ${archivo.name}` : "O subir CSV / TXT"}
              <input
                type="file"
                accept=".csv,.txt"
                style={{ display: "none" }}
                onChange={(e) => setArchivo(e.target.files?.[0] || null)}
              />
            </label>
          </div>
          {archivo ? (
            <div className="alerta row-entre" style={{ marginTop: 8 }}>
              <span>Se analizará el archivo <strong>{archivo.name}</strong>.</span>
              <button className="chip" onClick={() => setArchivo(null)}>Quitar archivo</button>
            </div>
          ) : (
            <textarea
              id="agent-comments"
              value={textoComentarios}
              onChange={(e) => setTextoComentarios(e.target.value)}
              placeholder="Pegá comentarios para un análisis comercial. Para consultar la documentación del proyecto con RAG, puedes dejarlo vacío."
              style={{ marginTop: 6, minHeight: 120 }}
            />
          )}
        </div>

        <div className="row-entre">
          <div className="row">
            <button className="boton-primario" onClick={ejecutar} disabled={cargando || !mensaje.trim()}>
              {cargando ? "Planificando y ejecutando…" : "Ejecutar agente"}
            </button>
            {cargando && (
              <button className="chip" onClick={cancelar}>
                Cancelar análisis
              </button>
            )}
          </div>
          <span className="chico tenue">Máx. 200 comentarios · Patrones: Planning + Tool Use + RAG</span>
        </div>

        {error && <div className="error">{error}</div>}
      </div>

      {resultado && <ResultadoAgente res={resultado} copiado={copiado} onCopiar={copiar} />}

      {logs.length > 0 && (
        <details>
          <summary>Historial reciente de trazas del agente ({logs.length})</summary>
          <div className="tabla-scroll" style={{ marginTop: 10 }}>
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Estado</th>
                  <th>Ruta</th>
                  <th>Herramientas</th>
                  <th>Duración</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id}>
                    <td className="mono">{l.analysis_id || "-"}</td>
                    <td>{l.status}</td>
                    <td className="mono">{l.route}</td>
                    <td className="chico">{(l.tools_executed || []).map((t) => t.tool).join(" → ") || "—"}</td>
                    <td className="mono">{l.duration_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}

function ResultadoAgente({ res, copiado, onCopiar }) {
  const st = STATUS_META[res.status] || STATUS_META.error;
  const exec = res.execution || {};

  return (
    <div className="stack">
      <div className="card">
        <div className="row-entre">
          <div className="row">
            <span className="badge-clase" style={{ background: st.bg, color: st.color, fontSize: "0.9rem", padding: "6px 12px" }}>
              {st.texto}
            </span>
            <span className="mono chico tenue">{res.analysis_id}</span>
            <span className="chip">Ruta: {res.route}</span>
          </div>
          <span className="chico tenue">
            {res.route === "project_docs" ? "Consulta documental" : `${res.comments_count} comentarios procesados`}
          </span>
        </div>

        <p style={{ marginTop: 12, fontSize: "1.02rem" }}>{res.summary}</p>

        {res.sources?.length > 0 && (
          <div className="card pad-chico" style={{ marginTop: 12, background: "var(--superficie-elev)" }}>
            <h3>Fuentes recuperadas (RAG)</h3>
            <div className="stack" style={{ gap: 10, marginTop: 8 }}>
              {res.sources.map((source, idx) => (
                <div key={`${source.file}-${source.section}-${idx}`}>
                  <div className="row-entre">
                    <strong className="chico">{source.file} · {source.section}</strong>
                    <span className="chico tenue">Relevancia: {Math.round(source.score * 100)}%</span>
                  </div>
                  <p className="chico tenue" style={{ marginTop: 4 }}>{source.excerpt}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {res.classification?.distribution && (
          <div className="grid grid-5" style={{ marginTop: 14 }}>
            {Object.entries(res.classification.distribution).map(([clase, n]) => {
              const m = metaDe(clase);
              return (
                <div key={clase} className="contador-clase">
                  <div className="numero" style={{ color: m.color }}>{n}</div>
                  <div className="nombre">{m.icono} {m.etiqueta}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {res.opportunities?.length > 0 && (
        <div className="card">
          <h2>Oportunidades priorizadas (S = 0.50·I + 0.30·U + 0.20·C)</h2>
          <p className="chico tenue">Prioridad comercial basada en intención, urgencia y confianza real del clasificador.</p>
          <div className="tabla-scroll" style={{ marginTop: 10 }}>
            <table>
              <thead>
                <tr>
                  <th>Prioridad</th>
                  <th>Comentario</th>
                  <th>Clase ML</th>
                  <th>Desglose (I / U / C)</th>
                  <th>Motivo</th>
                </tr>
              </thead>
              <tbody>
                {res.opportunities.map((o, idx) => {
                  const m = metaDe(o.clase);
                  return (
                    <tr key={idx}>
                      <td>
                        <strong style={{ color: o.score >= 70 ? "var(--exito)" : "var(--acento2)" }}>
                          {o.score}
                        </strong>
                        <span className="chico tenue"> / 100</span>
                      </td>
                      <td>{o.texto}</td>
                      <td>
                        <span className="chip" style={{ color: m.color, borderColor: m.color }}>
                          {m.icono} {m.etiqueta} ({Math.round(o.probabilidad * 100)}%)
                        </span>
                      </td>
                      <td className="mono chico">{o.intent_score} / {o.urgency_score} / {o.confidence_score}</td>
                      <td className="chico tenue">{o.reason}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {(res.customer_insights?.length > 0 || res.objections?.length > 0) && (
        <div className="grid grid-2">
          <div className="card">
            <h2>Customer Insights & Señales</h2>
            <div className="stack" style={{ gap: 10, marginTop: 10 }}>
              {res.customer_insights.map((ins, i) => (
                <div key={i} className="card pad-chico" style={{ background: "var(--superficie-elev)" }}>
                  <div className="row-entre">
                    <strong>{ins.topic}</strong>
                    <span className="chip">{ins.kind === "market_signal" ? "Señal" : "Tema"} · {ins.count}</span>
                  </div>
                  <p className="chico tenue" style={{ marginTop: 4 }}>{ins.detail}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="card">
            <h2>Objeciones detectadas</h2>
            {res.objections.length === 0 ? (
              <p className="chico tenue" style={{ marginTop: 10 }}>No se detectaron objeciones relevantes en este lote.</p>
            ) : (
              <div className="stack" style={{ gap: 10, marginTop: 10 }}>
                {res.objections.map((obj, i) => (
                  <div key={i} className="card pad-chico" style={{ background: "var(--superficie-elev)", borderColor: "#f59e0b55" }}>
                    <div className="row-entre">
                      <strong style={{ color: "var(--advertencia)" }}>⚠️ {obj.category}</strong>
                      <span className="chip">{obj.count}</span>
                    </div>
                    <p className="chico tenue" style={{ marginTop: 4 }}>{obj.examples.join(" · ")}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {res.recommendations?.length > 0 && (
        <div className="card">
          <h2>Sales Strategist — Recomendaciones y respuestas</h2>
          <div className="stack" style={{ gap: 12, marginTop: 10 }}>
            {res.recommendations.map((rec, idx) => (
              <div key={idx} className="card pad-chico" style={{ background: "var(--superficie-elev)" }}>
                {rec.target_comment && (
                  <div className="chico tenue">Comentario: “{rec.target_comment}”</div>
                )}
                <div style={{ marginTop: 4 }}><strong>Acción:</strong> {rec.action}</div>
                {rec.suggested_reply && (
                  <div className="row-entre" style={{ marginTop: 8, padding: "8px 10px", background: "var(--superficie)", borderRadius: 8 }}>
                    <span className="chico">💬 {rec.suggested_reply}</span>
                    <button className="chip" onClick={() => onCopiar(rec.suggested_reply, idx)}>
                      {copiado === idx ? "✓ Copiado" : "Copiar"}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>

          {res.suggested_posts?.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <h3>Ideas para próximas publicaciones / lives</h3>
              <ul>
                {res.suggested_posts.map((idea, i) => (
                  <li key={i} className="chico">{idea}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <details open>
        <summary>Traza agéntica — Patrones: {(exec.patterns || []).join(" + ")}</summary>
        <div style={{ marginTop: 10 }}>
          <p className="chico"><strong>Decisión de Planning:</strong> {exec.planning_reasoning}</p>
          <p className="chico tenue">
            Plan validado: <span className="mono">{(exec.plan || []).join(" → ") || "(sin herramientas)"}</span>
          </p>
          {(exec.tools_executed || []).length > 0 && (
            <div className="tabla-scroll" style={{ marginTop: 8 }}>
              <table>
                <thead>
                  <tr>
                    <th>Paso</th>
                    <th>Herramienta</th>
                    <th>Estado</th>
                    <th>Duración</th>
                    <th>Resultado / Error</th>
                  </tr>
                </thead>
                <tbody>
                  {exec.tools_executed.map((t) => (
                    <tr key={t.step}>
                      <td className="mono">{t.step}</td>
                      <td className="mono">{t.tool}</td>
                      <td style={{ color: t.status === "ok" ? "var(--exito)" : "var(--peligro)" }}>
                        {t.status}
                      </td>
                      <td className="mono">{t.duration_ms} ms</td>
                      <td className="mono chico">
                        {t.error ? t.error : JSON.stringify(t.result_summary)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </details>
    </div>
  );
}

