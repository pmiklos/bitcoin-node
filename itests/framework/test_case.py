from __future__ import annotations

import unittest
from dataclasses import dataclass

from itests.framework.chain_fixture import RegtestChainFixture
from itests.framework.clients.bitcoin_rpc_client import BitcoinRpcClient
from itests.framework.clients.http_client import HttpClient, HttpResponse
from itests.framework.compose_stack import ComposeStack
from itests.framework.environment import NodeTestConfiguration
from itests.framework.polling import wait_until


class RuntimeNotInitializedError(RuntimeError):
    pass


class HttpCheckError(RuntimeError):
    pass


@dataclass(frozen=True)
class IntegrationTestRuntime:
    configuration: NodeTestConfiguration
    stack: ComposeStack
    chain: RegtestChainFixture
    user_bitcoin_rpc: BitcoinRpcClient
    mempool_bitcoin_rpc: BitcoinRpcClient
    http_client: HttpClient
    skip_mdns: bool


_ACTIVE_RUNTIME: IntegrationTestRuntime | None = None


def set_active_runtime(runtime: IntegrationTestRuntime) -> None:
    global _ACTIVE_RUNTIME
    _ACTIVE_RUNTIME = runtime


def get_active_runtime() -> IntegrationTestRuntime:
    if _ACTIVE_RUNTIME is None:
        raise RuntimeNotInitializedError(
            "Integration test runtime is not initialized. "
            "Run tests via 'python3 itests/run.py'."
        )
    return _ACTIVE_RUNTIME


class BaseIntegrationTestCase(unittest.TestCase):
    configuration: NodeTestConfiguration
    stack: ComposeStack
    chain: RegtestChainFixture
    user_bitcoin_rpc: BitcoinRpcClient
    mempool_bitcoin_rpc: BitcoinRpcClient
    http_client: HttpClient
    skip_mdns: bool
    timeout_seconds: float

    @classmethod
    def setUpClass(cls) -> None:
        runtime = get_active_runtime()
        cls.configuration = runtime.configuration
        cls.stack = runtime.stack
        cls.chain = runtime.chain
        cls.user_bitcoin_rpc = runtime.user_bitcoin_rpc
        cls.mempool_bitcoin_rpc = runtime.mempool_bitcoin_rpc
        cls.http_client = runtime.http_client
        cls.skip_mdns = runtime.skip_mdns
        cls.timeout_seconds = runtime.configuration.readiness_timeout_seconds

    def assert_bitcoin_subversion_matches(self, subversion: str) -> None:
        expected_version = self.configuration.expected_versions.bitcoin_node
        if self.configuration.node_implementation == "bitcoinknots":
            version_prefix, _, knots_suffix = expected_version.partition(".knots")
            self.assertIn(version_prefix, subversion)
            self.assertIn("Knots", subversion)
            if knots_suffix:
                self.assertIn(knots_suffix, subversion)
            return

        self.assertIn(expected_version, subversion)

    def wait_for_http_ok(
        self,
        path: str,
        host_header: str,
        description: str,
    ) -> HttpResponse:
        def request_succeeded() -> HttpResponse:
            response = self.http_client.get(path, host_header=host_header)
            if response.status_code != 200:
                raise HttpCheckError(
                    f"GET {path} (Host: {host_header}) returned HTTP {response.status_code}"
                )
            return response

        return wait_until(
            condition=request_succeeded,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description=description,
        )
