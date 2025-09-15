import asyncio
import json
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime
from dataclasses import dataclass, asdict
from enum import Enum
from abc import ABC, abstractmethod
import aiohttp
from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey
from solders.keypair import Keypair
from solders.transaction import Transaction
from solders.instruction import Instruction
from solders.system_program import transfer, TransferParams
from solders.compute_budget import set_compute_unit_limit, set_compute_unit_price

from app.enhanced_logging import get_enhanced_logger
from app.config_manager import get_config_manager
from app.rpc_optimization import get_optimized_rpc_client


class DEXType(Enum):
    """Supported DEX types"""
    RAYDIUM = "raydium"
    ORCA = "orca"
    JUPITER = "jupiter"
    SERUM = "serum"


@dataclass
class TokenInfo:
    """Token information"""
    mint: str
    symbol: str
    name: str
    decimals: int
    logo_uri: Optional[str] = None
    coingecko_id: Optional[str] = None


@dataclass
class PoolInfo:
    """Pool information"""
    pool_id: str
    dex: DEXType
    token_a: TokenInfo
    token_b: TokenInfo
    liquidity: float
    volume_24h: float
    fee_rate: float
    price: float
    price_impact: float
    last_updated: str


@dataclass
class QuoteRequest:
    """Quote request parameters"""
    input_mint: str
    output_mint: str
    amount: int  # in lamports/smallest unit
    slippage_bps: int = 100  # 1% default
    dex_preference: Optional[List[DEXType]] = None


@dataclass
class Quote:
    """Trading quote from DEX"""
    dex: DEXType
    pool_id: str
    input_amount: int
    output_amount: int
    price_impact: float
    fee: int
    route: List[str]  # Token mints in route
    estimated_gas: int
    valid_until: str
    raw_quote: Dict[str, Any]


@dataclass
class SwapResult:
    """Swap execution result"""
    success: bool
    signature: Optional[str] = None
    dex: Optional[DEXType] = None
    input_amount: Optional[int] = None
    output_amount: Optional[int] = None
    actual_price_impact: Optional[float] = None
    gas_used: Optional[int] = None
    error_message: Optional[str] = None
    timestamp: Optional[str] = None


class BaseDEXAdapter(ABC):
    """Base class for DEX adapters"""
    
    def __init__(self, dex_type: DEXType):
        self.dex_type = dex_type
        self.logger = get_enhanced_logger(f"{dex_type.value}_adapter")
        self.config = get_config_manager()
        self.rpc_client = get_optimized_rpc_client()
    
    @abstractmethod
    async def get_quote(self, request: QuoteRequest) -> Optional[Quote]:
        """Get trading quote"""
        pass
    
    @abstractmethod
    async def execute_swap(self, quote: Quote, keypair: Keypair) -> SwapResult:
        """Execute swap transaction"""
        pass
    
    @abstractmethod
    async def get_pools(self, token_a: str, token_b: str) -> List[PoolInfo]:
        """Get available pools for token pair"""
        pass
    
    @abstractmethod
    async def get_token_info(self, mint: str) -> Optional[TokenInfo]:
        """Get token information"""
        pass


