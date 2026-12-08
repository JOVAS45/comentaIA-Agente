# Justificación de decisiones de diseño del agente

## 1. Relación con el propósito del enunciado

El enunciado solicita crear un agente para la aplicación del primer parcial, resolver una tarea del mismo dominio y aprovechar el servicio de predicción existente. Por eso se eligió **ComentaVentaAI Intelligence**, un copiloto comercial que analiza comentarios de ventas y ayuda a decidir qué responder primero.

La aplicación base ya clasifica comentarios de transmisiones y tiendas digitales en cinco clases: `Pedido`, `Pregunta`, `PagoEnvio`, `Objecion` y `Otros`. El agente reutiliza esa clasificación para entregar información accionable, en vez de construir un segundo clasificador o cambiar el problema original.

**Decisión:** conservar el dominio y el modelo del primer parcial, y agregar una capa agéntica que convierte las predicciones en prioridades, hallazgos y recomendaciones.

**Por qué:** satisface el propósito de extensión del proyecto original, conserva el trabajo ya validado y hace que el resultado del agente dependa de predicciones reales.

**Implementación:** [`api/service.py`](../api/service.py), [`src/tools/classifier.py`](../src/tools/classifier.py), [`src/agent/orchestrator.py`](../src/agent/orchestrator.py).

## 2. Decisiones por requisito de implementación

### 2.1 Caso de uso

**Decisión:** recibir una instrucción comercial y un lote de comentarios, clasificarlos y producir un informe con oportunidades, temas frecuentes, objeciones y recomendaciones.

**Entradas elegidas:**

- Comentarios pegados en la aplicación, uno por línea.
- Un archivo `.csv` con una columna `texto` o un `.txt` con un comentario por línea.
- Comentarios del chat de un Live, cuando la conexión a TikTok está disponible.

**Resultado verificable para el usuario:**

- Clase y confianza asignadas a cada comentario por el modelo de ML.
- Distribución de las cinco clases.
- Oportunidades ordenadas por prioridad.
- Insights, preguntas frecuentes y objeciones detectadas.
- Acciones sugeridas y respuestas listas para revisar o copiar.
- Ruta de ejecución y herramientas utilizadas en la traza.

**Por qué:** estos resultados responden a una necesidad concreta del vendedor: atender primero señales de compra y resolver dudas o frenos sin tener que leer manualmente todo el chat.

**Implementación:** [`frontend/src/componentes/Agente.jsx`](../frontend/src/componentes/Agente.jsx), [`api/agent.py`](../api/agent.py), [`src/tools/report_generator.py`](../src/tools/report_generator.py).

### 2.2 Integración con la aplicación y reutilización del servicio original

**Decisión:** integrar el agente en la aplicación web existente mediante React y exponer su ejecución con endpoints REST de FastAPI.

El endpoint `POST /api/v1/agent/chat` permite enviar instrucciones y comentarios; `POST /api/v1/analysis/batch` permite cargar CSV/TXT. El agente llama a `ModelService.predict()` a través de `analyze_batch`, por lo que las clases y probabilidades provienen del modelo del primer parcial.

**Por qué:** se accede al agente desde la misma interfaz y se cumple el requisito explícito de utilizar el resultado real del servicio original. Gemini no reemplaza ni inventa la clasificación: se usa para planificar la tarea y redactar recomendaciones basadas en los hallazgos recibidos.

**Implementación:** [`frontend/src/api.js`](../frontend/src/api.js), [`api/agent.py`](../api/agent.py), [`src/tools/classifier.py`](../src/tools/classifier.py), [`api/service.py`](../api/service.py).

### 2.3 Decisión durante la ejecución: Gemini con respuestas estructuradas

**Decisión:** usar Gemini como modelo de lenguaje para interpretar la intención de la solicitud y seleccionar una ruta y un plan. Se usa también para redactar recomendaciones a partir de resultados ya calculados.

Las rutas admitidas son:

