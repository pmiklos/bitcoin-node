from __future__ import annotations

import subprocess
import unittest
from dataclasses import dataclass
from typing import Any

from tests.integration.clients.bitcoin_rpc_client import BitcoinRpcClient
from tests.integration.clients.electrum_client import (
    ElectrumClient,
    script_pub_key_to_scripthash,
)
from tests.integration.clients.http_client import HttpClient
from tests.integration.clients.stratum_client import StratumClient
from tests.integration.clients.websocket_client import verify_websocket_upgrade
from tests.integration.compose_stack import ComposeStack
from tests.integration.environment import NodeTestConfiguration
from tests.integration.polling import wait_until

INITIAL_MINED_BLOCKS = 105
TEST_WALLET_NAME = "integration_wallet"
TEST_TRANSFER_AMOUNT_BTC = 1.25
SATOSHIS_PER_BITCOIN = 100_000_000


@dataclass
class SeededChainState:
    miner_address: str
    recipient_address: str
    recipient_scripthash: str
    unconfirmed_transaction_id: str
    expected_amount_satoshis: int
    seeded_height: int
    seeded_tip_hash: str


@dataclass(frozen=True)
class IntegrationTestContext:
    configuration: NodeTestConfiguration
    stack: ComposeStack
    skip_mdns: bool


_ACTIVE_CONTEXT: IntegrationTestContext | None = None


def set_test_context(context: IntegrationTestContext) -> None:
    global _ACTIVE_CONTEXT
    _ACTIVE_CONTEXT = context


def _require_context() -> IntegrationTestContext:
    if _ACTIVE_CONTEXT is None:
        raise RuntimeError(
            "Integration test context is not initialized. "
            "Run tests via 'python3 tests/integration/run.py'."
        )
    return _ACTIVE_CONTEXT


