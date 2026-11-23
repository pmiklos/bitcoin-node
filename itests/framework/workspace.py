from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

# DATUM Gateway's Bech32 decoder only recognizes 'bc' and 'tb' prefixes (not 'bcrt'),
# so we use the standard BIP-173 'tb1' test vector which decodes to a valid P2WPKH script.
DATUM_REGTEST_PAYOUT_ADDRESS = "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx"
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
OBSERVABILITY_CONFIG_SOURCE = REPOSITORY_ROOT / "node/observability/data/config"

DATA_SUBDIRECTORIES = (
    Path("bitcoind/data/bitcoin"),
    Path("datumgateway/data/config"),
    Path("electrs/data/db"),
    Path("mempool/data/backend"),
    Path("mempool/data/mysql"),
    Path("observability/data/grafana"),
    Path("observability/data/vector"),
    Path("observability/data/victorialogs"),
    Path("observability/data/victoriametrics"),
)


class TemporaryTestWorkspace:
    def __init__(self, prefix: str) -> None:
        self._prefix = prefix
        self._root_directory: Path | None = None

    @property
    def root_directory(self) -> Path:
        if self._root_directory is None:
            raise RuntimeError("Workspace has not been created yet.")
        return self._root_directory

    def create(self) -> Path:
        created_path = Path(tempfile.mkdtemp(prefix=f"{self._prefix}-"))
        os.chmod(created_path, 0o755)
        self._root_directory = created_path

        for relative_directory in DATA_SUBDIRECTORIES:
            full_directory = created_path / relative_directory
            full_directory.mkdir(parents=True, exist_ok=True)
            _make_tree_accessible(created_path, full_directory)

        self._write_bitcoin_configuration(created_path)
        self._write_datum_gateway_configuration(created_path)
        self._copy_observability_configuration(created_path)
        return created_path

    def remove(self) -> None:
        if self._root_directory is not None and self._root_directory.exists():
            shutil.rmtree(self._root_directory, ignore_errors=True)
            self._root_directory = None

    def _write_bitcoin_configuration(self, root_directory: Path) -> None:
        # Placed in bitcoin.conf instead of overriding Compose 'command' so the
        # production CLI flags in apps/bitcoincore and apps/bitcoinknots are exercised as-is.
        bitcoin_conf_content = "\n".join(
            [
                "chain=regtest",
                "fallbackfee=0.0001",
                "",
                "[regtest]",
                "rpcport=8332",
                "",
            ]
        )
        config_path = root_directory / "bitcoind/data/bitcoin/bitcoin.conf"
        config_path.write_text(bitcoin_conf_content, encoding="utf-8")
        os.chmod(config_path, 0o644)

    def _write_datum_gateway_configuration(self, root_directory: Path) -> None:
        datum_config = {
            "bitcoind": {
                "rpccookiefile": "/var/run/bitcoin/regtest/.cookie",
                "rpcurl": "http://bitcoind.bitcoin.local:8332",
                "work_update_seconds": 5,
                "notify_fallback": True,
            },
            "mining": {
                "pool_address": DATUM_REGTEST_PAYOUT_ADDRESS,
                "coinbase_tag_secondary": "IntegrationTest",
            },
            "datum": {
                "pool_host": "",
                "pooled_mining_only": False,
            },
            "api": {
                "admin_password": "integration-test-password",
                "listen_port": 7152,
                "modify_conf": False,
                "allow_insecure_auth": True,
            },
        }
        config_path = root_directory / "datumgateway/data/config/config.json"
        config_path.write_text(json.dumps(datum_config, indent=4) + "\n", encoding="utf-8")
        os.chmod(config_path, 0o644)

    def _copy_observability_configuration(self, root_directory: Path) -> None:
        destination = root_directory / "observability/data/config"
        shutil.copytree(OBSERVABILITY_CONFIG_SOURCE, destination)
        _make_config_tree_readable(destination)


def _make_config_tree_readable(directory: Path) -> None:
    os.chmod(directory, 0o755)
    for path in directory.rglob("*"):
        os.chmod(path, 0o755 if path.is_dir() else 0o644)


def _make_tree_accessible(root_directory: Path, leaf_directory: Path) -> None:
    current = leaf_directory
    os.chmod(current, 0o777)
    while current != root_directory:
        current = current.parent
        os.chmod(current, 0o755)
