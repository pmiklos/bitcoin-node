from __future__ import annotations

import os
import re
import socket
from dataclasses import dataclass
from pathlib import Path

TEST_USER_USERNAME = "user"
TEST_USER_PASSWORD = "changeit"
TEST_USER_RPCAUTH = (
    "user:a82311710c2e81a66db31e025a06d3f2$"
    "b2bad6f24b94d062a4e3e8feb4a69804443531dc51dc603a795aee79cf18f018"
)

TEST_MEMPOOL_USERNAME = "mempool"
TEST_MEMPOOL_PASSWORD = "mempool"
TEST_MEMPOOL_RPCAUTH = (
    "mempool:d4be1aadf85a31528a8bf88347b56dd4$"
    "a3501d5172b7cdefe3ceb799c10b0f5e34534d9d0210160b5cb7dfe715b7d755"
)

TEST_OBSERVABILITY_USERNAME = "observability"
TEST_OBSERVABILITY_PASSWORD = "observability"
TEST_OBSERVABILITY_RPCAUTH = (
    "observability:6a897a84a3ef67aa692b56f21b24cf74$"
    "985d01be0851185bf7034004c0b162a260e99c98cebb0c3980c37aec613f31a0"
)

TEST_GRAFANA_ADMIN_USER = "admin"
TEST_GRAFANA_ADMIN_PASSWORD = "changeit"

TEST_MYSQL_PASSWORD = "mempool"
TEST_MYSQL_ROOT_PASSWORD = "admin"

TEST_EXTERNAL_SUBNET = "10.199.0.0/24"
TEST_BITCOIN_SUBNET = "10.199.1.0/24"
TEST_MEMPOOL_SUBNET = "10.199.2.0/24"
TEST_ELECTRS_SUBNET = "10.199.3.0/24"
TEST_OBSERVABILITY_SUBNET = "10.199.4.0/24"

ALL_NODE_IMPLEMENTATIONS = ("bitcoincore", "bitcoinknots")
NODE_ENABLED_VARIABLE_NAMES = {
    "bitcoincore": "APP_BITCOINCORE_ENABLED",
    "bitcoinknots": "APP_BITCOINKNOTS_ENABLED",
}

VARIABLE_PATTERN = re.compile(r"\$\{([^}]+)\}")


@dataclass(frozen=True)
class AllocatedPorts:
    haproxy_http: int
    haproxy_bitcoin_rpc: int
    haproxy_electrum_rpc: int
    datum_stratum: int


@dataclass(frozen=True)
class ExpectedVersions:
    bitcoin_node: str
    electrs: str
    mempool: str
    datum_gateway: str
    haproxy: str
    mdns: str


@dataclass(frozen=True)
class NodeTestConfiguration:
    repository_root: Path
    node_implementation: str
    compose_project_name: str
    data_directory: Path
    allocated_ports: AllocatedPorts
    expected_versions: ExpectedVersions
    expected_service_images: dict[str, str]
    compose_environment: dict[str, str]
    datum_gateway_enabled: bool
    observability_enabled: bool
    mdns_enabled: bool
    mdns_image: str
    mdns_hosts: str
    readiness_timeout_seconds: float
    user_rpc_username: str = TEST_USER_USERNAME
    user_rpc_password: str = TEST_USER_PASSWORD
    mempool_rpc_username: str = TEST_MEMPOOL_USERNAME
    mempool_rpc_password: str = TEST_MEMPOOL_PASSWORD
    observability_rpc_username: str = TEST_OBSERVABILITY_USERNAME
    observability_rpc_password: str = TEST_OBSERVABILITY_PASSWORD
    grafana_admin_user: str = TEST_GRAFANA_ADMIN_USER
    grafana_admin_password: str = TEST_GRAFANA_ADMIN_PASSWORD


def allocate_ephemeral_ports() -> AllocatedPorts:
    bound_sockets: list[socket.socket] = []
    try:
        for _ in range(4):
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.bind(("127.0.0.1", 0))
            bound_sockets.append(listener)

        port_numbers = [listener.getsockname()[1] for listener in bound_sockets]
        return AllocatedPorts(
            haproxy_http=port_numbers[0],
            haproxy_bitcoin_rpc=port_numbers[1],
            haproxy_electrum_rpc=port_numbers[2],
            datum_stratum=port_numbers[3],
        )
    finally:
        for listener in bound_sockets:
            listener.close()


