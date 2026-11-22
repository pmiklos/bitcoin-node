---
name: upgrading-apps
description: >-
  Runbook for upgrading enabled Bitcoin applications under apps/ to their latest
  stable upstream versions, rebuilding their Docker images locally, and verifying
  the stack with regtest integration tests. Use when asked to check for app
  updates, bump app versions, or upgrade enabled apps.
---

# Upgrading Enabled Apps

Follow this runbook to safely upgrade enabled Bitcoin applications under `apps/` to their latest stable upstream versions, rebuild their Docker images, and verify the full stack with `make itest`.

## Scope & Safety Rules

- **In scope**: Enabled applications under `apps/` (`bitcoincore`, `bitcoinknots`, `datumgateway`, `mempool`, `electrs`). Skip any app whose `APP_<NAME>_ENABLED` flag is not `yes`.
- **Out of scope**: Supporting infrastructure (`node/haproxy`, `node/mdns`, and `mempool-db` `mariadb` in `apps/mempool/docker-compose.yml`) unless explicitly requested.
- **Version convention**: Every `APP_*_VERSION` in `.envrc` omits the leading `v` (per-app Makefiles/Dockerfiles prepend `v` when fetching git tags).
- **Never touch live mainnet**: Never run `make up` / `make down` or modify `$NODE_DATA_DIR` (`~/.bitcoin-node`) unless explicitly asked. Verify solely via the isolated `regtest` suite (`make itest`).
- **Preserve rollback images**: Do not delete old Docker images automatically.
- **Git commits**: Do not commit or push unless asked. When committing, prefer one atomic commit per upgraded app (e.g., `upgrade <app> to <version>`).

## Workflow

### 1. Resolve Enabled Apps & Read App Rules

1. Inspect `.envrc` and check whether a local gitignored `.env` exists. Determine effective `APP_*_ENABLED` and `APP_*_VERSION` values by layering `.env` over `.envrc` (matching `direnv` and `itests/framework/environment.py`):
   - `bitcoincore`: enabled iff `APP_BITCOINCORE_ENABLED=yes`
   - `bitcoinknots`: enabled iff `APP_BITCOINKNOTS_ENABLED=yes`
   - `datumgateway`: enabled iff `APP_DATUMGATEWAY_ENABLED=yes`
   - `mempool`, `electrs`: always enabled
2. If `.env` overrides any `APP_*_VERSION` variable, warn the user before proceeding because `.env` shadows `.envrc` during builds and tests.
3. Check `git status` and `git submodule status` to confirm a clean baseline and initialized submodules for enabled apps.
4. Read `apps/<app>/AGENTS.md` for every enabled app to load its upstream repository, stable-tag filter, and build/config quirks.

### 2. Discover Latest Stable Upstream Versions

1. For each enabled app, fetch or query upstream tags without modifying working trees yet:
   - Submodule apps (`bitcoincore`, `bitcoinknots`, `datumgateway`, `mempool`): `git -C apps/<app>/source fetch --tags origin`
   - Non-submodule apps (`electrs`): `git ls-remote --tags --refs https://github.com/romanz/electrs.git`
2. Filter tags using each app's stable-tag pattern in `apps/<app>/AGENTS.md` and sort with `sort -V` (never by date, since multi-branch repos release older maintenance lines after newer majors).
3. Summarize `Current -> Latest` and bump type (`up-to-date` / `patch` / `minor` / `major`) for each enabled app, plus which disabled apps are skipped. If all enabled apps are already at their latest stable version, report that and stop.
4. Review upstream release notes/changelogs for deprecated CLI flags, config schema changes, build toolchain bumps, or mainnet data migration steps. Pause for user confirmation before applying **major** version jumps or breaking changes unless already authorized.

### 3. Apply Per-App Upgrades

For each outdated enabled app, follow its `apps/<app>/AGENTS.md`:

1. Update `APP_<APP>_VERSION` (and `APP_BITCOINKNOTS_BRANCH` on Knots major jumps) in `.envrc`.
2. Sync the git submodule pointer (`git -C apps/<app>/source checkout v<VERSION>`) for submodule-backed apps.
3. Apply any app-specific Dockerfile, Compose, or pre-build steps documented in `apps/<app>/AGENTS.md` (for example, `rm -f apps/mempool/source/backend/Dockerfile` before building `mempool` so `./docker/init.sh` refreshes cleanly).

### 4. Reload Environment & Build Docker Images

Non-interactive shells do not auto-load `.envrc`, and interactive shells may retain stale exported `APP_*` variables that override `.envrc` in both `make` and `itests/framework/environment.py`. Always reload via `direnv`:

```bash
direnv allow
direnv exec . env | grep -E '^(APP_|NODE_)' | sort
```

Confirm the printed `APP_*_VERSION` and `APP_*_IMAGE` values match the newly updated versions, then build **only** the upgraded enabled apps (avoid blindly running `make all` or `make -C apps` when unchanged apps would rebuild unnecessarily):

```bash
direnv exec . make -C apps/<app>
```

Verify prerequisite `node/` images (`NODE_HAPROXY_IMAGE`, and `NODE_MDNS_IMAGE` if `NODE_MDNS_ENABLED=yes`) exist locally (`docker image inspect`); run `direnv exec . make -C node` only if missing. Then confirm every upgraded app's `APP_*_IMAGE` (including both `APP_MEMPOOL_FRONTEND_IMAGE` and `APP_MEMPOOL_BACKEND_IMAGE` for `mempool`) exists via `docker image inspect`.

### 5. Verify with Regtest Integration Tests

Run the full enabled integration test suite inside the refreshed environment:

```bash
direnv exec . make itest
```

Confirm:
- Disabled node implementations are skipped.
- `StackHealthIntegrationTests` verifies every running container uses the newly built image tag.
- All suites pass with exit code `0`.

If a test fails:
1. Re-run the failing suite with containers kept alive for inspection:
   ```bash
   direnv exec . make itest ITEST_ARGS="--suite <app> --keep-on-failure"
   ```
2. Fix the root cause (CLI flags, config, Dockerfile dependencies, or test assertions — following `writing-integration-tests` and `python-coding-standards` when modifying `itests/`).
3. Run the printed cleanup command for the kept stack, rebuild the affected image, and re-run the full `direnv exec . make itest`.

### 6. Hygiene & Final Report

1. Inspect `git status` and `git diff` to verify only intended files and submodule pointers changed (optionally prune stale worktrees in `apps/datumgateway/release/`).
2. Report:
   - Upgraded apps (`old -> new`) and built Docker image tags.
   - Disabled apps skipped.
   - Integration test results.
   - Any manual mainnet migration notes the user should review before running `make down && make up`.
