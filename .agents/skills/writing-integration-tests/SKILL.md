---
name: writing-integration-tests
description: >-
  Design principles and authoring guidelines for writing, modifying, or
  refactoring integration tests under itests/. Use when adding integration tests
  for a new app or evolving the integration test framework.
---

# Writing Integration Tests

Follow these principles when authoring or updating integration tests under `itests/`.
Also follow the `python-coding-standards` skill for Python style and modularity.

## Core Design Principles

1. **Keep Framework & Fixtures Separate from Test Suites**:
   - Place reusable infrastructure, Compose lifecycle, fixtures, and protocol clients in `itests/framework/` (no tests).
   - Place pure test cases in one auto-discovered file per app under `itests/suites/test_<app>.py`, subclassing `BaseIntegrationTestCase`.
   - Adding a new app's tests should only require adding a new `test_<app>.py` file — never editing `itests/run.py` or existing suites.

2. **Test Real Production Configs in Complete Isolation (`regtest`)**:
   - Layer `itests/framework/docker-compose.regtest.yml` onto the real production Compose files and test the locally built `APP_*_VERSION` images.
   - Isolate every run with a dedicated Compose project, temporary `NODE_DATA_DIR`, non-overlapping subnets, ephemeral `127.0.0.1` ports, and test-only credentials. Never touch `~/.bitcoin-node` or mainnet.
   - Preserve production `command:` flags (configure `bitcoind` regtest via temporary `bitcoin.conf` instead of overriding `command:`) so deprecated or invalid CLI flags fail immediately on upgrades.

3. **Keep Every Suite Self-Contained and Order-Independent**:
   - Never share mutable test state across suites or rely on test execution order.
   - Use `self.chain` (`RegtestChainFixture`: `get_tip()`, `broadcast_payment()`, `mine_block()`) so each test generates its own fresh address/payment and can run standalone via `--suite <app>`.

4. **Poll Asynchronous Boundaries; Fail Fast on Crashes**:
   - Cross-service propagation (`bitcoind` -> `electrs` -> `mempool` -> `datumgateway`) is asynchronous — always poll target state with `wait_until()` rather than using `time.sleep()` or assuming immediate consistency (for example, Mempool's `/api/v1/address/*` depends on Electrs indexing, not just `bitcoind`).
   - Fail fast on exited containers during startup and dump Compose status/logs on failure.

5. **Respect Feature Flags and Stay Offline-Safe**:
   - Automatically skip suites for disabled apps (`*_ENABLED != yes`).
   - Disable external network dependencies in test configs (e.g., mining pool remotes, fiat price feeds, GitHub pool updates) and avoid `network_mode: host` (smoke-test `mdns` in an isolated container instead).

## Verification

- Full enabled suite: `make itest`
- Standalone app suite (verifies order independence): `make itest ITEST_ARGS="--suite <app>"`
- Single test filter: `make itest ITEST_ARGS="-k <substring>"`
