from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SUITES_DIRECTORY = Path(__file__).resolve().parent / "suites"

if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from itests.framework.chain_fixture import RegtestChainFixture
from itests.framework.clients.bitcoin_rpc_client import BitcoinRpcClient
from itests.framework.clients.http_client import HttpClient
from itests.framework.compose_stack import ComposeStack, StackLifecycleError
from itests.framework.environment import (
    ALL_NODE_IMPLEMENTATIONS,
    NodeTestConfiguration,
    build_test_configuration,
    resolve_enabled_node_implementations,
)
from itests.framework.polling import PollingTimeoutError
from itests.framework.test_case import (
    IntegrationTestRuntime,
    set_active_runtime,
)
from itests.framework.workspace import TemporaryTestWorkspace


class InvalidSuiteSelectionError(ValueError):
    pass


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run end-to-end integration tests for bitcoin-node against an "
            "ephemeral local Bitcoin regtest network."
        )
    )
    parser.add_argument(
        "--node",
        choices=("enabled", "bitcoincore", "bitcoinknots", "all"),
        default="enabled",
        help="Bitcoin node implementation to test (default: only enabled implementations from .envrc/.env).",
    )
    parser.add_argument(
        "--suite",
        action="append",
        default=[],
        dest="suites",
        help="Run only specific suite(s) by app name (for example: --suite mempool --suite electrs).",
    )
    parser.add_argument(
        "-k",
        "--filter",
        default=None,
        dest="test_pattern",
        help="Only run test methods matching this substring pattern.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="Readiness timeout in seconds for each service check (default: 120).",
    )
    parser.add_argument(
        "--skip-mdns",
        action="store_true",
        help="Skip the isolated mDNS container smoke test.",
    )
    parser.add_argument(
        "--keep-on-failure",
        action="store_true",
        help="Keep containers and temporary data directory running if tests fail.",
    )
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="Continue running remaining tests even after an earlier test fails.",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Show compact unittest output instead of one line per test.",
    )
    return parser.parse_args(argv)


def resolve_target_nodes(selection: str) -> tuple[list[str], list[str]]:
    if selection == "enabled":
        return resolve_enabled_node_implementations(REPOSITORY_ROOT)
    if selection == "all":
        return list(ALL_NODE_IMPLEMENTATIONS), []
    return [selection], []


def list_available_suites(suites_directory: Path) -> list[str]:
    return [
        path.stem.removeprefix("test_")
        for path in sorted(suites_directory.glob("test_*.py"))
    ]


def discover_test_suites(
    suites_directory: Path,
    selected_suites: list[str],
    test_pattern: str | None,
) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    if test_pattern:
        loader.testNamePatterns = [f"*{test_pattern}*"]

    if not selected_suites:
        discovered = loader.discover(
            start_dir=str(suites_directory),
            pattern="test_*.py",
            top_level_dir=str(REPOSITORY_ROOT),
        )
        if discovered.countTestCases() == 0:
            raise InvalidSuiteSelectionError(
                f"No tests matched filter '{test_pattern}' in {suites_directory}."
            )
        return discovered

    available = list_available_suites(suites_directory)
    combined_suite = unittest.TestSuite()
    for suite_name in selected_suites:
        normalized = suite_name[:-3] if suite_name.endswith(".py") else suite_name
        module_name = normalized if normalized.startswith("test_") else f"test_{normalized}"
        filename = f"{module_name}.py"
        if not (suites_directory / filename).is_file():
            raise InvalidSuiteSelectionError(
                f"Unknown suite '{suite_name}'. Available suites: {', '.join(available)}"
            )

        discovered = loader.discover(
            start_dir=str(suites_directory),
            pattern=filename,
            top_level_dir=str(REPOSITORY_ROOT),
        )
        combined_suite.addTests(discovered)

    if combined_suite.countTestCases() == 0:
        raise InvalidSuiteSelectionError(
            f"No tests matched filter '{test_pattern}' in selected suite(s)."
        )
    return combined_suite