class NodeStackIntegrationTests(unittest.TestCase):
    chain_state: SeededChainState | None = None

    @classmethod
    def setUpClass(cls) -> None:
        context = _require_context()
        cls.configuration = context.configuration
        cls.stack = context.stack
        cls.skip_mdns = context.skip_mdns
        cls.timeout_seconds = cls.configuration.readiness_timeout_seconds

        ports = cls.configuration.allocated_ports
        cls.user_bitcoin_rpc = BitcoinRpcClient(
            host="127.0.0.1",
            port=ports.haproxy_bitcoin_rpc,
            username=cls.configuration.user_rpc_username,
            password=cls.configuration.user_rpc_password,
        )
        cls.mempool_bitcoin_rpc = BitcoinRpcClient(
            host="127.0.0.1",
            port=ports.haproxy_bitcoin_rpc,
            username=cls.configuration.mempool_rpc_username,
            password=cls.configuration.mempool_rpc_password,
        )
        cls.http_client = HttpClient(
            host="127.0.0.1",
            port=ports.haproxy_http,
        )

    def test_01_all_containers_running_with_expected_images(self) -> None:
        expected_images = self.configuration.expected_service_images

        def all_services_running() -> dict[str, Any] | None:
            statuses = self.stack.inspect_services()
            exited_services = [
                f"{name} ({statuses[name].status})"
                for name in expected_images
                if name in statuses and statuses[name].state == "exited"
            ]
            if exited_services:
                self.fail(
                    "Service container(s) exited unexpectedly: "
                    + ", ".join(exited_services)
                )

            for service_name in expected_images:
                status = statuses.get(service_name)
                if status is None or status.state != "running":
                    return None
            return statuses

        statuses = wait_until(
            condition=all_services_running,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="all Docker Compose services to reach running state",
        )

        for service_name, expected_image in expected_images.items():
            actual_image = statuses[service_name].image
            self.assertEqual(
                actual_image,
                expected_image,
                f"Service '{service_name}' image mismatch.",
            )

    def test_02_bitcoind_rpc_and_regtest_chain_seeding(self) -> None:
        blockchain_info = wait_until(
            condition=self.user_bitcoin_rpc.get_blockchain_info,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="bitcoind JSON-RPC through HAProxy",
        )
        self.assertEqual(blockchain_info["chain"], "regtest")

        mempool_chain_info = self.mempool_bitcoin_rpc.get_blockchain_info()
        self.assertEqual(mempool_chain_info["chain"], "regtest")

        network_info = self.user_bitcoin_rpc.get_network_info()
        subversion = str(network_info["subversion"])
        self._assert_bitcoin_subversion_matches(subversion)

        self.user_bitcoin_rpc.create_wallet(TEST_WALLET_NAME)
        miner_address = self.user_bitcoin_rpc.get_new_address(TEST_WALLET_NAME)
        recipient_address = self.user_bitcoin_rpc.get_new_address(TEST_WALLET_NAME)

        mined_hashes = self.user_bitcoin_rpc.generate_to_address(
            INITIAL_MINED_BLOCKS,
            miner_address,
        )
        self.assertEqual(len(mined_hashes), INITIAL_MINED_BLOCKS)

        updated_chain_info = self.user_bitcoin_rpc.get_blockchain_info()
        self.assertEqual(updated_chain_info["blocks"], INITIAL_MINED_BLOCKS)
        self.assertFalse(updated_chain_info["initialblockdownload"])

        def txindex_is_synced() -> bool:
            index_info = self.user_bitcoin_rpc.get_index_info()
            txindex = index_info.get("txindex", {})
            return bool(txindex.get("synced")) and int(
                txindex.get("best_block_height", 0)
            ) >= INITIAL_MINED_BLOCKS

        wait_until(
            condition=txindex_is_synced,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=0.5,
            description="bitcoind txindex to sync regtest blocks",
        )

        block_template = self.user_bitcoin_rpc.get_block_template()
        self.assertEqual(block_template["height"], INITIAL_MINED_BLOCKS + 1)
        self.assertEqual(
            block_template["previousblockhash"],
            updated_chain_info["bestblockhash"],
        )

        transaction_id = self.user_bitcoin_rpc.send_to_address(
            recipient_address,
            TEST_TRANSFER_AMOUNT_BTC,
            wallet_name=TEST_WALLET_NAME,
        )
        address_info = self.user_bitcoin_rpc.get_address_info(
            recipient_address,
            wallet_name=TEST_WALLET_NAME,
        )
        recipient_scripthash = script_pub_key_to_scripthash(
            str(address_info["scriptPubKey"])
        )

        NodeStackIntegrationTests.chain_state = SeededChainState(
            miner_address=miner_address,
            recipient_address=recipient_address,
            recipient_scripthash=recipient_scripthash,
            unconfirmed_transaction_id=transaction_id,
            expected_amount_satoshis=int(TEST_TRANSFER_AMOUNT_BTC * SATOSHIS_PER_BITCOIN),
            seeded_height=INITIAL_MINED_BLOCKS,
            seeded_tip_hash=str(updated_chain_info["bestblockhash"]),
        )

    def test_03_electrs_indexes_headers_and_unconfirmed_transaction(self) -> None:
        state = self._require_chain_state()
        electrum_port = self.configuration.allocated_ports.haproxy_electrum_rpc

        def electrs_synced_to_seeded_height() -> tuple[list[str], str, dict[str, Any]]:
            with ElectrumClient("127.0.0.1", electrum_port) as client:
                server_version = client.get_server_version()
                banner = client.get_server_banner()
                header = client.subscribe_headers()
                if int(header.get("height", 0)) < state.seeded_height:
                    raise RuntimeError(
                        f"electrs height {header.get('height')} < {state.seeded_height}"
                    )
                return server_version, banner, header

        server_version, banner, header = wait_until(
            condition=electrs_synced_to_seeded_height,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="electrs to sync headers via HAProxy",
        )

        self.assertTrue(server_version[0].lower().startswith("electrs"))
        self.assertIn(self.configuration.expected_versions.electrs, banner)
        self.assertEqual(int(header["height"]), state.seeded_height)

        def electrs_sees_unconfirmed_transaction() -> tuple[dict[str, int], list[dict[str, Any]]]:
            with ElectrumClient("127.0.0.1", electrum_port) as client:
                balance = client.get_scripthash_balance(state.recipient_scripthash)
                history = client.get_scripthash_history(state.recipient_scripthash)
                if balance["unconfirmed"] != state.expected_amount_satoshis:
                    raise RuntimeError(f"Unconfirmed balance not yet indexed: {balance}")
                return balance, history

        balance, history = wait_until(
            condition=electrs_sees_unconfirmed_transaction,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="electrs to index unconfirmed regtest transaction",
        )

        self.assertEqual(balance["confirmed"], 0)
        self.assertEqual(balance["unconfirmed"], state.expected_amount_satoshis)
        matching_entries = [
            entry
            for entry in history
            if entry.get("tx_hash") == state.unconfirmed_transaction_id
        ]
        self.assertEqual(len(matching_entries), 1)
        self.assertLessEqual(int(matching_entries[0]["height"]), 0)

    def test_04_mempool_serves_ui_api_and_unconfirmed_transaction(self) -> None:
        state = self._require_chain_state()

        def mempool_frontend_ready() -> str:
            response = self.http_client.get("/", host_header="mempool.local")
            if response.status_code != 200:
                raise RuntimeError(f"Frontend returned HTTP {response.status_code}")
            return response.body

        frontend_html = wait_until(
            condition=mempool_frontend_ready,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="Mempool frontend HTTP 200 through HAProxy",
        )
        self.assertIn("<html", frontend_html.lower())

        def mempool_tip_reached_seeded_height() -> int:
            response = self.http_client.get(
                "/api/v1/blocks/tip/height",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise RuntimeError(f"Tip height returned HTTP {response.status_code}")
            height = int(response.body.strip())
            if height < state.seeded_height:
                raise RuntimeError(f"Mempool height {height} < {state.seeded_height}")
            return height

        tip_height = wait_until(
            condition=mempool_tip_reached_seeded_height,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="Mempool backend to index seeded regtest blocks",
        )
        self.assertEqual(tip_height, state.seeded_height)

        tip_hash_response = self.http_client.get(
            "/api/v1/blocks/tip/hash",
            host_header="mempool.local",
        )
        self.assertEqual(tip_hash_response.status_code, 200)
        self.assertEqual(tip_hash_response.body.strip(), state.seeded_tip_hash)

        backend_info_response = self.http_client.get(
            "/api/v1/backend-info",
            host_header="mempool.local",
        )
        self.assertEqual(backend_info_response.status_code, 200)
        backend_info = backend_info_response.json()
        self.assertEqual(backend_info["backend"], "electrum")
        self._assert_bitcoin_subversion_matches(str(backend_info["coreVersion"]))

        def mempool_sees_unconfirmed_transaction() -> dict[str, Any]:
            response = self.http_client.get(
                f"/api/v1/tx/{state.unconfirmed_transaction_id}",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise RuntimeError(f"Transaction lookup returned HTTP {response.status_code}")
            return dict(response.json())

        transaction_data = wait_until(
            condition=mempool_sees_unconfirmed_transaction,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="Mempool API to serve unconfirmed transaction",
        )
        self.assertEqual(transaction_data["txid"], state.unconfirmed_transaction_id)
        self.assertFalse(transaction_data["status"]["confirmed"])

        def mempool_sees_address_mempool_balance() -> dict[str, Any]:
            response = self.http_client.get(
                f"/api/v1/address/{state.recipient_address}",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise RuntimeError(f"Address lookup returned HTTP {response.status_code}")
            payload = dict(response.json())
            mempool_sum = int(payload["mempool_stats"]["funded_txo_sum"])
            if mempool_sum != state.expected_amount_satoshis:
                raise RuntimeError(f"Address mempool balance not yet updated: {payload}")
            return payload

        address_data = wait_until(
            condition=mempool_sees_address_mempool_balance,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="Mempool address endpoint (via Electrs) to show unconfirmed balance",
        )
        self.assertEqual(address_data["address"], state.recipient_address)
        self.assertEqual(
            int(address_data["mempool_stats"]["funded_txo_sum"]),
            state.expected_amount_satoshis,
        )

        verify_websocket_upgrade(
            host="127.0.0.1",
            port=self.configuration.allocated_ports.haproxy_http,
            path="/api/v1/ws",
            host_header="mempool.local",
        )

    def test_05_datumgateway_serves_block_template_and_stratum_jobs(self) -> None:
        if not self.configuration.datum_gateway_enabled:
            self.skipTest("APP_DATUMGATEWAY_ENABLED is not 'yes'.")

        state = self._require_chain_state()

        dashboard_response = wait_until(
            condition=lambda: _require_http_200(
                self.http_client,
                "/",
                "datumgateway.local",
            ),
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="DATUM Gateway dashboard HTTP 200 through HAProxy",
        )
        self.assertIn("datum", dashboard_response.body.lower())

        def datum_job_ready() -> dict[str, Any]:
            stats_response = self.http_client.get(
                "/v1/decentralized_client_stats",
                host_header="datumgateway.local",
            )
            if stats_response.status_code != 200:
                raise RuntimeError(f"DATUM stats returned HTTP {stats_response.status_code}")
            stats = stats_response.json()
            if stats.get("ready") != "Non-Pooled Mode and Ready":
                raise RuntimeError(f"DATUM Gateway not ready yet: {stats.get('ready')}")

            job_response = self.http_client.get(
                "/v1/current_stratum_job",
                host_header="datumgateway.local",
            )
            if job_response.status_code != 200:
                raise RuntimeError(f"DATUM job returned HTTP {job_response.status_code}")
            job = dict(job_response.json())
            if int(job.get("block_height", 0)) != state.seeded_height + 1:
                raise RuntimeError(
                    f"DATUM block height {job.get('block_height')} != {state.seeded_height + 1}"
                )
            return job

        current_job = wait_until(
            condition=datum_job_ready,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="DATUM Gateway to fetch regtest block template",
        )
        self.assertEqual(int(current_job["block_height"]), state.seeded_height + 1)
        self.assertEqual(current_job["previous_block"], state.seeded_tip_hash)

        stratum_port = self.configuration.allocated_ports.datum_stratum
        with StratumClient("127.0.0.1", stratum_port) as stratum_client:
            subscription = stratum_client.subscribe()
            self.assertIsInstance(subscription[1], str)
            self.assertGreater(int(subscription[2]), 0)

            authorized = stratum_client.authorize("integration-worker")
            self.assertTrue(authorized)

            notify_message = stratum_client.wait_for_notification("mining.notify")
            notify_params = notify_message.get("params", [])
            self.assertGreaterEqual(len(notify_params), 8)

    def test_06_mining_confirmation_block_propagates_across_stack(self) -> None:
        state = self._require_chain_state()
        expected_confirmed_height = state.seeded_height + 1

        new_block_hashes = self.user_bitcoin_rpc.generate_to_address(
            1,
            state.miner_address,
        )
        confirmed_block_hash = new_block_hashes[0]

        if self.configuration.datum_gateway_enabled:
            notify_response = self.http_client.get(
                "/NOTIFY",
                host_header="datumgateway.local",
            )
            self.assertEqual(notify_response.status_code, 200)

        electrum_port = self.configuration.allocated_ports.haproxy_electrum_rpc

        def electrs_confirmed_transaction() -> dict[str, int]:
            with ElectrumClient("127.0.0.1", electrum_port) as client:
                balance = client.get_scripthash_balance(state.recipient_scripthash)
                if balance["confirmed"] != state.expected_amount_satoshis:
                    raise RuntimeError(f"Electrs balance not confirmed yet: {balance}")
                return balance

        electrs_balance = wait_until(
            condition=electrs_confirmed_transaction,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="electrs to confirm transaction after mining block",
        )
        self.assertEqual(electrs_balance["confirmed"], state.expected_amount_satoshis)
        self.assertEqual(electrs_balance["unconfirmed"], 0)

        with ElectrumClient("127.0.0.1", electrum_port) as client:
            raw_transaction_hex = client.get_transaction_hex(
                state.unconfirmed_transaction_id
            )
            self.assertGreater(len(raw_transaction_hex), 20)

        def mempool_confirmed_transaction() -> dict[str, Any]:
            tip_response = self.http_client.get(
                "/api/v1/blocks/tip/height",
                host_header="mempool.local",
            )
            if tip_response.status_code != 200 or int(tip_response.body.strip()) < expected_confirmed_height:
                raise RuntimeError(f"Mempool tip not at {expected_confirmed_height} yet")

            transaction_response = self.http_client.get(
                f"/api/v1/tx/{state.unconfirmed_transaction_id}",
                host_header="mempool.local",
            )
            if transaction_response.status_code != 200:
                raise RuntimeError(
                    f"Mempool transaction returned HTTP {transaction_response.status_code}"
                )
            payload = dict(transaction_response.json())
            if not payload["status"].get("confirmed"):
                raise RuntimeError("Mempool transaction not marked confirmed yet")
            return payload

        confirmed_transaction = wait_until(
            condition=mempool_confirmed_transaction,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="Mempool to reflect confirmed transaction and new tip",
        )
        self.assertTrue(confirmed_transaction["status"]["confirmed"])
        self.assertEqual(
            int(confirmed_transaction["status"]["block_height"]),
            expected_confirmed_height,
        )
        self.assertEqual(
            confirmed_transaction["status"]["block_hash"],
            confirmed_block_hash,
        )

        address_response = self.http_client.get(
            f"/api/v1/address/{state.recipient_address}",
            host_header="mempool.local",
        )
        self.assertEqual(address_response.status_code, 200)
        address_data = address_response.json()
        self.assertEqual(
            int(address_data["chain_stats"]["funded_txo_sum"]),
            state.expected_amount_satoshis,
        )

        if self.configuration.datum_gateway_enabled:
            def datum_advanced_to_next_height() -> dict[str, Any]:
                job_response = self.http_client.get(
                    "/v1/current_stratum_job",
                    host_header="datumgateway.local",
                )
                job = dict(job_response.json())
                if int(job.get("block_height", 0)) != expected_confirmed_height + 1:
                    raise RuntimeError(
                        f"DATUM height {job.get('block_height')} != {expected_confirmed_height + 1}"
                    )
                return job

            next_job = wait_until(
                condition=datum_advanced_to_next_height,
                timeout_seconds=self.timeout_seconds,
                interval_seconds=1.0,
                description="DATUM Gateway to advance block template after new block",
            )
            self.assertEqual(next_job["previous_block"], confirmed_block_hash)

    def test_07_haproxy_rejects_unknown_host(self) -> None:
        response = self.http_client.get("/", host_header="unknown.local")
        self.assertEqual(response.status_code, 503)

    def test_08_mdns_container_handles_inactive_and_active_modes(self) -> None:
        if not self.configuration.mdns_enabled:
            self.skipTest("NODE_MDNS_ENABLED is not 'yes'.")
        if self.skip_mdns:
            self.skipTest("mDNS smoke test skipped via --skip-mdns.")

        mdns_image = self.configuration.mdns_image
        inspect_result = subprocess.run(
            ["docker", "image", "inspect", mdns_image],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        self.assertEqual(
            inspect_result.returncode,
            0,
            f"mDNS Docker image '{mdns_image}' not found locally.",
        )

        inactive_result = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-e",
                "MDNS_ADVERTISE_IP=0.0.0.0",
                "-e",
                f"MDNS_HOSTS={self.configuration.mdns_hosts}",
                mdns_image,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(inactive_result.returncode, 0)
        combined_inactive_output = inactive_result.stdout + inactive_result.stderr
        self.assertIn("0.0.0.0", combined_inactive_output)

        container_name = f"{self.configuration.compose_project_name}-mdns-smoke"
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

        try:
            start_result = subprocess.run(
                [
                    "docker",
                    "run",
                    "-d",
                    "--name",
                    container_name,
                    "-e",
                    "MDNS_ADVERTISE_IP=127.0.0.1",
                    "-e",
                    f"MDNS_HOSTS={self.configuration.mdns_hosts}",
                    mdns_image,
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(
                start_result.returncode,
                0,
                f"Failed to start mDNS container: {start_result.stderr}",
            )

            def mdns_registered_all_services() -> str:
                logs_result = subprocess.run(
                    ["docker", "logs", container_name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                combined_logs = logs_result.stdout + logs_result.stderr
                if "mDNS Publisher is fully running." not in combined_logs:
                    raise RuntimeError(f"mDNS publisher not ready yet:\n{combined_logs}")
                return combined_logs

            startup_logs = wait_until(
                condition=mdns_registered_all_services,
                timeout_seconds=30.0,
                interval_seconds=0.5,
                description="mDNS publisher to register services in isolated container",
            )
            for host_entry in self.configuration.mdns_hosts.split():
                domain = host_entry.split(":", 1)[0]
                self.assertIn(domain, startup_logs)

            stop_result = subprocess.run(
                ["docker", "stop", "-t", "5", container_name],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(stop_result.returncode, 0)

            final_logs = subprocess.run(
                ["docker", "logs", container_name],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertIn(
                "mDNS Publisher stopped successfully.",
                final_logs.stdout + final_logs.stderr,
            )
        finally:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )

    def _require_chain_state(self) -> SeededChainState:
        if self.chain_state is None:
            self.fail(
                "Regtest chain state was not initialized by "
                "test_02_bitcoind_rpc_and_regtest_chain_seeding."
            )
        return self.chain_state

    def _assert_bitcoin_subversion_matches(self, subversion: str) -> None:
        expected_version = self.configuration.expected_versions.bitcoin_node
        if self.configuration.node_implementation == "bitcoinknots":
            version_prefix, _, knots_suffix = expected_version.partition(".knots")
            self.assertIn(version_prefix, subversion)
            self.assertIn("Knots", subversion)
            if knots_suffix:
                self.assertIn(knots_suffix, subversion)
            return

        self.assertIn(expected_version, subversion)


def _require_http_200(
    http_client: HttpClient,
    path: str,
    host_header: str,
) -> Any:
    response = http_client.get(path, host_header=host_header)
    if response.status_code != 200:
        raise RuntimeError(f"GET {path} (Host: {host_header}) returned HTTP {response.status_code}")
    return response