- `full_analysis`: análisis general.
- `opportunities_only`: priorización de oportunidades.
- `insights_only`: temas, preguntas y objeciones.
- `needs_info`: pedir comentarios si hacen falta.
- `out_of_scope`: rechazar solicitudes ajenas al análisis comercial.

Se solicita al modelo una respuesta JSON con esquema y se valida con Pydantic. Después, el plan se normaliza contra una lista fija de herramientas permitidas. Para preguntas sobre la propia aplicación, el plan puede escoger la ruta documental `project_docs`, que no necesita comentarios de ventas.

**Por qué:** las instrucciones del vendedor pueden expresarse de varias maneras; un LLM permite interpretar esa intención. El formato estructurado hace que la salida sea procesable por el backend, mientras que las rutas y herramientas limitadas evitan que la decisión del modelo se convierta en ejecución arbitraria.

**Separación de responsabilidades:** el modelo ML clasifica; el cálculo de oportunidades y la agrupación de hallazgos son determinísticos; Gemini redacta el plan y la estrategia comercial con esos datos como contexto.

**Implementación:** [`src/agent/llm_service.py`](../src/agent/llm_service.py), [`src/agent/prompts.py`](../src/agent/prompts.py), [`src/agent/planner.py`](../src/agent/planner.py), [`src/agent/state.py`](../src/agent/state.py).

### 2.4 Límites y registro

**Decisión:** validar entradas, restringir el conjunto de herramientas y guardar la traza del agente en PostgreSQL.

Límites relevantes:

- Instrucción: hasta 1.000 caracteres.
- Comentarios por análisis: hasta 200.
- Archivo: hasta 1 MB; se admite CSV o TXT.
- Plan: hasta 6 pasos.
- Herramientas: solo las definidas en `ALLOWED_TOOLS`.

El registro conserva ruta, plan, herramientas ejecutadas, resúmenes de resultados, errores y duración. La interfaz permite revisar la traza de cada análisis.

**Por qué:** los límites protegen la estabilidad del servicio y mantienen las demostraciones reproducibles. La traza permite explicar qué decidió el agente y localizar fallos sin depender solo de la respuesta final.

**Implementación:** [`src/agent/state.py`](../src/agent/state.py), [`src/agent/planner.py`](../src/agent/planner.py), [`api/agent.py`](../api/agent.py), [`src/db.py`](../src/db.py).

## 3. Patrones agénticos elegidos

El enunciado pide implementar al menos dos patrones en un mismo caso de uso. Se eligieron **Planning**, **Tool Use** y **RAG**: los dos primeros organizan el análisis de ventas y RAG permite contestar consultas sobre el proyecto usando evidencia documental.

### 3.1 Planning

**Qué hace:** antes del análisis, Gemini interpreta la solicitud y propone una ruta y una secuencia de herramientas. El sistema verifica que las herramientas estén permitidas, elimina duplicados, coloca `analyze_batch` al inicio y `generate_report` al final, y limita la longitud del plan.

**Por qué se eligió:**

- Una solicitud de “solo oportunidades” no necesita ejecutar el mismo flujo que un análisis completo.
- Una solicitud sin comentarios debe pedir información, no ejecutar herramientas sin datos.
- Una pregunta fuera del dominio comercial debe detenerse antes de hacer predicciones.
- Validar el plan antes de ejecutarlo hace el comportamiento más predecible y demostrable.

**Dónde interviene:** [`src/agent/planner.py`](../src/agent/planner.py), coordinado por [`src/agent/orchestrator.py`](../src/agent/orchestrator.py).

### 3.2 Tool Use

**Qué hace:** el orquestador ejecuta herramientas con entradas y salidas definidas, y usa los resultados de una herramienta como entrada para las siguientes.