def build_runtime(
    configuration: NodeTestConfiguration,
    stack: ComposeStack,
    skip_mdns: bool,
) -> IntegrationTestRuntime:
    ports = configuration.allocated_ports
    user_bitcoin_rpc = BitcoinRpcClient(
        host="127.0.0.1",
        port=ports.haproxy_bitcoin_rpc,
        username=configuration.user_rpc_username,
        password=configuration.user_rpc_password,
    )
    mempool_bitcoin_rpc = BitcoinRpcClient(
        host="127.0.0.1",
        port=ports.haproxy_bitcoin_rpc,
        username=configuration.mempool_rpc_username,
        password=configuration.mempool_rpc_password,
    )
    http_client = HttpClient(
        host="127.0.0.1",
        port=ports.haproxy_http,
    )
    chain = RegtestChainFixture(user_bitcoin_rpc)

    return IntegrationTestRuntime(
        configuration=configuration,
        stack=stack,
        chain=chain,
        user_bitcoin_rpc=user_bitcoin_rpc,
        mempool_bitcoin_rpc=mempool_bitcoin_rpc,
        http_client=http_client,
        skip_mdns=skip_mdns,
    )


def run_suite_for_node(
    node_implementation: str,
    suite: unittest.TestSuite,
    timeout_seconds: float,
    skip_mdns: bool,
    keep_on_failure: bool,
    failfast: bool,
    verbosity: int,
) -> bool:
    print(f"\n=== Integration Test Run: {node_implementation} (regtest) ===")
    workspace = TemporaryTestWorkspace(prefix=f"bitcoin-node-test-{node_implementation}")
    data_directory = workspace.create()

    configuration = build_test_configuration(
        repository_root=REPOSITORY_ROOT,
        node_implementation=node_implementation,
        data_directory=data_directory,
        readiness_timeout_seconds=timeout_seconds,
    )
    stack = ComposeStack(configuration)

    tests_passed = False
    try:
        stack.start()
        stack.wait_until_running(timeout_seconds)

        runtime = build_runtime(configuration, stack, skip_mdns)
        runtime.chain.bootstrap(timeout_seconds)
        set_active_runtime(runtime)

        runner = unittest.TextTestRunner(verbosity=verbosity, failfast=failfast)
        result = runner.run(suite)
        tests_passed = result.wasSuccessful()
        if not tests_passed:
            stack.dump_diagnostics()
        return tests_passed
    except (StackLifecycleError, PollingTimeoutError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        stack.dump_diagnostics()
        return False
    finally:
        if tests_passed or not keep_on_failure:
            stack.stop()
            workspace.remove()
        else:
            print(
                "\nKeeping failed test stack alive (--keep-on-failure).\n"
                f"Cleanup command:\n  {stack.format_manual_cleanup_command()}\n",
                file=sys.stderr,
            )


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    target_nodes, skipped_nodes = resolve_target_nodes(arguments.node)

    if skipped_nodes:
        print(f"Skipping disabled node implementation(s): {', '.join(skipped_nodes)}")

    if not target_nodes:
        print(
            "ERROR: No Bitcoin node implementation is enabled "
            "(set APP_BITCOINCORE_ENABLED=yes or APP_BITCOINKNOTS_ENABLED=yes).",
            file=sys.stderr,
        )
        return 1

    try:
        suite = discover_test_suites(
            suites_directory=SUITES_DIRECTORY,
            selected_suites=arguments.suites,
            test_pattern=arguments.test_pattern,
        )
    except InvalidSuiteSelectionError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    verbosity = 1 if arguments.quiet else 2
    all_passed = True
    try:
        for node_implementation in target_nodes:
            passed = run_suite_for_node(
                node_implementation=node_implementation,
                suite=suite,
                timeout_seconds=arguments.timeout,
                skip_mdns=arguments.skip_mdns,
                keep_on_failure=arguments.keep_on_failure,
                failfast=not arguments.keep_going,
                verbosity=verbosity,
            )
            if not passed:
                all_passed = False
    except KeyboardInterrupt:
        print("\nIntegration test run interrupted.", file=sys.stderr)
        return 130

    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
