import sqlite3
import logging
import json
from datetime import datetime
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict
from contextlib import contextmanager
import threading


@dataclass
class Transaction:
    """Transaction data model"""
    id: Optional[int] = None
    signature: str = ""
    token_mint: str = ""
    token_symbol: str = ""
    token_name: str = ""
    pair_address: str = ""
    transaction_type: str = ""  # 'buy' or 'sell'
    sol_amount: float = 0.0
    token_amount: float = 0.0
    price: float = 0.0
    slippage: float = 0.0
    priority_fee: float = 0.0
    status: str = "pending"  # 'pending', 'confirmed', 'failed'
    pnl_percentage: Optional[float] = None
    max_pnl: Optional[float] = None
    created_at: Optional[str] = None
    confirmed_at: Optional[str] = None
    metadata: Optional[str] = None  # JSON string for additional data


@dataclass
class TokenInfo:
    """Token information data model"""
    id: Optional[int] = None
    mint_address: str = ""
    symbol: str = ""
    name: str = ""
    pair_address: str = ""
    decimals: int = 9
    is_blacklisted: bool = False
    risk_score: Optional[float] = None
    risk_description: Optional[str] = None
    first_seen: Optional[str] = None
    last_traded: Optional[str] = None
    total_trades: int = 0
    total_volume_sol: float = 0.0
    metadata: Optional[str] = None


@dataclass
class BotSettings:
    """Bot settings data model"""
    id: Optional[int] = None
    key: str = ""
    value: str = ""
    value_type: str = "string"  # 'string', 'int', 'float', 'bool', 'json'
    description: Optional[str] = None
    updated_at: Optional[str] = None


@dataclass
class TradingStats:
    """Trading statistics data model"""
    id: Optional[int] = None
    date: str = ""
    total_trades: int = 0
    successful_trades: int = 0
    failed_trades: int = 0
    total_volume_sol: float = 0.0
    total_pnl: float = 0.0
    max_daily_pnl: float = 0.0
    min_daily_pnl: float = 0.0
    avg_trade_size: float = 0.0
    best_trade_pnl: float = 0.0
    worst_trade_pnl: float = 0.0
    created_at: Optional[str] = None


