import asyncio
import time
import psutil
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, asdict
from enum import Enum
import json
import threading
from contextlib import asynccontextmanager

from solana.rpc.api import Client
from solana.exceptions import SolanaRpcException

from app.enhanced_logging import get_enhanced_logger
from app.database import get_database
from app.global_bot import GlobalBot


class HealthStatus(Enum):
    """Health check status enumeration"""
    HEALTHY = "healthy"
    WARNING = "warning"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


@dataclass
class HealthCheck:
    """Health check result"""
    name: str
    status: HealthStatus
    message: str
    timestamp: datetime
    response_time_ms: Optional[float] = None
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class SystemMetrics:
    """System performance metrics"""
    timestamp: datetime
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_available_mb: float
    disk_usage_percent: float
    disk_free_gb: float
    network_sent_mb: float
    network_recv_mb: float
    process_count: int
    uptime_seconds: float


@dataclass
class TradingMetrics:
    """Trading performance metrics"""
    timestamp: datetime
    active_positions: int
    total_trades_today: int
    successful_trades_today: int
    failed_trades_today: int
    avg_response_time_ms: float
    current_balance_sol: float
    pnl_today_percent: float
    last_trade_time: Optional[datetime] = None
    rpc_errors_count: int = 0


class HealthChecker:
    """Health check manager"""
    
    def __init__(self):
        self.logger = get_enhanced_logger()
        self.db = get_database()
        self.global_bot = GlobalBot.get_instance()
        self.checks: Dict[str, Callable] = {}
        self.last_results: Dict[str, HealthCheck] = {}
        self.register_default_checks()
    
    def register_check(self, name: str, check_func: Callable):
        """Register a health check function"""
        self.checks[name] = check_func
        self.logger.info(f"Registered health check: {name}")
    
    def register_default_checks(self):
        """Register default health checks"""
        self.register_check("database", self._check_database)
        self.register_check("rpc_connection", self._check_rpc_connection)
        self.register_check("telegram_bot", self._check_telegram_bot)
        self.register_check("system_resources", self._check_system_resources)
        self.register_check("disk_space", self._check_disk_space)
        self.register_check("memory_usage", self._check_memory_usage)
    
    async def run_check(self, name: str) -> HealthCheck:
        """Run a specific health check"""
        if name not in self.checks:
            return HealthCheck(
                name=name,
                status=HealthStatus.UNKNOWN,
                message=f"Unknown health check: {name}",
                timestamp=datetime.now()
            )
        
        start_time = time.time()
        try:
            check_func = self.checks[name]
            if asyncio.iscoroutinefunction(check_func):
                result = await check_func()
            else:
                result = check_func()
            
            response_time = (time.time() - start_time) * 1000
            result.response_time_ms = response_time
            result.timestamp = datetime.now()
            
            self.last_results[name] = result
            return result
            
        except Exception as e:
            response_time = (time.time() - start_time) * 1000
            result = HealthCheck(
                name=name,
                status=HealthStatus.CRITICAL,
                message=f"Health check failed: {str(e)}",
                timestamp=datetime.now(),
                response_time_ms=response_time
            )
            self.last_results[name] = result
            self.logger.error(f"Health check {name} failed", exc_info=True)
            return result
    
    async def run_all_checks(self) -> Dict[str, HealthCheck]:
        """Run all registered health checks"""
        results = {}
        tasks = []
        
        for name in self.checks.keys():
            task = asyncio.create_task(self.run_check(name))
            tasks.append((name, task))
        
        for name, task in tasks:
            try:
                result = await task
                results[name] = result
            except Exception as e:
                results[name] = HealthCheck(
                    name=name,
                    status=HealthStatus.CRITICAL,
                    message=f"Task failed: {str(e)}",
                    timestamp=datetime.now()
                )
        
        return results
    
    def _check_database(self) -> HealthCheck:
        """Check database connectivity and performance"""
        try:
            start_time = time.time()
            
            # Test database connection
            with self.db.get_cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            
            # Check database size
            db_size = self.db.db_path
            if hasattr(db_size, 'stat'):
                size_mb = db_size.stat().st_size / (1024 * 1024)
            else:
                size_mb = 0
            
            query_time = (time.time() - start_time) * 1000
            
            if query_time > 1000:  # > 1 second
                status = HealthStatus.WARNING
                message = f"Database slow (query: {query_time:.1f}ms, size: {size_mb:.1f}MB)"
            elif size_mb > 1000:  # > 1GB
                status = HealthStatus.WARNING
                message = f"Database large (size: {size_mb:.1f}MB, query: {query_time:.1f}ms)"
            else:
                status = HealthStatus.HEALTHY
                message = f"Database OK (query: {query_time:.1f}ms, size: {size_mb:.1f}MB)"
            
            return HealthCheck(
                name="database",
                status=status,
                message=message,
                timestamp=datetime.now(),
                metadata={"query_time_ms": query_time, "size_mb": size_mb}
            )
            
        except Exception as e:
            return HealthCheck(
                name="database",
                status=HealthStatus.CRITICAL,
                message=f"Database error: {str(e)}",
                timestamp=datetime.now()
            )
    
    async def _check_rpc_connection(self) -> HealthCheck:
        """Check Solana RPC connection"""
        try:
            from app.config import client
            
            start_time = time.time()
            
            # Test RPC connection
            response = client.get_health()
            
            response_time = (time.time() - start_time) * 1000
            
            if response_time > 5000:  # > 5 seconds
                status = HealthStatus.WARNING
                message = f"RPC slow (response: {response_time:.1f}ms)"
            elif response_time > 10000:  # > 10 seconds
                status = HealthStatus.CRITICAL
                message = f"RPC very slow (response: {response_time:.1f}ms)"
            else:
                status = HealthStatus.HEALTHY
                message = f"RPC OK (response: {response_time:.1f}ms)"
            
            return HealthCheck(
                name="rpc_connection",
                status=status,
                message=message,
                timestamp=datetime.now(),
                metadata={"response_time_ms": response_time}
            )
            
        except SolanaRpcException as e:
            return HealthCheck(
                name="rpc_connection",
                status=HealthStatus.CRITICAL,
                message=f"RPC error: {str(e)}",
                timestamp=datetime.now()
            )
        except Exception as e:
            return HealthCheck(
                name="rpc_connection",
                status=HealthStatus.CRITICAL,
                message=f"RPC connection failed: {str(e)}",
                timestamp=datetime.now()
            )
    
    async def _check_telegram_bot(self) -> HealthCheck:
        """Check Telegram bot connectivity"""
        try:
            if not self.global_bot.bot or not self.global_bot.chat_id:
                return HealthCheck(
                    name="telegram_bot",
                    status=HealthStatus.WARNING,
                    message="Telegram bot not configured",
                    timestamp=datetime.now()
                )
            
            # Try to get bot info
            start_time = time.time()
            bot_info = await self.global_bot.bot.get_me()
            response_time = (time.time() - start_time) * 1000
            
            if response_time > 3000:  # > 3 seconds
                status = HealthStatus.WARNING
                message = f"Telegram API slow (response: {response_time:.1f}ms)"
            else:
                status = HealthStatus.HEALTHY
                message = f"Telegram bot OK (@{bot_info.username}, response: {response_time:.1f}ms)"
            
            return HealthCheck(
                name="telegram_bot",
                status=status,
                message=message,
                timestamp=datetime.now(),
                metadata={
                    "bot_username": bot_info.username,
                    "bot_id": bot_info.id,
                    "response_time_ms": response_time
                }
            )
            
        except Exception as e:
            return HealthCheck(
                name="telegram_bot",
                status=HealthStatus.CRITICAL,
                message=f"Telegram bot error: {str(e)}",
                timestamp=datetime.now()
            )
    
    def _check_system_resources(self) -> HealthCheck:
        """Check system resource usage"""
        try:
            cpu_percent = psutil.cpu_percent(interval=1)
            memory = psutil.virtual_memory()
            
            issues = []
            
            if cpu_percent > 90:
                issues.append(f"High CPU usage: {cpu_percent:.1f}%")
            elif cpu_percent > 70:
                issues.append(f"Moderate CPU usage: {cpu_percent:.1f}%")
            
            if memory.percent > 90:
                issues.append(f"High memory usage: {memory.percent:.1f}%")
            elif memory.percent > 70:
                issues.append(f"Moderate memory usage: {memory.percent:.1f}%")
            
            if issues:
                status = HealthStatus.CRITICAL if any("High" in issue for issue in issues) else HealthStatus.WARNING
                message = "; ".join(issues)
            else:
                status = HealthStatus.HEALTHY
                message = f"System OK (CPU: {cpu_percent:.1f}%, Memory: {memory.percent:.1f}%)"
            
            return HealthCheck(
                name="system_resources",
                status=status,
                message=message,
                timestamp=datetime.now(),
                metadata={
                    "cpu_percent": cpu_percent,
                    "memory_percent": memory.percent,
                    "memory_used_gb": memory.used / (1024**3),
                    "memory_total_gb": memory.total / (1024**3)
                }
            )
            
        except Exception as e:
            return HealthCheck(
                name="system_resources",
                status=HealthStatus.CRITICAL,
                message=f"System check failed: {str(e)}",
                timestamp=datetime.now()
            )
    
    def _check_disk_space(self) -> HealthCheck:
        """Check disk space availability"""
        try:
            disk = psutil.disk_usage('/')
            free_gb = disk.free / (1024**3)
            used_percent = (disk.used / disk.total) * 100
            
            if free_gb < 1:  # Less than 1GB free
                status = HealthStatus.CRITICAL
                message = f"Critical disk space: {free_gb:.1f}GB free ({used_percent:.1f}% used)"
            elif free_gb < 5:  # Less than 5GB free
                status = HealthStatus.WARNING
                message = f"Low disk space: {free_gb:.1f}GB free ({used_percent:.1f}% used)"
            else:
                status = HealthStatus.HEALTHY
                message = f"Disk space OK: {free_gb:.1f}GB free ({used_percent:.1f}% used)"
            
            return HealthCheck(
                name="disk_space",
                status=status,
                message=message,
                timestamp=datetime.now(),
                metadata={
                    "free_gb": free_gb,
                    "used_percent": used_percent,
                    "total_gb": disk.total / (1024**3)
                }
            )
            
        except Exception as e:
            return HealthCheck(
                name="disk_space",
                status=HealthStatus.CRITICAL,
                message=f"Disk check failed: {str(e)}",
                timestamp=datetime.now()
            )
    
    def _check_memory_usage(self) -> HealthCheck:
        """Check memory usage of current process"""
        try:
            process = psutil.Process()
            memory_info = process.memory_info()
            memory_mb = memory_info.rss / (1024 * 1024)
            
            if memory_mb > 1000:  # > 1GB
                status = HealthStatus.WARNING
                message = f"High process memory usage: {memory_mb:.1f}MB"
            elif memory_mb > 2000:  # > 2GB
                status = HealthStatus.CRITICAL
                message = f"Critical process memory usage: {memory_mb:.1f}MB"
            else:
                status = HealthStatus.HEALTHY
                message = f"Process memory OK: {memory_mb:.1f}MB"
            
            return HealthCheck(
                name="memory_usage",
                status=status,
                message=message,
                timestamp=datetime.now(),
                metadata={
                    "memory_mb": memory_mb,
                    "memory_percent": process.memory_percent()
                }
            )
            
        except Exception as e:
            return HealthCheck(
                name="memory_usage",
                status=HealthStatus.CRITICAL,
                message=f"Memory check failed: {str(e)}",
                timestamp=datetime.now()
            )


