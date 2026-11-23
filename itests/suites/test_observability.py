from __future__ import annotations

import base64
import json
import urllib.parse
from typing import Any

from itests.framework.clients.bitcoin_rpc_client import BitcoinRpcClient, BitcoinRpcError
from itests.framework.polling import wait_until
from itests.framework.test_case import BaseIntegrationTestCase

GRAFANA_HOST_HEADER = "grafana.local"
EXPECTED_DASHBOARD_UIDS = frozenset(
    {
        "bitcoin-node-overview",
        "bitcoin-stack-services",
        "stack-logs-explorer",
    }
)
CORE_SCRAPE_JOBS = frozenset(
    {
        "victoriametrics",
        "victorialogs",
        "haproxy",
        "electrs",
        "bitcoind",
        "node-exporter",
        "docker-exporter",
        "mempool_stats",
        "mempool_fees",
    }
)
DATUM_SCRAPE_JOBS = frozenset(
    {
        "datum_client_stats",
        "datum_stratum_info",
        "datum_current_job",
    }
)
EXPECTED_LOG_SERVICES = ("bitcoind", "electrs", "haproxy")
VALID_LOG_LEVELS = frozenset({"error", "warn", "info", "debug"})


class ObservabilityNotReadyError(RuntimeError):
    pass


