import logging
from datetime import datetime
from typing import Optional, Dict, Any
from solders.signature import Signature

from app.database import (
    get_database, 
    Transaction, 
    TokenInfo, 
    DatabaseManager
)
from app.global_bot import GlobalBot


class DatabaseIntegration:
    """Integration layer between trading functions and database"""
    
    def __init__(self):
        self.db = get_database()
        self.global_bot = GlobalBot.get_instance()
    
    async def log_buy_transaction(self, 
                                signature: str,
                                token_mint: str,
                                token_symbol: str,
                                token_name: str,
                                pair_address: str,
                                sol_amount: float,
                                token_amount: float,
                                price: float,
                                slippage: float,
                                priority_fee: float,
                                metadata: Optional[Dict] = None) -> int:
        """Log buy transaction to database"""
        try:
            transaction = Transaction(
                signature=signature,
                token_mint=token_mint,
                token_symbol=token_symbol,
                token_name=token_name,
                pair_address=pair_address,
                transaction_type="buy",
                sol_amount=sol_amount,
                token_amount=token_amount,
                price=price,
                slippage=slippage,
                priority_fee=priority_fee,
                status="pending",
                metadata=str(metadata) if metadata else None
            )
            
            tx_id = self.db.save_transaction(transaction)
            logging.info(f"Buy transaction logged to database: {signature[:8]}...")
            
            # Update token info
            await self._update_token_info(token_mint, token_symbol, token_name, pair_address)
            
            return tx_id
            
        except Exception as e:
            logging.error(f"Failed to log buy transaction: {e}")
            return 0
    
    async def log_sell_transaction(self,
                                 signature: str,
                                 token_mint: str,
                                 token_symbol: str,
                                 token_name: str,
                                 pair_address: str,
                                 sol_amount: float,
                                 token_amount: float,
                                 price: float,
                                 slippage: float,
                                 pnl_percentage: Optional[float] = None,
                                 metadata: Optional[Dict] = None) -> int:
        """Log sell transaction to database"""
        try:
            transaction = Transaction(
                signature=signature,
                token_mint=token_mint,
                token_symbol=token_symbol,
                token_name=token_name,
                pair_address=pair_address,
                transaction_type="sell",
                sol_amount=sol_amount,
                token_amount=token_amount,
                price=price,
                slippage=slippage,
                status="pending",
                pnl_percentage=pnl_percentage,
                metadata=str(metadata) if metadata else None
            )
            
            tx_id = self.db.save_transaction(transaction)
            logging.info(f"Sell transaction logged to database: {signature[:8]}...")
            
            # Update token trading stats
            await self._update_token_trading_stats(token_mint, sol_amount)
            
            return tx_id
            
        except Exception as e:
            logging.error(f"Failed to log sell transaction: {e}")
            return 0
    
    async def confirm_transaction(self, signature: str, success: bool = True):
        """Update transaction status after confirmation"""
        try:
            status = "confirmed" if success else "failed"
            self.db.update_transaction_status(
                signature, 
                status, 
                datetime.now().isoformat()
            )
            
            logging.info(f"Transaction {signature[:8]}... marked as {status}")
            
            # Update daily stats
            self.db.update_daily_stats()
            
        except Exception as e:
            logging.error(f"Failed to confirm transaction: {e}")
    
    async def update_pnl(self, signature: str, pnl_percentage: float, max_pnl: Optional[float] = None):
        """Update PnL for a transaction"""
        try:
            with self.db.get_cursor() as cursor:
                cursor.execute(
                    "UPDATE transactions SET pnl_percentage = ?, max_pnl = ? WHERE signature = ?",
                    (pnl_percentage, max_pnl, signature)
                )
            
            logging.debug(f"Updated PnL for {signature[:8]}...: {pnl_percentage:.2f}%")
            
        except Exception as e:
            logging.error(f"Failed to update PnL: {e}")
    
    async def _update_token_info(self, mint_address: str, symbol: str, name: str, pair_address: str):
        """Update or create token information"""
        try:
            existing_token = self.db.get_token_info(mint_address)
            
            if existing_token:
                # Update last traded time and increment trade count
                with self.db.get_cursor() as cursor:
                    cursor.execute(
                        "UPDATE token_info SET last_traded = ?, total_trades = total_trades + 1 WHERE mint_address = ?",
                        (datetime.now().isoformat(), mint_address)
                    )
            else:
                # Create new token info
                token_info = TokenInfo(
                    mint_address=mint_address,
                    symbol=symbol,
                    name=name,
                    pair_address=pair_address,
                    last_traded=datetime.now().isoformat(),
                    total_trades=1
                )
                self.db.save_token_info(token_info)
                
        except Exception as e:
            logging.error(f"Failed to update token info: {e}")
    
    async def _update_token_trading_stats(self, mint_address: str, sol_volume: float):
        """Update token trading statistics"""
        try:
            with self.db.get_cursor() as cursor:
                cursor.execute(
                    "UPDATE token_info SET total_volume_sol = total_volume_sol + ? WHERE mint_address = ?",
                    (sol_volume, mint_address)
                )
                
        except Exception as e:
            logging.error(f"Failed to update token trading stats: {e}")
    
    def is_token_blacklisted(self, mint_address: str) -> bool:
        """Check if token is blacklisted"""
        return self.db.is_token_blacklisted(mint_address)
    
    async def blacklist_token(self, mint_address: str, reason: str = ""):
        """Add token to blacklist"""
        try:
            self.db.blacklist_token(mint_address, reason)
            logging.warning(f"Token {mint_address} blacklisted: {reason}")
            
            # Send notification
            if self.global_bot.bot:
                await self.global_bot.send_message(
                    f"⚠️ **Token Blacklisted**\n"
                    f"Mint: `{mint_address}`\n"
                    f"Reason: {reason}"
                )
                
        except Exception as e:
            logging.error(f"Failed to blacklist token: {e}")
    
    def get_trading_performance(self, days: int = 7) -> Dict[str, Any]:
        """Get trading performance metrics"""
        try:
            with self.db.get_cursor() as cursor:
                # Get performance for last N days
                cursor.execute("""
                    SELECT 
                        COUNT(*) as total_trades,
                        SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) as successful_trades,
                        SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_trades,
                        SUM(sol_amount) as total_volume,
                        AVG(COALESCE(pnl_percentage, 0)) as avg_pnl,
                        MAX(COALESCE(pnl_percentage, 0)) as max_pnl,
                        MIN(COALESCE(pnl_percentage, 0)) as min_pnl,
                        SUM(CASE WHEN pnl_percentage > 0 THEN 1 ELSE 0 END) as profitable_trades
                    FROM transactions 
                    WHERE created_at >= datetime('now', '-{} days')
                """.format(days))
                
                result = cursor.fetchone()
                if result:
                    performance = dict(result)
                    
                    # Calculate additional metrics
                    if performance['total_trades'] > 0:
                        performance['success_rate'] = (performance['successful_trades'] / performance['total_trades']) * 100
                        performance['profit_rate'] = (performance['profitable_trades'] / performance['total_trades']) * 100
                    else:
                        performance['success_rate'] = 0
                        performance['profit_rate'] = 0
                    
                    return performance
                    
        except Exception as e:
            logging.error(f"Failed to get trading performance: {e}")
        
        return {}
    
    def get_token_performance(self, mint_address: str) -> Dict[str, Any]:
        """Get performance metrics for specific token"""
        try:
            with self.db.get_cursor() as cursor:
                cursor.execute("""
                    SELECT 
                        COUNT(*) as total_trades,
                        SUM(CASE WHEN transaction_type = 'buy' THEN 1 ELSE 0 END) as buy_trades,
                        SUM(CASE WHEN transaction_type = 'sell' THEN 1 ELSE 0 END) as sell_trades,
                        AVG(CASE WHEN transaction_type = 'buy' THEN price ELSE NULL END) as avg_buy_price,
                        AVG(CASE WHEN transaction_type = 'sell' THEN price ELSE NULL END) as avg_sell_price,
                        SUM(sol_amount) as total_volume,
                        AVG(COALESCE(pnl_percentage, 0)) as avg_pnl,
                        MAX(COALESCE(pnl_percentage, 0)) as max_pnl
                    FROM transactions 
                    WHERE token_mint = ?
                """, (mint_address,))
                
                result = cursor.fetchone()
                if result:
                    return dict(result)
                    
        except Exception as e:
            logging.error(f"Failed to get token performance: {e}")
        
        return {}
    
    async def send_daily_report(self):
        """Send daily trading report"""
        try:
            performance = self.get_trading_performance(1)  # Last 24 hours
            
            if performance and performance['total_trades'] > 0:
                report = f"""
📊 **Daily Trading Report**

🔢 **Trades**: {performance['total_trades']}
✅ **Successful**: {performance['successful_trades']} ({performance['success_rate']:.1f}%)
❌ **Failed**: {performance['failed_trades']}
💰 **Total Volume**: {performance['total_volume']:.4f} SOL

📈 **PnL Performance**:
• Average: {performance['avg_pnl']:.2f}%
• Best Trade: {performance['max_pnl']:.2f}%
• Worst Trade: {performance['min_pnl']:.2f}%
• Profitable Trades: {performance['profitable_trades']} ({performance['profit_rate']:.1f}%)

🎯 **Success Rate**: {performance['success_rate']:.1f}%
💎 **Profit Rate**: {performance['profit_rate']:.1f}%
                """
                
                if self.global_bot.bot:
                    await self.global_bot.send_message(report)
                    
        except Exception as e:
            logging.error(f"Failed to send daily report: {e}")
    
    def get_recent_transactions(self, limit: int = 10) -> list:
        """Get recent transactions for display"""
        try:
            return self.db.get_transactions(limit=limit)
        except Exception as e:
            logging.error(f"Failed to get recent transactions: {e}")
            return []
    
    def cleanup_old_data(self, days: int = 30):
        """Clean up old transaction data"""
        try:
            with self.db.get_cursor() as cursor:
                cursor.execute(
                    "DELETE FROM transactions WHERE created_at < datetime('now', '-{} days')".format(days)
                )
                deleted_count = cursor.rowcount
                
            logging.info(f"Cleaned up {deleted_count} old transactions")
            
        except Exception as e:
            logging.error(f"Failed to cleanup old data: {e}")


# Global database integration instance
_db_integration = None


def get_db_integration() -> DatabaseIntegration:
    """Get global database integration instance"""
    global _db_integration
    if _db_integration is None:
        _db_integration = DatabaseIntegration()
    return _db_integration


if __name__ == "__main__":
    # Test database integration
    import asyncio
    
    async def test_integration():
        db_int = DatabaseIntegration()
        
        # Test buy transaction logging
        await db_int.log_buy_transaction(
            signature="test_buy_123",
            token_mint="test_mint_456",
            token_symbol="TEST",
            token_name="Test Token",
            pair_address="test_pair_789",
            sol_amount=0.1,
            token_amount=1000,
            price=0.0001,
            slippage=5.0,
            priority_fee=0.00001
        )
        
        # Test transaction confirmation
        await db_int.confirm_transaction("test_buy_123", success=True)
        
        # Test PnL update
        await db_int.update_pnl("test_buy_123", pnl_percentage=15.5, max_pnl=20.0)
        
        # Test performance metrics
        performance = db_int.get_trading_performance()
        print(f"Trading performance: {performance}")
        
        print("Database integration test completed")
    
    asyncio.run(test_integration())