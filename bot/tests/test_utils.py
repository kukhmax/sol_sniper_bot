import pytest
import unittest.mock as mock
from unittest.mock import MagicMock, patch
from solders.pubkey import Pubkey
from solders.signature import Signature

# Import functions to test
import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.utils import (
    fetch_pool_keys,
    get_token_balance,
    confirm_txn,
    get_pair_address,
    find_data
)
from app.config import client


class TestUtils:
    """Test suite for utility functions"""
    
    def test_find_data_with_dict(self):
        """Test find_data function with dictionary input"""
        test_data = {
            "level1": {
                "level2": {
                    "target_field": "found_value"
                }
            },
            "other_field": "other_value"
        }
        
        result = find_data(test_data, "target_field")
        assert result == "found_value"
        
        # Test field not found
        result = find_data(test_data, "nonexistent_field")
        assert result is None
    
    def test_find_data_with_list(self):
        """Test find_data function with list input"""
        test_data = [
            {"field1": "value1"},
            {"target_field": "found_value"},
            {"field3": "value3"}
        ]
        
        result = find_data(test_data, "target_field")
        assert result == "found_value"
    
    @patch('app.utils.client')
    def test_get_token_balance_success(self, mock_client):
        """Test successful token balance retrieval"""
        # Mock successful response
        mock_response = MagicMock()
        mock_response.value = [MagicMock()]
        mock_response.value[0].account.data = b'\x00' * 165  # Mock account data
        mock_client.get_token_accounts_by_owner.return_value = mock_response
        
        # Mock ACCOUNT_LAYOUT.parse to return expected structure
        with patch('app.utils.ACCOUNT_LAYOUT') as mock_layout:
            mock_layout.parse.return_value = MagicMock(amount=1000000)
            
            result = get_token_balance("So11111111111111111111111111111111111111112")
            assert "balance" in result
    
    @patch('app.utils.client')
    def test_get_token_balance_no_accounts(self, mock_client):
        """Test token balance when no accounts found"""
        mock_response = MagicMock()
        mock_response.value = []
        mock_client.get_token_accounts_by_owner.return_value = mock_response
        
        result = get_token_balance("So11111111111111111111111111111111111111112")
        assert result["balance"] == 0
    
    @patch('app.utils.client')
    def test_confirm_txn_success(self, mock_client):
        """Test successful transaction confirmation"""
        # Create a mock signature
        mock_signature = MagicMock()
        
        # Mock successful confirmation
        mock_response = MagicMock()
        mock_response.value = [MagicMock()]
        mock_response.value[0].confirmation_status = "finalized"
        mock_client.get_signature_statuses.return_value = mock_response
        
        result = confirm_txn(mock_signature, "TEST_TOKEN", max_retries=1)
        assert result is True
    
    @patch('app.utils.client')
    def test_confirm_txn_failure(self, mock_client):
        """Test transaction confirmation failure"""
        mock_signature = MagicMock()
        
        # Mock failed confirmation (no response)
        mock_client.get_signature_statuses.return_value = None
        
        result = confirm_txn(mock_signature, "TEST_TOKEN", max_retries=1, retry_interval=0.1)
        assert result is False
    
    def test_get_pair_address_valid_mint(self):
        """Test pair address generation with valid mint"""
        test_mint = "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr"
        
        with patch('requests.get') as mock_get:
            # Mock successful API response
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "pairs": [{
                    "pairAddress": "test_pair_address"
                }]
            }
            mock_get.return_value = mock_response
            
            result = get_pair_address(test_mint)
            assert result == "test_pair_address"
    
    def test_get_pair_address_api_error(self):
        """Test pair address generation with API error"""
        test_mint = "invalid_mint"
        
        with patch('requests.get') as mock_get:
            # Mock API error
            mock_response = MagicMock()
            mock_response.status_code = 404
            mock_get.return_value = mock_response
            
            result = get_pair_address(test_mint)
            assert result is None
    
    @patch('app.utils.requests.get')
    def test_fetch_pool_keys_success(self, mock_get):
        """Test successful pool keys fetching"""
        test_pair_address = "test_pair_address"
        
        # Mock successful API response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "id": "test_id",
            "baseMint": "base_mint",
            "quoteMint": "quote_mint",
            "lpMint": "lp_mint",
            "baseDecimals": 9,
            "quoteDecimals": 6,
            "lpDecimals": 9,
            "version": 4,
            "programId": "program_id",
            "authority": "authority",
            "openOrders": "open_orders",
            "targetOrders": "target_orders",
            "baseVault": "base_vault",
            "quoteVault": "quote_vault",
            "withdrawQueue": "withdraw_queue",
            "lpVault": "lp_vault",
            "marketVersion": 3,
            "marketProgramId": "market_program_id",
            "marketId": "market_id",
            "marketAuthority": "market_authority",
            "marketBaseVault": "market_base_vault",
            "marketQuoteVault": "market_quote_vault",
            "marketBids": "market_bids",
            "marketAsks": "market_asks",
            "marketEventQueue": "market_event_queue"
        }
        mock_get.return_value = mock_response
        
        result = fetch_pool_keys(test_pair_address)
        assert result is not None
        assert "amm_id" in result
        assert "base_mint" in result
    
    @patch('app.utils.requests.get')
    def test_fetch_pool_keys_api_error(self, mock_get):
        """Test pool keys fetching with API error"""
        test_pair_address = "invalid_pair"
        
        # Mock API error
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_get.return_value = mock_response
        
        result = fetch_pool_keys(test_pair_address)
        assert result is None


if __name__ == "__main__":
    pytest.main([__file__])