class RaydiumAdapter(BaseDEXAdapter):
    """Raydium DEX adapter"""
    
    def __init__(self):
        super().__init__(DEXType.RAYDIUM)
        self.api_base = "https://api.raydium.io"
        self.program_id = Pubkey.from_string("675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8")
    
    async def get_quote(self, request: QuoteRequest) -> Optional[Quote]:
        """Get Raydium quote"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v2/ammV3/ammPools"
                params = {
                    'inputMint': request.input_mint,
                    'outputMint': request.output_mint,
                    'amount': request.amount,
                    'slippageBps': request.slippage_bps
                }
                
                async with session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_raydium_quote(data, request)
                    else:
                        self.logger.error(f"Raydium API error: {response.status}")
                        return None
        
        except Exception as e:
            self.logger.error(f"Failed to get Raydium quote: {e}")
            return None
    
    def _parse_raydium_quote(self, data: Dict[str, Any], request: QuoteRequest) -> Optional[Quote]:
        """Parse Raydium quote response"""
        try:
            if not data.get('success') or not data.get('data'):
                return None
            
            quote_data = data['data']
            
            return Quote(
                dex=DEXType.RAYDIUM,
                pool_id=quote_data.get('id', ''),
                input_amount=request.amount,
                output_amount=int(quote_data.get('outputAmount', 0)),
                price_impact=float(quote_data.get('priceImpact', 0)),
                fee=int(quote_data.get('fee', 0)),
                route=[request.input_mint, request.output_mint],
                estimated_gas=50000,  # Estimated
                valid_until=(datetime.now().timestamp() + 300).__str__(),  # 5 minutes
                raw_quote=quote_data
            )
        
        except Exception as e:
            self.logger.error(f"Failed to parse Raydium quote: {e}")
            return None
    
    async def execute_swap(self, quote: Quote, keypair: Keypair) -> SwapResult:
        """Execute Raydium swap"""
        try:
            # This would integrate with existing Raydium swap logic
            from app.raydium import buy, sell
            
            # Determine if this is a buy or sell based on quote
            is_buy = quote.route[1] != "So11111111111111111111111111111111111111112"  # Not WSOL
            
            if is_buy:
                # Convert amount from lamports to SOL
                sol_amount = quote.input_amount / 1e9
                signature, confirmed = buy(
                    quote.pool_id,
                    {},  # Pool keys would be fetched
                    sol_amount,
                    quote.price_impact * 100,  # Convert to percentage
                    "TOKEN"  # Placeholder symbol
                )
            else:
                # Sell transaction
                percentage = 100  # Sell all
                confirmed, signature, token_amount = sell(
                    quote.pool_id,
                    percentage,
                    quote.price_impact * 100,
                    "TOKEN"
                )
            
            return SwapResult(
                success=confirmed,
                signature=str(signature) if signature else None,
                dex=DEXType.RAYDIUM,
                input_amount=quote.input_amount,
                output_amount=quote.output_amount,
                actual_price_impact=quote.price_impact,
                timestamp=datetime.now().isoformat()
            )
        
        except Exception as e:
            self.logger.error(f"Raydium swap execution failed: {e}")
            return SwapResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def get_pools(self, token_a: str, token_b: str) -> List[PoolInfo]:
        """Get Raydium pools"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v2/sdk/liquidity/mainnet.json"
                
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_raydium_pools(data, token_a, token_b)
                    else:
                        return []
        
        except Exception as e:
            self.logger.error(f"Failed to get Raydium pools: {e}")
            return []
    
    def _parse_raydium_pools(self, data: Dict[str, Any], token_a: str, token_b: str) -> List[PoolInfo]:
        """Parse Raydium pools data"""
        pools = []
        
        try:
            for pool_data in data.get('official', []):
                base_mint = pool_data.get('baseMint')
                quote_mint = pool_data.get('quoteMint')
                
                if (base_mint == token_a and quote_mint == token_b) or \
                   (base_mint == token_b and quote_mint == token_a):
                    
                    pool = PoolInfo(
                        pool_id=pool_data.get('id', ''),
                        dex=DEXType.RAYDIUM,
                        token_a=TokenInfo(
                            mint=base_mint,
                            symbol=pool_data.get('baseSymbol', ''),
                            name=pool_data.get('baseName', ''),
                            decimals=pool_data.get('baseDecimals', 9)
                        ),
                        token_b=TokenInfo(
                            mint=quote_mint,
                            symbol=pool_data.get('quoteSymbol', ''),
                            name=pool_data.get('quoteName', ''),
                            decimals=pool_data.get('quoteDecimals', 9)
                        ),
                        liquidity=float(pool_data.get('liquidity', 0)),
                        volume_24h=float(pool_data.get('volume24h', 0)),
                        fee_rate=0.0025,  # 0.25% for Raydium
                        price=float(pool_data.get('price', 0)),
                        price_impact=0.0,
                        last_updated=datetime.now().isoformat()
                    )
                    pools.append(pool)
        
        except Exception as e:
            self.logger.error(f"Failed to parse Raydium pools: {e}")
        
        return pools
    
    async def get_token_info(self, mint: str) -> Optional[TokenInfo]:
        """Get Raydium token info"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v2/sdk/token/raydium.mainnet.json"
                
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        for token_data in data.get('tokens', []):
                            if token_data.get('address') == mint:
                                return TokenInfo(
                                    mint=mint,
                                    symbol=token_data.get('symbol', ''),
                                    name=token_data.get('name', ''),
                                    decimals=token_data.get('decimals', 9),
                                    logo_uri=token_data.get('logoURI')
                                )
                        
                        return None
        
        except Exception as e:
            self.logger.error(f"Failed to get Raydium token info: {e}")
            return None


class OrcaAdapter(BaseDEXAdapter):
    """Orca DEX adapter"""
    
    def __init__(self):
        super().__init__(DEXType.ORCA)
        self.api_base = "https://api.orca.so"
        self.program_id = Pubkey.from_string("9W959DqEETiGZocYWCQPaJ6sBmUzgfxXfqGeTEdp3aQP")
    
    async def get_quote(self, request: QuoteRequest) -> Optional[Quote]:
        """Get Orca quote"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v1/quote"
                params = {
                    'inputMint': request.input_mint,
                    'outputMint': request.output_mint,
                    'amount': request.amount,
                    'slippageBps': request.slippage_bps
                }
                
                async with session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_orca_quote(data, request)
                    else:
                        self.logger.error(f"Orca API error: {response.status}")
                        return None
        
        except Exception as e:
            self.logger.error(f"Failed to get Orca quote: {e}")
            return None
    
    def _parse_orca_quote(self, data: Dict[str, Any], request: QuoteRequest) -> Optional[Quote]:
        """Parse Orca quote response"""
        try:
            return Quote(
                dex=DEXType.ORCA,
                pool_id=data.get('marketInfos', [{}])[0].get('id', ''),
                input_amount=request.amount,
                output_amount=int(data.get('outAmount', 0)),
                price_impact=float(data.get('priceImpact', 0)),
                fee=int(data.get('fee', 0)),
                route=data.get('route', [request.input_mint, request.output_mint]),
                estimated_gas=int(data.get('computeUnitLimit', 200000)),
                valid_until=(datetime.now().timestamp() + 300).__str__(),
                raw_quote=data
            )
        
        except Exception as e:
            self.logger.error(f"Failed to parse Orca quote: {e}")
            return None
    
    async def execute_swap(self, quote: Quote, keypair: Keypair) -> SwapResult:
        """Execute Orca swap"""
        try:
            # Get swap transaction from Orca API
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v1/swap"
                
                swap_data = {
                    'userPublicKey': str(keypair.pubkey()),
                    'quoteResponse': quote.raw_quote
                }
                
                async with session.post(url, json=swap_data) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        # Deserialize and sign transaction
                        tx_bytes = bytes.fromhex(data['swapTransaction'])
                        transaction = Transaction.from_bytes(tx_bytes)
                        
                        # Sign transaction
                        transaction.sign([keypair])
                        
                        # Send transaction
                        result = await self.rpc_client.send_transaction(transaction)
                        
                        if result.value:
                            # Wait for confirmation
                            confirmation = await self.rpc_client.confirm_transaction(result.value)
                            
                            return SwapResult(
                                success=confirmation.value[0].confirmation_status == 'confirmed',
                                signature=str(result.value),
                                dex=DEXType.ORCA,
                                input_amount=quote.input_amount,
                                output_amount=quote.output_amount,
                                actual_price_impact=quote.price_impact,
                                timestamp=datetime.now().isoformat()
                            )
                        else:
                            return SwapResult(
                                success=False,
                                error_message="Transaction failed to send",
                                timestamp=datetime.now().isoformat()
                            )
                    else:
                        return SwapResult(
                            success=False,
                            error_message=f"Orca swap API error: {response.status}",
                            timestamp=datetime.now().isoformat()
                        )
        
        except Exception as e:
            self.logger.error(f"Orca swap execution failed: {e}")
            return SwapResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def get_pools(self, token_a: str, token_b: str) -> List[PoolInfo]:
        """Get Orca pools"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v1/whirlpool/list"
                
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_orca_pools(data, token_a, token_b)
                    else:
                        return []
        
        except Exception as e:
            self.logger.error(f"Failed to get Orca pools: {e}")
            return []
    
    def _parse_orca_pools(self, data: Dict[str, Any], token_a: str, token_b: str) -> List[PoolInfo]:
        """Parse Orca pools data"""
        pools = []
        
        try:
            for pool_data in data.get('whirlpools', []):
                token_mint_a = pool_data.get('tokenMintA')
                token_mint_b = pool_data.get('tokenMintB')
                
                if (token_mint_a == token_a and token_mint_b == token_b) or \
                   (token_mint_a == token_b and token_mint_b == token_a):
                    
                    pool = PoolInfo(
                        pool_id=pool_data.get('address', ''),
                        dex=DEXType.ORCA,
                        token_a=TokenInfo(
                            mint=token_mint_a,
                            symbol=pool_data.get('tokenASymbol', ''),
                            name=pool_data.get('tokenAName', ''),
                            decimals=pool_data.get('tokenADecimals', 9)
                        ),
                        token_b=TokenInfo(
                            mint=token_mint_b,
                            symbol=pool_data.get('tokenBSymbol', ''),
                            name=pool_data.get('tokenBName', ''),
                            decimals=pool_data.get('tokenBDecimals', 9)
                        ),
                        liquidity=float(pool_data.get('tvl', 0)),
                        volume_24h=float(pool_data.get('volume24h', 0)),
                        fee_rate=float(pool_data.get('feeRate', 0)) / 10000,  # Convert from basis points
                        price=float(pool_data.get('price', 0)),
                        price_impact=0.0,
                        last_updated=datetime.now().isoformat()
                    )
                    pools.append(pool)
        
        except Exception as e:
            self.logger.error(f"Failed to parse Orca pools: {e}")
        
        return pools
    
    async def get_token_info(self, mint: str) -> Optional[TokenInfo]:
        """Get Orca token info"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v1/token/{mint}"
                
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        return TokenInfo(
                            mint=mint,
                            symbol=data.get('symbol', ''),
                            name=data.get('name', ''),
                            decimals=data.get('decimals', 9),
                            logo_uri=data.get('logoURI'),
                            coingecko_id=data.get('coingeckoId')
                        )
                    else:
                        return None
        
        except Exception as e:
            self.logger.error(f"Failed to get Orca token info: {e}")
            return None