class DatabaseManager:
    """SQLite database manager for the sniper bot"""
    
    def __init__(self, db_path: str = "data/sniper_bot.db"):
        self.db_path = db_path
        self._local = threading.local()
        self.init_database()
    
    def get_connection(self) -> sqlite3.Connection:
        """Get thread-local database connection"""
        if not hasattr(self._local, 'connection'):
            self._local.connection = sqlite3.connect(
                self.db_path, 
                check_same_thread=False,
                timeout=30.0
            )
            self._local.connection.row_factory = sqlite3.Row
            # Enable WAL mode for better concurrency
            self._local.connection.execute("PRAGMA journal_mode=WAL")
            self._local.connection.execute("PRAGMA synchronous=NORMAL")
            self._local.connection.execute("PRAGMA cache_size=10000")
            self._local.connection.execute("PRAGMA temp_store=MEMORY")
        return self._local.connection
    
    @contextmanager
    def get_cursor(self):
        """Context manager for database cursor"""
        conn = self.get_connection()
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except Exception as e:
            conn.rollback()
            logging.error(f"Database error: {e}")
            raise
        finally:
            cursor.close()
    
    def init_database(self):
        """Initialize database with all required tables"""
        import os
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        with self.get_cursor() as cursor:
            # Transactions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    signature TEXT UNIQUE NOT NULL,
                    token_mint TEXT NOT NULL,
                    token_symbol TEXT,
                    token_name TEXT,
                    pair_address TEXT,
                    transaction_type TEXT NOT NULL CHECK (transaction_type IN ('buy', 'sell')),
                    sol_amount REAL NOT NULL,
                    token_amount REAL NOT NULL,
                    price REAL NOT NULL,
                    slippage REAL DEFAULT 0,
                    priority_fee REAL DEFAULT 0,
                    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'failed')),
                    pnl_percentage REAL,
                    max_pnl REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    confirmed_at TIMESTAMP,
                    metadata TEXT
                )
            """)
            
            # Token info table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS token_info (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mint_address TEXT UNIQUE NOT NULL,
                    symbol TEXT,
                    name TEXT,
                    pair_address TEXT,
                    decimals INTEGER DEFAULT 9,
                    is_blacklisted BOOLEAN DEFAULT FALSE,
                    risk_score REAL,
                    risk_description TEXT,
                    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_traded TIMESTAMP,
                    total_trades INTEGER DEFAULT 0,
                    total_volume_sol REAL DEFAULT 0,
                    metadata TEXT
                )
            """)
            
            # Bot settings table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS bot_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT UNIQUE NOT NULL,
                    value TEXT NOT NULL,
                    value_type TEXT DEFAULT 'string' CHECK (value_type IN ('string', 'int', 'float', 'bool', 'json')),
                    description TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Trading statistics table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trading_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT UNIQUE NOT NULL,
                    total_trades INTEGER DEFAULT 0,
                    successful_trades INTEGER DEFAULT 0,
                    failed_trades INTEGER DEFAULT 0,
                    total_volume_sol REAL DEFAULT 0,
                    total_pnl REAL DEFAULT 0,
                    max_daily_pnl REAL DEFAULT 0,
                    min_daily_pnl REAL DEFAULT 0,
                    avg_trade_size REAL DEFAULT 0,
                    best_trade_pnl REAL DEFAULT 0,
                    worst_trade_pnl REAL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Create indexes for better performance
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_signature ON transactions(signature)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_token_mint ON transactions(token_mint)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_created_at ON transactions(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_type ON transactions(transaction_type)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_token_info_mint ON token_info(mint_address)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_token_info_symbol ON token_info(symbol)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_bot_settings_key ON bot_settings(key)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trading_stats_date ON trading_stats(date)")
            
            logging.info("Database initialized successfully")
    
    # Transaction methods
    def save_transaction(self, transaction: Transaction) -> int:
        """Save transaction to database"""
        with self.get_cursor() as cursor:
            if transaction.created_at is None:
                transaction.created_at = datetime.now().isoformat()
            
            cursor.execute("""
                INSERT OR REPLACE INTO transactions 
                (signature, token_mint, token_symbol, token_name, pair_address, 
                 transaction_type, sol_amount, token_amount, price, slippage, 
                 priority_fee, status, pnl_percentage, max_pnl, created_at, 
                 confirmed_at, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                transaction.signature, transaction.token_mint, transaction.token_symbol,
                transaction.token_name, transaction.pair_address, transaction.transaction_type,
                transaction.sol_amount, transaction.token_amount, transaction.price,
                transaction.slippage, transaction.priority_fee, transaction.status,
                transaction.pnl_percentage, transaction.max_pnl, transaction.created_at,
                transaction.confirmed_at, transaction.metadata
            ))
            return cursor.lastrowid
    
    def get_transaction(self, signature: str) -> Optional[Transaction]:
        """Get transaction by signature"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM transactions WHERE signature = ?", (signature,))
            row = cursor.fetchone()
            if row:
                return Transaction(**dict(row))
            return None
    
    def get_transactions(self, limit: int = 100, offset: int = 0, 
                       token_mint: Optional[str] = None) -> List[Transaction]:
        """Get transactions with optional filtering"""
        with self.get_cursor() as cursor:
            query = "SELECT * FROM transactions"
            params = []
            
            if token_mint:
                query += " WHERE token_mint = ?"
                params.append(token_mint)
            
            query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            
            cursor.execute(query, params)
            return [Transaction(**dict(row)) for row in cursor.fetchall()]
    
    def update_transaction_status(self, signature: str, status: str, 
                                confirmed_at: Optional[str] = None):
        """Update transaction status"""
        with self.get_cursor() as cursor:
            if confirmed_at is None and status == 'confirmed':
                confirmed_at = datetime.now().isoformat()
            
            cursor.execute(
                "UPDATE transactions SET status = ?, confirmed_at = ? WHERE signature = ?",
                (status, confirmed_at, signature)
            )
    
    # Token info methods
    def save_token_info(self, token_info: TokenInfo) -> int:
        """Save token information"""
        with self.get_cursor() as cursor:
            if token_info.first_seen is None:
                token_info.first_seen = datetime.now().isoformat()
            
            cursor.execute("""
                INSERT OR REPLACE INTO token_info 
                (mint_address, symbol, name, pair_address, decimals, is_blacklisted,
                 risk_score, risk_description, first_seen, last_traded, total_trades,
                 total_volume_sol, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                token_info.mint_address, token_info.symbol, token_info.name,
                token_info.pair_address, token_info.decimals, token_info.is_blacklisted,
                token_info.risk_score, token_info.risk_description, token_info.first_seen,
                token_info.last_traded, token_info.total_trades, token_info.total_volume_sol,
                token_info.metadata
            ))
            return cursor.lastrowid
    
    def get_token_info(self, mint_address: str) -> Optional[TokenInfo]:
        """Get token information by mint address"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM token_info WHERE mint_address = ?", (mint_address,))
            row = cursor.fetchone()
            if row:
                return TokenInfo(**dict(row))
            return None
    
    def is_token_blacklisted(self, mint_address: str) -> bool:
        """Check if token is blacklisted"""
        with self.get_cursor() as cursor:
            cursor.execute(
                "SELECT is_blacklisted FROM token_info WHERE mint_address = ?", 
                (mint_address,)
            )
            row = cursor.fetchone()
            return bool(row and row['is_blacklisted']) if row else False
    
    def blacklist_token(self, mint_address: str, reason: str = ""):
        """Add token to blacklist"""
        with self.get_cursor() as cursor:
            cursor.execute("""
                INSERT OR REPLACE INTO token_info (mint_address, is_blacklisted, risk_description)
                VALUES (?, TRUE, ?)
            """, (mint_address, reason))
    
    # Settings methods
    def get_setting(self, key: str, default: Any = None) -> Any:
        """Get bot setting value"""
        with self.get_cursor() as cursor:
            cursor.execute("SELECT value, value_type FROM bot_settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            
            if not row:
                return default
            
            value, value_type = row['value'], row['value_type']
            
            # Convert value based on type
            if value_type == 'int':
                return int(value)
            elif value_type == 'float':
                return float(value)
            elif value_type == 'bool':
                return value.lower() in ('true', '1', 'yes')
            elif value_type == 'json':
                return json.loads(value)
            else:
                return value
    
    def set_setting(self, key: str, value: Any, description: str = ""):
        """Set bot setting value"""
        # Determine value type
        if isinstance(value, bool):
            value_type = 'bool'
            value_str = str(value).lower()
        elif isinstance(value, int):
            value_type = 'int'
            value_str = str(value)
        elif isinstance(value, float):
            value_type = 'float'
            value_str = str(value)
        elif isinstance(value, (dict, list)):
            value_type = 'json'
            value_str = json.dumps(value)
        else:
            value_type = 'string'
            value_str = str(value)
        
        with self.get_cursor() as cursor:
            cursor.execute("""
                INSERT OR REPLACE INTO bot_settings (key, value, value_type, description, updated_at)
                VALUES (?, ?, ?, ?, ?)
            """, (key, value_str, value_type, description, datetime.now().isoformat()))
    
    # Statistics methods
    def update_daily_stats(self, date: str = None):
        """Update daily trading statistics"""
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')
        
        with self.get_cursor() as cursor:
            # Calculate daily stats from transactions
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) as successful_trades,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_trades,
                    SUM(sol_amount) as total_volume_sol,
                    SUM(COALESCE(pnl_percentage, 0)) as total_pnl,
                    MAX(COALESCE(pnl_percentage, 0)) as max_pnl,
                    MIN(COALESCE(pnl_percentage, 0)) as min_pnl,
                    AVG(sol_amount) as avg_trade_size,
                    MAX(COALESCE(max_pnl, 0)) as best_trade_pnl
                FROM transactions 
                WHERE DATE(created_at) = ?
            """, (date,))
            
            stats = cursor.fetchone()
            if stats:
                cursor.execute("""
                    INSERT OR REPLACE INTO trading_stats 
                    (date, total_trades, successful_trades, failed_trades, total_volume_sol,
                     total_pnl, max_daily_pnl, min_daily_pnl, avg_trade_size, best_trade_pnl,
                     worst_trade_pnl, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    date, stats['total_trades'], stats['successful_trades'],
                    stats['failed_trades'], stats['total_volume_sol'], stats['total_pnl'],
                    stats['max_pnl'], stats['min_pnl'], stats['avg_trade_size'],
                    stats['best_trade_pnl'], stats['min_pnl'], datetime.now().isoformat()
                ))
    
    def get_daily_stats(self, date: str = None) -> Optional[TradingStats]:
        """Get daily trading statistics"""
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')
        
        with self.get_cursor() as cursor:
            cursor.execute("SELECT * FROM trading_stats WHERE date = ?", (date,))
            row = cursor.fetchone()
            if row:
                return TradingStats(**dict(row))
            return None
    
    def close(self):
        """Close database connections"""
        if hasattr(self._local, 'connection'):
            self._local.connection.close()


