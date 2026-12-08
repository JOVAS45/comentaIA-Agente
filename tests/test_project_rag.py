from src.tools.project_rag import retrieve_project_docs


def test_recupera_documentacion_relevante_con_fuentes():
    results = retrieve_project_docs("¿Qué patrones agénticos implementa el agente?")

    assert results
    assert any("patrones agénticos" in result["section"].lower() for result in results)
    assert all(result["section"] and result["excerpt"] and result["score"] > 0 for result in results)


def test_no_devuelve_fuentes_para_consulta_sin_coincidencias():
    assert retrieve_project_docs("xqzplmokñv 123457") == []