| Herramienta | Función | Justificación |
|---|---|---|
| `analyze_batch` | Usa el modelo del primer parcial para clasificar los comentarios y obtener clases y probabilidades. | Es la integración verificable con el servicio original y la base factual del análisis. |
| `calculate_opportunity_score` | Ordena señales comerciales según intención, urgencia y confianza: `S = 0.50·I + 0.30·U + 0.20·C`. | Da una prioridad explicable para decidir a quién responder primero, sin pedirle al LLM que invente una puntuación. |
| `group_comment_topics` | Agrupa temas y preguntas frecuentes a partir de los comentarios clasificados. | Resume necesidades repetidas que el vendedor puede responder en el chat o en cámara. |
| `detect_objections` | Identifica objeciones y posibles frenos de compra. | Separa las barreras comerciales de las preguntas y los pedidos. |
| `generate_strategy` | Pide a Gemini acciones y respuestas sugeridas usando la distribución y los hallazgos calculados. | Convierte resultados técnicos en recomendaciones redactadas para el usuario, con los datos del análisis como contexto. |
| `generate_report` | Ensambla clasificación, oportunidades, hallazgos, recomendaciones y traza en una respuesta estructurada. | Mantiene una salida consistente para la interfaz, el historial y la demostración. |

**Por qué se eligió:** la tarea requiere más que una respuesta conversacional: necesita consultar el clasificador real, realizar cálculos repetibles y combinar sus resultados en un informe. Las herramientas separadas hacen posible probar cada responsabilidad y registrar qué se ejecutó.

**Dónde interviene:** [`src/agent/orchestrator.py`](../src/agent/orchestrator.py), [`src/tools/`](../src/tools), [`src/specialists/`](../src/specialists).

### 3.3 RAG (recuperación aumentada por generación)

**Qué hace:** cuando el usuario pregunta por el funcionamiento o la implementación del proyecto, el agente divide la documentación Markdown disponible en fragmentos, recupera los más relacionados con la pregunta mediante TF-IDF y entrega esos fragmentos a Gemini para redactar una respuesta. La respuesta incluye los archivos, encabezados, fragmentos y relevancia de las fuentes recuperadas.

**Corpus elegido:** `README.md`, `data/README.md` y los documentos `.md` de `docs/`. Esta selección responde al ejemplo orientativo del punto 4 del enunciado, adaptándolo al producto real: se consultan documentos de ComentaVentaAI, no un manual de una mesa de ayuda. No se afirman precios, inventario ni políticas de una tienda, porque esos datos no forman parte del corpus.

**Por qué se eligió:** permite responder preguntas sobre el sistema con información existente, mostrar de dónde sale la respuesta y evitar que el modelo tenga que contestar de memoria. Si no se recupera evidencia pertinente, la aplicación informa que la documentación no contiene una respuesta, en lugar de inventar una.

**Dónde interviene:** [`src/tools/project_rag.py`](../src/tools/project_rag.py) recupera los fragmentos; [`src/agent/llm_service.py`](../src/agent/llm_service.py) solicita la respuesta fundamentada; [`src/agent/orchestrator.py`](../src/agent/orchestrator.py) coordina el flujo `retrieve_project_docs → answer_from_docs → generate_report`.

### 3.4 Patrones complementarios y descartados

El agente también tiene rutas especializadas y componentes separados para oportunidades, insights y estrategia. Estos complementan los patrones elegidos. No se eligió **CodeAct** porque el caso no necesita generar ni ejecutar código. Se prefirió una secuencia validada frente a **paralelización**, porque el cálculo de oportunidades e insights depende primero de la clasificación.

## 4. Decisiones de herramientas y arquitectura

