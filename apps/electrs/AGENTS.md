# Electrs (`apps/electrs`)

- **Enable flag**: Always enabled (no `*_ENABLED` toggle).
- **Upstream**: `https://github.com/romanz/electrs.git` (no git submodule; cloned directly inside `apps/electrs/Dockerfile`).
- **Version format**: `APP_ELECTRS_VERSION` omits the leading `v` (e.g., `0.12.0`); `Dockerfile` clones tag `v$VERSION`.
- **Latest stable tag**: Query via `git ls-remote --tags --refs https://github.com/romanz/electrs.git` and match `^v[0-9]+\.[0-9]+\.[0-9]+$` (exclude `-rc`, `-beta`, `-alpha`). Sort with `sort -V`.

## Build & Upgrade Quirks

- Update the default `ARG VERSION` in `Dockerfile` to match `.envrc`.
- Check upstream `Cargo.toml` (`rust-version` / MSRV) and native build/runtime dependencies against `FROM rust:...` and `FROM debian:...` in `Dockerfile`.
- Check upstream release notes for changed `ELECTRS_*` environment variables in `docker-compose.yml` or required `bitcoind` flags (e.g., `-rest=1`, `-rpcmaxconnections`).
