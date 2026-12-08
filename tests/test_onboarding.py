from __future__ import annotations

import base64
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import httpx
from openai import OpenAI

from careerlens.config import AzureSettings, load_env
from careerlens.documents import MAX_FILE_BYTES, extract_resume_text
from careerlens.models import Extraction
from careerlens.profiling import ProfileError, confirm_profile, extract_with_azure, manual_profile, profile_from_extraction
from careerlens.server import ROOT, example_profile, make_server


def extraction_data():
    return json.loads((ROOT / "examples" / "student_extraction.json").read_text(encoding="utf-8"))


def sample_text():
    return (ROOT / "examples" / "student_resume.txt").read_text(encoding="utf-8")


class ProfileTests(unittest.TestCase):
    def test_example_is_explicit_and_contains_supported_evidence(self):
        profile = example_profile()["profile"]
        self.assertEqual(profile["provenance"]["method"], "example")
        self.assertIsNone(profile["provenance"]["deployment"])
        self.assertEqual(profile["skills"], ["Python", "SQL", "Git"])
        self.assertTrue(profile["provenance"]["warnings"])
        self.assertTrue(all(item["quote"] in sample_text() for item in profile["evidence"]))

    def test_missing_preferences_are_not_invented_from_education_or_projects(self):
        data = extraction_data()
        for field in ("interests", "target_roles", "locations", "constraints"):
            data[field] = []
        data["availability"] = None
        result = profile_from_extraction(Extraction.model_validate(data), sample_text(), input_kind="resume", deployment="test")
        self.assertEqual(result.interests, [])
        self.assertEqual(result.preferences.target_roles, [])
        self.assertEqual(result.preferences.locations, [])
        self.assertIn("locations", result.missing_fields)
        self.assertNotIn("Singapore", result.search_terms)

    def test_unsupported_evidence_is_removed(self):
        data = extraction_data()
        data["skills"].append({"name": "Kubernetes", "evidence": "I use Kubernetes at work."})
        result = profile_from_extraction(Extraction.model_validate(data), sample_text(), input_kind="resume", deployment="test")
        self.assertNotIn("Kubernetes", result.skills)
        self.assertTrue(result.provenance.warnings)

    def test_manual_normalization_and_no_fake_ai_provenance(self):
        result = manual_profile({"skills": ["python3", "Python", " SQL ", "SQL"], "interests": ["search"],
                                 "preferences": {"locations": ["Singapore"]}})
        self.assertEqual(result.skills, ["Python", "SQL"])
        self.assertEqual(result.provenance.method, "manual")
        self.assertFalse(result.evidence)
        self.assertNotIn("Singapore", result.search_terms)
        self.assertIn("target_roles", result.missing_fields)

    def test_confirm_removes_stale_evidence_after_user_edit(self):
        profile = example_profile()["profile"]
        profile["skills"] = ["Rust"]
        result = confirm_profile(profile, ["skills"])
        self.assertEqual(result.status, "confirmed")
        self.assertIn("Rust", result.search_terms)
        self.assertFalse(any(item.field == "skills" for item in result.evidence))
        self.assertTrue(any(item.field == "projects" for item in result.evidence))
        self.assertTrue(result.provenance.confirmed_at)

    def test_empty_profiles_and_invalid_preferences_are_rejected(self):
        with self.assertRaises(ProfileError):
            manual_profile({"skills": []})
        with self.assertRaises(ProfileError):
            manual_profile({"skills": ["Python"], "preferences": {"work_modes": ["anything"]}})
        profile = manual_profile({"skills": ["Python"]}).model_dump()
        profile["skills"] = []
        with self.assertRaises(ProfileError):
            confirm_profile(profile, ["skills"])

    def test_azure_request_contract_with_real_sdk_and_mock_transport(self):
        observed = []

        def responder(request):
            observed.append(request)
            return httpx.Response(200, json={
                "id": "mock-completion", "object": "chat.completion", "created": 0, "model": "test-deployment",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(extraction_data()), "refusal": None,
                }}],
            })

        settings = AzureSettings(endpoint="https://example.openai.azure.com", api_key="unit-test-secret", deployment="test-deployment")
        with OpenAI(api_key=settings.api_key, base_url=settings.v1_base_url,
                    http_client=httpx.Client(transport=httpx.MockTransport(responder))) as client:
            result = extract_with_azure(sample_text(), settings, client=client)
        self.assertEqual(result.provenance.method, "llm")
        self.assertEqual(str(observed[0].url), "https://example.openai.azure.com/openai/v1/chat/completions")
        payload = json.loads(observed[0].content)
        self.assertEqual(payload["model"], "test-deployment")
        self.assertFalse(payload["store"])
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        schema = payload["response_format"]["json_schema"]["schema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(schema["properties"]))
        self.assertNotIn("unit-test-secret", json.dumps(result.model_dump()))
        self.assertNotIn("unit-test-secret", repr(settings))

    def test_model_refusal_is_not_treated_as_a_profile(self):
        response = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal="no", content=None))])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: response)))
        with self.assertRaises(ProfileError):
            extract_with_azure(sample_text(), AzureSettings("https://example.openai.azure.com", "test", "deployment"), client=client)

    def test_missing_azure_settings_fail_without_network(self):
        with self.assertRaises(ProfileError):
            extract_with_azure(sample_text(), AzureSettings())

    def test_env_file_preserves_explicit_environment_and_literal_values(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text('TEST_EXISTING=file\nTEST_NEW="literal $value"\n# comment\n', encoding="utf-8")
            with patch.dict("os.environ", {"TEST_EXISTING": "environment"}, clear=True):
                load_env(path)
                import os
                self.assertEqual(os.environ["TEST_EXISTING"], "environment")
                self.assertEqual(os.environ["TEST_NEW"], "literal $value")


class DocumentTests(unittest.TestCase):
    def test_text_and_bom(self):
        text = "Skills: Python and SQL.\nInterested in search."
        self.assertEqual(extract_resume_text("resume.TXT", text.encode("utf-8-sig")), text)

    def test_docx_paragraphs_and_table(self):
        from docx import Document
        document = Document()
        document.add_paragraph("Project: course search in Python.")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Skill"
        table.cell(0, 1).text = "SQL"
        buffer = io.BytesIO()
        document.save(buffer)
        result = extract_resume_text("resume.docx", buffer.getvalue())
        self.assertIn("Python", result)
        self.assertIn("SQL", result)

    def test_real_pdf_text_extraction(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        writer = PdfWriter()
        page = writer.add_blank_page(width=500, height=500)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 50 400 Td (Skills: Python and SQL for search projects.) Tj ET")
        page[NameObject("/Contents")] = stream
        buffer = io.BytesIO()
        writer.write(buffer)
        self.assertIn("Python and SQL", extract_resume_text("resume.pdf", buffer.getvalue()))

    def test_scanned_empty_encrypted_oversize_and_invalid_files(self):
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=500, height=500)
        buffer = io.BytesIO()
        writer.write(buffer)
        with self.assertRaisesRegex(ProfileError, "No readable text"):
            extract_resume_text("scan.pdf", buffer.getvalue())
        writer.encrypt("test-password")
        encrypted = io.BytesIO()
        writer.write(encrypted)
        with self.assertRaisesRegex(ProfileError, "Encrypted PDFs"):
            extract_resume_text("locked.pdf", encrypted.getvalue())
        for filename, data in [("bad.exe", b"not a resume"), ("bad.docx", b"not a zip"), ("large.txt", b"x" * (MAX_FILE_BYTES + 1))]:
            with self.subTest(filename=filename), self.assertRaises(ProfileError):
                extract_resume_text(filename, data)


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0, AzureSettings())
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def call(self, path, payload=None, headers=None):
        request = Request(self.base + path, data=json.dumps(payload).encode() if payload is not None else None,
                          headers={"Content-Type": "application/json", **(headers or {})})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_public_config_has_no_secret_and_manual_flow_round_trips(self):
        status, config = self.call("/api/config")
        self.assertEqual(status, 200)
        self.assertFalse(config["ai_available"])
        self.assertNotIn("api_key", config)
        status, result = self.call("/api/profiles/manual", {"skills": ["Python", "SQL"], "interests": ["information retrieval"]})
        self.assertEqual(status, 200)
        status, result = self.call("/api/profiles/confirm", {"profile": result["profile"], "edited_fields": []})
        self.assertEqual(status, 200)
        self.assertEqual(result["profile"]["status"], "confirmed")

    def test_upload_endpoint_returns_text_without_azure(self):
        text = "Skills: Python and SQL. Interested in data engineering."
        status, result = self.call("/api/resume/text", {"filename": "resume.txt", "content_base64": base64.b64encode(text.encode()).decode()})
        self.assertEqual(status, 200)
        self.assertEqual(result["text"], text)

    def test_consent_required_and_cross_origin_requests_rejected(self):
        status, result = self.call("/api/profiles/extract", {"text": sample_text(), "consent": False})
        self.assertEqual(status, 400)
        self.assertIn("Agree to send", result["error"])
        status, _ = self.call("/api/profiles/manual", {"skills": ["Python"]}, {"Origin": "https://untrusted.example"})
        self.assertEqual(status, 403)

    def test_invalid_payloads_and_path_do_not_expose_files(self):
        for path, payload in [("/api/profiles/manual", []), ("/api/profiles/confirm", {"profile": None}),
                              ("/api/resume/text", {"filename": "x.txt", "content_base64": "!!!"})]:
            with self.subTest(path=path):
                status, _ = self.call(path, payload)
                self.assertEqual(status, 400)
        status, _ = self.call("/.env")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
