import asyncio
import time
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from enum import Enum
import numpy as np
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.instruction import Instruction

from app.enhanced_logging import get_enhanced_logger
from app.config_manager import get_config_manager
from app.multi_dex import (
    get_multi_dex_manager, DEXType, QuoteRequest, Quote, SwapResult,
    TokenInfo, PoolInfo
)
from app.database_integration import get_db_integration
from app.rpc_optimization import get_optimized_rpc_client


class ArbitrageType(Enum):
    """Types of arbitrage opportunities"""
    SIMPLE = "simple"  # Buy on DEX A, sell on DEX B
    TRIANGULAR = "triangular"  # A->B->C->A cycle
    FLASH_LOAN = "flash_loan"  # Using flash loans for larger capital


@dataclass
class ArbitrageOpportunity:
    """Arbitrage opportunity data"""
    id: str
    type: ArbitrageType
    token_a: str
    token_b: str
    token_c: Optional[str]  # For triangular arbitrage
    
    # DEX information
    buy_dex: DEXType
    sell_dex: DEXType
    intermediate_dex: Optional[DEXType]  # For triangular
    
    # Financial data
    buy_price: float
    sell_price: float
    price_difference: float
    profit_percentage: float
    estimated_profit_sol: float
    
    # Execution data
    required_capital: float
    max_trade_size: float
    gas_cost_estimate: float
    net_profit: float
    
    # Risk assessment
    risk_score: float  # 0-100, higher is riskier
    confidence: float  # 0-1, confidence in opportunity
    slippage_impact: float
    
    # Timing
    discovered_at: str
    expires_at: str
    execution_window: float  # seconds
    
    # Market data
    liquidity_a: float
    liquidity_b: float
    volume_24h: float
    
    # Quotes for execution
    buy_quote: Optional[Quote] = None
    sell_quote: Optional[Quote] = None
    intermediate_quote: Optional[Quote] = None


@dataclass
class ArbitrageResult:
    """Result of arbitrage execution"""
    opportunity_id: str
    success: bool
    
    # Execution details
    buy_signature: Optional[str] = None
    sell_signature: Optional[str] = None
    intermediate_signature: Optional[str] = None
    
    # Financial results
    actual_profit_sol: Optional[float] = None
    actual_profit_percentage: Optional[float] = None
    gas_costs: Optional[float] = None
    net_profit: Optional[float] = None
    
    # Execution metrics
    execution_time: Optional[float] = None
    slippage_experienced: Optional[float] = None
    
    # Error information
    error_message: Optional[str] = None
    failed_step: Optional[str] = None
    
    timestamp: str = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now().isoformat()


