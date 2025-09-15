import asyncio
import json
from typing import Dict, Any, Optional, List
from datetime import datetime
from aiohttp import web
from aiohttp.web import Request, Response, json_response
from dataclasses import dataclass, asdict

from services.base_service import BaseService
from app.enhanced_logging import get_enhanced_logger
from app.database_integration import get_db_integration
from app.config_manager import get_config_manager
from app.rpc_optimization import get_optimized_rpc_client
from app.raydium import buy, sell
from app.utils import get_token_balance, fetch_pool_keys
from app.track_pnl import RaydiumPnLTracker


@dataclass
class TradeRequest:
    """Trade request data structure"""
    action: str  # 'buy' or 'sell'
    token_mint: str
    token_symbol: str
    token_name: str
    pair_address: str
    amount: float
    slippage: Optional[float] = None
    priority_fee: Optional[float] = None
    percentage: Optional[int] = None  # For sell orders
    
    def validate(self) -> bool:
        """Validate trade request"""
        if self.action not in ['buy', 'sell']:
            return False
        if not self.token_mint or not self.pair_address:
            return False
        if self.action == 'buy' and self.amount <= 0:
            return False
        if self.action == 'sell' and (not self.percentage or self.percentage <= 0 or self.percentage > 100):
            return False
        return True


@dataclass
class TradeResult:
    """Trade result data structure"""
    success: bool
    transaction_signature: Optional[str] = None
    error_message: Optional[str] = None
    token_amount: Optional[float] = None
    sol_amount: Optional[float] = None
    price: Optional[float] = None
    timestamp: Optional[str] = None


