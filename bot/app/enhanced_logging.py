import logging
import logging.handlers
import json
import os
import sys
import traceback
from datetime import datetime
from typing import Dict, Any, Optional
from contextlib import contextmanager
import uuid
import threading
from pathlib import Path

from colorama import Fore, Style, init

# Initialize colorama
init()


class CorrelationIdFilter(logging.Filter):
    """Add correlation ID to log records for request tracing"""
    
    def __init__(self):
        super().__init__()
        self._local = threading.local()
    
    def set_correlation_id(self, correlation_id: str):
        """Set correlation ID for current thread"""
        self._local.correlation_id = correlation_id
    
    def get_correlation_id(self) -> str:
        """Get correlation ID for current thread"""
        return getattr(self._local, 'correlation_id', str(uuid.uuid4())[:8])
    
    def filter(self, record):
        record.correlation_id = self.get_correlation_id()
        return True


class SensitiveDataFilter(logging.Filter):
    """Filter out sensitive information from logs"""
    
    SENSITIVE_PATTERNS = [
        "helius-rpc.com/?api-key=",
        "HTTP Request: POST https://mainnet",
        "HTTP Response: 200 OK",
        "Got difference for",
        "private_key",
        "api_key",
        "secret",
        "password",
        "token=",
        "authorization",
        "bearer "
    ]
    
    def filter(self, record):
        message = record.getMessage().lower()
        return not any(pattern.lower() in message for pattern in self.SENSITIVE_PATTERNS)


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging"""
    
    def __init__(self, include_extra_fields=True):
        super().__init__()
        self.include_extra_fields = include_extra_fields
    
    def format(self, record):
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
            "correlation_id": getattr(record, 'correlation_id', 'unknown')
        }
        
        # Add exception info if present
        if record.exc_info:
            log_entry["exception"] = {
                "type": record.exc_info[0].__name__,
                "message": str(record.exc_info[1]),
                "traceback": traceback.format_exception(*record.exc_info)
            }
        
        # Add extra fields if enabled
        if self.include_extra_fields:
            for key, value in record.__dict__.items():
                if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 'pathname',
                              'filename', 'module', 'lineno', 'funcName', 'created',
                              'msecs', 'relativeCreated', 'thread', 'threadName',
                              'processName', 'process', 'getMessage', 'exc_info',
                              'exc_text', 'stack_info', 'correlation_id']:
                    log_entry["extra"] = log_entry.get("extra", {})
                    log_entry["extra"][key] = value
        
        return json.dumps(log_entry, ensure_ascii=False, default=str)


class ColoredConsoleFormatter(logging.Formatter):
    """Colored console formatter for better readability"""
    
    COLORS = {
        'DEBUG': Fore.BLUE,
        'INFO': Fore.GREEN,
        'WARNING': Fore.YELLOW,
        'ERROR': Fore.RED,
        'CRITICAL': Fore.RED + Style.BRIGHT,
    }
    
    def format(self, record):
        color = self.COLORS.get(record.levelname, '')
        
        # Format timestamp
        timestamp = datetime.fromtimestamp(record.created).strftime('%H:%M:%S')
        
        # Format correlation ID
        correlation_id = getattr(record, 'correlation_id', 'unknown')[:8]
        
        # Format message
        message = record.getMessage()
        
        # Format location
        location = f"{record.filename}:{record.lineno}"
        
        formatted = (
            f"{color}{timestamp}{Style.RESET_ALL} "
            f"{color}[{record.levelname:8}]{Style.RESET_ALL} "
            f"[{correlation_id}] "
            f"{message} "
            f"{Fore.CYAN}({location}){Style.RESET_ALL}"
        )
        
        # Add exception info if present
        if record.exc_info:
            formatted += "\n" + self.formatException(record.exc_info)
        
        return formatted


class TradingContextFilter(logging.Filter):
    """Add trading context to log records"""
    
    def __init__(self):
        super().__init__()
        self._local = threading.local()
    
    def set_trading_context(self, token_symbol: str = None, pair_address: str = None, 
                          transaction_type: str = None):
        """Set trading context for current thread"""
        self._local.token_symbol = token_symbol
        self._local.pair_address = pair_address
        self._local.transaction_type = transaction_type
    
    def clear_trading_context(self):
        """Clear trading context"""
        self._local.token_symbol = None
        self._local.pair_address = None
        self._local.transaction_type = None
    
    def filter(self, record):
        record.token_symbol = getattr(self._local, 'token_symbol', None)
        record.pair_address = getattr(self._local, 'pair_address', None)
        record.transaction_type = getattr(self._local, 'transaction_type', None)
        return True


class EnhancedLogger:
    """Enhanced logger with structured logging and context management"""
    
    def __init__(self, name: str = "sniper_bot", log_dir: str = "logs"):
        self.name = name
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)
        
        # Create filters
        self.correlation_filter = CorrelationIdFilter()
        self.sensitive_filter = SensitiveDataFilter()
        self.trading_filter = TradingContextFilter()
        
        # Setup logger
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)
        
        # Clear existing handlers
        self.logger.handlers.clear()
        
        # Add filters to logger
        self.logger.addFilter(self.correlation_filter)
        self.logger.addFilter(self.sensitive_filter)
        self.logger.addFilter(self.trading_filter)
        
        self._setup_handlers()
    
    def _setup_handlers(self):
        """Setup log handlers"""
        
        # Console handler with colored output
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = ColoredConsoleFormatter()
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)
        
        # JSON file handler for structured logs
        json_file_handler = logging.handlers.RotatingFileHandler(
            self.log_dir / "bot_structured.jsonl",
            maxBytes=50*1024*1024,  # 50MB
            backupCount=10,
            encoding='utf-8'
        )
        json_file_handler.setLevel(logging.DEBUG)
        json_formatter = JSONFormatter()
        json_file_handler.setFormatter(json_formatter)
        self.logger.addHandler(json_file_handler)
        
        # Human-readable file handler
        text_file_handler = logging.handlers.RotatingFileHandler(
            self.log_dir / "bot_readable.log",
            maxBytes=20*1024*1024,  # 20MB
            backupCount=5,
            encoding='utf-8'
        )
        text_file_handler.setLevel(logging.INFO)
        text_formatter = logging.Formatter(
            "%(asctime)s - %(levelname)s - [%(correlation_id)s] - %(message)s - [%(filename)s:%(lineno)d]",
            datefmt="%Y-%m-%d %H:%M:%S"
        )
        text_file_handler.setFormatter(text_formatter)
        self.logger.addHandler(text_file_handler)
        
        # Error-only file handler
        error_file_handler = logging.handlers.RotatingFileHandler(
            self.log_dir / "bot_errors.log",
            maxBytes=10*1024*1024,  # 10MB
            backupCount=3,
            encoding='utf-8'
        )
        error_file_handler.setLevel(logging.ERROR)
        error_formatter = logging.Formatter(
            "%(asctime)s - %(levelname)s - [%(correlation_id)s] - %(message)s\n"
            "Location: %(pathname)s:%(lineno)d in %(funcName)s\n"
            "Token: %(token_symbol)s | Pair: %(pair_address)s | Type: %(transaction_type)s\n",
            datefmt="%Y-%m-%d %H:%M:%S"
        )
        error_file_handler.setFormatter(error_formatter)
        self.logger.addHandler(error_file_handler)
        
        # Trading-specific handler
        trading_file_handler = logging.handlers.RotatingFileHandler(
            self.log_dir / "trading.log",
            maxBytes=30*1024*1024,  # 30MB
            backupCount=7,
            encoding='utf-8'
        )
        trading_file_handler.setLevel(logging.INFO)
        trading_formatter = logging.Formatter(
            "%(asctime)s - %(levelname)s - [%(correlation_id)s] - %(token_symbol)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )
        trading_file_handler.setFormatter(trading_formatter)
        
        # Add filter to only log trading-related messages
        class TradingOnlyFilter(logging.Filter):
            def filter(self, record):
                return getattr(record, 'token_symbol', None) is not None
        
        trading_file_handler.addFilter(TradingOnlyFilter())
        self.logger.addHandler(trading_file_handler)
    
    @contextmanager
    def correlation_context(self, correlation_id: str = None):
        """Context manager for correlation ID"""
        if correlation_id is None:
            correlation_id = str(uuid.uuid4())[:8]
        
        old_id = self.correlation_filter.get_correlation_id()
        self.correlation_filter.set_correlation_id(correlation_id)
        try:
            yield correlation_id
        finally:
            self.correlation_filter.set_correlation_id(old_id)
    
    @contextmanager
    def trading_context(self, token_symbol: str = None, pair_address: str = None, 
                       transaction_type: str = None):
        """Context manager for trading context"""
        self.trading_filter.set_trading_context(token_symbol, pair_address, transaction_type)
        try:
            yield
        finally:
            self.trading_filter.clear_trading_context()
    
    def log_transaction_start(self, transaction_type: str, token_symbol: str, 
                            pair_address: str, amount: float, **kwargs):
        """Log transaction start with context"""
        with self.trading_context(token_symbol, pair_address, transaction_type):
            self.logger.info(
                f"Starting {transaction_type} transaction",
                extra={
                    "event_type": "transaction_start",
                    "amount": amount,
                    **kwargs
                }
            )
    
    def log_transaction_success(self, transaction_type: str, token_symbol: str,
                              signature: str, **kwargs):
        """Log successful transaction"""
        with self.trading_context(token_symbol, transaction_type=transaction_type):
            self.logger.info(
                f"{transaction_type.capitalize()} transaction successful",
                extra={
                    "event_type": "transaction_success",
                    "signature": signature,
                    **kwargs
                }
            )
    
    def log_transaction_error(self, transaction_type: str, token_symbol: str,
                            error: Exception, **kwargs):
        """Log transaction error"""
        with self.trading_context(token_symbol, transaction_type=transaction_type):
            self.logger.error(
                f"{transaction_type.capitalize()} transaction failed: {error}",
                extra={
                    "event_type": "transaction_error",
                    "error_type": type(error).__name__,
                    **kwargs
                },
                exc_info=True
            )
    
    def log_pnl_update(self, token_symbol: str, pnl: float, max_pnl: float, 
                      current_price: float, **kwargs):
        """Log PnL update"""
        with self.trading_context(token_symbol):
            self.logger.info(
                f"PnL update: {pnl:.2f}% (max: {max_pnl:.2f}%)",
                extra={
                    "event_type": "pnl_update",
                    "pnl": pnl,
                    "max_pnl": max_pnl,
                    "current_price": current_price,
                    **kwargs
                }
            )
    
    def log_risk_check(self, token_symbol: str, risk_score: float, 
                      risk_description: str, passed: bool):
        """Log risk check result"""
        with self.trading_context(token_symbol):
            level = logging.INFO if passed else logging.WARNING
            self.logger.log(
                level,
                f"Risk check {'passed' if passed else 'failed'}: {risk_description}",
                extra={
                    "event_type": "risk_check",
                    "risk_score": risk_score,
                    "risk_description": risk_description,
                    "passed": passed
                }
            )
    
    def log_performance_metric(self, metric_name: str, value: float, 
                             unit: str = "", **kwargs):
        """Log performance metric"""
        self.logger.info(
            f"Performance metric - {metric_name}: {value}{unit}",
            extra={
                "event_type": "performance_metric",
                "metric_name": metric_name,
                "metric_value": value,
                "metric_unit": unit,
                **kwargs
            }
        )
    
    def debug(self, message: str, **kwargs):
        """Debug level logging"""
        self.logger.debug(message, extra=kwargs)
    
    def info(self, message: str, **kwargs):
        """Info level logging"""
        self.logger.info(message, extra=kwargs)
    
    def warning(self, message: str, **kwargs):
        """Warning level logging"""
        self.logger.warning(message, extra=kwargs)
    
    def error(self, message: str, **kwargs):
        """Error level logging"""
        self.logger.error(message, extra=kwargs)
    
    def critical(self, message: str, **kwargs):
        """Critical level logging"""
        self.logger.critical(message, extra=kwargs)
    
    def exception(self, message: str, **kwargs):
        """Exception logging with traceback"""
        self.logger.exception(message, extra=kwargs)


# Global enhanced logger instance
_enhanced_logger = None


def get_enhanced_logger(name: str = "sniper_bot") -> EnhancedLogger:
    """Get global enhanced logger instance"""
    global _enhanced_logger
    if _enhanced_logger is None:
        _enhanced_logger = EnhancedLogger(name)
    return _enhanced_logger


def setup_enhanced_logging(log_level: str = "INFO", log_dir: str = "logs") -> EnhancedLogger:
    """Setup enhanced logging system"""
    # Set root logger level
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    logging.getLogger().setLevel(numeric_level)
    
    # Create enhanced logger
    enhanced_logger = EnhancedLogger(log_dir=log_dir)
    
    # Suppress noisy third-party loggers
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("solana").setLevel(logging.WARNING)
    
    enhanced_logger.info("Enhanced logging system initialized", 
                        extra={"log_level": log_level, "log_dir": log_dir})
    
    return enhanced_logger


if __name__ == "__main__":
    # Test enhanced logging
    logger = setup_enhanced_logging("DEBUG", "test_logs")
    
    # Test correlation context
    with logger.correlation_context("test-123") as correlation_id:
        logger.info(f"Testing correlation ID: {correlation_id}")
        
        # Test trading context
        with logger.trading_context("TEST", "test_pair_123", "buy"):
            logger.log_transaction_start("buy", "TEST", "test_pair_123", 0.1, slippage=5.0)
            logger.log_pnl_update("TEST", 15.5, 20.0, 0.00015)
            logger.log_risk_check("TEST", 85.0, "Low risk token", True)
    
    # Test error logging
    try:
        raise ValueError("Test error for logging")
    except Exception as e:
        logger.log_transaction_error("buy", "TEST", e, amount=0.1)
    
    # Test performance logging
    logger.log_performance_metric("rpc_response_time", 150.5, "ms")
    
    logger.info("Enhanced logging test completed")