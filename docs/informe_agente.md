# Informe técnico — ComentaVentaAI Intelligence (Proyecto final)

## 1. Caso de uso y proyecto base
- **Proyecto base (1.er parcial):** `ComentaVenta IA` (`api/service.py`, `artifacts/model.joblib`), clasificador supervisado de comentarios en 5 clases (`Pedido`, `Pregunta`, `PagoEnvio`, `Objecion`, `Otros`).
- **Caso de uso del agente:** *ComentaVentaAI Intelligence* convierte comentarios desordenados de redes sociales (ingresados manualmente, en CSV/TXT o capturados del Live) en oportunidades de venta priorizadas ($S = 0.50I + 0.30U + 0.20C$), hallazgos/objeciones recurrentes y un plan de acción con respuestas sugeridas. También responde preguntas sobre la aplicación recuperando evidencia de su documentación (RAG).
- **Integración real:** La herramienta `analyze_batch` (`src/tools/classifier.py`) ejecuta directamente `ModelService.predict(...)`. El LLM nunca inventa categorías ni reemplaza al clasificador.

## 2. Diagrama del flujo agéntico

```mermaid
flowchart TD
    A["Vendedor envía solicitud y comentarios"] --> B["FastAPI (/api/v1/agent/chat)"]
    B --> C["Validación de entrada y límites"]
    C --> D["Intelligence Orchestrator + Gemini (Planning)"]
    D --> E{"¿Ruta decidida?"}
    E -->|needs_info| F["Pedir comentarios faltantes"]
    E -->|out_of_scope| G["Explicar alcance comercial"]
    E -->|full_analysis / opportunities_only / insights_only| H["Tool Use: analyze_batch (Modelo 1.er parcial)"]
    E -->|project_docs| R["RAG: recuperar fragmentos de README e informes"]
    R --> S["Gemini responde con el contexto recuperado y fuentes"]
    S --> M
    H -->|Fallo del clasificador| I["Registrar error y responder con claridad"]
    H -->|OK| J["Opportunity Analyst (calculate_opportunity_score)"]
    H -->|OK| K["Customer Insights Analyst (topics + objections)"]
    J --> L["Sales Strategist (Gemini: generate_strategy)"]
    K --> L
    L --> M["generate_report + Persistencia en PostgreSQL (analyses, agent_logs)"]
```

## 3. Justificación de los patrones agénticos
1. **Planning (`src/agent/planner.py`):** Antes de invocar herramientas, Gemini analiza la intención y la disponibilidad de datos para elegir una ruta (`full_analysis`, `opportunities_only`, `insights_only`, `project_docs`, `needs_info` u `out_of_scope`) y proponer la secuencia de pasos. El sistema valida cada paso contra el catálogo `ALLOWED_TOOLS`, garantiza que `analyze_batch` corra primero en rutas de comentarios y acota la ejecución a un máximo de 6 pasos.
2. **Tool Use (`src/tools/` + `src/agent/orchestrator.py`):** El orquestador ejecuta herramientas con contratos definidos (`analyze_batch`, `calculate_opportunity_score`, `group_comment_topics`, `detect_objections`, `generate_strategy`, `generate_report`), combinando el clasificador real de Machine Learning con cálculos determinísticos y síntesis estratégica en Gemini. Cada paso queda registrado en `execution.tools_executed` y en la tabla `agent_logs`.
3. **RAG (`src/tools/project_rag.py` + `src/agent/llm_service.py`):** Para preguntas sobre el proyecto, TF-IDF recupera fragmentos de `README.md`, `data/README.md` y `docs/*.md`. Gemini recibe esos fragmentos como contexto y responde sin usar fuentes externas; el informe presenta los archivos y secciones recuperados. Esta es una adaptación del ejemplo orientativo del punto 4 del enunciado. El flujo detallado está en [`funcionamiento_rag_agente.md`](funcionamiento_rag_agente.md).

## 4. Matriz de pruebas reproducibles (`tests/test_agent.py`)

| N.º | Escenario | Entrada | Resultado esperado | Resultado observado |
|---|---|---|---|---|
| 1 | Solicitud válida con modelo del 1.er parcial | Mensaje de análisis completo + 3 comentarios | `status="success"`, `route="full_analysis"`, usa `analyze_batch` real, prioriza oportunidades y detecta objeciones | Verificado (`test_escenario_1_analisis_completo_valido`) |
| 2 | Ruta especializada distinta | `"Solo prioriza las oportunidades de compra"` + 3 comentarios | `route="opportunities_only"`, ejecuta `calculate_opportunity_score` sin `group_comment_topics` | Verificado (`test_escenario_2_ruta_especializada_solo_oportunidades`) |
| 3 | Solicitud incompleta | `"Analiza mis comentarios y dime qué mejorar"`, `comments=[]` | `status="needs_info"`, sin ejecutar herramientas, pide comentarios al usuario | Verificado (`test_escenario_3_solicitud_incompleta_sin_comentarios`) |
| 4 | Solicitud fuera de alcance | `"¿Cuál es la capital de Francia?"` | `status="out_of_scope"`, explica el dominio comercial sin ejecutar herramientas | Verificado (`test_escenario_4_solicitud_fuera_de_alcance`) |
| 5 | Fallo del servicio de predicción | `ModelService.loaded = False` + comentario válido | `status="error"`, informa indisponibilidad del clasificador y registra error en `execution.errors` | Verificado (`test_escenario_5_fallo_servicio_prediccion`) |
| 6 | Pregunta sobre el proyecto con RAG | Consulta sobre patrones agénticos, sin comentarios | Recupera fuentes Markdown y devuelve una respuesta con `route="project_docs"` y patrón `rag` | Verificado (`test_consulta_documental_usa_rag_sin_comentarios`) |

## 5. Declaración de uso de asistentes de IA
Durante el desarrollo se utilizó asistencia de IA generativa para estructuración modular del código, diseño de pruebas automatizadas y redacción técnica, validando y ejecutando cada componente sobre el repositorio real.

