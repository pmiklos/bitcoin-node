# Bitcoin Knots (`apps/bitcoinknots`)

- **Enable flag**: `APP_BITCOINKNOTS_ENABLED` (default `no` in `.envrc`; mutually exclusive with `bitcoincore` in production `make up`).
- **Upstream**: `https://github.com/bitcoinknots/bitcoin.git` (git submodule `apps/bitcoinknots/source`) and release tarballs at `https://bitcoinknots.org/files/<MAJOR>.x/<VERSION>/`.
- **Version format**: `APP_BITCOINKNOTS_VERSION` omits the leading `v` (e.g., `29.4.knots20260508`); git tag is `v<VERSION>`. `APP_BITCOINKNOTS_BRANCH` tracks the major line (e.g., `29.x-knots`).
- **Latest stable tag**: Match `^v[0-9]+\.[0-9]+(\.[0-9]+)?\.knots[0-9]{8}$` (exclude `rc` and `-release-notes`). Sort with `sort -V`.

## Build & Upgrade Quirks

- `Makefile` does **not** update `source/`; manually fetch tags and check out `v<VERSION>` in `apps/bitcoinknots/source` so the submodule pointer stays in sync.
- `docker/<BRANCH>/Dockerfile` downloads and GPG-verifies the official release tarball from `bitcoinknots.org` (it does not compile from `source/`).
- **Minor/patch bump**: Update the default `ARG VERSION` in `docker/<BRANCH>/Dockerfile`.
- **Major bump**: Update `APP_BITCOINKNOTS_BRANCH` in `.envrc`, create `docker/<NEW_MAJOR>.x-knots/Dockerfile`, and update the `https://bitcoinknots.org/files/<MAJOR>.x/` download URLs inside it.
- If GPG signature verification fails because of new signers, refresh `ENV KEYS` in the Dockerfile using `docker/list-builder-keys.sh`.
- Verify `-DRDTS_CONSENT` (`APP_BITCOINKNOTS_RDTS_CONSENT`), BerkeleyDB/CMake flags, and `docker-compose.yml` `bitcoind` CLI flags against release notes.