class TradingService(BaseService):
    """Microservice for handling trading operations"""
    
    def __init__(self, port: int = 8081):
        super().__init__("trading_service", port)
        self.app = web.Application()
        self.db_integration = get_db_integration()
        self.rpc_client = get_optimized_rpc_client()
        
        # Trading state
        self.active_trades: Dict[str, Dict[str, Any]] = {}
        self.trade_queue: List[TradeRequest] = []
        self.processing_trade = False
        
        # Performance metrics
        self.trade_metrics = {
            'total_trades': 0,
            'successful_trades': 0,
            'failed_trades': 0,
            'total_volume_sol': 0.0,
            'avg_execution_time': 0.0,
            'last_trade_time': None
        }
        
        self._setup_routes()
    
    def _setup_routes(self):
        """Setup trading service routes"""
        # Health check
        self.app.router.add_get('/health', self.health_endpoint)
        
        # Trading endpoints
        self.app.router.add_post('/trade', self.execute_trade)
        self.app.router.add_post('/buy', self.buy_token)
        self.app.router.add_post('/sell', self.sell_token)
        
        # Trade management
        self.app.router.add_get('/trades/active', self.get_active_trades)
        self.app.router.add_get('/trades/history', self.get_trade_history)
        self.app.router.add_get('/trades/{signature}', self.get_trade_status)
        
        # Portfolio
        self.app.router.add_get('/portfolio', self.get_portfolio)
        self.app.router.add_get('/balance', self.get_balance)
        
        # Metrics
        self.app.router.add_get('/metrics', self.get_trading_metrics)
    
    async def initialize(self):
        """Initialize trading service"""
        # Start trade processing loop
        asyncio.create_task(self._trade_processing_loop())
        
        # Start PnL tracking loop
        asyncio.create_task(self._pnl_tracking_loop())
        
        self.logger.info("Trading service initialized")
    
    async def run(self):
        """Run trading service HTTP server"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        
        self.logger.info(f"Trading service running on port {self.port}")
        
        # Keep running
        while self.is_running:
            await asyncio.sleep(1)
        
        await runner.cleanup()
    
    async def shutdown(self):
        """Shutdown trading service"""
        # Cancel any pending trades
        self.trade_queue.clear()
        self.logger.info("Trading service shutdown complete")
    
    async def process_request(self, request_data: Dict[str, Any]) -> Any:
        """Process trading service request"""
        action = request_data.get('action')
        
        if action == 'trade':
            trade_request = TradeRequest(**request_data)
            return await self._execute_trade_internal(trade_request)
        elif action == 'get_portfolio':
            return await self._get_portfolio_internal()
        elif action == 'get_balance':
            return await self._get_balance_internal()
        else:
            raise ValueError(f"Unknown action: {action}")
    
    # HTTP Route handlers
    async def health_endpoint(self, request: Request) -> Response:
        """Health check endpoint"""
        health_data = await self.health_check()
        return json_response(health_data)
    
    async def execute_trade(self, request: Request) -> Response:
        """Execute trade endpoint"""
        try:
            data = await request.json()
            trade_request = TradeRequest(**data)
            
            if not trade_request.validate():
                return json_response({'error': 'Invalid trade request'}, status=400)
            
            result = await self._execute_trade_internal(trade_request)
            return json_response(asdict(result))
            
        except Exception as e:
            self.logger.error(f"Trade execution failed: {e}", exc_info=True)
            return json_response({'error': str(e)}, status=500)
    
    async def buy_token(self, request: Request) -> Response:
        """Buy token endpoint"""
        try:
            data = await request.json()
            
            trade_request = TradeRequest(
                action='buy',
                token_mint=data['token_mint'],
                token_symbol=data.get('token_symbol', ''),
                token_name=data.get('token_name', ''),
                pair_address=data['pair_address'],
                amount=data['amount'],
                slippage=data.get('slippage'),
                priority_fee=data.get('priority_fee')
            )
            
            result = await self._execute_trade_internal(trade_request)
            return json_response(asdict(result))
            
        except Exception as e:
            self.logger.error(f"Buy token failed: {e}", exc_info=True)
            return json_response({'error': str(e)}, status=500)
    
    async def sell_token(self, request: Request) -> Response:
        """Sell token endpoint"""
        try:
            data = await request.json()
            
            trade_request = TradeRequest(
                action='sell',
                token_mint=data['token_mint'],
                token_symbol=data.get('token_symbol', ''),
                token_name=data.get('token_name', ''),
                pair_address=data['pair_address'],
                amount=0,  # Not used for sell
                percentage=data.get('percentage', 100),
                slippage=data.get('slippage')
            )
            
            result = await self._execute_trade_internal(trade_request)
            return json_response(asdict(result))
            
        except Exception as e:
            self.logger.error(f"Sell token failed: {e}", exc_info=True)
            return json_response({'error': str(e)}, status=500)
    
    async def get_active_trades(self, request: Request) -> Response:
        """Get active trades"""
        return json_response({
            'active_trades': self.active_trades,
            'queue_length': len(self.trade_queue)
        })
    
    async def get_trade_history(self, request: Request) -> Response:
        """Get trade history"""
        try:
            limit = int(request.query.get('limit', 50))
            transactions = self.db_integration.get_recent_transactions(limit)
            
            return json_response({
                'transactions': [asdict(tx) for tx in transactions],
                'total': len(transactions)
            })
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_trade_status(self, request: Request) -> Response:
        """Get trade status by signature"""
        signature = request.match_info['signature']
        
        try:
            # Check active trades first
            if signature in self.active_trades:
                return json_response(self.active_trades[signature])
            
            # Check database
            transaction = self.db_integration.db.get_transaction(signature)
            if transaction:
                return json_response(asdict(transaction))
            
            return json_response({'error': 'Trade not found'}, status=404)
            
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_portfolio(self, request: Request) -> Response:
        """Get portfolio endpoint"""
        try:
            portfolio = await self._get_portfolio_internal()
            return json_response(portfolio)
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_balance(self, request: Request) -> Response:
        """Get balance endpoint"""
        try:
            balance = await self._get_balance_internal()
            return json_response(balance)
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_trading_metrics(self, request: Request) -> Response:
        """Get trading metrics"""
        return json_response({
            'metrics': self.trade_metrics,
            'service_metrics': self.get_metrics()
        })
    
    # Internal methods
    async def _execute_trade_internal(self, trade_request: TradeRequest) -> TradeResult:
        """Execute trade internally"""
        start_time = datetime.now()
        
        try:
            with self.logger.trading_context(
                trade_request.token_symbol, 
                trade_request.pair_address, 
                trade_request.action
            ):
                self.logger.log_transaction_start(
                    trade_request.action,
                    trade_request.token_symbol,
                    trade_request.pair_address,
                    trade_request.amount
                )
                
                # Get configuration
                config = get_config_manager()
                slippage = trade_request.slippage or config.get('trading.slippage', 10)
                priority_fee = trade_request.priority_fee or config.get('trading.priority_fee', 0.00005)
                
                # Execute trade
                if trade_request.action == 'buy':
                    result = await self._execute_buy(trade_request, slippage, priority_fee)
                else:
                    result = await self._execute_sell(trade_request, slippage)
                
                # Update metrics
                execution_time = (datetime.now() - start_time).total_seconds()
                self._update_trade_metrics(result.success, trade_request.amount, execution_time)
                
                if result.success:
                    self.logger.log_transaction_success(
                        trade_request.action,
                        trade_request.token_symbol,
                        result.transaction_signature
                    )
                else:
                    self.logger.error(f"Trade failed: {result.error_message}")
                
                return result
        
        except Exception as e:
            execution_time = (datetime.now() - start_time).total_seconds()
            self._update_trade_metrics(False, trade_request.amount, execution_time)
            
            self.logger.log_transaction_error(
                trade_request.action,
                trade_request.token_symbol,
                e
            )
            
            return TradeResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def _execute_buy(self, trade_request: TradeRequest, slippage: float, priority_fee: float) -> TradeResult:
        """Execute buy order"""
        try:
            # Get pool keys
            pool_keys = fetch_pool_keys(trade_request.pair_address)
            if not pool_keys:
                return TradeResult(
                    success=False,
                    error_message="Pool keys not found",
                    timestamp=datetime.now().isoformat()
                )
            
            # Execute buy
            signature, confirmed = buy(
                trade_request.pair_address,
                pool_keys,
                trade_request.amount,
                slippage,
                trade_request.token_symbol
            )
            
            if confirmed:
                # Log to database
                await self.db_integration.log_buy_transaction(
                    str(signature),
                    trade_request.token_mint,
                    trade_request.token_symbol,
                    trade_request.token_name,
                    trade_request.pair_address,
                    trade_request.amount,
                    0,  # Token amount will be updated later
                    0,  # Price will be calculated later
                    slippage,
                    priority_fee
                )
                
                # Add to active trades for tracking
                self.active_trades[str(signature)] = {
                    'signature': str(signature),
                    'action': 'buy',
                    'token_symbol': trade_request.token_symbol,
                    'pair_address': trade_request.pair_address,
                    'sol_amount': trade_request.amount,
                    'status': 'confirmed',
                    'timestamp': datetime.now().isoformat()
                }
                
                return TradeResult(
                    success=True,
                    transaction_signature=str(signature),
                    sol_amount=trade_request.amount,
                    timestamp=datetime.now().isoformat()
                )
            else:
                return TradeResult(
                    success=False,
                    error_message="Transaction not confirmed",
                    timestamp=datetime.now().isoformat()
                )
        
        except Exception as e:
            return TradeResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def _execute_sell(self, trade_request: TradeRequest, slippage: float) -> TradeResult:
        """Execute sell order"""
        try:
            # Execute sell
            confirmed, signature, token_amount = sell(
                trade_request.pair_address,
                trade_request.percentage,
                slippage,
                trade_request.token_symbol
            )
            
            if confirmed:
                # Log to database
                await self.db_integration.log_sell_transaction(
                    str(signature),
                    trade_request.token_mint,
                    trade_request.token_symbol,
                    trade_request.token_name,
                    trade_request.pair_address,
                    0,  # SOL amount will be calculated
                    token_amount,
                    0,  # Price will be calculated
                    slippage
                )
                
                return TradeResult(
                    success=True,
                    transaction_signature=str(signature),
                    token_amount=token_amount,
                    timestamp=datetime.now().isoformat()
                )
            else:
                return TradeResult(
                    success=False,
                    error_message="Transaction not confirmed",
                    timestamp=datetime.now().isoformat()
                )
        
        except Exception as e:
            return TradeResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def _get_portfolio_internal(self) -> Dict[str, Any]:
        """Get portfolio information"""
        try:
            # Get performance metrics
            performance = self.db_integration.get_trading_performance(7)  # Last 7 days
            
            # Get active positions
            with self.db_integration.db.get_cursor() as cursor:
                cursor.execute("""
                    SELECT token_mint, token_symbol, COUNT(*) as position_count,
                           SUM(token_amount) as total_tokens, AVG(price) as avg_price
                    FROM transactions 
                    WHERE transaction_type = 'buy' AND status = 'confirmed'
                    AND token_mint NOT IN (
                        SELECT DISTINCT token_mint FROM transactions 
                        WHERE transaction_type = 'sell' AND status = 'confirmed'
                        AND created_at > transactions.created_at
                    )
                    GROUP BY token_mint, token_symbol
                """)
                
                positions = [dict(row) for row in cursor.fetchall()]
            
            return {
                'performance': performance,
                'active_positions': positions,
                'total_positions': len(positions)
            }
        
        except Exception as e:
            self.logger.error(f"Failed to get portfolio: {e}")
            return {'error': str(e)}
    
    async def _get_balance_internal(self) -> Dict[str, Any]:
        """Get wallet balance"""
        try:
            from app.config import payer_pubkey
            
            # Get SOL balance
            account_info = await self.rpc_client.get_account_info(payer_pubkey)
            sol_balance = account_info.value.lamports / 10**9 if account_info.value else 0
            
            return {
                'sol_balance': sol_balance,
                'timestamp': datetime.now().isoformat()
            }
        
        except Exception as e:
            self.logger.error(f"Failed to get balance: {e}")
            return {'error': str(e)}
    
    def _update_trade_metrics(self, success: bool, volume: float, execution_time: float):
        """Update trading metrics"""
        self.trade_metrics['total_trades'] += 1
        
        if success:
            self.trade_metrics['successful_trades'] += 1
            self.trade_metrics['total_volume_sol'] += volume
        else:
            self.trade_metrics['failed_trades'] += 1
        
        # Update average execution time
        total_time = self.trade_metrics['avg_execution_time'] * (self.trade_metrics['total_trades'] - 1)
        self.trade_metrics['avg_execution_time'] = (total_time + execution_time) / self.trade_metrics['total_trades']
        
        self.trade_metrics['last_trade_time'] = datetime.now().isoformat()
    
    async def _trade_processing_loop(self):
        """Process queued trades"""
        while self.is_running:
            try:
                if self.trade_queue and not self.processing_trade:
                    self.processing_trade = True
                    trade_request = self.trade_queue.pop(0)
                    
                    result = await self._execute_trade_internal(trade_request)
                    self.logger.info(f"Processed queued trade: {result.success}")
                    
                    self.processing_trade = False
                
                await asyncio.sleep(1)
            
            except Exception as e:
                self.logger.error(f"Trade processing loop error: {e}")
                self.processing_trade = False
                await asyncio.sleep(5)
    
    async def _pnl_tracking_loop(self):
        """Track PnL for active trades"""
        while self.is_running:
            try:
                for signature, trade_data in list(self.active_trades.items()):
                    if trade_data['action'] == 'buy':
                        # Track PnL for buy orders
                        # This would integrate with the PnL tracking system
                        pass
                
                await asyncio.sleep(30)  # Check every 30 seconds
            
            except Exception as e:
                self.logger.error(f"PnL tracking loop error: {e}")
                await asyncio.sleep(30)
    
    async def service_health_check(self) -> Dict[str, Any]:
        """Trading service specific health check"""
        return {
            'active_trades': len(self.active_trades),
            'queue_length': len(self.trade_queue),
            'processing_trade': self.processing_trade,
            'trade_metrics': self.trade_metrics
        }


if __name__ == "__main__":
    # Test trading service
    async def test_trading_service():
        service = TradingService(port=8081)
        
        try:
            await service.start()
        except KeyboardInterrupt:
            await service.stop()
    
    asyncio.run(test_trading_service())