def resolve_enabled_node_implementations(
    repository_root: Path,
) -> tuple[list[str], list[str]]:
    variables = load_project_variables(repository_root)
    enabled: list[str] = []
    disabled: list[str] = []
    for implementation in ALL_NODE_IMPLEMENTATIONS:
        variable_name = NODE_ENABLED_VARIABLE_NAMES[implementation]
        if variables.get(variable_name) == "yes":
            enabled.append(implementation)
        else:
            disabled.append(implementation)
    return enabled, disabled


def load_project_variables(repository_root: Path) -> dict[str, str]:
    variables: dict[str, str] = {"HOME": os.environ.get("HOME", "")}

    envrc_path = repository_root / ".envrc"
    if envrc_path.is_file():
        _parse_assignment_file(envrc_path, variables)

    dotenv_path = repository_root / ".env"
    if dotenv_path.is_file():
        _parse_assignment_file(dotenv_path, variables)

    for key, value in os.environ.items():
        if key.startswith(("PROJECT", "NODE_", "APP_")):
            variables[key] = value

    return variables


def build_test_configuration(
    repository_root: Path,
    node_implementation: str,
    data_directory: Path,
    readiness_timeout_seconds: float,
) -> NodeTestConfiguration:
    if node_implementation not in ("bitcoincore", "bitcoinknots"):
        raise ValueError(
            f"Unsupported node implementation: {node_implementation!r}. "
            "Expected 'bitcoincore' or 'bitcoinknots'."
        )

    variables = load_project_variables(repository_root)
    allocated_ports = allocate_ephemeral_ports()
    compose_project_name = f"bitcoin-node-test-{node_implementation}"

    bitcoincore_enabled = "yes" if node_implementation == "bitcoincore" else "no"
    bitcoinknots_enabled = "yes" if node_implementation == "bitcoinknots" else "no"
    datum_gateway_enabled = variables.get("APP_DATUMGATEWAY_ENABLED", "yes") == "yes"
    observability_enabled = variables.get("NODE_OBSERVABILITY_ENABLED", "yes") == "yes"
    mdns_enabled = variables.get("NODE_MDNS_ENABLED", "yes") == "yes"

    bitcoin_version = (
        variables["APP_BITCOINCORE_VERSION"]
        if node_implementation == "bitcoincore"
        else variables["APP_BITCOINKNOTS_VERSION"]
    )
    bitcoin_image = (
        variables["APP_BITCOINCORE_IMAGE"]
        if node_implementation == "bitcoincore"
        else variables["APP_BITCOINKNOTS_IMAGE"]
    )

    expected_versions = ExpectedVersions(
        bitcoin_node=bitcoin_version,
        electrs=variables["APP_ELECTRS_VERSION"],
        mempool=variables["APP_MEMPOOL_VERSION"],
        datum_gateway=variables["APP_DATUMGATEWAY_VERSION"],
        haproxy=variables["NODE_HAPROXY_VERSION"],
        mdns=variables["NODE_MDNS_VERSION"],
    )

    expected_service_images: dict[str, str] = {
        "bitcoind": bitcoin_image,
        "electrs": variables["APP_ELECTRS_IMAGE"],
        "mempool": variables["APP_MEMPOOL_FRONTEND_IMAGE"],
        "mempool-backend": variables["APP_MEMPOOL_BACKEND_IMAGE"],
        "mempool-db": "mariadb:10.5.8",
        "haproxy": variables["NODE_HAPROXY_IMAGE"],
    }
    if datum_gateway_enabled:
        expected_service_images["datumgateway"] = variables["APP_DATUMGATEWAY_IMAGE"]
    if observability_enabled:
        expected_service_images.update(
            {
                "socket-proxy": variables["NODE_OBSERVABILITY_SOCKET_PROXY_IMAGE"],
                "victoriametrics": variables["NODE_OBSERVABILITY_VICTORIAMETRICS_IMAGE"],
                "victorialogs": variables["NODE_OBSERVABILITY_VICTORIALOGS_IMAGE"],
                "vector": variables["NODE_OBSERVABILITY_VECTOR_IMAGE"],
                "grafana": variables["NODE_OBSERVABILITY_GRAFANA_IMAGE"],
                "bitcoin-exporter": variables["NODE_OBSERVABILITY_BITCOIN_EXPORTER_IMAGE"],
                "json-exporter": variables["NODE_OBSERVABILITY_JSON_EXPORTER_IMAGE"],
                "node-exporter": variables["NODE_OBSERVABILITY_NODE_EXPORTER_IMAGE"],
                "docker-exporter": variables["NODE_OBSERVABILITY_DOCKER_EXPORTER_IMAGE"],
            }
        )

    compose_environment = dict(os.environ)
    compose_environment.update(variables)
    compose_environment.update(
        {
            "PROJECT": compose_project_name,
            "NODE_DATA_DIR": str(data_directory),
            "NODE_EXTERNAL_NETWORK": TEST_EXTERNAL_SUBNET,
            "NODE_BITCOIN_NETWORK": TEST_BITCOIN_SUBNET,
            "NODE_MEMPOOL_NETWORK": TEST_MEMPOOL_SUBNET,
            "NODE_ELECTRS_NETWORK": TEST_ELECTRS_SUBNET,
            "NODE_OBSERVABILITY_NETWORK": TEST_OBSERVABILITY_SUBNET,
            "NODE_OBSERVABILITY_ENABLED": "yes" if observability_enabled else "no",
            "NODE_OBSERVABILITY_CONFIG_DIR": str(repository_root / "node/observability/config"),
            "NODE_OBSERVABILITY_BITCOIND_PASSWORD": TEST_OBSERVABILITY_PASSWORD,
            "NODE_OBSERVABILITY_GRAFANA_ADMIN_USER": TEST_GRAFANA_ADMIN_USER,
            "NODE_OBSERVABILITY_GRAFANA_ADMIN_PASSWORD": TEST_GRAFANA_ADMIN_PASSWORD,
            "NODE_HAPROXY_EXPOSE_IP": "127.0.0.1",
            "NODE_HAPROXY_EXPOSE_HTTP_PORT": str(allocated_ports.haproxy_http),
            "NODE_HAPROXY_EXPOSE_BITCOIND_RPC_PORT": str(allocated_ports.haproxy_bitcoin_rpc),
            "NODE_HAPROXY_EXPOSE_ELECTRS_RPC_PORT": str(allocated_ports.haproxy_electrum_rpc),
            "NODE_MDNS_ENABLED": "no",
            "APP_BITCOINCORE_ENABLED": bitcoincore_enabled,
            "APP_BITCOINKNOTS_ENABLED": bitcoinknots_enabled,
            "APP_DATUMGATEWAY_ENABLED": "yes" if datum_gateway_enabled else "no",
            "APP_DATUMGATEWAY_EXPOSE_IP": "127.0.0.1",
            "APP_DATUMGATEWAY_EXPOSE_STRATUM_PORT": str(allocated_ports.datum_stratum),
            "APP_BITCOIND_USER_RPCAUTH": TEST_USER_RPCAUTH,
            "APP_BITCOIND_MEMPOOL_RPCAUTH": TEST_MEMPOOL_RPCAUTH,
            "APP_BITCOIND_OBSERVABILITY_RPCAUTH": TEST_OBSERVABILITY_RPCAUTH,
            "APP_MEMPOOL_BITCOIND_PASSWORD": TEST_MEMPOOL_PASSWORD,
            "APP_MEMPOOL_MYSQL_PASSWORD": TEST_MYSQL_PASSWORD,
            "APP_MEMPOOL_MYSQL_ROOT_PASSWORD": TEST_MYSQL_ROOT_PASSWORD,
        }
    )

    return NodeTestConfiguration(
        repository_root=repository_root,
        node_implementation=node_implementation,
        compose_project_name=compose_project_name,
        data_directory=data_directory,
        allocated_ports=allocated_ports,
        expected_versions=expected_versions,
        expected_service_images=expected_service_images,
        compose_environment=compose_environment,
        datum_gateway_enabled=datum_gateway_enabled,
        observability_enabled=observability_enabled,
        mdns_enabled=mdns_enabled,
        mdns_image=variables["NODE_MDNS_IMAGE"],
        mdns_hosts=variables["NODE_MDNS_HOSTS"],
        readiness_timeout_seconds=readiness_timeout_seconds,
    )


def _parse_assignment_file(file_path: Path, variables: dict[str, str]) -> None:
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, raw_value = line.split("=", 1)
        key = key.strip()
        raw_value = raw_value.strip()
        if not key:
            continue

        variables[key] = _evaluate_value(raw_value, variables)


def _evaluate_value(raw_value: str, variables: dict[str, str]) -> str:
    if len(raw_value) >= 2 and raw_value[0] == "'" and raw_value[-1] == "'":
        return raw_value[1:-1]

    if len(raw_value) >= 2 and raw_value[0] == '"' and raw_value[-1] == '"':
        raw_value = raw_value[1:-1]

    def replace_match(match: re.Match[str]) -> str:
        expression = match.group(1)
        if "%%.*" in expression:
            variable_name = expression.split("%%.*", 1)[0]
            return variables.get(variable_name, "").split(".", 1)[0]
        return variables.get(expression, "")

    return VARIABLE_PATTERN.sub(replace_match, raw_value)