class JupiterAdapter(BaseDEXAdapter):
    """Jupiter aggregator adapter"""
    
    def __init__(self):
        super().__init__(DEXType.JUPITER)
        self.api_base = "https://quote-api.jup.ag"
    
    async def get_quote(self, request: QuoteRequest) -> Optional[Quote]:
        """Get Jupiter quote"""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v6/quote"
                params = {
                    'inputMint': request.input_mint,
                    'outputMint': request.output_mint,
                    'amount': request.amount,
                    'slippageBps': request.slippage_bps,
                    'onlyDirectRoutes': 'false',
                    'asLegacyTransaction': 'false'
                }
                
                if request.dex_preference:
                    # Jupiter supports DEX filtering
                    dex_names = [dex.value for dex in request.dex_preference]
                    params['dexes'] = ','.join(dex_names)
                
                async with session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                        return self._parse_jupiter_quote(data, request)
                    else:
                        self.logger.error(f"Jupiter API error: {response.status}")
                        return None
        
        except Exception as e:
            self.logger.error(f"Failed to get Jupiter quote: {e}")
            return None
    
    def _parse_jupiter_quote(self, data: Dict[str, Any], request: QuoteRequest) -> Optional[Quote]:
        """Parse Jupiter quote response"""
        try:
            route_plan = data.get('routePlan', [])
            route_mints = [request.input_mint]
            
            for step in route_plan:
                route_mints.append(step.get('swapInfo', {}).get('outputMint', ''))
            
            return Quote(
                dex=DEXType.JUPITER,
                pool_id='jupiter_aggregator',
                input_amount=int(data.get('inAmount', 0)),
                output_amount=int(data.get('outAmount', 0)),
                price_impact=float(data.get('priceImpactPct', 0)),
                fee=int(data.get('platformFee', {}).get('amount', 0)),
                route=route_mints,
                estimated_gas=200000,  # Jupiter typically uses more compute
                valid_until=(datetime.now().timestamp() + 300).__str__(),
                raw_quote=data
            )
        
        except Exception as e:
            self.logger.error(f"Failed to parse Jupiter quote: {e}")
            return None
    
    async def execute_swap(self, quote: Quote, keypair: Keypair) -> SwapResult:
        """Execute Jupiter swap"""
        try:
            # Get swap transaction from Jupiter API
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_base}/v6/swap"
                
                swap_data = {
                    'userPublicKey': str(keypair.pubkey()),
                    'quoteResponse': quote.raw_quote,
                    'wrapAndUnwrapSol': True,
                    'useSharedAccounts': True,
                    'feeAccount': None,
                    'trackingAccount': None,
                    'computeUnitPriceMicroLamports': 'auto'
                }
                
                async with session.post(url, json=swap_data) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        # Deserialize and sign transaction
                        tx_bytes = bytes.fromhex(data['swapTransaction'])
                        transaction = Transaction.from_bytes(tx_bytes)
                        
                        # Sign transaction
                        transaction.sign([keypair])
                        
                        # Send transaction with higher compute budget
                        result = await self.rpc_client.send_transaction(
                            transaction,
                            opts={'skip_preflight': False, 'max_retries': 3}
                        )
                        
                        if result.value:
                            # Wait for confirmation
                            confirmation = await self.rpc_client.confirm_transaction(
                                result.value,
                                commitment='confirmed'
                            )
                            
                            return SwapResult(
                                success=confirmation.value[0].confirmation_status == 'confirmed',
                                signature=str(result.value),
                                dex=DEXType.JUPITER,
                                input_amount=quote.input_amount,
                                output_amount=quote.output_amount,
                                actual_price_impact=quote.price_impact,
                                timestamp=datetime.now().isoformat()
                            )
                        else:
                            return SwapResult(
                                success=False,
                                error_message="Transaction failed to send",
                                timestamp=datetime.now().isoformat()
                            )
                    else:
                        error_text = await response.text()
                        return SwapResult(
                            success=False,
                            error_message=f"Jupiter swap API error: {response.status} - {error_text}",
                            timestamp=datetime.now().isoformat()
                        )
        
        except Exception as e:
            self.logger.error(f"Jupiter swap execution failed: {e}")
            return SwapResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def get_pools(self, token_a: str, token_b: str) -> List[PoolInfo]:
        """Get Jupiter supported pools (aggregated from multiple DEXes)"""
        # Jupiter is an aggregator, so it doesn't have its own pools
        # Instead, we can get available routes
        try:
            quote_request = QuoteRequest(
                input_mint=token_a,
                output_mint=token_b,
                amount=1000000,  # 1 token (assuming 6 decimals)
                slippage_bps=100
            )
            
            quote = await self.get_quote(quote_request)
            
            if quote:
                # Create a synthetic pool info from the quote
                return [PoolInfo(
                    pool_id='jupiter_aggregated',
                    dex=DEXType.JUPITER,
                    token_a=TokenInfo(mint=token_a, symbol='', name='', decimals=9),
                    token_b=TokenInfo(mint=token_b, symbol='', name='', decimals=9),
                    liquidity=0.0,  # Not available from Jupiter
                    volume_24h=0.0,  # Not available from Jupiter
                    fee_rate=0.0,  # Variable based on route
                    price=quote.output_amount / quote.input_amount,
                    price_impact=quote.price_impact,
                    last_updated=datetime.now().isoformat()
                )]
            else:
                return []
        
        except Exception as e:
            self.logger.error(f"Failed to get Jupiter pools: {e}")
            return []
    
    async def get_token_info(self, mint: str) -> Optional[TokenInfo]:
        """Get Jupiter token info"""
        try:
            async with aiohttp.ClientSession() as session:
                url = "https://token.jup.ag/all"
                
                async with session.get(url) as response:
                    if response.status == 200:
                        tokens = await response.json()
                        
                        for token_data in tokens:
                            if token_data.get('address') == mint:
                                return TokenInfo(
                                    mint=mint,
                                    symbol=token_data.get('symbol', ''),
                                    name=token_data.get('name', ''),
                                    decimals=token_data.get('decimals', 9),
                                    logo_uri=token_data.get('logoURI'),
                                    coingecko_id=token_data.get('coingeckoId')
                                )
                        
                        return None
        
        except Exception as e:
            self.logger.error(f"Failed to get Jupiter token info: {e}")
            return None


