from __future__ import annotations

from itests.framework.chain_fixture import INITIAL_MINED_BLOCKS
from itests.framework.test_case import BaseIntegrationTestCase


class BitcoindIntegrationTests(BaseIntegrationTestCase):
    def test_rpc_authentication_and_regtest_chain_info(self) -> None:
        user_chain_info = self.user_bitcoin_rpc.get_blockchain_info()
        self.assertEqual(user_chain_info["chain"], "regtest")
        self.assertFalse(user_chain_info["initialblockdownload"])
        self.assertGreaterEqual(int(user_chain_info["blocks"]), INITIAL_MINED_BLOCKS)

        mempool_chain_info = self.mempool_bitcoin_rpc.get_blockchain_info()
        self.assertEqual(mempool_chain_info["chain"], "regtest")

        network_info = self.user_bitcoin_rpc.get_network_info()
        self.assert_bitcoin_subversion_matches(str(network_info["subversion"]))

    def test_transaction_index_is_synced(self) -> None:
        tip = self.chain.get_tip()
        index_info = self.user_bitcoin_rpc.get_index_info()
        transaction_index = index_info.get("txindex", {})

        self.assertTrue(transaction_index.get("synced"))
        self.assertGreaterEqual(int(transaction_index.get("best_block_height", 0)), tip.height)

    def test_get_block_template_tracks_current_tip(self) -> None:
        tip = self.chain.get_tip()
        block_template = self.user_bitcoin_rpc.get_block_template()

        self.assertEqual(int(block_template["height"]), tip.height + 1)
        self.assertEqual(block_template["previousblockhash"], tip.block_hash)
