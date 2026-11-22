# Bitcoin Core (`apps/bitcoincore`)

- **Enable flag**: `APP_BITCOINCORE_ENABLED` (mutually exclusive with `bitcoinknots` in production `make up`).
- **Upstream**: `https://github.com/bitcoin/bitcoin.git` (git submodule `apps/bitcoincore/source`).
- **Version format**: `APP_BITCOINCORE_VERSION` omits the leading `v` (e.g., `32.1`); git tag is `v<VERSION>`.
- **Latest stable tag**: Match `^v[0-9]+\.[0-9]+(\.[0-9]+)?$` (exclude `rc`). Sort with `sort -V`, never by date (`bitcoin/bitcoin` maintains multiple major branches concurrently).

## Build & Upgrade Quirks

- `Makefile`'s `checkout` target automatically fetches tags and checks out `v$(APP_BITCOINCORE_VERSION)` in `source/`.
- **Minor/patch bump**: Update the default `ARG VERSION` in `docker/<MAJOR>.x/Dockerfile` to stay aligned with `.envrc`.
- **Major bump**: `APP_BITCOINCORE_DOCKER` resolves to `docker/${APP_BITCOINCORE_VERSION%%.*}.x`. Create `docker/<NEW_MAJOR>.x/Dockerfile` and verify CMake flags and Alpine build/runtime packages against upstream `doc/build-unix.md`.
- Check upstream release notes for deprecated or removed `bitcoind` CLI flags used in `docker-compose.yml` (`-listen`, `-txindex`, `-prune`, `-rest`, `-rpcmaxconnections`, `-rpcbind`, `-rpcallowip`, `-rpcauth`).