# Global database instance
_db_instance = None


def get_database() -> DatabaseManager:
    """Get global database instance"""
    global _db_instance
    if _db_instance is None:
        _db_instance = DatabaseManager()
    return _db_instance


if __name__ == "__main__":
    # Test database functionality
    db = DatabaseManager("test_sniper_bot.db")
    
    # Test transaction
    tx = Transaction(
        signature="test_signature_123",
        token_mint="test_mint",
        token_symbol="TEST",
        transaction_type="buy",
        sol_amount=0.1,
        token_amount=1000,
        price=0.0001
    )
    
    tx_id = db.save_transaction(tx)
    print(f"Saved transaction with ID: {tx_id}")
    
    # Test settings
    db.set_setting("sol_in", 0.005, "Default SOL amount for trades")
    db.set_setting("slippage", 10, "Default slippage percentage")
    db.set_setting("auto_trading", True, "Enable automatic trading")
    
    print(f"SOL in: {db.get_setting('sol_in')}")
    print(f"Slippage: {db.get_setting('slippage')}")
    print(f"Auto trading: {db.get_setting('auto_trading')}")
    
    # Test daily stats
    db.update_daily_stats()
    stats = db.get_daily_stats()
    if stats:
        print(f"Daily stats: {stats.total_trades} trades")
    
    db.close()
    print("Database test completed")