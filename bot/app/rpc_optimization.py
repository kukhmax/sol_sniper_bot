import asyncio
import time
import json
from typing import Dict, Any, Optional, List, Callable, Union
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import threading
from contextlib import asynccontextmanager
import hashlib
from collections import defaultdict
import logging

from solana.rpc.api import Client
from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Commitment, Finalized, Confirmed
from solana.exceptions import SolanaRpcException
from solders.pubkey import Pubkey
from solders.signature import Signature

from app.enhanced_logging import get_enhanced_logger


@dataclass
class CacheEntry:
    """Cache entry with expiration"""
    data: Any
    timestamp: datetime
    ttl_seconds: int
    access_count: int = 0
    last_access: datetime = field(default_factory=datetime.now)
    
    def is_expired(self) -> bool:
        """Check if cache entry is expired"""
        return datetime.now() - self.timestamp > timedelta(seconds=self.ttl_seconds)
    
    def access(self) -> Any:
        """Access cached data and update stats"""
        self.access_count += 1
        self.last_access = datetime.now()
        return self.data


@dataclass
class RpcStats:
    """RPC performance statistics"""
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    total_response_time: float = 0.0
    min_response_time: float = float('inf')
    max_response_time: float = 0.0
    retry_count: int = 0
    
    @property
    def success_rate(self) -> float:
        """Calculate success rate percentage"""
        if self.total_requests == 0:
            return 0.0
        return (self.successful_requests / self.total_requests) * 100
    
    @property
    def cache_hit_rate(self) -> float:
        """Calculate cache hit rate percentage"""
        total_cache_requests = self.cache_hits + self.cache_misses
        if total_cache_requests == 0:
            return 0.0
        return (self.cache_hits / total_cache_requests) * 100
    
    @property
    def avg_response_time(self) -> float:
        """Calculate average response time"""
        if self.successful_requests == 0:
            return 0.0
        return self.total_response_time / self.successful_requests


