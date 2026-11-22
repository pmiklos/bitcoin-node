from __future__ import annotations

import base64
import hashlib
import os
import socket

WEBSOCKET_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class WebSocketHandshakeError(RuntimeError):
    pass


def verify_websocket_upgrade(
    host: str,
    port: int,
    path: str,
    host_header: str,
    timeout_seconds: float = 10.0,
) -> None:
    client_key = base64.b64encode(os.urandom(16)).decode("ascii")
    expected_accept = base64.b64encode(
        hashlib.sha1((client_key + WEBSOCKET_MAGIC_GUID).encode("ascii")).digest()
    ).decode("ascii")

    request_lines = [
        f"GET {path} HTTP/1.1",
        f"Host: {host_header}",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Key: {client_key}",
        "Sec-WebSocket-Version: 13",
        "",
        "",
    ]
    raw_request = "\r\n".join(request_lines).encode("ascii")

    with socket.create_connection((host, port), timeout=timeout_seconds) as connection:
        connection.settimeout(timeout_seconds)
        connection.sendall(raw_request)
        header_block = _read_http_header_block(connection)

    status_line, headers = _parse_http_headers(header_block)
    if " 101 " not in status_line:
        raise WebSocketHandshakeError(
            f"Expected HTTP 101 Switching Protocols for {path}, got: {status_line}"
        )

    actual_accept = headers.get("sec-websocket-accept", "")
    if actual_accept != expected_accept:
        raise WebSocketHandshakeError(
            f"Invalid Sec-WebSocket-Accept header: expected {expected_accept!r}, "
            f"got {actual_accept!r}"
        )


def _read_http_header_block(connection: socket.socket) -> str:
    buffer = bytearray()
    while b"\r\n\r\n" not in buffer:
        chunk = connection.recv(4096)
        if not chunk:
            raise WebSocketHandshakeError("Socket closed before HTTP headers completed.")
        buffer.extend(chunk)
        if len(buffer) > 65536:
            raise WebSocketHandshakeError("HTTP response header block exceeded 64 KiB.")

    header_bytes = bytes(buffer).split(b"\r\n\r\n", 1)[0]
    return header_bytes.decode("iso-8859-1")


def _parse_http_headers(header_block: str) -> tuple[str, dict[str, str]]:
    lines = header_block.split("\r\n")
    status_line = lines[0]
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    return status_line, headers
