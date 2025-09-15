import pytest
import unittest.mock as mock
from unittest.mock import MagicMock, patch
from solders.pubkey import Pubkey
from solders.signature import Signature
import base58

# Import functions to test
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.track_pnl import RaydiumPnLTracker


class TestRaydiumPnLTracker:
    """Test suite for RaydiumPnLTracker class"""
    
    def setup_method(self):
        """Setup test fixtures"""
        self.pool_id = Pubkey.from_string("J6TqXv7aKViW9ksWh7p9fAPfGxuKASnEJnm6RZyNfVSN")
        self.from_token = "So11111111111111111111111111111111111111112"  # SOL
        self.to_token = "GEWtemSg3rXSXZikMStCjq67vEqxTSiNfnL7cTfpump"  # Test token
        self.tracker = RaydiumPnLTracker(
            self.pool_id, 
            self.from_token, 
            self.to_token, 
            0.1
        )
    
    @patch('app.track_pnl.Client')
    def test_tracker_initialization(self, mock_client):
        """Test tracker initialization"""
        tracker = RaydiumPnLTracker(
            self.pool_id,
            self.from_token,
            self.to_token,
            0.05
        )
        
        assert tracker.pool_id == self.pool_id
        assert tracker.from_token == self.from_token
        assert tracker.to_token == self.to_token
        assert tracker.amount == 0.05
        mock_client.assert_called_once()
    
    @patch.object(RaydiumPnLTracker, 'get_current_price')
    def test_get_price_for_current_transaction_success(self, mock_get_price):
        """Test successful price retrieval for current transaction"""
        # Mock signatures response
        mock_signature = MagicMock()
        mock_signature.signature = "test_signature"
        
        mock_signatures_response = MagicMock()
        mock_signatures_response.value = [mock_signature]
        
        self.tracker.client.get_signatures_for_address.return_value = mock_signatures_response
        
        # Mock get_current_price return
        mock_get_price.return_value = (0.000001, 1000, 0.005, 0.0001)
        
        result = self.tracker.get_price_for_current_transaction()
        
        assert result == 0.000001
        self.tracker.client.get_signatures_for_address.assert_called_once_with(self.pool_id)
        mock_get_price.assert_called_once_with("test_signature")
    
    def test_get_price_for_current_transaction_no_signatures(self):
        """Test price retrieval when no signatures found"""
        # Mock empty signatures response
        mock_signatures_response = MagicMock()
        mock_signatures_response.value = []
        
        self.tracker.client.get_signatures_for_address.return_value = mock_signatures_response
        
        result = self.tracker.get_price_for_current_transaction()
        
        assert result is None
    
    def test_get_price_for_current_transaction_exception(self):
        """Test price retrieval with exception"""
        # Mock exception
        self.tracker.client.get_signatures_for_address.side_effect = Exception("RPC Error")
        
        result = self.tracker.get_price_for_current_transaction()
        
        assert result is None
    
    def test_get_current_price_success(self):
        """Test successful current price calculation"""
        # Create test signature
        test_signature = Signature(base58.b58decode("4WoqGuLaBjGWYABD2fF1xQXAduEp7KWsZqFYrU4aehpBJ5PCz6Koeo3vErceLe3UzrTDk3dqbKgFE2rhkNeTDn6v"))
        
        # Mock transaction response
        mock_transaction = MagicMock()
        mock_meta = MagicMock()
        
        # Mock balance changes
        mock_meta.pre_balances = [1000000000, 0]  # 1 SOL, 0 tokens
        mock_meta.post_balances = [995000000, 0]   # 0.995 SOL after fees
        
        # Mock token balance changes
        mock_pre_token = MagicMock()
        mock_pre_token.account_index = 1
        mock_pre_token.ui_token_amount.ui_amount_string = "0"
        mock_pre_token.ui_token_amount.decimals = 9
        mock_pre_token.mint = self.to_token
        
        mock_post_token = MagicMock()
        mock_post_token.account_index = 1
        mock_post_token.ui_token_amount.ui_amount_string = "1000000"
        mock_post_token.ui_token_amount.decimals = 9
        mock_post_token.mint = self.to_token
        
        mock_pre_sol = MagicMock()
        mock_pre_sol.account_index = 0
        mock_pre_sol.ui_token_amount.ui_amount_string = "1.0"
        mock_pre_sol.ui_token_amount.decimals = 9
        mock_pre_sol.mint = self.from_token
        
        mock_post_sol = MagicMock()
        mock_post_sol.account_index = 0
        mock_post_sol.ui_token_amount.ui_amount_string = "0.995"
        mock_post_sol.ui_token_amount.decimals = 9
        mock_post_sol.mint = self.from_token
        
        mock_meta.pre_token_balances = [mock_pre_token, mock_pre_sol]
        mock_meta.post_token_balances = [mock_post_token, mock_post_sol]
        
        mock_transaction.meta = mock_meta
        
        mock_response = MagicMock()
        mock_response.value.transaction = mock_transaction
        
        self.tracker.client.get_transaction.return_value = mock_response
        
        result = self.tracker.get_current_price(test_signature)
        
        assert result is not None
        price, bought_amount, cost = result
        assert isinstance(price, (int, float))
        assert isinstance(bought_amount, (int, float))
        assert isinstance(cost, (int, float))
    
    def test_get_current_price_no_transaction(self):
        """Test current price calculation when no transaction found"""
        test_signature = Signature(base58.b58decode("4WoqGuLaBjGWYABD2fF1xQXAduEp7KWsZqFYrU4aehpBJ5PCz6Koeo3vErceLe3UzrTDk3dqbKgFE2rhkNeTDn6v"))
        
        # Mock no transaction response
        self.tracker.client.get_transaction.return_value = None
        
        result = self.tracker.get_current_price(test_signature)
        
        assert result == (None, 0, 0)
    
    def test_get_current_price_exception(self):
        """Test current price calculation with exception"""
        test_signature = Signature(base58.b58decode("4WoqGuLaBjGWYABD2fF1xQXAduEp7KWsZqFYrU4aehpBJ5PCz6Koeo3vErceLe3UzrTDk3dqbKgFE2rhkNeTDn6v"))
        
        # Mock exception
        self.tracker.client.get_transaction.side_effect = Exception("RPC Error")
        
        result = self.tracker.get_current_price(test_signature)
        
        assert result == (None, 0, 0)
    
    def test_zero_division_in_price_calculation(self):
        """Test handling of zero division in price calculation"""
        test_signature = Signature(base58.b58decode("4WoqGuLaBjGWYABD2fF1xQXAduEp7KWsZqFYrU4aehpBJ5PCz6Koeo3vErceLe3UzrTDk3dqbKgFE2rhkNeTDn6v"))
        
        # Mock transaction with zero token amount (should cause division by zero)
        mock_transaction = MagicMock()
        mock_meta = MagicMock()
        
        mock_meta.pre_balances = [1000000000]
        mock_meta.post_balances = [995000000]
        
        # Mock zero token change
        mock_pre_token = MagicMock()
        mock_pre_token.account_index = 1
        mock_pre_token.ui_token_amount.ui_amount_string = "0"
        mock_pre_token.ui_token_amount.decimals = 9
        mock_pre_token.mint = self.to_token
        
        mock_post_token = MagicMock()
        mock_post_token.account_index = 1
        mock_post_token.ui_token_amount.ui_amount_string = "0"  # No change
        mock_post_token.ui_token_amount.decimals = 9
        mock_post_token.mint = self.to_token
        
        mock_meta.pre_token_balances = [mock_pre_token]
        mock_meta.post_token_balances = [mock_post_token]
        
        mock_transaction.meta = mock_meta
        
        mock_response = MagicMock()
        mock_response.value.transaction = mock_transaction
        
        self.tracker.client.get_transaction.return_value = mock_response
        
        result = self.tracker.get_current_price(test_signature)
        
        # Should handle zero division gracefully
        assert result is not None
        price, bought_amount, cost = result
        assert price == 0  # Should be 0 due to zero division handling


if __name__ == "__main__":
    pytest.main([__file__])