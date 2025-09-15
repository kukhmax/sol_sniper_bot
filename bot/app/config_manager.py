import os
import yaml
import json
from typing import Dict, Any, Optional, Union, List, Callable
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
import threading
from contextlib import contextmanager

from app.database import get_database
from app.enhanced_logging import get_enhanced_logger


@dataclass
class ConfigSchema:
    """Configuration schema definition"""
    key: str
    value_type: str  # 'str', 'int', 'float', 'bool', 'list', 'dict'
    default_value: Any
    description: str
    min_value: Optional[Union[int, float]] = None
    max_value: Optional[Union[int, float]] = None
    allowed_values: Optional[List[Any]] = None
    validation_func: Optional[Callable] = None
    requires_restart: bool = False
    category: str = "general"
    
    def validate(self, value: Any) -> bool:
        """Validate configuration value"""
        try:
            # Type validation
            if self.value_type == 'str':
                if not isinstance(value, str):
                    return False
            elif self.value_type == 'int':
                value = int(value)
                if self.min_value is not None and value < self.min_value:
                    return False
                if self.max_value is not None and value > self.max_value:
                    return False
            elif self.value_type == 'float':
                value = float(value)
                if self.min_value is not None and value < self.min_value:
                    return False
                if self.max_value is not None and value > self.max_value:
                    return False
            elif self.value_type == 'bool':
                if not isinstance(value, bool):
                    if isinstance(value, str):
                        value = value.lower() in ('true', '1', 'yes', 'on')
                    else:
                        return False
            elif self.value_type == 'list':
                if not isinstance(value, list):
                    return False
            elif self.value_type == 'dict':
                if not isinstance(value, dict):
                    return False
            
            # Allowed values validation
            if self.allowed_values and value not in self.allowed_values:
                return False
            
            # Custom validation function
            if self.validation_func and not self.validation_func(value):
                return False
            
            return True
            
        except (ValueError, TypeError):
            return False