class RpcCache:
    """Thread-safe RPC response cache"""
    
    def __init__(self, max_size: int = 1000, default_ttl: int = 30):
        self.max_size = max_size
        self.default_ttl = default_ttl
        self.cache: Dict[str, CacheEntry] = {}
        self.lock = threading.RLock()
        self.logger = get_enhanced_logger()
    
    def _generate_key(self, method: str, params: tuple, commitment: Optional[str] = None) -> str:
        """Generate cache key from method and parameters"""
        key_data = {
            'method': method,
            'params': params,
            'commitment': commitment
        }
        key_str = json.dumps(key_data, sort_keys=True, default=str)
        return hashlib.md5(key_str.encode()).hexdigest()
    
    def get(self, method: str, params: tuple, commitment: Optional[str] = None) -> Optional[Any]:
        """Get cached response"""
        key = self._generate_key(method, params, commitment)
        
        with self.lock:
            entry = self.cache.get(key)
            if entry and not entry.is_expired():
                self.logger.debug(f"Cache hit for {method}")
                return entry.access()
            elif entry:
                # Remove expired entry
                del self.cache[key]
                self.logger.debug(f"Cache expired for {method}")
        
        return None
    
    def set(self, method: str, params: tuple, data: Any, 
           ttl: Optional[int] = None, commitment: Optional[str] = None):
        """Set cached response"""
        key = self._generate_key(method, params, commitment)
        ttl = ttl or self.default_ttl
        
        with self.lock:
            # Clean up if cache is full
            if len(self.cache) >= self.max_size:
                self._cleanup_cache()
            
            self.cache[key] = CacheEntry(
                data=data,
                timestamp=datetime.now(),
                ttl_seconds=ttl
            )
            
            self.logger.debug(f"Cached response for {method} (TTL: {ttl}s)")
    
    def _cleanup_cache(self):
        """Remove expired and least recently used entries"""
        now = datetime.now()
        
        # Remove expired entries
        expired_keys = [
            key for key, entry in self.cache.items() 
            if entry.is_expired()
        ]
        
        for key in expired_keys:
            del self.cache[key]
        
        # If still too many entries, remove least recently used
        if len(self.cache) >= self.max_size:
            sorted_entries = sorted(
                self.cache.items(),
                key=lambda x: x[1].last_access
            )
            
            # Remove oldest 25% of entries
            remove_count = len(sorted_entries) // 4
            for key, _ in sorted_entries[:remove_count]:
                del self.cache[key]
        
        self.logger.debug(f"Cache cleanup completed. Size: {len(self.cache)}")
    
    def clear(self):
        """Clear all cached entries"""
        with self.lock:
            self.cache.clear()
            self.logger.info("Cache cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        with self.lock:
            total_entries = len(self.cache)
            expired_entries = sum(1 for entry in self.cache.values() if entry.is_expired())
            total_accesses = sum(entry.access_count for entry in self.cache.values())
            
            return {
                'total_entries': total_entries,
                'expired_entries': expired_entries,
                'active_entries': total_entries - expired_entries,
                'total_accesses': total_accesses,
                'max_size': self.max_size
            }


class RpcConnectionPool:
    """Connection pool for RPC clients"""
    
    def __init__(self, rpc_urls: List[str], max_connections: int = 10):
        self.rpc_urls = rpc_urls
        self.max_connections = max_connections
        self.connections: Dict[str, List[Client]] = defaultdict(list)
        self.async_connections: Dict[str, List[AsyncClient]] = defaultdict(list)
        self.connection_stats: Dict[str, RpcStats] = defaultdict(RpcStats)
        self.lock = threading.RLock()
        self.logger = get_enhanced_logger()
        
        # Initialize connections
        self._initialize_connections()
    
    def _initialize_connections(self):
        """Initialize connection pools for each RPC URL"""
        for url in self.rpc_urls:
            # Create sync connections
            for _ in range(min(3, self.max_connections)):
                try:
                    client = Client(url)
                    self.connections[url].append(client)
                except Exception as e:
                    self.logger.error(f"Failed to create connection to {url}: {e}")
            
            # Create async connections
            for _ in range(min(3, self.max_connections)):
                try:
                    async_client = AsyncClient(url)
                    self.async_connections[url].append(async_client)
                except Exception as e:
                    self.logger.error(f"Failed to create async connection to {url}: {e}")
        
        self.logger.info(f"Initialized connection pools for {len(self.rpc_urls)} RPC endpoints")
    
    def get_best_rpc_url(self) -> str:
        """Get RPC URL with best performance"""
        if not self.rpc_urls:
            raise ValueError("No RPC URLs configured")
        
        # Sort by success rate and average response time
        sorted_urls = sorted(
            self.rpc_urls,
            key=lambda url: (
                -self.connection_stats[url].success_rate,
                self.connection_stats[url].avg_response_time
            )
        )
        
        return sorted_urls[0]
    
    @asynccontextmanager
    async def get_connection(self, url: Optional[str] = None, async_client: bool = False):
        """Get connection from pool"""
        if url is None:
            url = self.get_best_rpc_url()
        
        with self.lock:
            if async_client:
                pool = self.async_connections[url]
                if not pool:
                    # Create new async connection if pool is empty
                    connection = AsyncClient(url)
                else:
                    connection = pool.pop()
            else:
                pool = self.connections[url]
                if not pool:
                    # Create new sync connection if pool is empty
                    connection = Client(url)
                else:
                    connection = pool.pop()
        
        try:
            yield connection
        finally:
            # Return connection to pool
            with self.lock:
                if async_client:
                    if len(self.async_connections[url]) < self.max_connections:
                        self.async_connections[url].append(connection)
                else:
                    if len(self.connections[url]) < self.max_connections:
                        self.connections[url].append(connection)
    
    def update_stats(self, url: str, success: bool, response_time: float, retries: int = 0):
        """Update connection statistics"""
        stats = self.connection_stats[url]
        stats.total_requests += 1
        
        if success:
            stats.successful_requests += 1
            stats.total_response_time += response_time
            stats.min_response_time = min(stats.min_response_time, response_time)
            stats.max_response_time = max(stats.max_response_time, response_time)
        else:
            stats.failed_requests += 1
        
        stats.retry_count += retries
    
    def get_stats(self) -> Dict[str, Dict[str, Any]]:
        """Get connection pool statistics"""
        return {
            url: {
                'total_requests': stats.total_requests,
                'success_rate': stats.success_rate,
                'avg_response_time': stats.avg_response_time,
                'min_response_time': stats.min_response_time if stats.min_response_time != float('inf') else 0,
                'max_response_time': stats.max_response_time,
                'retry_count': stats.retry_count,
                'active_connections': len(self.connections[url]),
                'active_async_connections': len(self.async_connections[url])
            }
            for url, stats in self.connection_stats.items()
        }


class OptimizedRpcClient:
    """Optimized RPC client with caching, pooling, and retry logic"""
    
    def __init__(self, rpc_urls: List[str], cache_size: int = 1000, 
                 max_retries: int = 3, retry_delay: float = 1.0):
        self.rpc_urls = rpc_urls
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        
        self.cache = RpcCache(max_size=cache_size)
        self.connection_pool = RpcConnectionPool(rpc_urls)
        self.logger = get_enhanced_logger()
        
        # Method-specific cache TTL settings
        self.cache_ttl = {
            'get_account_info': 10,  # Account info changes frequently
            'get_token_accounts_by_owner': 15,
            'get_signatures_for_address': 5,
            'get_transaction': 300,  # Transactions are immutable
            'get_block': 300,
            'get_slot': 2,  # Slot changes very frequently
            'get_block_height': 5,
            'get_health': 30,
            'get_version': 3600,  # Version rarely changes
        }
        
        # Methods that should not be cached
        self.no_cache_methods = {
            'send_transaction',
            'send_raw_transaction',
            'simulate_transaction'
        }
    
    async def call_rpc_method(self, method: str, *args, 
                            commitment: Optional[Commitment] = None,
                            cache_ttl: Optional[int] = None,
                            force_refresh: bool = False,
                            **kwargs) -> Any:
        """Call RPC method with optimization"""
        # Convert args to tuple for hashing
        params = tuple(str(arg) for arg in args)
        commitment_str = str(commitment) if commitment else None
        
        # Check cache first (unless force refresh or method shouldn't be cached)
        if not force_refresh and method not in self.no_cache_methods:
            cached_result = self.cache.get(method, params, commitment_str)
            if cached_result is not None:
                self.connection_pool.connection_stats[self.connection_pool.get_best_rpc_url()].cache_hits += 1
                return cached_result
            else:
                self.connection_pool.connection_stats[self.connection_pool.get_best_rpc_url()].cache_misses += 1
        
        # Execute RPC call with retries
        last_exception = None
        
        for attempt in range(self.max_retries + 1):
            rpc_url = self.connection_pool.get_best_rpc_url()
            start_time = time.time()
            
            try:
                async with self.connection_pool.get_connection(rpc_url, async_client=True) as client:
                    # Get the method from client
                    if hasattr(client, method):
                        rpc_method = getattr(client, method)
                        
                        # Call the method
                        if commitment:
                            result = await rpc_method(*args, commitment=commitment, **kwargs)
                        else:
                            result = await rpc_method(*args, **kwargs)
                        
                        response_time = (time.time() - start_time) * 1000
                        
                        # Update stats
                        self.connection_pool.update_stats(rpc_url, True, response_time, attempt)
                        
                        # Cache result if applicable
                        if method not in self.no_cache_methods:
                            ttl = cache_ttl or self.cache_ttl.get(method, 30)
                            self.cache.set(method, params, result, ttl, commitment_str)
                        
                        self.logger.debug(
                            f"RPC call successful: {method} (attempt {attempt + 1}, {response_time:.1f}ms)"
                        )
                        
                        return result
                    else:
                        raise AttributeError(f"Method {method} not found on client")
            
            except Exception as e:
                last_exception = e
                response_time = (time.time() - start_time) * 1000
                
                # Update stats
                self.connection_pool.update_stats(rpc_url, False, response_time, attempt)
                
                self.logger.warning(
                    f"RPC call failed: {method} (attempt {attempt + 1}/{self.max_retries + 1}): {e}"
                )
                
                # Don't retry on certain errors
                if isinstance(e, (ValueError, TypeError)):
                    break
                
                # Wait before retry
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_delay * (2 ** attempt))  # Exponential backoff
        
        # All retries failed
        self.logger.error(f"RPC call failed after {self.max_retries + 1} attempts: {method}")
        raise last_exception
    
    # Convenience methods for common RPC calls
    async def get_account_info(self, pubkey: Pubkey, commitment: Optional[Commitment] = None):
        """Get account info with caching"""
        return await self.call_rpc_method('get_account_info', pubkey, commitment=commitment)
    
    async def get_token_accounts_by_owner(self, owner: Pubkey, mint: Optional[Pubkey] = None,
                                        commitment: Optional[Commitment] = None):
        """Get token accounts by owner with caching"""
        if mint:
            return await self.call_rpc_method(
                'get_token_accounts_by_owner', 
                owner, 
                {'mint': mint},
                commitment=commitment
            )
        else:
            return await self.call_rpc_method(
                'get_token_accounts_by_owner',
                owner,
                {'programId': 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'},
                commitment=commitment
            )
    
    async def get_signatures_for_address(self, address: Pubkey, limit: int = 1000,
                                       commitment: Optional[Commitment] = None):
        """Get signatures for address with caching"""
        return await self.call_rpc_method(
            'get_signatures_for_address',
            address,
            {'limit': limit},
            commitment=commitment,
            cache_ttl=5  # Short cache for signatures
        )
    
    async def get_transaction(self, signature: Signature, 
                            commitment: Optional[Commitment] = None):
        """Get transaction with long-term caching"""
        return await self.call_rpc_method(
            'get_transaction',
            signature,
            commitment=commitment,
            cache_ttl=300  # Long cache for immutable transactions
        )
    
    async def send_transaction(self, transaction, **kwargs):
        """Send transaction (no caching)"""
        return await self.call_rpc_method('send_transaction', transaction, **kwargs)
    
    def get_performance_stats(self) -> Dict[str, Any]:
        """Get comprehensive performance statistics"""
        return {
            'cache_stats': self.cache.get_stats(),
            'connection_stats': self.connection_pool.get_stats(),
            'rpc_urls': self.rpc_urls
        }
    
    def clear_cache(self):
        """Clear all cached data"""
        self.cache.clear()
    
    async def health_check(self) -> Dict[str, Any]:
        """Perform health check on all RPC endpoints"""
        results = {}
        
        for url in self.rpc_urls:
            try:
                start_time = time.time()
                async with self.connection_pool.get_connection(url, async_client=True) as client:
                    health = await client.get_health()
                    response_time = (time.time() - start_time) * 1000
                    
                    results[url] = {
                        'status': 'healthy',
                        'response_time_ms': response_time,
                        'health_response': str(health)
                    }
            except Exception as e:
                results[url] = {
                    'status': 'unhealthy',
                    'error': str(e)
                }
        
        return results


# Global optimized RPC client instance
_optimized_rpc_client = None


def get_optimized_rpc_client(rpc_urls: Optional[List[str]] = None) -> OptimizedRpcClient:
    """Get global optimized RPC client instance"""
    global _optimized_rpc_client
    
    if _optimized_rpc_client is None:
        if rpc_urls is None:
            # Default RPC URLs
            from app.config import RPC, MAIN_RPC
            rpc_urls = [RPC, MAIN_RPC] if RPC != MAIN_RPC else [RPC]
        
        _optimized_rpc_client = OptimizedRpcClient(rpc_urls)
    
    return _optimized_rpc_client


if __name__ == "__main__":
    # Test optimized RPC client
    import asyncio
    from solders.pubkey import Pubkey
    
    async def test_rpc_optimization():
        # Test with multiple RPC endpoints
        rpc_urls = [
            "https://api.mainnet-beta.solana.com",
            "https://solana-api.projectserum.com"
        ]
        
        client = OptimizedRpcClient(rpc_urls)
        
        # Test account info (should be cached)
        test_pubkey = Pubkey.from_string("11111111111111111111111111111112")
        
        print("Testing account info (first call - should miss cache)")
        start_time = time.time()
        result1 = await client.get_account_info(test_pubkey)
        time1 = time.time() - start_time
        print(f"First call: {time1*1000:.1f}ms")
        
        print("Testing account info (second call - should hit cache)")
        start_time = time.time()
        result2 = await client.get_account_info(test_pubkey)
        time2 = time.time() - start_time
        print(f"Second call: {time2*1000:.1f}ms")
        
        # Test health check
        print("\nTesting health check")
        health_results = await client.health_check()
        for url, result in health_results.items():
            print(f"  {url}: {result['status']}")
        
        # Print performance stats
        print("\nPerformance statistics:")
        stats = client.get_performance_stats()
        print(f"Cache stats: {stats['cache_stats']}")
        print(f"Connection stats: {stats['connection_stats']}")
    
    asyncio.run(test_rpc_optimization())