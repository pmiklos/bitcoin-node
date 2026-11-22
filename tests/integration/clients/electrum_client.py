from __future__ import annotations

import hashlib
import json
import socket
from types import TracebackType
from typing import Any


class ElectrumProtocolError(RuntimeError):
    pass


def script_pub_key_to_scripthash(script_pub_key_hex: str) -> str:
    digest = hashlib.sha256(bytes.fromhex(script_pub_key_hex)).digest()
    return digest[::-1].hex()


class ElectrumClient:
    def __init__(self, host: str, port: int, timeout_seconds: float = 10.0) -> None:
        self._host = host
        self._port = port
        self._timeout_seconds = timeout_seconds
        self._socket: socket.socket | None = None
        self._reader: Any = None
        self._request_counter = 0

    def __enter__(self) -> ElectrumClient:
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

    def call(self, method: str, parameters: list[Any] | None = None) -> Any:
        if self._socket is None or self._reader is None:
            raise ElectrumProtocolError("Electrum client is not connected.")

        self._request_counter += 1
        request_id = self._request_counter
        payload = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": parameters if parameters is not None else [],
            }
        )
        self._socket.sendall((payload + "\n").encode("utf-8"))

        return self._read_matching_response(method, request_id)

    def _read_matching_response(self, method: str, expected_request_id: int) -> Any:
        while True:
            raw_line = self._reader.readline()
            if not raw_line:
                raise ElectrumProtocolError(
                    f"Connection closed while waiting for response to '{method}'."
                )

            message = json.loads(raw_line)
            if message.get("id") != expected_request_id:
                continue

            if message.get("error") is not None:
                raise ElectrumProtocolError(
                    f"Electrum RPC '{method}' failed: {message['error']}"
                )

            return message.get("result")

    def get_server_version(self) -> list[str]:
        result = self.call("server.version", ["bitcoin-node-integration-test", "1.4"])
        return [str(entry) for entry in result]

    def get_server_banner(self) -> str:
        return str(self.call("server.banner"))

    def subscribe_headers(self) -> dict[str, Any]:
        return dict(self.call("blockchain.headers.subscribe"))

    def get_scripthash_balance(self, scripthash: str) -> dict[str, int]:
        raw_balance = self.call("blockchain.scripthash.get_balance", [scripthash])
        return {
            "confirmed": int(raw_balance["confirmed"]),
            "unconfirmed": int(raw_balance["unconfirmed"]),
        }

    def get_scripthash_history(self, scripthash: str) -> list[dict[str, Any]]:
        history = self.call("blockchain.scripthash.get_history", [scripthash])
        return [dict(entry) for entry in history]

    def get_transaction_hex(self, transaction_id: str) -> str:
        return str(self.call("blockchain.transaction.get", [transaction_id]))
