from __future__ import annotations

import base64
import http.client
import json
from typing import Any


class BitcoinRpcError(RuntimeError):
    def __init__(self, method: str, code: int | None, message: str) -> None:
        self.method = method
        self.code = code
        self.message = message
        super().__init__(f"Bitcoin RPC '{method}' failed (code={code}): {message}")


class BitcoinRpcClient:
    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._host = host
        self._port = port
        self._timeout_seconds = timeout_seconds
        raw_credentials = f"{username}:{password}".encode("utf-8")
        encoded_credentials = base64.b64encode(raw_credentials).decode("ascii")
        self._authorization_header = f"Basic {encoded_credentials}"
        self._request_counter = 0

    def call(
        self,
        method: str,
        parameters: list[Any] | None = None,
        wallet_name: str | None = None,
    ) -> Any:
        self._request_counter += 1
        request_body = json.dumps(
            {
                "jsonrpc": "1.0",
                "id": f"integration-{self._request_counter}",
                "method": method,
                "params": parameters if parameters is not None else [],
            }
        )
        request_path = f"/wallet/{wallet_name}" if wallet_name else "/"
        headers = {
            "Authorization": self._authorization_header,
            "Content-Type": "application/json",
        }

        connection = http.client.HTTPConnection(
            self._host,
            self._port,
            timeout=self._timeout_seconds,
        )
        try:
            connection.request("POST", request_path, body=request_body, headers=headers)
            response = connection.getresponse()
            raw_body = response.read().decode("utf-8", errors="replace")
        finally:
            connection.close()

        if response.status >= 400 and not raw_body.strip():
            raise BitcoinRpcError(
                method=method,
                code=response.status,
                message=f"HTTP {response.status} {response.reason}",
            )

        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError as error:
            if response.status >= 400:
                raise BitcoinRpcError(
                    method=method,
                    code=response.status,
                    message=raw_body.strip() or f"HTTP {response.status} {response.reason}",
                ) from error
            raise
        error_object = payload.get("error")
        if error_object is not None:
            raise BitcoinRpcError(
                method=method,
                code=error_object.get("code"),
                message=str(error_object.get("message", error_object)),
            )

        return payload["result"]

    def get_blockchain_info(self) -> dict[str, Any]:
        return dict(self.call("getblockchaininfo"))

    def get_network_info(self) -> dict[str, Any]:
        return dict(self.call("getnetworkinfo"))

    def get_index_info(self) -> dict[str, Any]:
        return dict(self.call("getindexinfo"))

    def get_block_template(self) -> dict[str, Any]:
        return dict(self.call("getblocktemplate", [{"rules": ["segwit"]}]))

    def create_wallet(self, wallet_name: str) -> dict[str, Any]:
        return dict(self.call("createwallet", [wallet_name]))

    def get_new_address(self, wallet_name: str) -> str:
        return str(self.call("getnewaddress", wallet_name=wallet_name))

    def get_address_info(self, address: str, wallet_name: str) -> dict[str, Any]:
        return dict(self.call("getaddressinfo", [address], wallet_name=wallet_name))

    def generate_to_address(self, block_count: int, address: str) -> list[str]:
        block_hashes = self.call("generatetoaddress", [block_count, address])
        return [str(block_hash) for block_hash in block_hashes]

    def send_to_address(
        self,
        address: str,
        amount_btc: float,
        wallet_name: str,
    ) -> str:
        return str(self.call("sendtoaddress", [address, amount_btc], wallet_name=wallet_name))
