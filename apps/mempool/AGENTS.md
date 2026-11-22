# Mempool (`apps/mempool`)

- **Enable flag**: Always enabled (no `*_ENABLED` toggle).
- **Upstream**: `https://github.com/mempool/mempool.git` (git submodule `apps/mempool/source`).
- **Version format**: `APP_MEMPOOL_VERSION` omits the leading `v` (e.g., `3.3.2`); git tag is `v<VERSION>`. Builds two images: `APP_MEMPOOL_FRONTEND_IMAGE` and `APP_MEMPOOL_BACKEND_IMAGE`.
- **Latest stable tag**: Match `^v[0-9]+\.[0-9]+\.[0-9]+$` (exclude `-alpha`, `-beta`, `-rc`, `-dev`). Sort with `sort -V`.

## Build & Upgrade Quirks

- `Makefile` does **not** update `source/`; manually run `git -C apps/mempool/source fetch --tags origin && git -C apps/mempool/source checkout v<VERSION>`.
- **Stale `docker/init.sh` cache trap**: `Makefile`'s `init` target runs `cmp -s backend/Dockerfile docker/backend/Dockerfile || ./docker/init.sh`. Because generated files inside `source/` (`backend/Dockerfile`, `frontend/nginx.conf`, `frontend/Dockerfile`, `backend/start.sh`, `backend/GeoIP/`, etc.) are gitignored, they persist across `git checkout`. If `docker/backend/Dockerfile` did not change between versions, `init.sh` is skipped and stale files from the previous version are baked into the build. Always run `rm -f apps/mempool/source/backend/Dockerfile` before `make -C apps/mempool` to force a clean `./docker/init.sh`.
- Check upstream `source/docker/` changes against `Makefile` build contexts (`rustgbt`, `backend`, `commitHash`) and `docker-compose.yml` environment variables.
- `mempool-db` pins `mariadb:10.5.8` in both `docker-compose.yml` and `itests/framework/environment.py`. Do not bump MariaDB routinely; if upstream requires a newer MariaDB, update both files in sync and note mainnet database migration steps.
