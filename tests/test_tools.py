"""Pruebas unitarias de las herramientas del agente ComentaVentaAI Intelligence."""

import pytest

from src.tools.classifier import ClassifierUnavailableError, analyze_batch, classify_comment
from src.tools.objection_detector import detect_objections
from src.tools.opportunity_score import calculate_opportunity_score
from src.tools.topic_grouping import group_comment_topics


class FakeModelService:
    loaded = True
    bundle = {"label": "Naive Bayes multinomial", "version": "test-v1"}

    def predict(self, texts: list[str]) -> list[dict]:
        out = []
        for t in texts:
            low = t.lower()
            if "quiero" in low or "mío" in low or "mio" in low:
                clase, p = "Pedido", 0.94
            elif "envío" in low or "envio" in low or "qr" in low:
                clase, p = "PagoEnvio", 0.88
            elif "caro" in low or "estafa" in low or "original" in low:
                clase, p = "Objecion", 0.85
            elif "cuánto" in low or "cuanto" in low or "?" in low:
                clase, p = "Pregunta", 0.86
            else:
                clase, p = "Otros", 0.78
            probs = {c: 0.02 for c in ("Pedido", "Objecion", "PagoEnvio", "Pregunta", "Otros")}
            probs[clase] = p
            out.append({"clase": clase, "probabilidad": p, "probabilidades": probs})
        return out


class DisconnectedModelService:
    loaded = False
    bundle = None

    def predict(self, texts: list[str]) -> list[dict]:
        raise RuntimeError("Modelo no disponible")


def test_classify_comment_usa_servicio_real():
    res = classify_comment(FakeModelService(), "Quiero comprar 2 ya!")
    assert res["clase"] == "Pedido"
    assert res["probabilidad"] == 0.94


def test_classify_comment_servicio_desconectado_falla():
    with pytest.raises(ClassifierUnavailableError):
        classify_comment(DisconnectedModelService(), "Quiero comprar")


def test_analyze_batch_valida_y_omite_invalidos():
    res = analyze_batch(FakeModelService(), ["Quiero 1", "12345", "   ", "¿Cuánto cuesta?"])
    assert res["total"] == 2
    assert len(res["skipped"]) == 2
    assert res["distribution"]["Pedido"] == 1
    assert res["distribution"]["Pregunta"] == 1


def test_opportunity_score_prioriza_pedidos_sobre_otros():
    batch = analyze_batch(FakeModelService(), [
        "Hola saludos",
        "¿Cuánto cuesta?",
        "Quiero comprar 2 talla M ya porfa!",
    ])
    opps = calculate_opportunity_score(batch["items"])
    assert opps[0]["clase"] == "Pedido"
    assert opps[0]["score"] > opps[-1]["score"]


def test_topic_grouping_y_objection_detector():
    batch = analyze_batch(FakeModelService(), [
        "¿Hacen envíos?",
        "Está muy caro y no sé si es original",
    ])
    topics = group_comment_topics(batch["items"])
    objections = detect_objections(batch["items"])
    assert len(topics["topics"]) >= 2
    assert len(objections) >= 1

