from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from itests.framework.environment import NodeTestConfiguration
from itests.framework.polling import wait_until


class StackLifecycleError(RuntimeError):
    pass


@dataclass(frozen=True)
class ContainerStatus:
    service_name: str
    container_name: str
    image: str
    state: str
    status: str


class ComposeStack:
    def __init__(self, configuration: NodeTestConfiguration) -> None:
        self._configuration = configuration
        self._compose_files = _build_compose_file_list(configuration)

    @property
    def configuration(self) -> NodeTestConfiguration:
        return self._configuration

    def verify_local_images_exist(self) -> None:
        missing_images: list[str] = []
        for image_reference in self._configuration.expected_service_images.values():
            result = subprocess.run(
                ["docker", "image", "inspect", image_reference],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if result.returncode != 0:
                missing_images.append(image_reference)

        if missing_images:
            formatted = ", ".join(sorted(set(missing_images)))
            raise StackLifecycleError(
                f"Required Docker image(s) not found locally: {formatted}. "
                "Build them first (for example: 'make all' or the app Makefile target)."
            )

    def start(self) -> None:
        self.verify_local_images_exist()
        self._run_compose(["up", "-d"])

    def wait_until_running(self, timeout_seconds: float) -> dict[str, ContainerStatus]:
        expected_services = list(self._configuration.expected_service_images)

        def all_services_running() -> dict[str, ContainerStatus] | None:
            statuses = self.inspect_services()
            exited_services = [
                f"{service_name} ({statuses[service_name].status})"
                for service_name in expected_services
                if service_name in statuses and statuses[service_name].state == "exited"
            ]
            if exited_services:
                raise StackLifecycleError(
                    "Service container(s) exited unexpectedly: "
                    + ", ".join(exited_services)
                )

            for service_name in expected_services:
                service_status = statuses.get(service_name)
                if service_status is None or service_status.state != "running":
                    return None
            return statuses

        return wait_until(
            condition=all_services_running,
            timeout_seconds=timeout_seconds,
            interval_seconds=1.0,
            description="all Docker Compose services to reach running state",
            fatal_exceptions=(AssertionError, StackLifecycleError),
        )

    def stop(self) -> None:
        self._run_compose(["down", "-v", "--remove-orphans"], check=False)

    def inspect_services(self) -> dict[str, ContainerStatus]:
        completed = self._run_compose(["ps", "--all", "--format", "json"])
        raw_output = completed.stdout.strip()
        if not raw_output:
            return {}

        records = _parse_compose_ps_json(raw_output)
        statuses: dict[str, ContainerStatus] = {}
        for record in records:
            service_name = str(record.get("Service", ""))
            statuses[service_name] = ContainerStatus(
                service_name=service_name,
                container_name=str(record.get("Name", "")),
                image=str(record.get("Image", "")),
                state=str(record.get("State", "")),
                status=str(record.get("Status", "")),
            )
        return statuses

    def dump_diagnostics(self, tail_lines: int = 80) -> None:
        print("\n=== Compose Service Status ===", file=sys.stderr)
        status_output = self._run_compose(["ps", "--all"], check=False)
        print(status_output.stdout, file=sys.stderr)

        print(f"=== Compose Logs (last {tail_lines} lines per service) ===", file=sys.stderr)
        logs_output = self._run_compose(
            ["logs", "--no-color", f"--tail={tail_lines}"],
            check=False,
        )
        print(logs_output.stdout, file=sys.stderr)
        if logs_output.stderr:
            print(logs_output.stderr, file=sys.stderr)

    def format_manual_cleanup_command(self) -> str:
        file_arguments = " ".join(f"-f {path}" for path in self._compose_files)
        return (
            f"docker compose -p {self._configuration.compose_project_name} "
            f"{file_arguments} down -v --remove-orphans && "
            f"rm -rf {self._configuration.data_directory}"
        )

    def _run_compose(
        self,
        arguments: list[str],
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        command = [
            "docker",
            "compose",
            "-p",
            self._configuration.compose_project_name,
        ]
        for compose_file in self._compose_files:
            command.extend(["-f", str(compose_file)])
        command.extend(arguments)

        completed = subprocess.run(
            command,
            cwd=str(self._configuration.repository_root),
            env=self._configuration.compose_environment,
            capture_output=True,
            text=True,
            check=False,
        )
        if check and completed.returncode != 0:
            raise StackLifecycleError(
                f"Docker Compose command failed (exit {completed.returncode}): "
                f"{' '.join(arguments)}\nSTDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
            )
        return completed


def _build_compose_file_list(configuration: NodeTestConfiguration) -> list[Path]:
    root = configuration.repository_root
    files: list[Path] = [
        root / "node/docker-compose.yml",
        root / "node/haproxy/docker-compose.yml",
        root / f"apps/{configuration.node_implementation}/docker-compose.yml",
    ]
    if configuration.datum_gateway_enabled:
        files.append(root / "apps/datumgateway/docker-compose.yml")

    files.extend(
        [
            root / "apps/mempool/docker-compose.yml",
            root / "apps/electrs/docker-compose.yml",
        ]
    )
    if configuration.observability_enabled:
        files.append(root / "node/observability/docker-compose.yml")

    files.append(root / "itests/framework/docker-compose.regtest.yml")
    return files


def _parse_compose_ps_json(raw_output: str) -> list[dict[str, object]]:
    if raw_output.startswith("["):
        parsed = json.loads(raw_output)
        return list(parsed)

    records: list[dict[str, object]] = []
    for line in raw_output.splitlines():
        stripped = line.strip()
        if stripped:
            records.append(json.loads(stripped))
    return records
