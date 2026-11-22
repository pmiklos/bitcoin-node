from __future__ import annotations

from typing import Any

from itests.framework.clients.websocket_client import verify_websocket_upgrade
from itests.framework.polling import wait_until
from itests.framework.test_case import BaseIntegrationTestCase


class MempoolSyncError(RuntimeError):
    pass


class MempoolIntegrationTests(BaseIntegrationTestCase):
    def test_frontend_ui_backend_info_and_websocket(self) -> None:
        tip = self.chain.get_tip()

        frontend_response = self.wait_for_http_ok(
            path="/",
            host_header="mempool.local",
            description="Mempool frontend HTTP 200 through HAProxy",
        )
        self.assertIn("<html", frontend_response.body.lower())

        tip_height = self._wait_for_tip_height(tip.height)
        self.assertGreaterEqual(tip_height, tip.height)

        latest_tip = self.chain.get_tip()
        tip_hash_response = self.http_client.get(
            "/api/v1/blocks/tip/hash",
            host_header="mempool.local",
        )
        self.assertEqual(tip_hash_response.status_code, 200)
        self.assertEqual(tip_hash_response.body.strip(), latest_tip.block_hash)

        backend_info = self._wait_for_backend_info()
        self.assertEqual(backend_info["backend"], "electrum")
        self.assert_bitcoin_subversion_matches(str(backend_info["coreVersion"]))

        verify_websocket_upgrade(
            host="127.0.0.1",
            port=self.configuration.allocated_ports.haproxy_http,
            path="/api/v1/ws",
            host_header="mempool.local",
        )

    def test_unconfirmed_and_confirmed_transaction_and_address_lookup(self) -> None:
        payment = self.chain.broadcast_payment()
        self._wait_for_tip_height(self.chain.get_tip().height)

        unconfirmed_transaction = self._wait_for_transaction(
            transaction_id=payment.transaction_id,
            require_confirmed=False,
        )
        self.assertEqual(unconfirmed_transaction["txid"], payment.transaction_id)
        self.assertFalse(unconfirmed_transaction["status"]["confirmed"])

        unconfirmed_address_summary = self._wait_for_address_funded_sum(
            recipient_address=payment.recipient_address,
            stats_key="mempool_stats",
            expected_satoshis=payment.amount_satoshis,
        )
        self.assertEqual(unconfirmed_address_summary["address"], payment.recipient_address)
        self.assertEqual(
            int(unconfirmed_address_summary["mempool_stats"]["funded_txo_sum"]),
            payment.amount_satoshis,
        )

        confirmed_block = self.chain.mine_block()
        self._wait_for_tip_height(confirmed_block.height)

        confirmed_transaction = self._wait_for_transaction(
            transaction_id=payment.transaction_id,
            require_confirmed=True,
        )
        self.assertTrue(confirmed_transaction["status"]["confirmed"])
        self.assertEqual(
            int(confirmed_transaction["status"]["block_height"]),
            confirmed_block.height,
        )
        self.assertEqual(
            confirmed_transaction["status"]["block_hash"],
            confirmed_block.block_hash,
        )

        confirmed_address_summary = self._wait_for_address_funded_sum(
            recipient_address=payment.recipient_address,
            stats_key="chain_stats",
            expected_satoshis=payment.amount_satoshis,
        )
        self.assertEqual(
            int(confirmed_address_summary["chain_stats"]["funded_txo_sum"]),
            payment.amount_satoshis,
        )

    def _wait_for_tip_height(self, minimum_height: int) -> int:
        def tip_reached_minimum_height() -> int:
            response = self.http_client.get(
                "/api/v1/blocks/tip/height",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise MempoolSyncError(
                    f"Tip height returned HTTP {response.status_code}"
                )
            height = int(response.body.strip())
            if height < minimum_height:
                raise MempoolSyncError(
                    f"Mempool height {height} < {minimum_height}"
                )
            return height

        return wait_until(
            condition=tip_reached_minimum_height,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description=f"Mempool backend to reach block height {minimum_height}",
        )

    def _wait_for_backend_info(self) -> dict[str, Any]:
        def backend_info_populated() -> dict[str, Any]:
            response = self.http_client.get(
                "/api/v1/backend-info",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise MempoolSyncError(
                    f"Backend info returned HTTP {response.status_code}"
                )
            payload = dict(response.json())
            if str(payload.get("coreVersion", "?")) == "?":
                raise MempoolSyncError("Mempool backend coreVersion not yet populated.")
            return payload

        return wait_until(
            condition=backend_info_populated,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="Mempool backend info to report coreVersion",
        )

    def _wait_for_transaction(
        self,
        transaction_id: str,
        require_confirmed: bool,
    ) -> dict[str, Any]:
        def transaction_ready() -> dict[str, Any]:
            response = self.http_client.get(
                f"/api/v1/tx/{transaction_id}",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise MempoolSyncError(
                    f"Transaction lookup returned HTTP {response.status_code}"
                )
            payload = dict(response.json())
            is_confirmed = bool(payload.get("status", {}).get("confirmed"))
            if require_confirmed and not is_confirmed:
                raise MempoolSyncError(
                    f"Transaction {transaction_id} not yet marked confirmed."
                )
            return payload

        state_label = "confirmed" if require_confirmed else "unconfirmed"
        return wait_until(
            condition=transaction_ready,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description=f"Mempool API to report {state_label} transaction {transaction_id}",
        )

    def _wait_for_address_funded_sum(
        self,
        recipient_address: str,
        stats_key: str,
        expected_satoshis: int,
    ) -> dict[str, Any]:
        def address_updated() -> dict[str, Any]:
            response = self.http_client.get(
                f"/api/v1/address/{recipient_address}",
                host_header="mempool.local",
            )
            if response.status_code != 200:
                raise MempoolSyncError(
                    f"Address lookup returned HTTP {response.status_code}"
                )
            payload = dict(response.json())
            funded_sum = int(payload[stats_key]["funded_txo_sum"])
            if funded_sum != expected_satoshis:
                raise MempoolSyncError(
                    f"Address {stats_key} balance {funded_sum} != {expected_satoshis}"
                )
            return payload

        return wait_until(
            condition=address_updated,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description=(
                f"Mempool address endpoint (via Electrs) to report {stats_key} "
                f"balance {expected_satoshis}"
            ),
        )
