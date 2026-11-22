from __future__ import annotations

from typing import Any

from itests.framework.clients.electrum_client import ElectrumClient
from itests.framework.polling import wait_until
from itests.framework.test_case import BaseIntegrationTestCase


class ElectrsSyncError(RuntimeError):
    pass


class ElectrsIntegrationTests(BaseIntegrationTestCase):
    def test_server_version_banner_and_header_sync(self) -> None:
        tip = self.chain.get_tip()
        electrum_port = self.configuration.allocated_ports.haproxy_electrum_rpc

        def headers_synced() -> tuple[list[str], str, dict[str, Any]]:
            with ElectrumClient("127.0.0.1", electrum_port) as client:
                server_version = client.get_server_version()
                banner = client.get_server_banner()
                header = client.subscribe_headers()
                if int(header.get("height", 0)) < tip.height:
                    raise ElectrsSyncError(
                        f"electrs height {header.get('height')} < {tip.height}"
                    )
                return server_version, banner, header

        server_version, banner, header = wait_until(
            condition=headers_synced,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="electrs to sync headers via HAProxy",
        )

        self.assertTrue(server_version[0].lower().startswith("electrs"))
        self.assertIn(self.configuration.expected_versions.electrs, banner)
        self.assertGreaterEqual(int(header["height"]), tip.height)

    def test_unconfirmed_and_confirmed_transaction_indexing(self) -> None:
        payment = self.chain.broadcast_payment()
        electrum_port = self.configuration.allocated_ports.haproxy_electrum_rpc

        def unconfirmed_indexed() -> tuple[dict[str, int], list[dict[str, Any]]]:
            with ElectrumClient("127.0.0.1", electrum_port) as client:
                balance = client.get_scripthash_balance(payment.recipient_scripthash)
                history = client.get_scripthash_history(payment.recipient_scripthash)
                if balance["unconfirmed"] != payment.amount_satoshis:
                    raise ElectrsSyncError(f"Unconfirmed balance not yet indexed: {balance}")
                return balance, history

        unconfirmed_balance, history = wait_until(
            condition=unconfirmed_indexed,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="electrs to index unconfirmed regtest payment",
        )

        self.assertEqual(unconfirmed_balance["confirmed"], 0)
        self.assertEqual(unconfirmed_balance["unconfirmed"], payment.amount_satoshis)
        matching_entries = [
            entry
            for entry in history
            if entry.get("tx_hash") == payment.transaction_id
        ]
        self.assertEqual(len(matching_entries), 1)
        self.assertLessEqual(int(matching_entries[0]["height"]), 0)

        self.chain.mine_block()

        def confirmed_indexed() -> dict[str, int]:
            with ElectrumClient("127.0.0.1", electrum_port) as client:
                balance = client.get_scripthash_balance(payment.recipient_scripthash)
                if balance["confirmed"] != payment.amount_satoshis:
                    raise ElectrsSyncError(f"Confirmed balance not yet indexed: {balance}")
                return balance

        confirmed_balance = wait_until(
            condition=confirmed_indexed,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="electrs to index confirmed regtest payment",
        )
        self.assertEqual(confirmed_balance["confirmed"], payment.amount_satoshis)
        self.assertEqual(confirmed_balance["unconfirmed"], 0)

        with ElectrumClient("127.0.0.1", electrum_port) as client:
            raw_transaction_hex = client.get_transaction_hex(payment.transaction_id)
        self.assertGreater(len(raw_transaction_hex), 20)
