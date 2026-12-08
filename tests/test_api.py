"""Pruebas de contratos y validaciones del backend."""

import pytest
from fastapi.testclient import TestClient

import api.live
import api.main
from api.main import app
from api.schemas import validate_text


client = TestClient(app)


def test_validate_text_vacio():
    with pytest.raises(ValueError):
        validate_text("")


def test_validate_text_solo_espacios():
    with pytest.raises(ValueError):
        validate_text("   ")


def test_validate_text_demasiado_largo():
    with pytest.raises(ValueError):
        validate_text("x" * 500)


def test_validate_text_sin_letras():
    with pytest.raises(ValueError):
        validate_text("12345 !!! ???")


def test_validate_text_ok():
    assert validate_text("  yo el 3  ") == "yo el 3"


def test_health_responde():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert "estado" in r.json()


def test_predict_vacio_devuelve_422():
    r = client.post("/api/predict", json={"texto": ""})
    assert r.status_code == 422
    assert "error" in r.json()


def test_predict_sin_texto_devuelve_422():
    r = client.post("/api/predict", json={})
    assert r.status_code == 422


def test_predict_largo_devuelve_422():
    r = client.post("/api/predict", json={"texto": "x" * 500})
    assert r.status_code == 422


def test_predict_campo_extra_devuelve_422():
    r = client.post("/api/predict", json={"texto": "hola", "extra": "no permitido"})
    assert r.status_code == 422


def test_live_resolve_extrae_usuario_de_url_de_perfil():
    assert api.live.resolver_usuario_tiktok(
        "https://www.tiktok.com/@vendedora/live?from=share"
    ) == "vendedora"


def test_live_resolve_rechaza_host_externo():
    with pytest.raises(ValueError, match="enlace HTTPS válido"):
        api.live.resolver_usuario_tiktok("https://example.com/@vendedora/live")


def test_live_resolve_rechaza_redireccion_fuera_de_tiktok():
    request = api.live.Request("https://vt.tiktok.com/example/")

    with pytest.raises(ValueError, match="fuera de un dominio permitido"):
        api.live._TikTokRedirectHandler().redirect_request(
            request, None, 302, "Found", {}, "https://example.com/"
        )


def test_live_resolve_enlace_corto(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def geturl(self):
            return "https://www.tiktok.com/@vendedora/live"

    class Opener:
        def open(self, request, timeout):
            assert request.full_url == "https://vt.tiktok.com/example/"
            assert timeout == 10
            return Response()

    monkeypatch.setattr(api.live, "build_opener", lambda _handler: Opener())

    assert api.live.resolver_usuario_tiktok(
        "https://vt.tiktok.com/example/"
    ) == "vendedora"


def test_live_resolve_endpoint_expone_usuario(monkeypatch):
    monkeypatch.setattr(api.main, "resolver_usuario_tiktok", lambda _link: "vendedora")

    response = client.post("/api/live/resolve", json={"link": "https://vt.tiktok.com/test"})

    assert response.status_code == 200
    assert response.json() == {"usuario": "vendedora"}
