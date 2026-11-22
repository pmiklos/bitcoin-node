from __future__ import annotations

from dataclasses import dataclass

from itests.framework.clients.bitcoin_rpc_client import BitcoinRpcClient
from itests.framework.clients.electrum_client import (
    script_pub_key_to_scripthash,
)
from itests.framework.polling import wait_until

INITIAL_MINED_BLOCKS = 105
FIXTURE_WALLET_NAME = "integration_wallet"
SATOSHIS_PER_BITCOIN = 100_000_000


class ChainFixtureError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChainTip:
    height: int
    block_hash: str


@dataclass(frozen=True)
class PaymentFixture:
    recipient_address: str
    recipient_scripthash: str
    transaction_id: str
    amount_satoshis: int


@dataclass(frozen=True)
class MinedBlock:
    height: int
    block_hash: str


class RegtestChainFixture:
    def __init__(self, bitcoin_rpc: BitcoinRpcClient) -> None:
        self._bitcoin_rpc = bitcoin_rpc
        self._miner_address: str | None = None

    def bootstrap(self, timeout_seconds: float) -> ChainTip:
        wait_until(
            condition=self._bitcoin_rpc.get_blockchain_info,
            timeout_seconds=timeout_seconds,
            interval_seconds=1.0,
            description="bitcoind JSON-RPC through HAProxy",
        )

        self._bitcoin_rpc.create_wallet(FIXTURE_WALLET_NAME)
        self._miner_address = self._bitcoin_rpc.get_new_address(FIXTURE_WALLET_NAME)
        self._bitcoin_rpc.generate_to_address(INITIAL_MINED_BLOCKS, self._miner_address)

        wait_until(
            condition=self._is_txindex_synced,
            timeout_seconds=timeout_seconds,
            interval_seconds=0.5,
            description="bitcoind txindex to sync regtest blocks",
        )
        return self.get_tip()

    def get_tip(self) -> ChainTip:
        blockchain_info = self._bitcoin_rpc.get_blockchain_info()
        return ChainTip(
            height=int(blockchain_info["blocks"]),
            block_hash=str(blockchain_info["bestblockhash"]),
        )

    def broadcast_payment(self, amount_btc: float = 1.25) -> PaymentFixture:
        recipient_address = self._bitcoin_rpc.get_new_address(FIXTURE_WALLET_NAME)
        address_info = self._bitcoin_rpc.get_address_info(
            recipient_address,
            wallet_name=FIXTURE_WALLET_NAME,
        )
        recipient_scripthash = script_pub_key_to_scripthash(
            str(address_info["scriptPubKey"])
        )
        transaction_id = self._bitcoin_rpc.send_to_address(
            recipient_address,
            amount_btc,
            wallet_name=FIXTURE_WALLET_NAME,
        )
        return PaymentFixture(
            recipient_address=recipient_address,
            recipient_scripthash=recipient_scripthash,
            transaction_id=transaction_id,
            amount_satoshis=int(round(amount_btc * SATOSHIS_PER_BITCOIN)),
        )

    def mine_block(self) -> MinedBlock:
        if self._miner_address is None:
            raise ChainFixtureError(
                "RegtestChainFixture.bootstrap() must be called before mine_block()."
            )

        mined_hashes = self._bitcoin_rpc.generate_to_address(1, self._miner_address)
        tip = self.get_tip()
        return MinedBlock(height=tip.height, block_hash=mined_hashes[0])

    def _is_txindex_synced(self) -> bool:
        index_info = self._bitcoin_rpc.get_index_info()
        txindex = index_info.get("txindex", {})
        return bool(txindex.get("synced")) and int(
            txindex.get("best_block_height", 0)
        ) >= INITIAL_MINED_BLOCKS
