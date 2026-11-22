from __future__ import annotations

from typing import Any

from itests.framework.clients.stratum_client import StratumClient
from itests.framework.polling import wait_until
from itests.framework.test_case import BaseIntegrationTestCase


class DatumGatewayNotReadyError(RuntimeError):
    pass


class DatumGatewayIntegrationTests(BaseIntegrationTestCase):
    def setUp(self) -> None:
        if not self.configuration.datum_gateway_enabled:
            self.skipTest("APP_DATUMGATEWAY_ENABLED is not 'yes'.")

    def test_dashboard_and_block_template_advancement(self) -> None:
        dashboard_response = self.wait_for_http_ok(
            path="/",
            host_header="datumgateway.local",
            description="DATUM Gateway dashboard HTTP 200 through HAProxy",
        )
        self.assertIn("datum", dashboard_response.body.lower())

        tip = self.chain.get_tip()
        current_job = self._wait_for_template_height(tip.height + 1)
        self.assertEqual(int(current_job["block_height"]), tip.height + 1)
        self.assertEqual(current_job["previous_block"], tip.block_hash)

        next_block = self.chain.mine_block()
        notify_response = self.http_client.get(
            "/NOTIFY",
            host_header="datumgateway.local",
        )
        self.assertEqual(notify_response.status_code, 200)

        next_job = self._wait_for_template_height(next_block.height + 1)
        self.assertEqual(int(next_job["block_height"]), next_block.height + 1)
        self.assertEqual(next_job["previous_block"], next_block.block_hash)

    def test_stratum_subscribe_authorize_and_job_notification(self) -> None:
        self._wait_until_non_pooled_ready()

        stratum_port = self.configuration.allocated_ports.datum_stratum
        with StratumClient("127.0.0.1", stratum_port) as stratum_client:
            subscription = stratum_client.subscribe()
            self.assertIsInstance(subscription[1], str)
            self.assertGreater(int(subscription[2]), 0)

            authorized = stratum_client.authorize("integration-worker")
            self.assertTrue(authorized)

            notify_message = stratum_client.wait_for_notification("mining.notify")
            notify_parameters = notify_message.get("params", [])
            self.assertGreaterEqual(len(notify_parameters), 8)

    def _wait_until_non_pooled_ready(self) -> dict[str, Any]:
        def stats_ready() -> dict[str, Any]:
            response = self.http_client.get(
                "/v1/decentralized_client_stats",
                host_header="datumgateway.local",
            )
            if response.status_code != 200:
                raise DatumGatewayNotReadyError(
                    f"DATUM stats returned HTTP {response.status_code}"
                )
            stats = dict(response.json())
            if stats.get("ready") != "Non-Pooled Mode and Ready":
                raise DatumGatewayNotReadyError(
                    f"DATUM Gateway not ready yet: {stats.get('ready')}"
                )
            return stats

        return wait_until(
            condition=stats_ready,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description="DATUM Gateway to enter Non-Pooled Mode and Ready state",
        )

    def _wait_for_template_height(self, expected_height: int) -> dict[str, Any]:
        def job_matches_height() -> dict[str, Any]:
            self._wait_until_non_pooled_ready()

            job_response = self.http_client.get(
                "/v1/current_stratum_job",
                host_header="datumgateway.local",
            )
            if job_response.status_code != 200:
                raise DatumGatewayNotReadyError(
                    f"DATUM job returned HTTP {job_response.status_code}"
                )
            job = dict(job_response.json())
            if int(job.get("block_height", 0)) != expected_height:
                raise DatumGatewayNotReadyError(
                    f"DATUM block height {job.get('block_height')} != {expected_height}"
                )
            return job

        return wait_until(
            condition=job_matches_height,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=1.0,
            description=f"DATUM Gateway to serve template for block {expected_height}",
        )