class ObservabilityIntegrationTests(BaseIntegrationTestCase):
    def setUp(self) -> None:
        if not self.configuration.observability_enabled:
            self.skipTest("NODE_OBSERVABILITY_ENABLED is not 'yes'.")

    def test_grafana_health_datasources_and_dashboards_provisioned(self) -> None:
        health_response = self.wait_for_http_ok(
            path="/api/health",
            host_header=GRAFANA_HOST_HEADER,
            description="Grafana /api/health HTTP 200 through HAProxy",
        )
        self.assertEqual(health_response.json().get("database"), "ok")

        datasources = self._get_grafana_json("/api/datasources")
        self.assertIsInstance(datasources, list)
        datasource_types_by_uid = {
            str(entry["uid"]): str(entry["type"])
            for entry in datasources
        }
        self.assertEqual(datasource_types_by_uid.get("victoriametrics"), "prometheus")
        self.assertEqual(
            datasource_types_by_uid.get("victorialogs"),
            "victoriametrics-logs-datasource",
        )

        dashboards = self._get_grafana_json("/api/search?type=dash-db")
        self.assertIsInstance(dashboards, list)
        dashboard_uids = {str(entry["uid"]) for entry in dashboards}
        self.assertTrue(
            EXPECTED_DASHBOARD_UIDS.issubset(dashboard_uids),
            f"Missing expected dashboards: {EXPECTED_DASHBOARD_UIDS - dashboard_uids}",
        )

    def test_victoriametrics_scrapes_all_targets_and_metrics(self) -> None:
        self.wait_for_http_ok(
            path="/api/health",
            host_header=GRAFANA_HOST_HEADER,
            description="Grafana /api/health HTTP 200 before metrics verification",
        )

        expected_jobs = set(CORE_SCRAPE_JOBS)
        if self.configuration.datum_gateway_enabled:
            expected_jobs.update(DATUM_SCRAPE_JOBS)

        def all_targets_up() -> dict[str, float]:
            results = self._query_victoriametrics("up")
            up_by_job = {
                str(sample["metric"].get("job", "")): float(sample["value"][1])
                for sample in results
            }
            missing_or_down = sorted(
                job for job in expected_jobs if up_by_job.get(job) != 1.0
            )
            if missing_or_down:
                raise ObservabilityNotReadyError(
                    f"VictoriaMetrics targets not yet up: {missing_or_down} (current={up_by_job})"
                )
            return up_by_job

        wait_until(
            condition=all_targets_up,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=2.0,
            description="all VictoriaMetrics scrape targets to report up == 1",
        )

        tip = self.chain.get_tip()
        bitcoin_blocks = self._wait_for_metric_value(
            query="bitcoin_blocks",
            minimum_value=float(tip.height),
            description=f"bitcoin_blocks >= {tip.height}",
        )
        self.assertGreaterEqual(bitcoin_blocks, float(tip.height))

        docker_exporter_up = self._wait_for_metric_value(
            query="docker_exporter_up",
            minimum_value=1.0,
            description="docker_exporter_up == 1",
        )
        self.assertEqual(docker_exporter_up, 1.0)

        running_containers = self._wait_for_metric_value(
            query='count(container_state{state="running"})',
            minimum_value=1.0,
            description="docker-exporter container_state running metrics",
        )
        self.assertGreaterEqual(running_containers, 1.0)

        node_memory_total = self._wait_for_metric_value(
            query="node_memory_MemTotal_bytes",
            minimum_value=1.0,
            description="node_memory_MemTotal_bytes > 0",
        )
        self.assertGreater(node_memory_total, 0.0)

        haproxy_requests = self._wait_for_metric_value(
            query="sum(haproxy_frontend_http_requests_total)",
            minimum_value=1.0,
            description="haproxy_frontend_http_requests_total > 0",
        )
        self.assertGreater(haproxy_requests, 0.0)

        electrs_series_count = self._wait_for_metric_value(
            query='count({job="electrs"})',
            minimum_value=2.0,
            description="Electrs native Prometheus metrics scraped",
        )
        self.assertGreaterEqual(electrs_series_count, 2.0)

        mempool_fastest_fee = self._wait_for_metric_value(
            query="mempool_recommended_fee_fastest",
            minimum_value=0.0,
            description="Mempool recommended fastest fee metric present",
        )
        self.assertGreaterEqual(mempool_fastest_fee, 0.0)

        if self.configuration.datum_gateway_enabled:
            datum_block_height = self._wait_for_metric_value(
                query="datum_job_block_height",
                minimum_value=float(tip.height + 1),
                description=f"datum_job_block_height >= {tip.height + 1}",
            )
            self.assertGreaterEqual(datum_block_height, float(tip.height + 1))

    def test_victorialogs_ingests_stack_container_logs(self) -> None:
        self.wait_for_http_ok(
            path="/api/health",
            host_header=GRAFANA_HOST_HEADER,
            description="Grafana /api/health HTTP 200 before log verification",
        )
        self.chain.mine_block()

        for service_name in EXPECTED_LOG_SERVICES:
            entries = self._wait_for_service_logs(service_name)
            self.assertGreater(len(entries), 0)
            for entry in entries:
                self.assertEqual(entry.get("compose_service"), service_name)
                self.assertEqual(
                    entry.get("compose_project"),
                    self.configuration.compose_project_name,
                )
                self.assertIn(entry.get("level"), VALID_LOG_LEVELS)

    def test_bitcoind_observability_rpc_whitelist_enforced(self) -> None:
        observability_rpc = BitcoinRpcClient(
            host="127.0.0.1",
            port=self.configuration.allocated_ports.haproxy_bitcoin_rpc,
            username=self.configuration.observability_rpc_username,
            password=self.configuration.observability_rpc_password,
        )

        blockchain_info = observability_rpc.get_blockchain_info()
        self.assertIn("blocks", blockchain_info)

        with self.assertRaises(BitcoinRpcError) as raised_error:
            observability_rpc.call("stop")

        self.assertEqual(raised_error.exception.code, 403)

    def _grafana_auth_headers(self) -> dict[str, str]:
        credentials = (
            f"{self.configuration.grafana_admin_user}:"
            f"{self.configuration.grafana_admin_password}"
        ).encode("utf-8")
        encoded = base64.b64encode(credentials).decode("ascii")
        return {"Authorization": f"Basic {encoded}"}

    def _get_grafana_json(self, path: str) -> Any:
        response = self.http_client.get(
            path=path,
            host_header=GRAFANA_HOST_HEADER,
            extra_headers=self._grafana_auth_headers(),
        )
        if response.status_code != 200:
            raise ObservabilityNotReadyError(
                f"Grafana GET {path} returned HTTP {response.status_code}: {response.body}"
            )
        return response.json()

    def _query_victoriametrics(self, promql_query: str) -> list[dict[str, Any]]:
        encoded_query = urllib.parse.urlencode({"query": promql_query})
        payload = self._get_grafana_json(
            f"/api/datasources/proxy/uid/victoriametrics/api/v1/query?{encoded_query}"
        )
        if payload.get("status") != "success":
            raise ObservabilityNotReadyError(
                f"VictoriaMetrics query '{promql_query}' returned non-success: {payload}"
            )
        return list(payload.get("data", {}).get("result", []))

    def _wait_for_metric_value(
        self,
        query: str,
        minimum_value: float,
        description: str,
    ) -> float:
        def metric_ready() -> float:
            results = self._query_victoriametrics(query)
            if not results:
                raise ObservabilityNotReadyError(
                    f"No samples returned yet for metric query '{query}'."
                )
            numeric_value = float(results[0]["value"][1])
            if numeric_value < minimum_value:
                raise ObservabilityNotReadyError(
                    f"Metric '{query}' value {numeric_value} < {minimum_value}"
                )
            return numeric_value

        return wait_until(
            condition=metric_ready,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=2.0,
            description=description,
        )

    def _wait_for_service_logs(self, service_name: str) -> list[dict[str, Any]]:
        query_parameters = urllib.parse.urlencode(
            {
                "query": f"compose_service:{service_name}",
                "limit": "5",
            }
        )
        proxy_path = (
            f"/api/datasources/proxy/uid/victorialogs/select/logsql/query?{query_parameters}"
        )

        def logs_present() -> list[dict[str, Any]]:
            response = self.http_client.get(
                path=proxy_path,
                host_header=GRAFANA_HOST_HEADER,
                extra_headers=self._grafana_auth_headers(),
            )
            if response.status_code != 200:
                raise ObservabilityNotReadyError(
                    f"VictoriaLogs query for '{service_name}' returned HTTP {response.status_code}"
                )
            records = [
                json.loads(line)
                for line in response.body.splitlines()
                if line.strip()
            ]
            if not records:
                raise ObservabilityNotReadyError(
                    f"No logs ingested yet for compose_service:{service_name}"
                )
            return records

        return wait_until(
            condition=logs_present,
            timeout_seconds=self.timeout_seconds,
            interval_seconds=2.0,
            description=f"VictoriaLogs to ingest logs for service '{service_name}'",
        )