| Tecnología o componente | Uso en el agente | Motivo de elección |
|---|---|---|
| FastAPI | Endpoints de chat, carga por lotes, estado e historial. | Reutiliza el backend Python y permite validar contratos de entrada. |
| React | Pantalla del agente, carga de archivos, resultados y trazas. | Integra el flujo en la interfaz ya usada por el vendedor. |
| Gemini (`google-genai`) | Planificación y redacción de estrategias. | Interpreta instrucciones y produce texto comercial; no sustituye al clasificador. |
| Pydantic | Esquemas de planes, recomendaciones y solicitudes. | Valida entradas y respuestas estructuradas entre componentes. |
| Modelo ML del primer parcial | Clasificación real de los comentarios. | Cumple el requisito de reutilización y proporciona categorías y confianza medibles. |
| Python para puntuación y agregación | Prioridad de oportunidades, resúmenes e indicadores. | Mantiene cálculos repetibles y explicables fuera del LLM. |
| Scikit-learn TF-IDF | Recuperación de fragmentos de los documentos del proyecto para RAG. | Reutiliza una dependencia ya instalada y permite mostrar qué evidencia se entregó al modelo. |
| PostgreSQL | Persistencia de análisis, oportunidades, insights y trazas. | Permite consultar resultados y reproducir qué ocurrió en una ejecución. |
| Docker Compose | Arranque coordinado de base de datos, entrenamiento, API y frontend. | Facilita instalar y demostrar el mismo conjunto de servicios. |

## 5. Pruebas y evidencia

Las pruebas del agente cubren los cinco escenarios obligatorios del enunciado:

1. Solicitud válida de análisis completo que usa el clasificador.
2. Solicitud válida con ruta especializada de oportunidades.
3. Solicitud incompleta que pide comentarios.
4. Solicitud fuera del alcance comercial.
5. Fallo del servicio de predicción con un error claro.

En las pruebas se simula Gemini para que las decisiones sean deterministas y no dependan de red o de cuotas del proveedor. El clasificador real se carga cuando el artefacto está disponible; de lo contrario, se usa un servicio falso de prueba. En producción, el agente utiliza el modelo cargado por la API.

La ejecución enfocada de `tests/test_agent.py` y `tests/test_project_rag.py` pasó **9 pruebas**, incluidas la consulta documental con fuentes y la consulta sin coincidencias. En una ejecución anterior de la suite general se observaron dos fallos en pruebas de NLP y preparación de datos (`test_tokenizar_descarta_una_letra` y `test_split_es_estratificado_y_reproducible`), ajenos a estas funciones.

**Evidencia:** [`tests/test_agent.py`](../tests/test_agent.py), [`api/agent.py`](../api/agent.py), historial en `agent_logs` de PostgreSQL.

## 6. Decisión adicional: cancelar un análisis

Se agregó la posibilidad de cancelar un análisis desde la interfaz del agente y del copiloto Live, para que el usuario pueda iniciar otro sin esperar a que la pantalla termine de cargar. En Live, cancelar también pausa Auto-IA para evitar que vuelva a iniciar inmediatamente.

El navegador aborta la petición y la API señaliza la cancelación; el orquestador deja de avanzar por las siguientes etapas cuando la detecta. Si Gemini ya está atendiendo una llamada externa, esa llamada puede terminar antes de que el backend detenga el resto del flujo.

**Por qué:** es una mejora de control y experiencia de uso, especialmente cuando una respuesta del proveedor tarda. No cambia el catálogo de herramientas ni los patrones agénticos elegidos.

**Implementación:** [`frontend/src/api.js`](../frontend/src/api.js), [`frontend/src/componentes/Agente.jsx`](../frontend/src/componentes/Agente.jsx), [`frontend/src/componentes/Live.jsx`](../frontend/src/componentes/Live.jsx), [`api/agent.py`](../api/agent.py), [`src/agent/orchestrator.py`](../src/agent/orchestrator.py).

## 7. Conclusión

La selección de **Gemini para interpretar y redactar**, el **modelo de ML existente para clasificar**, las **herramientas determinísticas para puntuar y agrupar**, y los patrones **Planning + Tool Use** responde directamente a los requisitos: el agente decide qué flujo ejecutar, utiliza resultados reales del primer parcial, limita sus acciones y deja evidencia de la ejecución.
