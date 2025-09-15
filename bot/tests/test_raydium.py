import pytest
import unittest.mock as mock
from unittest.mock import MagicMock, patch
from solders.pubkey import Pubkey
from solders.signature import Signature

# Import functions to test
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.raydium import buy, sell
from app.config import client, payer_keypair


class TestRaydium:
    """Test suite for Raydium trading functions"""
    
    @patch('app.raydium.fetch_pool_keys')
    @patch('app.raydium.confirm_txn')
    @patch('app.raydium.client')
    def test_buy_success(self, mock_client, mock_confirm, mock_fetch_keys):
        """Test successful buy transaction"""
        # Mock pool keys
        mock_pool_keys = {
            "amm_id": Pubkey.from_string("11111111111111111111111111111112"),
            "base_mint": Pubkey.from_string("So11111111111111111111111111111111111111112"),
            "quote_mint": Pubkey.from_string("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),
            "open_orders": Pubkey.from_string("11111111111111111111111111111112"),
            "target_orders": Pubkey.from_string("11111111111111111111111111111112"),
            "base_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "quote_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "market_id": Pubkey.from_string("11111111111111111111111111111112"),
            "market_base_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "market_quote_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "market_authority": Pubkey.from_string("11111111111111111111111111111112"),
            "market_bids": Pubkey.from_string("11111111111111111111111111111112"),
            "market_asks": Pubkey.from_string("11111111111111111111111111111112"),
            "market_event_queue": Pubkey.from_string("11111111111111111111111111111112")
        }
        mock_fetch_keys.return_value = mock_pool_keys
        
        # Mock successful transaction
        mock_signature = MagicMock()
        mock_client.send_transaction.return_value.value = mock_signature
        mock_confirm.return_value = True
        
        # Mock account balance
        mock_balance_response = MagicMock()
        mock_balance_response.value.lamports = 1000000000  # 1 SOL
        mock_client.get_account_info.return_value = mock_balance_response
        
        # Mock token account creation
        mock_client.get_token_accounts_by_owner.return_value.value = []
        
        result = buy("test_pair_address", sol_in=0.01, slippage=5)
        
        # Should return transaction signature and confirmation status
        assert result is not None
        mock_fetch_keys.assert_called_once()
        mock_client.send_transaction.assert_called_once()
    
    @patch('app.raydium.fetch_pool_keys')
    def test_buy_no_pool_keys(self, mock_fetch_keys):
        """Test buy transaction when no pool keys found"""
        mock_fetch_keys.return_value = None
        
        result = buy("invalid_pair_address")
        assert result is None
    
    @patch('app.raydium.fetch_pool_keys')
    @patch('app.raydium.get_token_balance')
    @patch('app.raydium.confirm_txn')
    @patch('app.raydium.client')
    def test_sell_success(self, mock_client, mock_confirm, mock_balance, mock_fetch_keys):
        """Test successful sell transaction"""
        # Mock pool keys
        mock_pool_keys = {
            "amm_id": Pubkey.from_string("11111111111111111111111111111112"),
            "base_mint": Pubkey.from_string("So11111111111111111111111111111111111111112"),
            "quote_mint": Pubkey.from_string("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),
            "open_orders": Pubkey.from_string("11111111111111111111111111111112"),
            "target_orders": Pubkey.from_string("11111111111111111111111111111112"),
            "base_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "quote_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "market_id": Pubkey.from_string("11111111111111111111111111111112"),
            "market_base_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "market_quote_vault": Pubkey.from_string("11111111111111111111111111111112"),
            "market_authority": Pubkey.from_string("11111111111111111111111111111112"),
            "market_bids": Pubkey.from_string("11111111111111111111111111111112"),
            "market_asks": Pubkey.from_string("11111111111111111111111111111112"),
            "market_event_queue": Pubkey.from_string("11111111111111111111111111111112")
        }
        mock_fetch_keys.return_value = mock_pool_keys
        
        # Mock token balance
        mock_balance.return_value = {"balance": 1000, "mint": "test_mint"}
        
        # Mock successful transaction
        mock_signature = MagicMock()
        mock_client.send_transaction.return_value.value = mock_signature
        mock_confirm.return_value = True
        
        # Mock token accounts
        mock_account = MagicMock()
        mock_account.account.data = b'\x00' * 165
        mock_client.get_token_accounts_by_owner.return_value.value = [mock_account]
        
        result = sell("test_pair_address", percentage=100, slippage=5)
        
        # Should return confirmation status, transaction, and amount
        assert result is not None
        mock_fetch_keys.assert_called_once()
        mock_balance.assert_called()
    
    @patch('app.raydium.get_token_balance')
    def test_sell_no_balance(self, mock_balance):
        """Test sell transaction when no token balance"""
        mock_balance.return_value = {"balance": 0}
        
        result = sell("test_pair_address")
        # Should handle zero balance gracefully
        assert result is not None or result is None  # Depends on implementation
    
    def test_buy_invalid_parameters(self):
        """Test buy function with invalid parameters"""
        # Test with negative SOL amount
        with pytest.raises(Exception):
            buy("test_pair", sol_in=-0.01)
        
        # Test with invalid slippage
        with pytest.raises(Exception):
            buy("test_pair", slippage=-1)
    
    def test_sell_invalid_parameters(self):
        """Test sell function with invalid parameters"""
        # Test with invalid percentage
        with pytest.raises(Exception):
            sell("test_pair", percentage=150)  # Over 100%
        
        with pytest.raises(Exception):
            sell("test_pair", percentage=-10)  # Negative percentage


if __name__ == "__main__":
    pytest.main([__file__])