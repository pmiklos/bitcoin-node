from __future__ import annotations

import json
import socket
import time
from types import TracebackType
from typing import Any


class StratumProtocolError(RuntimeError):
    pass


class StratumClient:
    def __init__(self, host: str, port: int, timeout_seconds: float = 10.0) -> None:
        self._host = host
        self._port = port
        self._timeout_seconds = timeout_seconds
        self._socket: socket.socket | None = None
        self._reader: Any = None
        self._request_counter = 0
        self._buffered_notifications: list[dict[str, Any]] = []

    def __enter__(self) -> StratumClient:
        self.connect()
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def connect(self) -> None:
        connection = socket.create_connection(
            (self._host, self._port),
            timeout=self._timeout_seconds,
        )
        connection.settimeout(self._timeout_seconds)
        self._socket = connection
        self._reader = connection.makefile("r", encoding="utf-8", newline="\n")

    def close(self) -> None:
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def subscribe(self, user_agent: str = "bitcoin-node-integration-test/1.0") -> list[Any]:
        result = self._call("mining.subscribe", [user_agent])
        if not isinstance(result, list) or len(result) < 3:
            raise StratumProtocolError(
                f"Unexpected mining.subscribe response format: {result!r}"
            )
        return result

    def authorize(self, worker_name: str, password: str = "x") -> bool:
        result = self._call("mining.authorize", [worker_name, password])
        return bool(result)

    def wait_for_notification(
        self,
        method: str,
        timeout_seconds: float = 15.0,
    ) -> dict[str, Any]:
        for index, notification in enumerate(self._buffered_notifications):
            if notification.get("method") == method:
                return self._buffered_notifications.pop(index)

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            remaining = max(0.2, deadline - time.monotonic())
            if self._socket is None:
                raise StratumProtocolError("Stratum client is not connected.")
            self._socket.settimeout(remaining)

            message = self._read_message()
            if message.get("method") == method:
                return message
            if message.get("id") is None:
                self._buffered_notifications.append(message)

        raise StratumProtocolError(
            f"Timed out waiting for Stratum '{method}' notification."
        )

    def _call(self, method: str, parameters: list[Any]) -> Any:
        if self._socket is None:
            raise StratumProtocolError("Stratum client is not connected.")

        self._request_counter += 1
        request_id = self._request_counter
        payload = json.dumps(
            {
                "id": request_id,
                "method": method,
                "params": parameters,
            }
        )
        self._socket.sendall((payload + "\n").encode("utf-8"))

        while True:
            message = self._read_message()
            if message.get("id") is None:
                self._buffered_notifications.append(message)
                continue

            if message.get("id") != request_id:
                continue

            if message.get("error") is not None:
                raise StratumProtocolError(
                    f"Stratum method '{method}' returned error: {message['error']}"
                )

            return message.get("result")

    def _read_message(self) -> dict[str, Any]:
        if self._reader is None:
            raise StratumProtocolError("Stratum client is not connected.")
        raw_line = self._reader.readline()
        if not raw_line:
            raise StratumProtocolError("Stratum server closed the connection.")
        return dict(json.loads(raw_line))