class MetricsCollector:
    """System and trading metrics collector"""
    
    def __init__(self):
        self.logger = get_enhanced_logger()
        self.db = get_database()
        self.start_time = time.time()
        self.network_start = psutil.net_io_counters()
    
    def collect_system_metrics(self) -> SystemMetrics:
        """Collect current system metrics"""
        try:
            # CPU and Memory
            cpu_percent = psutil.cpu_percent(interval=0.1)
            memory = psutil.virtual_memory()
            
            # Disk usage
            disk = psutil.disk_usage('/')
            
            # Network stats
            network = psutil.net_io_counters()
            network_sent_mb = (network.bytes_sent - self.network_start.bytes_sent) / (1024 * 1024)
            network_recv_mb = (network.bytes_recv - self.network_start.bytes_recv) / (1024 * 1024)
            
            # Process count
            process_count = len(psutil.pids())
            
            # Uptime
            uptime_seconds = time.time() - self.start_time
            
            return SystemMetrics(
                timestamp=datetime.now(),
                cpu_percent=cpu_percent,
                memory_percent=memory.percent,
                memory_used_mb=memory.used / (1024 * 1024),
                memory_available_mb=memory.available / (1024 * 1024),
                disk_usage_percent=(disk.used / disk.total) * 100,
                disk_free_gb=disk.free / (1024**3),
                network_sent_mb=network_sent_mb,
                network_recv_mb=network_recv_mb,
                process_count=process_count,
                uptime_seconds=uptime_seconds
            )
            
        except Exception as e:
            self.logger.error(f"Failed to collect system metrics: {e}")
            raise
    
    def collect_trading_metrics(self) -> TradingMetrics:
        """Collect current trading metrics"""
        try:
            today = datetime.now().strftime('%Y-%m-%d')
            
            with self.db.get_cursor() as cursor:
                # Get today's trading stats
                cursor.execute("""
                    SELECT 
                        COUNT(*) as total_trades,
                        SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) as successful_trades,
                        SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_trades,
                        AVG(CASE WHEN status = 'confirmed' THEN 
                            (julianday(confirmed_at) - julianday(created_at)) * 24 * 60 * 60 * 1000 
                            ELSE NULL END) as avg_response_time_ms,
                        SUM(COALESCE(pnl_percentage, 0)) as total_pnl,
                        MAX(created_at) as last_trade_time
                    FROM transactions 
                    WHERE DATE(created_at) = ?
                """, (today,))
                
                stats = cursor.fetchone()
                
                # Get active positions (buy transactions without corresponding sells)
                cursor.execute("""
                    SELECT COUNT(*) as active_positions
                    FROM transactions t1
                    WHERE t1.transaction_type = 'buy' 
                    AND t1.status = 'confirmed'
                    AND NOT EXISTS (
                        SELECT 1 FROM transactions t2 
                        WHERE t2.token_mint = t1.token_mint 
                        AND t2.transaction_type = 'sell' 
                        AND t2.status = 'confirmed'
                        AND t2.created_at > t1.created_at
                    )
                """)
                
                active_positions = cursor.fetchone()['active_positions']
            
            # Get current SOL balance
            try:
                from app.config import client, payer_pubkey
                balance_response = client.get_account_info(payer_pubkey)
                current_balance_sol = balance_response.value.lamports / 10**9 if balance_response.value else 0
            except Exception:
                current_balance_sol = 0
            
            return TradingMetrics(
                timestamp=datetime.now(),
                active_positions=active_positions,
                total_trades_today=stats['total_trades'] or 0,
                successful_trades_today=stats['successful_trades'] or 0,
                failed_trades_today=stats['failed_trades'] or 0,
                avg_response_time_ms=stats['avg_response_time_ms'] or 0,
                current_balance_sol=current_balance_sol,
                pnl_today_percent=stats['total_pnl'] or 0,
                last_trade_time=datetime.fromisoformat(stats['last_trade_time']) if stats['last_trade_time'] else None
            )
            
        except Exception as e:
            self.logger.error(f"Failed to collect trading metrics: {e}")
            raise