class MultiDEXManager:
    """Manager for multiple DEX integrations"""
    
    def __init__(self):
        self.logger = get_enhanced_logger("MultiDEXManager")
        self.config = get_config_manager()
        
        # Initialize DEX adapters
        self.adapters: Dict[DEXType, BaseDEXAdapter] = {
            DEXType.RAYDIUM: RaydiumAdapter(),
            DEXType.ORCA: OrcaAdapter(),
            DEXType.JUPITER: JupiterAdapter()
        }
        
        # Default DEX preference order
        self.default_dex_preference = [
            DEXType.JUPITER,  # Best aggregated prices
            DEXType.ORCA,     # Good liquidity
            DEXType.RAYDIUM   # Fallback
        ]
    
    async def get_best_quote(self, request: QuoteRequest) -> Optional[Quote]:
        """Get best quote across all DEXes"""
        quotes = await self.get_all_quotes(request)
        
        if not quotes:
            return None
        
        # Sort by output amount (best price)
        quotes.sort(key=lambda q: q.output_amount, reverse=True)
        
        # Consider price impact and fees
        best_quote = None
        best_score = float('-inf')
        
        for quote in quotes:
            # Calculate score: output amount - (price impact penalty) - (fee penalty)
            price_impact_penalty = quote.output_amount * (quote.price_impact / 100)
            fee_penalty = quote.fee
            
            score = quote.output_amount - price_impact_penalty - fee_penalty
            
            if score > best_score:
                best_score = score
                best_quote = quote
        
        return best_quote
    
    async def get_all_quotes(self, request: QuoteRequest) -> List[Quote]:
        """Get quotes from all available DEXes"""
        quotes = []
        
        # Use specified DEX preference or default
        dex_list = request.dex_preference or self.default_dex_preference
        
        # Get quotes concurrently
        tasks = []
        for dex_type in dex_list:
            if dex_type in self.adapters:
                task = self.adapters[dex_type].get_quote(request)
                tasks.append((dex_type, task))
        
        # Wait for all quotes
        results = await asyncio.gather(*[task for _, task in tasks], return_exceptions=True)
        
        for (dex_type, _), result in zip(tasks, results):
            if isinstance(result, Quote):
                quotes.append(result)
            elif isinstance(result, Exception):
                self.logger.error(f"Failed to get quote from {dex_type.value}: {result}")
        
        return quotes
    
    async def execute_best_swap(self, request: QuoteRequest, keypair: Keypair) -> SwapResult:
        """Execute swap on the DEX with the best quote"""
        try:
            # Get best quote
            best_quote = await self.get_best_quote(request)
            
            if not best_quote:
                return SwapResult(
                    success=False,
                    error_message="No quotes available",
                    timestamp=datetime.now().isoformat()
                )
            
            self.logger.info(f"Executing swap on {best_quote.dex.value} with output: {best_quote.output_amount}")
            
            # Execute swap on the best DEX
            adapter = self.adapters[best_quote.dex]
            result = await adapter.execute_swap(best_quote, keypair)
            
            return result
        
        except Exception as e:
            self.logger.error(f"Failed to execute best swap: {e}")
            return SwapResult(
                success=False,
                error_message=str(e),
                timestamp=datetime.now().isoformat()
            )
    
    async def get_all_pools(self, token_a: str, token_b: str) -> Dict[DEXType, List[PoolInfo]]:
        """Get pools from all DEXes"""
        all_pools = {}
        
        # Get pools concurrently
        tasks = []
        for dex_type, adapter in self.adapters.items():
            task = adapter.get_pools(token_a, token_b)
            tasks.append((dex_type, task))
        
        results = await asyncio.gather(*[task for _, task in tasks], return_exceptions=True)
        
        for (dex_type, _), result in zip(tasks, results):
            if isinstance(result, list):
                all_pools[dex_type] = result
            elif isinstance(result, Exception):
                self.logger.error(f"Failed to get pools from {dex_type.value}: {result}")
                all_pools[dex_type] = []
        
        return all_pools
    
    async def get_token_info(self, mint: str) -> Optional[TokenInfo]:
        """Get token info from any available DEX"""
        # Try each DEX until we get token info
        for dex_type, adapter in self.adapters.items():
            try:
                token_info = await adapter.get_token_info(mint)
                if token_info:
                    return token_info
            except Exception as e:
                self.logger.error(f"Failed to get token info from {dex_type.value}: {e}")
        
        return None
    
    def get_supported_dexes(self) -> List[DEXType]:
        """Get list of supported DEXes"""
        return list(self.adapters.keys())
    
    async def health_check(self) -> Dict[DEXType, bool]:
        """Check health of all DEX adapters"""
        health_status = {}
        
        # Test each DEX with a simple quote request
        test_request = QuoteRequest(
            input_mint="So11111111111111111111111111111111111111112",  # WSOL
            output_mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
            amount=1000000,  # 0.001 SOL
            slippage_bps=100
        )
        
        for dex_type, adapter in self.adapters.items():
            try:
                quote = await adapter.get_quote(test_request)
                health_status[dex_type] = quote is not None
            except Exception as e:
                self.logger.error(f"Health check failed for {dex_type.value}: {e}")
                health_status[dex_type] = False
        
        return health_status


# Global instance
_multi_dex_manager = None


def get_multi_dex_manager() -> MultiDEXManager:
    """Get global MultiDEXManager instance"""
    global _multi_dex_manager
    if _multi_dex_manager is None:
        _multi_dex_manager = MultiDEXManager()
    return _multi_dex_manager


if __name__ == "__main__":
    # Test multi-DEX functionality
    async def test_multi_dex():
        manager = get_multi_dex_manager()
        
        # Test quote request
        request = QuoteRequest(
            input_mint="So11111111111111111111111111111111111111112",  # WSOL
            output_mint="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
            amount=1000000000,  # 1 SOL
            slippage_bps=100
        )
        
        # Get all quotes
        quotes = await manager.get_all_quotes(request)
        print(f"Got {len(quotes)} quotes")
        
        for quote in quotes:
            print(f"{quote.dex.value}: {quote.output_amount} output, {quote.price_impact}% impact")
        
        # Get best quote
        best_quote = await manager.get_best_quote(request)
        if best_quote:
            print(f"Best quote: {best_quote.dex.value} with {best_quote.output_amount} output")
        
        # Health check
        health = await manager.health_check()
        print(f"Health status: {health}")
    
    asyncio.run(test_multi_dex())