"""Server-only Azure settings. Secrets never appear in the public configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


def load_env(path: Path) -> None:
    """Read simple KEY=VALUE entries without executing expansion or overwriting env."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.strip().replace("_", "").isalnum():
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class AzureSettings:
    endpoint: str = ""
    api_key: str = field(default="", repr=False)
    deployment: str = ""
    api_version: str = ""
    output_format: str = "json_schema"

    @classmethod
    def from_env(cls) -> AzureSettings:
        return cls(
            endpoint=os.getenv("AZURE_OPENAI_ENDPOINT", "").strip(),
            api_key=os.getenv("AZURE_OPENAI_API_KEY", "").strip(),
            deployment=(os.getenv("AZURE_OPENAI_DEPLOYMENT") or os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "")).strip(),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "").strip(),
            output_format=os.getenv("AZURE_OPENAI_OUTPUT_FORMAT", "json_schema").strip(),
        )

    @property
    def configured(self) -> bool:
        return bool(self.endpoint and self.api_key and self.deployment)

    def validate(self) -> None:
        if not self.configured:
            raise ValueError("Configure the Azure endpoint, API key, and deployment name, or use manual entry.")
        url = urlparse(self.endpoint)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("The Azure endpoint must be a valid HTTPS URL without credentials or query parameters.")
        if self.output_format not in {"json_schema", "json_object"}:
            raise ValueError("AZURE_OPENAI_OUTPUT_FORMAT must be json_schema or json_object.")
        if self.api_version and url.path.rstrip("/") not in {"", "/openai"}:
            raise ValueError("Use the Azure resource base URL with the dated API.")
        if not self.api_version and url.path.rstrip("/") not in {"", "/openai", "/openai/v1"}:
            raise ValueError("Use the Azure resource base URL or an endpoint ending in /openai/v1/.")

    @property
    def v1_base_url(self) -> str:
        endpoint = self.endpoint.rstrip("/")
        if endpoint.endswith("/openai/v1"):
            return endpoint + "/"
        if endpoint.endswith("/openai"):
            return endpoint + "/v1/"
        return endpoint + "/openai/v1/"