class MonitoringSystem:
    """Main monitoring system coordinator"""
    
    def __init__(self, check_interval: int = 60):
        self.logger = get_enhanced_logger()
        self.health_checker = HealthChecker()
        self.metrics_collector = MetricsCollector()
        self.global_bot = GlobalBot.get_instance()
        self.check_interval = check_interval
        self.running = False
        self.last_alert_time = {}
        self.alert_cooldown = 300  # 5 minutes
    
    async def start_monitoring(self):
        """Start the monitoring system"""
        self.running = True
        self.logger.info("Starting monitoring system")
        
        while self.running:
            try:
                await self._monitoring_cycle()
                await asyncio.sleep(self.check_interval)
            except Exception as e:
                self.logger.error(f"Monitoring cycle failed: {e}", exc_info=True)
                await asyncio.sleep(self.check_interval)
    
    def stop_monitoring(self):
        """Stop the monitoring system"""
        self.running = False
        self.logger.info("Stopping monitoring system")
    
    async def _monitoring_cycle(self):
        """Single monitoring cycle"""
        # Run health checks
        health_results = await self.health_checker.run_all_checks()
        
        # Collect metrics
        try:
            system_metrics = self.metrics_collector.collect_system_metrics()
            trading_metrics = self.metrics_collector.collect_trading_metrics()
        except Exception as e:
            self.logger.error(f"Failed to collect metrics: {e}")
            return
        
        # Log metrics
        self.logger.log_performance_metric("cpu_usage", system_metrics.cpu_percent, "%")
        self.logger.log_performance_metric("memory_usage", system_metrics.memory_percent, "%")
        self.logger.log_performance_metric("active_positions", trading_metrics.active_positions)
        self.logger.log_performance_metric("sol_balance", trading_metrics.current_balance_sol, " SOL")
        
        # Check for alerts
        await self._check_alerts(health_results, system_metrics, trading_metrics)
    
    async def _check_alerts(self, health_results: Dict[str, HealthCheck], 
                          system_metrics: SystemMetrics, trading_metrics: TradingMetrics):
        """Check for alert conditions and send notifications"""
        alerts = []
        
        # Health check alerts
        for name, result in health_results.items():
            if result.status == HealthStatus.CRITICAL:
                if self._should_send_alert(f"health_{name}"):
                    alerts.append(f"🚨 **{name.upper()} CRITICAL**: {result.message}")
            elif result.status == HealthStatus.WARNING:
                if self._should_send_alert(f"health_{name}_warning"):
                    alerts.append(f"⚠️ **{name.upper()} WARNING**: {result.message}")
        
        # System alerts
        if system_metrics.cpu_percent > 90:
            if self._should_send_alert("high_cpu"):
                alerts.append(f"🚨 **HIGH CPU USAGE**: {system_metrics.cpu_percent:.1f}%")
        
        if system_metrics.memory_percent > 90:
            if self._should_send_alert("high_memory"):
                alerts.append(f"🚨 **HIGH MEMORY USAGE**: {system_metrics.memory_percent:.1f}%")
        
        if system_metrics.disk_free_gb < 1:
            if self._should_send_alert("low_disk"):
                alerts.append(f"🚨 **LOW DISK SPACE**: {system_metrics.disk_free_gb:.1f}GB free")
        
        # Trading alerts
        if trading_metrics.current_balance_sol < 0.01:  # Less than 0.01 SOL
            if self._should_send_alert("low_balance"):
                alerts.append(f"🚨 **LOW SOL BALANCE**: {trading_metrics.current_balance_sol:.4f} SOL")
        
        if trading_metrics.failed_trades_today > 10:
            if self._should_send_alert("high_failures"):
                alerts.append(f"⚠️ **HIGH FAILURE RATE**: {trading_metrics.failed_trades_today} failed trades today")
        
        # Send alerts
        if alerts and self.global_bot.bot:
            alert_message = "\n".join(alerts)
            await self.global_bot.send_message(f"🔔 **MONITORING ALERTS**\n\n{alert_message}")
    
    def _should_send_alert(self, alert_type: str) -> bool:
        """Check if alert should be sent based on cooldown"""
        now = time.time()
        last_sent = self.last_alert_time.get(alert_type, 0)
        
        if now - last_sent > self.alert_cooldown:
            self.last_alert_time[alert_type] = now
            return True
        return False
    
    async def get_status_report(self) -> str:
        """Generate comprehensive status report"""
        # Run health checks
        health_results = await self.health_checker.run_all_checks()
        
        # Collect metrics
        system_metrics = self.metrics_collector.collect_system_metrics()
        trading_metrics = self.metrics_collector.collect_trading_metrics()
        
        # Generate report
        report_lines = ["📊 **BOT STATUS REPORT**\n"]
        
        # Health status
        report_lines.append("🏥 **Health Checks:**")
        for name, result in health_results.items():
            status_emoji = {
                HealthStatus.HEALTHY: "✅",
                HealthStatus.WARNING: "⚠️",
                HealthStatus.CRITICAL: "🚨",
                HealthStatus.UNKNOWN: "❓"
            }[result.status]
            
            response_time = f" ({result.response_time_ms:.0f}ms)" if result.response_time_ms else ""
            report_lines.append(f"• {status_emoji} **{name}**: {result.message}{response_time}")
        
        # System metrics
        report_lines.append("\n💻 **System Metrics:**")
        report_lines.append(f"• CPU: {system_metrics.cpu_percent:.1f}%")
        report_lines.append(f"• Memory: {system_metrics.memory_percent:.1f}% ({system_metrics.memory_used_mb:.0f}MB used)")
        report_lines.append(f"• Disk: {system_metrics.disk_usage_percent:.1f}% ({system_metrics.disk_free_gb:.1f}GB free)")
        report_lines.append(f"• Uptime: {system_metrics.uptime_seconds/3600:.1f} hours")
        
        # Trading metrics
        report_lines.append("\n📈 **Trading Metrics:**")
        report_lines.append(f"• Active Positions: {trading_metrics.active_positions}")
        report_lines.append(f"• Trades Today: {trading_metrics.total_trades_today} (✅{trading_metrics.successful_trades_today} ❌{trading_metrics.failed_trades_today})")
        report_lines.append(f"• SOL Balance: {trading_metrics.current_balance_sol:.4f}")
        report_lines.append(f"• PnL Today: {trading_metrics.pnl_today_percent:.2f}%")
        
        if trading_metrics.last_trade_time:
            time_since = datetime.now() - trading_metrics.last_trade_time
            report_lines.append(f"• Last Trade: {time_since.total_seconds()/60:.0f} minutes ago")
        
        return "\n".join(report_lines)


# Global monitoring instance
_monitoring_system = None


def get_monitoring_system() -> MonitoringSystem:
    """Get global monitoring system instance"""
    global _monitoring_system
    if _monitoring_system is None:
        _monitoring_system = MonitoringSystem()
    return _monitoring_system


if __name__ == "__main__":
    # Test monitoring system
    import asyncio
    
    async def test_monitoring():
        monitoring = MonitoringSystem(check_interval=10)
        
        # Test health checks
        health_results = await monitoring.health_checker.run_all_checks()
        print("Health check results:")
        for name, result in health_results.items():
            print(f"  {name}: {result.status.value} - {result.message}")
        
        # Test metrics collection
        system_metrics = monitoring.metrics_collector.collect_system_metrics()
        print(f"\nSystem metrics: CPU {system_metrics.cpu_percent:.1f}%, Memory {system_metrics.memory_percent:.1f}%")
        
        # Test status report
        report = await monitoring.get_status_report()
        print(f"\nStatus report:\n{report}")
    
    asyncio.run(test_monitoring())