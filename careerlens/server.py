"""Local onboarding and opportunity search. Run with python -m careerlens."""

from __future__ import annotations

import argparse
import base64
import binascii
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from pydantic import ValidationError

from .config import AzureSettings, load_env
from .documents import extract_resume_text
from .models import Extraction, Preferences
from .profiling import ProfileError, confirm_profile, extract_with_azure, finish_profile, manual_profile, profile_from_extraction
from .retrieval import default_index

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).parent / "static"
MAX_REQUEST_BYTES = 7 * 1024 * 1024


def example_profile() -> dict:
    text = (ROOT / "examples" / "student_resume.txt").read_text(encoding="utf-8")
    extraction = Extraction.model_validate_json((ROOT / "examples" / "student_extraction.json").read_text(encoding="utf-8"))
    profile = profile_from_extraction(extraction, text, input_kind="resume", deployment=None, method="example")
    profile.display_name = "Alex (sample profile)"
    return {"profile": profile.model_dump(), "source_text": text}


def make_server(port: int = 8765, settings: AzureSettings | None = None) -> ThreadingHTTPServer:
    settings = settings or AzureSettings.from_env()
    opportunities = default_index()

    class Handler(BaseHTTPRequestHandler):
        server_version = "CareerLensLocal/1.0"

        def _send_json(self, payload: dict, status: int = 200) -> None:
            self._send(json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

        def _send(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _origin_allowed(self) -> bool:
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            expected = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            return host in expected and (origin is None or origin in {"http://" + x for x in expected})

        def do_GET(self) -> None:
            if not self._origin_allowed():
                self._send_json({"error": "This service is only available on your local machine."}, 403)
                return
            route = urlparse(self.path).path
            if route == "/api/config":
                self._send_json({"ai_available": settings.configured, "provider": "Azure OpenAI", "max_file_mb": 5, "max_text_chars": 40000})
            elif route == "/api/example":
                self._send_json(example_profile())
            else:
                assets = {"/": ("index.html", "text/html; charset=utf-8"),
                          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                          "/styles.css": ("styles.css", "text/css; charset=utf-8"),
                          "/favicon.svg": ("favicon.svg", "image/svg+xml")}
                if route not in assets:
                    self._send_json({"error": "Page not found."}, 404)
                    return
                filename, content_type = assets[route]
                self._send((STATIC / filename).read_bytes(), content_type)

        def do_POST(self) -> None:
            if not self._origin_allowed():
                self._send_json({"error": "Submit this request from the local CareerLens page."}, 403)
                return
            try:
                if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                    self._send_json({"error": "The request must use JSON."}, 415)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    raise ProfileError("Invalid request length.") from None
                if not 0 < length <= MAX_REQUEST_BYTES:
                    self._send_json({"error": "The request is empty or too large."}, 413)
                    return
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ProfileError("The request must be a JSON object.")
                route = urlparse(self.path).path
                if route == "/api/resume/text":
                    filename, encoded = body.get("filename"), body.get("content_base64")
                    if not isinstance(filename, str) or not isinstance(encoded, str):
                        raise ProfileError("Provide a valid file name and file contents.")
                    try:
                        data = base64.b64decode(encoded, validate=True)
                    except (binascii.Error, ValueError):
                        raise ProfileError("Invalid file encoding. Choose the file again.") from None
                    self._send_json({"text": extract_resume_text(filename, data)})
                elif route == "/api/profiles/extract":
                    if body.get("consent") is not True:
                        raise ProfileError("Agree to send your text to the configured Azure AI service first.")
                    overrides = body.get("preferences", {})
                    if not isinstance(overrides, dict):
                        raise ProfileError("Invalid preferences format.")
                    parsed = Preferences.model_validate(overrides)
                    profile = extract_with_azure(body.get("text"), settings, input_kind=body.get("input_kind", "resume"))
                    for field in overrides:
                        value = getattr(parsed, field)
                        if value not in (None, "", []):
                            setattr(profile.preferences, field, value)
                            evidence_field = "preferences." + field
                            profile.evidence = [x for x in profile.evidence if x.field != evidence_field]
                            profile.provenance.edited_fields.append(evidence_field)
                    self._send_json({"profile": finish_profile(profile).model_dump()})
                elif route == "/api/profiles/manual":
                    self._send_json({"profile": manual_profile(body).model_dump()})
                elif route == "/api/profiles/confirm":
                    profile = confirm_profile(body.get("profile"), body.get("edited_fields", []))
                    confirmed = profile.model_dump()
                    self._send_json({"profile": confirmed, "retrieval_profile": opportunities.profile_context(confirmed)})
                elif route in {"/api/opportunities/search", "/api/opportunities/recommend"}:
                    top_k = body.get("top_k", 20)
                    if type(top_k) is not int or not 1 <= top_k <= 100:
                        raise ProfileError("top_k must be an integer from 1 to 100.")
                    profile = body.get("profile")
                    mode = body.get("mode", "personalized")
                    try:
                        if route.endswith("/search"):
                            result = opportunities.search(body.get("query"), profile, top_k, mode=mode)
                        else:
                            result = opportunities.recommend(profile, top_k, mode=mode)
                    except ValueError as exc:
                        raise ProfileError(str(exc)) from exc
                    self._send_json(result)
                else:
                    self._send_json({"error": "Endpoint not found."}, 404)
            except (ProfileError, ValidationError) as exc:
                message = str(exc) if isinstance(exc, ProfileError) else "Check the input fields and their length limits."
                self._send_json({"error": message}, 400)
            except (json.JSONDecodeError, UnicodeError):
                self._send_json({"error": "Could not read the request. Check your input."}, 400)
            except Exception as exc:
                # Never echo SDK exceptions, which can contain input or authentication details.
                print(f"Request failed: {type(exc).__name__}", flush=True)
                self._send_json({"error": "Could not complete the request. Please try again."}, 500)

        def log_message(self, format: str, *args) -> None:
            # Request/response bodies and resume text are deliberately not logged.
            return

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="CareerLens local onboarding prototype")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    load_env(ROOT / ".env")
    server = make_server(args.port)
    print(f"CareerLens local: http://127.0.0.1:{server.server_port}", flush=True)
    print("Azure configured: " + ("yes" if AzureSettings.from_env().configured else "no; manual and fictional example are available"), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
