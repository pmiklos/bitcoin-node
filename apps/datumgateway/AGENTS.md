# DATUM Gateway (`apps/datumgateway`)

- **Enable flag**: `APP_DATUMGATEWAY_ENABLED` (default `yes` in `.envrc`).
- **Upstream**: `https://github.com/OCEAN-xyz/datum_gateway.git` (git submodule `apps/datumgateway/source`).
- **Version format**: `APP_DATUMGATEWAY_VERSION` omits the leading `v` (e.g., `0.5.1beta`); git tag is `v<VERSION>`.
- **Latest stable tag**: Upstream currently tags official releases with a `beta` suffix (e.g., `v0.5.1beta`). Match `^v[0-9]+\.[0-9]+(\.[0-9]+)?(beta)?$` (exclude `rc`, `alpha`, `dev`), sort with `sort -V`, and prefer a non-beta release over beta once upstream publishes GA tags.

## Build & Upgrade Quirks

- `Makefile`'s `checkout` target creates a detached git worktree at `release/<VERSION>` from `source/` without fetching tags or moving `source/` `HEAD`. Manually run `git -C apps/datumgateway/source fetch --tags origin && git -C apps/datumgateway/source checkout v<VERSION>` **before** building.
- `release/` is gitignored; prune stale old-version worktrees when desired (`git -C apps/datumgateway/source worktree list` and `git -C apps/datumgateway/source worktree remove ../release/<OLD_VERSION>`).
- Check upstream `source/doc/example_datum_gateway_config.json` against `data/config/config.json` and `itests/framework/workspace.py` for configuration schema changes.
