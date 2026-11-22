from __future__ import annotations

import http.client
import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    headers: dict[str, str]
    body: str

    def json(self) -> Any:
        return json.loads(self.body)


class HttpClient:
    def __init__(self, host: str, port: int, timeout_seconds: float = 15.0) -> None:
        self._host = host
        self._port = port
        self._timeout_seconds = timeout_seconds

    def get(
        self,
        path: str,
        host_header: str,
        extra_headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        headers = {"Host": host_header}
        if extra_headers:
            headers.update(extra_headers)

        connection = http.client.HTTPConnection(
            self._host,
            self._port,
            timeout=self._timeout_seconds,
        )
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            body = response.read().decode("utf-8", errors="replace")
            response_headers = {
                key.lower(): value for key, value in response.getheaders()
            }
            return HttpResponse(
                status_code=response.status,
                headers=response_headers,
                body=body,
            )
        finally:
            connection.close()
