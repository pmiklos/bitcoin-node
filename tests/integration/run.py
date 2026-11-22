from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from tests.integration.compose_stack import ComposeStack, StackLifecycleError
from tests.integration.environment import (
    ALL_NODE_IMPLEMENTATIONS,
    build_test_configuration,
    resolve_enabled_node_implementations,
)
from tests.integration.test_node_stack import (
    IntegrationTestContext,
    NodeStackIntegrationTests,
    set_test_context,
)
from tests.integration.workspace import TemporaryTestWorkspace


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


def run_suite_for_node(
    node_implementation: str,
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
        NodeStackIntegrationTests.chain_state = None
        set_test_context(
            IntegrationTestContext(
                configuration=configuration,
                stack=stack,
                skip_mdns=skip_mdns,
            )
        )

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(NodeStackIntegrationTests)
        runner = unittest.TextTestRunner(verbosity=verbosity, failfast=failfast)
        result = runner.run(suite)
        tests_passed = result.wasSuccessful()
        if not tests_passed:
            stack.dump_diagnostics()
        return tests_passed
    except StackLifecycleError as error:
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
    verbosity = 1 if arguments.quiet else 2

    if skipped_nodes:
        print(f"Skipping disabled node implementation(s): {', '.join(skipped_nodes)}")

    if not target_nodes:
        print(
            "ERROR: No Bitcoin node implementation is enabled "
            "(set APP_BITCOINCORE_ENABLED=yes or APP_BITCOINKNOTS_ENABLED=yes).",
            file=sys.stderr,
        )
        return 1

    all_passed = True
    try:
        for node_implementation in target_nodes:
            passed = run_suite_for_node(
                node_implementation=node_implementation,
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
