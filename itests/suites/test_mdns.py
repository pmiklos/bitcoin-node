from __future__ import annotations

import subprocess

from itests.framework.polling import wait_until
from itests.framework.test_case import BaseIntegrationTestCase


class MdnsReadinessError(RuntimeError):
    pass


class MdnsIntegrationTests(BaseIntegrationTestCase):
    def setUp(self) -> None:
        if not self.configuration.mdns_enabled:
            self.skipTest("NODE_MDNS_ENABLED is not 'yes'.")
        if self.skip_mdns:
            self.skipTest("mDNS smoke test skipped via --skip-mdns.")

    def test_inactive_and_active_container_lifecycle(self) -> None:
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

        self._verify_inactive_mode(mdns_image)
        self._verify_active_mode(mdns_image)

    def _verify_inactive_mode(self, mdns_image: str) -> None:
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
        combined_output = inactive_result.stdout + inactive_result.stderr
        self.assertIn("0.0.0.0", combined_output)

    def _verify_active_mode(self, mdns_image: str) -> None:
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

            startup_logs = self._wait_for_service_registration(container_name)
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

    def _wait_for_service_registration(self, container_name: str) -> str:
        def services_registered() -> str:
            logs_result = subprocess.run(
                ["docker", "logs", container_name],
                capture_output=True,
                text=True,
                check=False,
            )
            combined_logs = logs_result.stdout + logs_result.stderr
            if "mDNS Publisher is fully running." not in combined_logs:
                raise MdnsReadinessError(f"mDNS publisher not ready yet:\n{combined_logs}")
            return combined_logs

        return wait_until(
            condition=services_registered,
            timeout_seconds=30.0,
            interval_seconds=0.5,
            description="mDNS publisher to register services in isolated container",
        )