class ArbitrageScanner:
    """Scanner for arbitrage opportunities"""
    
    def __init__(self):
        self.logger = get_enhanced_logger("ArbitrageScanner")
        self.config = get_config_manager()
        self.multi_dex = get_multi_dex_manager()
        
        # Scanning parameters
        self.min_profit_percentage = self.config.get('arbitrage.min_profit_percentage', 0.5)
        self.max_risk_score = self.config.get('arbitrage.max_risk_score', 70)
        self.min_confidence = self.config.get('arbitrage.min_confidence', 0.7)
        self.scan_interval = self.config.get('arbitrage.scan_interval', 10)  # seconds
        
        # Token pairs to monitor
        self.monitored_pairs = [
            ("So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),  # SOL/USDC
            ("So11111111111111111111111111111111111111112", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"),  # SOL/USDT
            ("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"),  # USDC/USDT
        ]
        
        # Active opportunities
        self.opportunities: Dict[str, ArbitrageOpportunity] = {}
        self.opportunity_history: List[ArbitrageOpportunity] = []
        
        # Performance tracking
        self.scan_count = 0
        self.opportunities_found = 0
        self.last_scan_time = 0
    
    async def scan_for_opportunities(self) -> List[ArbitrageOpportunity]:
        """Scan for arbitrage opportunities"""
        start_time = time.time()
        opportunities = []
        
        try:
            self.scan_count += 1
            self.logger.info(f"Starting arbitrage scan #{self.scan_count}")
            
            # Scan each monitored pair
            for token_a, token_b in self.monitored_pairs:
                try:
                    # Simple arbitrage opportunities
                    simple_opps = await self._scan_simple_arbitrage(token_a, token_b)
                    opportunities.extend(simple_opps)
                    
                    # Triangular arbitrage opportunities
                    triangular_opps = await self._scan_triangular_arbitrage(token_a, token_b)
                    opportunities.extend(triangular_opps)
                    
                except Exception as e:
                    self.logger.error(f"Error scanning pair {token_a[:8]}.../{token_b[:8]}...: {e}")
            
            # Filter and rank opportunities
            filtered_opportunities = self._filter_opportunities(opportunities)
            ranked_opportunities = self._rank_opportunities(filtered_opportunities)
            
            # Update active opportunities
            self._update_active_opportunities(ranked_opportunities)
            
            self.opportunities_found += len(ranked_opportunities)
            scan_time = time.time() - start_time
            self.last_scan_time = scan_time
            
            self.logger.info(
                f"Scan completed in {scan_time:.2f}s. "
                f"Found {len(ranked_opportunities)} opportunities"
            )
            
            return ranked_opportunities
        
        except Exception as e:
            self.logger.error(f"Arbitrage scan failed: {e}")
            return []
    
    async def _scan_simple_arbitrage(self, token_a: str, token_b: str) -> List[ArbitrageOpportunity]:
        """Scan for simple arbitrage opportunities between two tokens"""
        opportunities = []
        
        try:
            # Standard trade amount for comparison
            trade_amount = int(1 * 10**9)  # 1 SOL equivalent
            
            # Get quotes from all DEXes for both directions
            quote_request_a_to_b = QuoteRequest(
                input_mint=token_a,
                output_mint=token_b,
                amount=trade_amount,
                slippage_bps=50  # 0.5% for scanning
            )
            
            quote_request_b_to_a = QuoteRequest(
                input_mint=token_b,
                output_mint=token_a,
                amount=trade_amount,
                slippage_bps=50
            )
            
            # Get quotes from all DEXes
            quotes_a_to_b = await self.multi_dex.get_all_quotes(quote_request_a_to_b)
            quotes_b_to_a = await self.multi_dex.get_all_quotes(quote_request_b_to_a)
            
            # Compare prices across DEXes
            for buy_quote in quotes_a_to_b:
                for sell_quote in quotes_b_to_a:
                    if buy_quote.dex != sell_quote.dex:
                        opportunity = await self._analyze_simple_opportunity(
                            token_a, token_b, buy_quote, sell_quote, trade_amount
                        )
                        
                        if opportunity:
                            opportunities.append(opportunity)
            
            # Also check reverse direction (B to A)
            for buy_quote in quotes_b_to_a:
                for sell_quote in quotes_a_to_b:
                    if buy_quote.dex != sell_quote.dex:
                        opportunity = await self._analyze_simple_opportunity(
                            token_b, token_a, buy_quote, sell_quote, trade_amount
                        )
                        
                        if opportunity:
                            opportunities.append(opportunity)
        
        except Exception as e:
            self.logger.error(f"Simple arbitrage scan failed for {token_a}/{token_b}: {e}")
        
        return opportunities
    
    async def _analyze_simple_opportunity(
        self, 
        token_a: str, 
        token_b: str, 
        buy_quote: Quote, 
        sell_quote: Quote,
        trade_amount: int
    ) -> Optional[ArbitrageOpportunity]:
        """Analyze a potential simple arbitrage opportunity"""
        try:
            # Calculate prices
            buy_price = buy_quote.input_amount / buy_quote.output_amount
            sell_price = sell_quote.output_amount / sell_quote.input_amount
            
            # Calculate profit
            price_difference = sell_price - buy_price
            profit_percentage = (price_difference / buy_price) * 100
            
            # Estimate costs
            gas_cost = (buy_quote.estimated_gas + sell_quote.estimated_gas) * 0.000005  # SOL
            
            # Calculate net profit
            gross_profit = (trade_amount / 10**9) * (profit_percentage / 100)
            net_profit = gross_profit - gas_cost
            
            # Risk assessment
            risk_score = self._calculate_risk_score(buy_quote, sell_quote)
            confidence = self._calculate_confidence(buy_quote, sell_quote)
            
            # Check if opportunity meets criteria
            if (profit_percentage >= self.min_profit_percentage and 
                risk_score <= self.max_risk_score and 
                confidence >= self.min_confidence and
                net_profit > 0):
                
                opportunity_id = f"simple_{buy_quote.dex.value}_{sell_quote.dex.value}_{int(time.time())}"
                
                return ArbitrageOpportunity(
                    id=opportunity_id,
                    type=ArbitrageType.SIMPLE,
                    token_a=token_a,
                    token_b=token_b,
                    token_c=None,
                    buy_dex=buy_quote.dex,
                    sell_dex=sell_quote.dex,
                    intermediate_dex=None,
                    buy_price=buy_price,
                    sell_price=sell_price,
                    price_difference=price_difference,
                    profit_percentage=profit_percentage,
                    estimated_profit_sol=net_profit,
                    required_capital=trade_amount / 10**9,
                    max_trade_size=min(buy_quote.output_amount, sell_quote.input_amount) / 10**9,
                    gas_cost_estimate=gas_cost,
                    net_profit=net_profit,
                    risk_score=risk_score,
                    confidence=confidence,
                    slippage_impact=buy_quote.price_impact + sell_quote.price_impact,
                    discovered_at=datetime.now().isoformat(),
                    expires_at=(datetime.now() + timedelta(minutes=5)).isoformat(),
                    execution_window=300,  # 5 minutes
                    liquidity_a=0,  # Would need to fetch from pools
                    liquidity_b=0,
                    volume_24h=0,
                    buy_quote=buy_quote,
                    sell_quote=sell_quote
                )
            
            return None
        
        except Exception as e:
            self.logger.error(f"Failed to analyze simple opportunity: {e}")
            return None
    
    async def _scan_triangular_arbitrage(self, token_a: str, token_b: str) -> List[ArbitrageOpportunity]:
        """Scan for triangular arbitrage opportunities"""
        opportunities = []
        
        try:
            # Common intermediate tokens for triangular arbitrage
            intermediate_tokens = [
                "So11111111111111111111111111111111111111112",  # SOL
                "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
                "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
            ]
            
            trade_amount = int(0.1 * 10**9)  # 0.1 SOL for triangular
            
            for token_c in intermediate_tokens:
                if token_c != token_a and token_c != token_b:
                    # Try A -> C -> B -> A cycle
                    opportunity = await self._analyze_triangular_cycle(
                        token_a, token_c, token_b, trade_amount
                    )
                    
                    if opportunity:
                        opportunities.append(opportunity)
        
        except Exception as e:
            self.logger.error(f"Triangular arbitrage scan failed: {e}")
        
        return opportunities
    
    async def _analyze_triangular_cycle(
        self, 
        token_a: str, 
        token_c: str, 
        token_b: str, 
        trade_amount: int
    ) -> Optional[ArbitrageOpportunity]:
        """Analyze triangular arbitrage cycle A -> C -> B -> A"""
        try:
            # Get quotes for each leg of the triangle
            quote_a_to_c = await self.multi_dex.get_best_quote(QuoteRequest(
                input_mint=token_a,
                output_mint=token_c,
                amount=trade_amount,
                slippage_bps=50
            ))
            
            if not quote_a_to_c:
                return None
            
            quote_c_to_b = await self.multi_dex.get_best_quote(QuoteRequest(
                input_mint=token_c,
                output_mint=token_b,
                amount=quote_a_to_c.output_amount,
                slippage_bps=50
            ))
            
            if not quote_c_to_b:
                return None
            
            quote_b_to_a = await self.multi_dex.get_best_quote(QuoteRequest(
                input_mint=token_b,
                output_mint=token_a,
                amount=quote_c_to_b.output_amount,
                slippage_bps=50
            ))
            
            if not quote_b_to_a:
                return None
            
            # Calculate profit
            final_amount = quote_b_to_a.output_amount
            profit_amount = final_amount - trade_amount
            profit_percentage = (profit_amount / trade_amount) * 100
            
            # Estimate costs
            total_gas = (quote_a_to_c.estimated_gas + 
                        quote_c_to_b.estimated_gas + 
                        quote_b_to_a.estimated_gas)
            gas_cost = total_gas * 0.000005  # SOL
            
            net_profit = (profit_amount / 10**9) - gas_cost
            
            # Risk assessment
            total_price_impact = (quote_a_to_c.price_impact + 
                                quote_c_to_b.price_impact + 
                                quote_b_to_a.price_impact)
            
            risk_score = min(100, total_price_impact * 10 + 30)  # Base risk for triangular
            confidence = max(0.1, 1.0 - (total_price_impact / 10))
            
            if (profit_percentage >= self.min_profit_percentage * 1.5 and  # Higher threshold for triangular
                risk_score <= self.max_risk_score and
                confidence >= self.min_confidence and
                net_profit > 0):
                
                opportunity_id = f"triangular_{token_a[:8]}_{token_c[:8]}_{token_b[:8]}_{int(time.time())}"
                
                return ArbitrageOpportunity(
                    id=opportunity_id,
                    type=ArbitrageType.TRIANGULAR,
                    token_a=token_a,
                    token_b=token_b,
                    token_c=token_c,
                    buy_dex=quote_a_to_c.dex,
                    sell_dex=quote_b_to_a.dex,
                    intermediate_dex=quote_c_to_b.dex,
                    buy_price=trade_amount / quote_a_to_c.output_amount,
                    sell_price=quote_b_to_a.output_amount / quote_c_to_b.output_amount,
                    price_difference=profit_amount / 10**9,
                    profit_percentage=profit_percentage,
                    estimated_profit_sol=net_profit,
                    required_capital=trade_amount / 10**9,
                    max_trade_size=trade_amount / 10**9,  # Conservative for triangular
                    gas_cost_estimate=gas_cost,
                    net_profit=net_profit,
                    risk_score=risk_score,
                    confidence=confidence,
                    slippage_impact=total_price_impact,
                    discovered_at=datetime.now().isoformat(),
                    expires_at=(datetime.now() + timedelta(minutes=3)).isoformat(),  # Shorter window
                    execution_window=180,  # 3 minutes
                    liquidity_a=0,
                    liquidity_b=0,
                    volume_24h=0,
                    buy_quote=quote_a_to_c,
                    sell_quote=quote_b_to_a,
                    intermediate_quote=quote_c_to_b
                )
            
            return None
        
        except Exception as e:
            self.logger.error(f"Failed to analyze triangular cycle: {e}")
            return None
    
    def _calculate_risk_score(self, buy_quote: Quote, sell_quote: Quote) -> float:
        """Calculate risk score for an opportunity"""
        try:
            # Base risk factors
            price_impact_risk = (buy_quote.price_impact + sell_quote.price_impact) * 5
            
            # DEX reliability risk (Jupiter is most reliable)
            dex_risk_scores = {
                DEXType.JUPITER: 0,
                DEXType.ORCA: 5,
                DEXType.RAYDIUM: 10
            }
            
            dex_risk = (dex_risk_scores.get(buy_quote.dex, 15) + 
                       dex_risk_scores.get(sell_quote.dex, 15))
            
            # Time risk (quotes become stale)
            time_risk = 10  # Base time risk
            
            # Liquidity risk (estimated)
            liquidity_risk = 5  # Base liquidity risk
            
            total_risk = min(100, price_impact_risk + dex_risk + time_risk + liquidity_risk)
            
            return total_risk
        
        except Exception:
            return 100  # Maximum risk if calculation fails
    
    def _calculate_confidence(self, buy_quote: Quote, sell_quote: Quote) -> float:
        """Calculate confidence in an opportunity"""
        try:
            # Base confidence from quote quality
            base_confidence = 0.8
            
            # Reduce confidence for high price impact
            price_impact_penalty = (buy_quote.price_impact + sell_quote.price_impact) / 20
            
            # Increase confidence for Jupiter (aggregator)
            dex_bonus = 0
            if buy_quote.dex == DEXType.JUPITER or sell_quote.dex == DEXType.JUPITER:
                dex_bonus = 0.1
            
            confidence = max(0.1, min(1.0, base_confidence - price_impact_penalty + dex_bonus))
            
            return confidence
        
        except Exception:
            return 0.1  # Minimum confidence if calculation fails
    
    def _filter_opportunities(self, opportunities: List[ArbitrageOpportunity]) -> List[ArbitrageOpportunity]:
        """Filter opportunities based on criteria"""
        filtered = []
        
        for opp in opportunities:
            # Check profitability
            if opp.profit_percentage < self.min_profit_percentage:
                continue
            
            # Check risk
            if opp.risk_score > self.max_risk_score:
                continue
            
            # Check confidence
            if opp.confidence < self.min_confidence:
                continue
            
            # Check net profit
            if opp.net_profit <= 0:
                continue
            
            # Check if not expired
            expires_at = datetime.fromisoformat(opp.expires_at)
            if datetime.now() >= expires_at:
                continue
            
            filtered.append(opp)
        
        return filtered
    
    def _rank_opportunities(self, opportunities: List[ArbitrageOpportunity]) -> List[ArbitrageOpportunity]:
        """Rank opportunities by attractiveness"""
        def score_opportunity(opp: ArbitrageOpportunity) -> float:
            # Weighted score based on multiple factors
            profit_score = opp.profit_percentage * 10
            confidence_score = opp.confidence * 20
            risk_penalty = opp.risk_score * 0.5
            net_profit_score = opp.net_profit * 100
            
            return profit_score + confidence_score - risk_penalty + net_profit_score
        
        # Sort by score (highest first)
        opportunities.sort(key=score_opportunity, reverse=True)
        
        return opportunities
    
    def _update_active_opportunities(self, opportunities: List[ArbitrageOpportunity]):
        """Update active opportunities list"""
        # Remove expired opportunities
        current_time = datetime.now()
        expired_ids = []
        
        for opp_id, opp in self.opportunities.items():
            expires_at = datetime.fromisoformat(opp.expires_at)
            if current_time >= expires_at:
                expired_ids.append(opp_id)
        
        for opp_id in expired_ids:
            expired_opp = self.opportunities.pop(opp_id)
            self.opportunity_history.append(expired_opp)
        
        # Add new opportunities
        for opp in opportunities:
            self.opportunities[opp.id] = opp
        
        # Limit history size
        if len(self.opportunity_history) > 1000:
            self.opportunity_history = self.opportunity_history[-1000:]
    
    def get_active_opportunities(self) -> List[ArbitrageOpportunity]:
        """Get currently active opportunities"""
        return list(self.opportunities.values())
    
    def get_opportunity_by_id(self, opportunity_id: str) -> Optional[ArbitrageOpportunity]:
        """Get opportunity by ID"""
        return self.opportunities.get(opportunity_id)
    
    def get_scan_statistics(self) -> Dict[str, Any]:
        """Get scanning statistics"""
        return {
            'total_scans': self.scan_count,
            'opportunities_found': self.opportunities_found,
            'active_opportunities': len(self.opportunities),
            'last_scan_time': self.last_scan_time,
            'average_opportunities_per_scan': self.opportunities_found / max(1, self.scan_count)
        }


class ArbitrageExecutor:
    """Executor for arbitrage opportunities"""
    
    def __init__(self, keypair: Keypair):
        self.logger = get_enhanced_logger("ArbitrageExecutor")
        self.config = get_config_manager()
        self.multi_dex = get_multi_dex_manager()
        self.rpc_client = get_optimized_rpc_client()
        self.db_integration = get_db_integration()
        self.keypair = keypair
        
        # Execution parameters
        self.max_slippage = self.config.get('arbitrage.max_slippage', 2.0)  # 2%
        self.execution_timeout = self.config.get('arbitrage.execution_timeout', 30)  # seconds
        
        # Execution history
        self.execution_history: List[ArbitrageResult] = []
        
        # Performance tracking
        self.total_executions = 0
        self.successful_executions = 0
        self.total_profit = 0.0
    
    async def execute_opportunity(self, opportunity: ArbitrageOpportunity) -> ArbitrageResult:
        """Execute an arbitrage opportunity"""
        start_time = time.time()
        
        try:
            self.total_executions += 1
            self.logger.info(f"Executing arbitrage opportunity: {opportunity.id}")
            
            # Check if opportunity is still valid
            if not self._is_opportunity_valid(opportunity):
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message="Opportunity expired or invalid",
                    timestamp=datetime.now().isoformat()
                )
            
            # Execute based on arbitrage type
            if opportunity.type == ArbitrageType.SIMPLE:
                result = await self._execute_simple_arbitrage(opportunity)
            elif opportunity.type == ArbitrageType.TRIANGULAR:
                result = await self._execute_triangular_arbitrage(opportunity)
            else:
                result = ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message=f"Unsupported arbitrage type: {opportunity.type}",
                    timestamp=datetime.now().isoformat()
                )
            
            # Update performance tracking
            result.execution_time = time.time() - start_time
            
            if result.success:
                self.successful_executions += 1
                if result.actual_profit_sol:
                    self.total_profit += result.actual_profit_sol
            
            # Store result
            self.execution_history.append(result)
            
            # Log to database
            await self._log_arbitrage_result(opportunity, result)
            
            return result
        
        except Exception as e:
            self.logger.error(f"Arbitrage execution failed: {e}")
            
            result = ArbitrageResult(
                opportunity_id=opportunity.id,
                success=False,
                error_message=str(e),
                execution_time=time.time() - start_time,
                timestamp=datetime.now().isoformat()
            )
            
            self.execution_history.append(result)
            return result
    
    async def _execute_simple_arbitrage(self, opportunity: ArbitrageOpportunity) -> ArbitrageResult:
        """Execute simple arbitrage (buy on one DEX, sell on another)"""
        try:
            # Refresh quotes to ensure they're still valid
            buy_quote = await self._refresh_quote(opportunity.buy_quote)
            sell_quote = await self._refresh_quote(opportunity.sell_quote)
            
            if not buy_quote or not sell_quote:
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message="Failed to refresh quotes",
                    timestamp=datetime.now().isoformat()
                )
            
            # Execute buy transaction
            buy_adapter = self.multi_dex.adapters[buy_quote.dex]
            buy_result = await buy_adapter.execute_swap(buy_quote, self.keypair)
            
            if not buy_result.success:
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message=f"Buy transaction failed: {buy_result.error_message}",
                    failed_step="buy",
                    timestamp=datetime.now().isoformat()
                )
            
            # Wait a moment for transaction to settle
            await asyncio.sleep(2)
            
            # Execute sell transaction
            sell_adapter = self.multi_dex.adapters[sell_quote.dex]
            sell_result = await sell_adapter.execute_swap(sell_quote, self.keypair)
            
            if not sell_result.success:
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message=f"Sell transaction failed: {sell_result.error_message}",
                    failed_step="sell",
                    buy_signature=buy_result.signature,
                    timestamp=datetime.now().isoformat()
                )
            
            # Calculate actual profit
            actual_profit = self._calculate_actual_profit(
                buy_result, sell_result, opportunity.required_capital
            )
            
            return ArbitrageResult(
                opportunity_id=opportunity.id,
                success=True,
                buy_signature=buy_result.signature,
                sell_signature=sell_result.signature,
                actual_profit_sol=actual_profit,
                actual_profit_percentage=(actual_profit / opportunity.required_capital) * 100,
                gas_costs=(buy_result.gas_used or 0) + (sell_result.gas_used or 0),
                net_profit=actual_profit - opportunity.gas_cost_estimate,
                slippage_experienced=(buy_result.actual_price_impact or 0) + (sell_result.actual_price_impact or 0),
                timestamp=datetime.now().isoformat()
            )
        
        except Exception as e:
            return ArbitrageResult(
                opportunity_id=opportunity.id,
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def _execute_triangular_arbitrage(self, opportunity: ArbitrageOpportunity) -> ArbitrageResult:
        """Execute triangular arbitrage (A -> C -> B -> A)"""
        try:
            # Refresh all quotes
            buy_quote = await self._refresh_quote(opportunity.buy_quote)
            intermediate_quote = await self._refresh_quote(opportunity.intermediate_quote)
            sell_quote = await self._refresh_quote(opportunity.sell_quote)
            
            if not all([buy_quote, intermediate_quote, sell_quote]):
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message="Failed to refresh triangular quotes",
                    timestamp=datetime.now().isoformat()
                )
            
            # Execute first leg (A -> C)
            first_adapter = self.multi_dex.adapters[buy_quote.dex]
            first_result = await first_adapter.execute_swap(buy_quote, self.keypair)
            
            if not first_result.success:
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message=f"First leg failed: {first_result.error_message}",
                    failed_step="first_leg",
                    timestamp=datetime.now().isoformat()
                )
            
            await asyncio.sleep(2)
            
            # Execute second leg (C -> B)
            second_adapter = self.multi_dex.adapters[intermediate_quote.dex]
            second_result = await second_adapter.execute_swap(intermediate_quote, self.keypair)
            
            if not second_result.success:
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message=f"Second leg failed: {second_result.error_message}",
                    failed_step="second_leg",
                    buy_signature=first_result.signature,
                    timestamp=datetime.now().isoformat()
                )
            
            await asyncio.sleep(2)
            
            # Execute third leg (B -> A)
            third_adapter = self.multi_dex.adapters[sell_quote.dex]
            third_result = await third_adapter.execute_swap(sell_quote, self.keypair)
            
            if not third_result.success:
                return ArbitrageResult(
                    opportunity_id=opportunity.id,
                    success=False,
                    error_message=f"Third leg failed: {third_result.error_message}",
                    failed_step="third_leg",
                    buy_signature=first_result.signature,
                    intermediate_signature=second_result.signature,
                    timestamp=datetime.now().isoformat()
                )
            
            # Calculate actual profit
            actual_profit = self._calculate_triangular_profit(
                first_result, second_result, third_result, opportunity.required_capital
            )
            
            return ArbitrageResult(
                opportunity_id=opportunity.id,
                success=True,
                buy_signature=first_result.signature,
                intermediate_signature=second_result.signature,
                sell_signature=third_result.signature,
                actual_profit_sol=actual_profit,
                actual_profit_percentage=(actual_profit / opportunity.required_capital) * 100,
                gas_costs=sum([
                    first_result.gas_used or 0,
                    second_result.gas_used or 0,
                    third_result.gas_used or 0
                ]),
                net_profit=actual_profit - opportunity.gas_cost_estimate,
                slippage_experienced=sum([
                    first_result.actual_price_impact or 0,
                    second_result.actual_price_impact or 0,
                    third_result.actual_price_impact or 0
                ]),
                timestamp=datetime.now().isoformat()
            )
        
        except Exception as e:
            return ArbitrageResult(
                opportunity_id=opportunity.id,
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def _refresh_quote(self, quote: Quote) -> Optional[Quote]:
        """Refresh a quote to ensure it's still valid"""
        try:
            request = QuoteRequest(
                input_mint=quote.route[0],
                output_mint=quote.route[-1],
                amount=quote.input_amount,
                slippage_bps=int(self.max_slippage * 100)
            )
            
            adapter = self.multi_dex.adapters[quote.dex]
            return await adapter.get_quote(request)
        
        except Exception as e:
            self.logger.error(f"Failed to refresh quote: {e}")
            return None
    
    def _is_opportunity_valid(self, opportunity: ArbitrageOpportunity) -> bool:
        """Check if opportunity is still valid"""
        expires_at = datetime.fromisoformat(opportunity.expires_at)
        return datetime.now() < expires_at
    
    def _calculate_actual_profit(self, buy_result: SwapResult, sell_result: SwapResult, capital: float) -> float:
        """Calculate actual profit from simple arbitrage"""
        # This is a simplified calculation
        # In practice, you'd need to track actual token amounts
        return 0.0  # Placeholder
    
    def _calculate_triangular_profit(self, first: SwapResult, second: SwapResult, third: SwapResult, capital: float) -> float:
        """Calculate actual profit from triangular arbitrage"""
        # This is a simplified calculation
        # In practice, you'd need to track actual token amounts through the cycle
        return 0.0  # Placeholder
    
    async def _log_arbitrage_result(self, opportunity: ArbitrageOpportunity, result: ArbitrageResult):
        """Log arbitrage result to database"""
        try:
            # This would integrate with the database to log arbitrage results
            self.logger.info(f"Arbitrage result logged: {result.opportunity_id} - Success: {result.success}")
        except Exception as e:
            self.logger.error(f"Failed to log arbitrage result: {e}")
    
    def get_execution_statistics(self) -> Dict[str, Any]:
        """Get execution statistics"""
        success_rate = (self.successful_executions / max(1, self.total_executions)) * 100
        
        return {
            'total_executions': self.total_executions,
            'successful_executions': self.successful_executions,
            'success_rate': success_rate,
            'total_profit': self.total_profit,
            'average_profit_per_execution': self.total_profit / max(1, self.successful_executions)
        }


class ArbitrageManager:
    """Main arbitrage management system"""
    
    def __init__(self, keypair: Keypair):
        self.logger = get_enhanced_logger("ArbitrageManager")
        self.config = get_config_manager()
        
        self.scanner = ArbitrageScanner()
        self.executor = ArbitrageExecutor(keypair)
        
        # Management state
        self.is_running = False
        self.auto_execute = self.config.get('arbitrage.auto_execute', False)
        self.max_concurrent_executions = self.config.get('arbitrage.max_concurrent_executions', 3)
        
        # Active executions
        self.active_executions: Dict[str, asyncio.Task] = {}
    
    async def start(self):
        """Start arbitrage management"""
        if self.is_running:
            return
        
        self.is_running = True
        self.logger.info("Starting arbitrage management")
        
        # Start scanning loop
        asyncio.create_task(self._scanning_loop())
        
        # Start execution management loop
        if self.auto_execute:
            asyncio.create_task(self._execution_loop())
    
    async def stop(self):
        """Stop arbitrage management"""
        self.is_running = False
        
        # Cancel active executions
        for task in self.active_executions.values():
            task.cancel()
        
        self.active_executions.clear()
        
        self.logger.info("Arbitrage management stopped")
    
    async def _scanning_loop(self):
        """Main scanning loop"""
        while self.is_running:
            try:
                await self.scanner.scan_for_opportunities()
                await asyncio.sleep(self.scanner.scan_interval)
            except Exception as e:
                self.logger.error(f"Scanning loop error: {e}")
                await asyncio.sleep(30)  # Wait before retrying
    
    async def _execution_loop(self):
        """Main execution loop"""
        while self.is_running:
            try:
                # Clean up completed executions
                completed_ids = []
                for opp_id, task in self.active_executions.items():
                    if task.done():
                        completed_ids.append(opp_id)
                
                for opp_id in completed_ids:
                    del self.active_executions[opp_id]
                
                # Check for new opportunities to execute
                if len(self.active_executions) < self.max_concurrent_executions:
                    opportunities = self.scanner.get_active_opportunities()
                    
                    for opp in opportunities:
                        if (opp.id not in self.active_executions and 
                            len(self.active_executions) < self.max_concurrent_executions):
                            
                            # Start execution task
                            task = asyncio.create_task(self.executor.execute_opportunity(opp))
                            self.active_executions[opp.id] = task
                            
                            self.logger.info(f"Started execution for opportunity: {opp.id}")
                
                await asyncio.sleep(5)  # Check every 5 seconds
            
            except Exception as e:
                self.logger.error(f"Execution loop error: {e}")
                await asyncio.sleep(10)
    
    async def execute_opportunity_manually(self, opportunity_id: str) -> ArbitrageResult:
        """Manually execute a specific opportunity"""
        opportunity = self.scanner.get_opportunity_by_id(opportunity_id)
        
        if not opportunity:
            return ArbitrageResult(
                opportunity_id=opportunity_id,
                success=False,
                error_message="Opportunity not found",
                timestamp=datetime.now().isoformat()
            )
        
        return await self.executor.execute_opportunity(opportunity)
    
    def get_status(self) -> Dict[str, Any]:
        """Get arbitrage manager status"""
        return {
            'is_running': self.is_running,
            'auto_execute': self.auto_execute,
            'active_executions': len(self.active_executions),
            'scanner_stats': self.scanner.get_scan_statistics(),
            'executor_stats': self.executor.get_execution_statistics(),
            'active_opportunities': len(self.scanner.get_active_opportunities())
        }
    
    def get_opportunities(self) -> List[Dict[str, Any]]:
        """Get current opportunities"""
        opportunities = self.scanner.get_active_opportunities()
        return [asdict(opp) for opp in opportunities]
    
    def get_execution_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get execution history"""
        history = self.executor.execution_history[-limit:]
        return [asdict(result) for result in history]


# Global instance
_arbitrage_manager = None


def get_arbitrage_manager(keypair: Keypair) -> ArbitrageManager:
    """Get global ArbitrageManager instance"""
    global _arbitrage_manager
    if _arbitrage_manager is None:
        _arbitrage_manager = ArbitrageManager(keypair)
    return _arbitrage_manager


if __name__ == "__main__":
    # Test arbitrage functionality
    async def test_arbitrage():
        # This would use a test keypair
        test_keypair = Keypair()  # Generate test keypair
        
        manager = get_arbitrage_manager(test_keypair)
        
        # Start scanning
        await manager.start()
        
        # Let it run for a bit
        await asyncio.sleep(60)
        
        # Check status
        status = manager.get_status()
        print(f"Arbitrage status: {status}")
        
        # Get opportunities
        opportunities = manager.get_opportunities()
        print(f"Found {len(opportunities)} opportunities")
        
        # Stop
        await manager.stop()
    
    # asyncio.run(test_arbitrage())
    print("Arbitrage system ready for testing")