class ConfigManager:
    """Dynamic configuration manager with database persistence"""
    
    def __init__(self, config_file: Optional[str] = None):
        self.logger = get_enhanced_logger()
        self.db = get_database()
        self.config_file = Path(config_file) if config_file else Path("config/bot_config.yaml")
        self.lock = threading.RLock()
        
        # In-memory config cache
        self._config_cache: Dict[str, Any] = {}
        self._config_schemas: Dict[str, ConfigSchema] = {}
        self._change_listeners: Dict[str, List[Callable]] = {}
        
        # Initialize default schemas
        self._register_default_schemas()
        
        # Load configuration
        self._load_configuration()
    
    def _register_default_schemas(self):
        """Register default configuration schemas"""
        schemas = [
            # Trading parameters
            ConfigSchema(
                key="trading.sol_in",
                value_type="float",
                default_value=0.005,
                description="Default SOL amount for buy transactions",
                min_value=0.001,
                max_value=10.0,
                category="trading"
            ),
            ConfigSchema(
                key="trading.slippage",
                value_type="int",
                default_value=10,
                description="Default slippage percentage",
                min_value=1,
                max_value=50,
                category="trading"
            ),
            ConfigSchema(
                key="trading.priority_fee",
                value_type="float",
                default_value=0.00005,
                description="Priority fee for transactions",
                min_value=0.0,
                max_value=0.01,
                category="trading"
            ),
            ConfigSchema(
                key="trading.auto_trading_enabled",
                value_type="bool",
                default_value=True,
                description="Enable automatic trading",
                category="trading"
            ),
            ConfigSchema(
                key="trading.max_daily_trades",
                value_type="int",
                default_value=50,
                description="Maximum trades per day",
                min_value=1,
                max_value=1000,
                category="trading"
            ),
            
            # Risk management
            ConfigSchema(
                key="risk.stop_loss_percentage",
                value_type="float",
                default_value=-10.0,
                description="Default stop loss percentage",
                min_value=-50.0,
                max_value=0.0,
                category="risk"
            ),
            ConfigSchema(
                key="risk.take_profit_percentage",
                value_type="float",
                default_value=30.0,
                description="Default take profit percentage",
                min_value=5.0,
                max_value=1000.0,
                category="risk"
            ),
            ConfigSchema(
                key="risk.max_position_size",
                value_type="float",
                default_value=0.1,
                description="Maximum position size in SOL",
                min_value=0.001,
                max_value=100.0,
                category="risk"
            ),
            ConfigSchema(
                key="risk.max_daily_loss",
                value_type="float",
                default_value=1.0,
                description="Maximum daily loss in SOL",
                min_value=0.01,
                max_value=100.0,
                category="risk"
            ),
            ConfigSchema(
                key="risk.min_liquidity_sol",
                value_type="float",
                default_value=10.0,
                description="Minimum liquidity required in SOL",
                min_value=1.0,
                max_value=10000.0,
                category="risk"
            ),
            
            # Monitoring and alerts
            ConfigSchema(
                key="monitoring.health_check_interval",
                value_type="int",
                default_value=60,
                description="Health check interval in seconds",
                min_value=10,
                max_value=3600,
                category="monitoring"
            ),
            ConfigSchema(
                key="monitoring.alert_cooldown",
                value_type="int",
                default_value=300,
                description="Alert cooldown in seconds",
                min_value=60,
                max_value=3600,
                category="monitoring"
            ),
            ConfigSchema(
                key="monitoring.performance_logging",
                value_type="bool",
                default_value=True,
                description="Enable performance metrics logging",
                category="monitoring"
            ),
            
            # RPC and caching
            ConfigSchema(
                key="rpc.max_retries",
                value_type="int",
                default_value=3,
                description="Maximum RPC retry attempts",
                min_value=1,
                max_value=10,
                category="rpc"
            ),
            ConfigSchema(
                key="rpc.retry_delay",
                value_type="float",
                default_value=1.0,
                description="RPC retry delay in seconds",
                min_value=0.1,
                max_value=10.0,
                category="rpc"
            ),
            ConfigSchema(
                key="rpc.cache_size",
                value_type="int",
                default_value=1000,
                description="RPC response cache size",
                min_value=100,
                max_value=10000,
                category="rpc"
            ),
            ConfigSchema(
                key="rpc.default_cache_ttl",
                value_type="int",
                default_value=30,
                description="Default cache TTL in seconds",
                min_value=1,
                max_value=3600,
                category="rpc"
            ),
            
            # Telegram notifications
            ConfigSchema(
                key="telegram.send_trade_notifications",
                value_type="bool",
                default_value=True,
                description="Send trade notifications to Telegram",
                category="telegram"
            ),
            ConfigSchema(
                key="telegram.send_pnl_updates",
                value_type="bool",
                default_value=True,
                description="Send PnL updates to Telegram",
                category="telegram"
            ),
            ConfigSchema(
                key="telegram.pnl_update_threshold",
                value_type="float",
                default_value=30.0,
                description="PnL change threshold for notifications (%)",
                min_value=1.0,
                max_value=100.0,
                category="telegram"
            ),
            
            # Logging
            ConfigSchema(
                key="logging.level",
                value_type="str",
                default_value="INFO",
                description="Logging level",
                allowed_values=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                requires_restart=True,
                category="logging"
            ),
            ConfigSchema(
                key="logging.max_file_size_mb",
                value_type="int",
                default_value=50,
                description="Maximum log file size in MB",
                min_value=1,
                max_value=1000,
                requires_restart=True,
                category="logging"
            ),
        ]
        
        for schema in schemas:
            self._config_schemas[schema.key] = schema
    
    def _load_configuration(self):
        """Load configuration from file and database"""
        # Load from file first (if exists)
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r') as f:
                    file_config = yaml.safe_load(f) or {}
                self._flatten_dict(file_config, self._config_cache)
                self.logger.info(f"Loaded configuration from {self.config_file}")
            except Exception as e:
                self.logger.error(f"Failed to load config file: {e}")
        
        # Load from database (overrides file config)
        try:
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT key, value, value_type FROM bot_settings")
                for row in cursor.fetchall():
                    key, value, value_type = row['key'], row['value'], row['value_type']
                    
                    # Convert value based on type
                    if value_type == 'int':
                        value = int(value)
                    elif value_type == 'float':
                        value = float(value)
                    elif value_type == 'bool':
                        value = value.lower() in ('true', '1', 'yes')
                    elif value_type == 'json':
                        value = json.loads(value)
                    
                    self._config_cache[key] = value
            
            self.logger.info("Loaded configuration from database")
        except Exception as e:
            self.logger.error(f"Failed to load config from database: {e}")
        
        # Set defaults for missing values
        for key, schema in self._config_schemas.items():
            if key not in self._config_cache:
                self._config_cache[key] = schema.default_value
    
    def _flatten_dict(self, d: Dict[str, Any], result: Dict[str, Any], prefix: str = ""):
        """Flatten nested dictionary with dot notation"""
        for key, value in d.items():
            full_key = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                self._flatten_dict(value, result, full_key)
            else:
                result[full_key] = value
    
    def _unflatten_dict(self, flat_dict: Dict[str, Any]) -> Dict[str, Any]:
        """Convert flat dictionary back to nested structure"""
        result = {}
        for key, value in flat_dict.items():
            parts = key.split('.')
            current = result
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                current = current[part]
            current[parts[-1]] = value
        return result
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get configuration value"""
        with self.lock:
            return self._config_cache.get(key, default)
    
    def set(self, key: str, value: Any, persist: bool = True, 
           validate: bool = True) -> bool:
        """Set configuration value"""
        with self.lock:
            # Validate if schema exists
            if validate and key in self._config_schemas:
                schema = self._config_schemas[key]
                if not schema.validate(value):
                    self.logger.error(f"Invalid value for {key}: {value}")
                    return False
            
            old_value = self._config_cache.get(key)
            self._config_cache[key] = value
            
            # Persist to database
            if persist:
                try:
                    self.db.set_setting(key, value, 
                                       description=self._config_schemas.get(key, ConfigSchema(
                                           key=key, value_type='str', default_value=None, description=""
                                       )).description)
                    self.logger.info(f"Configuration updated: {key} = {value}")
                except Exception as e:
                    self.logger.error(f"Failed to persist config {key}: {e}")
                    return False
            
            # Notify listeners
            self._notify_listeners(key, old_value, value)
            
            return True
    
    def get_category(self, category: str) -> Dict[str, Any]:
        """Get all configuration values for a category"""
        with self.lock:
            result = {}
            for key, schema in self._config_schemas.items():
                if schema.category == category:
                    result[key] = self._config_cache.get(key, schema.default_value)
            return result
    
    def get_all(self) -> Dict[str, Any]:
        """Get all configuration values"""
        with self.lock:
            return self._config_cache.copy()
    
    def reset_to_default(self, key: str) -> bool:
        """Reset configuration value to default"""
        if key in self._config_schemas:
            default_value = self._config_schemas[key].default_value
            return self.set(key, default_value)
        return False
    
    def reset_category_to_default(self, category: str) -> int:
        """Reset all values in category to defaults"""
        count = 0
        for key, schema in self._config_schemas.items():
            if schema.category == category:
                if self.reset_to_default(key):
                    count += 1
        return count
    
    def add_change_listener(self, key: str, callback: Callable[[str, Any, Any], None]):
        """Add listener for configuration changes"""
        with self.lock:
            if key not in self._change_listeners:
                self._change_listeners[key] = []
            self._change_listeners[key].append(callback)
    
    def remove_change_listener(self, key: str, callback: Callable):
        """Remove configuration change listener"""
        with self.lock:
            if key in self._change_listeners:
                try:
                    self._change_listeners[key].remove(callback)
                except ValueError:
                    pass
    
    def _notify_listeners(self, key: str, old_value: Any, new_value: Any):
        """Notify change listeners"""
        listeners = self._change_listeners.get(key, [])
        for callback in listeners:
            try:
                callback(key, old_value, new_value)
            except Exception as e:
                self.logger.error(f"Error in config change listener: {e}")
    
    def export_to_file(self, file_path: Optional[str] = None) -> bool:
        """Export configuration to YAML file"""
        file_path = Path(file_path) if file_path else self.config_file
        
        try:
            # Create directory if it doesn't exist
            file_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Convert flat config to nested structure
            nested_config = self._unflatten_dict(self._config_cache)
            
            with open(file_path, 'w') as f:
                yaml.dump(nested_config, f, default_flow_style=False, indent=2)
            
            self.logger.info(f"Configuration exported to {file_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to export config: {e}")
            return False
    
    def get_schema(self, key: str) -> Optional[ConfigSchema]:
        """Get configuration schema for a key"""
        return self._config_schemas.get(key)
    
    def get_all_schemas(self) -> Dict[str, ConfigSchema]:
        """Get all configuration schemas"""
        return self._config_schemas.copy()
    
    def get_categories(self) -> List[str]:
        """Get list of all configuration categories"""
        categories = set()
        for schema in self._config_schemas.values():
            categories.add(schema.category)
        return sorted(list(categories))
    
    def validate_all(self) -> Dict[str, List[str]]:
        """Validate all configuration values"""
        errors = {}
        
        for key, schema in self._config_schemas.items():
            value = self._config_cache.get(key)
            if value is not None and not schema.validate(value):
                if schema.category not in errors:
                    errors[schema.category] = []
                errors[schema.category].append(f"{key}: Invalid value {value}")
        
        return errors
    
    @contextmanager
    def batch_update(self):
        """Context manager for batch configuration updates"""
        old_cache = self._config_cache.copy()
        try:
            yield
        except Exception:
            # Rollback on error
            self._config_cache = old_cache
            raise
    
    def get_config_summary(self) -> str:
        """Get human-readable configuration summary"""
        lines = ["📋 **Configuration Summary**\n"]
        
        categories = self.get_categories()
        for category in categories:
            lines.append(f"**{category.upper()}:**")
            
            category_config = self.get_category(category)
            for key, value in category_config.items():
                schema = self._config_schemas.get(key)
                if schema:
                    # Format value based on type
                    if isinstance(value, bool):
                        value_str = "✅" if value else "❌"
                    elif isinstance(value, float):
                        value_str = f"{value:.4f}"
                    else:
                        value_str = str(value)
                    
                    short_key = key.split('.')[-1]
                    lines.append(f"• {short_key}: {value_str}")
            
            lines.append("")  # Empty line between categories
        
        return "\n".join(lines)


# Global configuration manager instance
_config_manager = None


def get_config_manager() -> ConfigManager:
    """Get global configuration manager instance"""
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager


# Convenience functions
def get_config(key: str, default: Any = None) -> Any:
    """Get configuration value"""
    return get_config_manager().get(key, default)


def set_config(key: str, value: Any) -> bool:
    """Set configuration value"""
    return get_config_manager().set(key, value)


if __name__ == "__main__":
    # Test configuration manager
    config = ConfigManager()
    
    # Test getting values
    print(f"SOL in: {config.get('trading.sol_in')}")
    print(f"Slippage: {config.get('trading.slippage')}")
    print(f"Auto trading: {config.get('trading.auto_trading_enabled')}")
    
    # Test setting values
    config.set('trading.sol_in', 0.01)
    config.set('risk.stop_loss_percentage', -15.0)
    
    # Test validation
    result = config.set('trading.slippage', 150)  # Should fail (max is 50)
    print(f"Invalid slippage set: {result}")
    
    # Test category retrieval
    trading_config = config.get_category('trading')
    print(f"Trading config: {trading_config}")
    
    # Test export
    config.export_to_file('test_config.yaml')
    
    # Test validation
    errors = config.validate_all()
    print(f"Validation errors: {errors}")
    
    # Test summary
    summary = config.get_config_summary()
    print(f"\nConfig summary:\n{summary}")