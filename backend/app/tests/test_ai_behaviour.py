import asyncio
import io
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fitz
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import ai as ai_service

client = TestClient(app)


def _make_pdf(lines=((50, 100, "Hello world"),), **save_options):
    doc = fitz.open()
    page = doc.new_page()
    for x, y, text in lines:
        page.insert_text((x, y), text)
    stream = io.BytesIO()
    doc.save(stream, **save_options)
    doc.close()
    return stream.getvalue()


def _upload(content):
    return {"file": ("doc.pdf", io.BytesIO(content), "application/pdf")}


ENCRYPTED = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": "u", "owner_pw": "o"}


@pytest.fixture
def upstream():
    """Local server standing in for a provider; set .status / .body."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            self.send_response(server.status)
            self.send_header("content-type", server.content_type)
            self.send_header("content-length", str(len(server.body)))
            self.end_headers()
            self.wfile.write(server.body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.status, server.body, server.content_type = 200, b"{}", "application/json"
    server.url = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_pdf_to_markdown_endpoint_returns_the_document_text():
    response = client.post("/api/v1/ai/pdf-to-markdown", files=_upload(_make_pdf()))
    assert response.status_code == 200
    assert "Hello world" in response.text


def test_extraction_keeps_text_near_the_page_edges():
    pdf = _make_pdf(((50, 30, "Top heading"), (50, 300, "Body"), (50, 825, "Bottom note")))
    markdown = client.post("/api/v1/ai/jobs", files=_upload(pdf)).json()["markdown"]
    assert "Top heading" in markdown
    assert "Bottom note" in markdown


@pytest.mark.parametrize("route", ["/api/v1/ai/jobs", "/api/v1/ai/pdf-to-markdown"])
def test_password_protected_pdf_is_a_client_error(route):
    response = client.post(route, files=_upload(_make_pdf(**ENCRYPTED)))
    assert response.status_code == 400
    assert "mot de passe" in response.json()["detail"]


@pytest.mark.parametrize(
    ("action", "extra"), [("summarize", {}), ("translate", {}), ("chat", {"question": "?"})]
)
def test_ai_actions_refuse_a_pdf_without_text(action, extra):
    job_id = client.post("/api/v1/ai/jobs", files=_upload(_make_pdf(lines=()))).json()["job_id"]
    response = client.post(
        f"/api/v1/ai/jobs/{job_id}/{action}",
        json={"config": {"provider": "ollama", "base_url": "http://127.0.0.1:1", "model": "m"}, **extra},
    )
    assert response.status_code == 422


def test_ai_actions_reuse_the_text_extracted_at_job_creation(monkeypatch, upstream):
    job_id = client.post("/api/v1/ai/jobs", files=_upload(_make_pdf())).json()["job_id"]
    monkeypatch.setattr(ai_service, "pdf_to_markdown", lambda *_: pytest.fail("extracted twice"))
    upstream.body = b'{"response": "summary"}'
    response = client.post(
        f"/api/v1/ai/jobs/{job_id}/summarize",
        json={"config": {"provider": "ollama", "base_url": upstream.url, "model": "m"}},
    )
    assert response.text == "summary"


def test_empty_model_is_rejected():
    response = client.post(
        "/api/v1/ai/jobs/unknown/summarize", json={"config": {"provider": "ollama", "model": ""}}
    )
    assert response.status_code == 422


def test_ollama_without_base_url_uses_the_default():
    provider = ai_service.get_provider("ollama", {"base_url": None, "model": "m"})
    assert provider.base_url == "http://localhost:11434"


@pytest.mark.parametrize("name", ["openai", "anthropic", "openrouter"])
def test_openai_compatible_base_url_cannot_reach_cloud_metadata(name):
    with pytest.raises(ValueError):
        ai_service.get_provider(name, {"api_key": "k", "model": "m", "base_url": "http://169.254.169.254/v1"})


def test_anthropic_default_model_is_not_a_retired_one():
    assert ai_service.get_provider("anthropic", {"api_key": "k"}).model == "claude-sonnet-5-6"


def _complete(name, url):
    provider = ai_service.get_provider(name, {"api_key": "k", "model": "m", "base_url": url})
    return asyncio.run(provider.complete("system", "user"))


@pytest.mark.parametrize("name", ["openai", "ollama"])
@pytest.mark.parametrize("status", [401, 403])
def test_upstream_auth_failure_does_not_look_like_a_closed_session(upstream, name, status):
    # A 401 from our API makes the frontend restart the login flow.
    upstream.status = status
    with pytest.raises(HTTPException) as error:
        _complete(name, upstream.url)
    assert error.value.status_code == 502


@pytest.mark.parametrize("name", ["openai", "ollama"])
def test_unreadable_upstream_answer_is_a_bad_gateway(upstream, name):
    upstream.body, upstream.content_type = b"<html>not an API</html>", "text/html"
    with pytest.raises(HTTPException) as error:
        _complete(name, upstream.url)
    assert error.value.status_code == 502
