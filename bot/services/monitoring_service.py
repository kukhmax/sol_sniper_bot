import asyncio
import json
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from aiohttp import web
from aiohttp.web import Request, Response, json_response
from dataclasses import dataclass, asdict
import psutil

from services.base_service import BaseService
from app.enhanced_logging import get_enhanced_logger
from app.monitoring import get_monitoring_system, HealthStatus
from app.database import get_database
from app.config_manager import get_config_manager


@dataclass
class Alert:
    """Alert data structure"""
    id: str
    severity: str  # 'info', 'warning', 'critical'
    title: str
    message: str
    service: str
    timestamp: str
    acknowledged: bool = False
    resolved: bool = False


@dataclass
class MetricThreshold:
    """Metric threshold configuration"""
    metric_name: str
    warning_threshold: float
    critical_threshold: float
    comparison: str = 'greater'  # 'greater', 'less', 'equal'


class MonitoringService(BaseService):
    """Microservice for system monitoring and alerting"""
    
    def __init__(self, port: int = 8082):
        super().__init__("monitoring_service", port)
        self.app = web.Application()
        self.monitoring_system = get_monitoring_system()
        self.db = get_database()
        
        # Alert management
        self.alerts: Dict[str, Alert] = {}
        self.alert_counter = 0
        
        # Metric thresholds
        self.metric_thresholds = {
            'cpu_usage': MetricThreshold('cpu_usage', 70.0, 90.0),
            'memory_usage': MetricThreshold('memory_usage', 80.0, 95.0),
            'disk_usage': MetricThreshold('disk_usage', 85.0, 95.0),
            'rpc_response_time': MetricThreshold('rpc_response_time', 5000.0, 10000.0),
            'failed_trades_rate': MetricThreshold('failed_trades_rate', 20.0, 50.0)
        }
        
        # Historical data storage
        self.metrics_history: Dict[str, List[Dict[str, Any]]] = {}
        self.max_history_points = 1440  # 24 hours of minute-by-minute data
        
        self._setup_routes()
    
    def _setup_routes(self):
        """Setup monitoring service routes"""
        # Health check
        self.app.router.add_get('/health', self.health_endpoint)
        
        # System monitoring
        self.app.router.add_get('/system/status', self.get_system_status)
        self.app.router.add_get('/system/metrics', self.get_system_metrics)
        self.app.router.add_get('/system/metrics/history', self.get_metrics_history)
        
        # Service monitoring
        self.app.router.add_get('/services/status', self.get_services_status)
        self.app.router.add_get('/services/{service_name}/health', self.get_service_health)
        self.app.router.add_get('/services/{service_name}/metrics', self.get_service_metrics)
        
        # Alerts
        self.app.router.add_get('/alerts', self.get_alerts)
        self.app.router.add_post('/alerts/{alert_id}/acknowledge', self.acknowledge_alert)
        self.app.router.add_post('/alerts/{alert_id}/resolve', self.resolve_alert)
        self.app.router.add_delete('/alerts/{alert_id}', self.delete_alert)
        
        # Thresholds
        self.app.router.add_get('/thresholds', self.get_thresholds)
        self.app.router.add_put('/thresholds/{metric_name}', self.update_threshold)
        
        # Reports
        self.app.router.add_get('/reports/daily', self.get_daily_report)
        self.app.router.add_get('/reports/performance', self.get_performance_report)
    
    async def initialize(self):
        """Initialize monitoring service"""
        # Start monitoring loops
        asyncio.create_task(self._metrics_collection_loop())
        asyncio.create_task(self._alert_processing_loop())
        asyncio.create_task(self._cleanup_loop())
        
        self.logger.info("Monitoring service initialized")
    
    async def run(self):
        """Run monitoring service HTTP server"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        
        self.logger.info(f"Monitoring service running on port {self.port}")
        
        # Keep running
        while self.is_running:
            await asyncio.sleep(1)
        
        await runner.cleanup()
    
    async def shutdown(self):
        """Shutdown monitoring service"""
        self.logger.info("Monitoring service shutdown complete")
    
    async def process_request(self, request_data: Dict[str, Any]) -> Any:
        """Process monitoring service request"""
        action = request_data.get('action')
        
        if action == 'get_status':
            return await self._get_system_status_internal()
        elif action == 'get_alerts':
            return self._get_alerts_internal()
        elif action == 'create_alert':
            return self._create_alert_internal(request_data)
        else:
            raise ValueError(f"Unknown action: {action}")
    
    # HTTP Route handlers
    async def health_endpoint(self, request: Request) -> Response:
        """Health check endpoint"""
        health_data = await self.health_check()
        return json_response(health_data)
    
    async def get_system_status(self, request: Request) -> Response:
        """Get overall system status"""
        try:
            status = await self._get_system_status_internal()
            return json_response(status)
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_system_metrics(self, request: Request) -> Response:
        """Get current system metrics"""
        try:
            metrics = await self._collect_system_metrics()
            return json_response(metrics)
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_metrics_history(self, request: Request) -> Response:
        """Get historical metrics data"""
        try:
            hours = int(request.query.get('hours', 24))
            metric_name = request.query.get('metric')
            
            if metric_name and metric_name in self.metrics_history:
                # Return specific metric history
                history = self.metrics_history[metric_name][-hours*60:]  # Last N hours
                return json_response({
                    'metric': metric_name,
                    'data': history,
                    'points': len(history)
                })
            else:
                # Return all metrics history
                filtered_history = {}
                for metric, data in self.metrics_history.items():
                    filtered_history[metric] = data[-hours*60:]
                
                return json_response({
                    'metrics': filtered_history,
                    'hours': hours
                })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_services_status(self, request: Request) -> Response:
        """Get status of all services"""
        try:
            health_data = await self.monitoring_system.health_checker.run_all_checks()
            
            services_status = {}
            for name, result in health_data.items():
                services_status[name] = {
                    'status': result.status.value,
                    'message': result.message,
                    'response_time_ms': result.response_time_ms,
                    'timestamp': result.timestamp.isoformat()
                }
            
            return json_response({
                'services': services_status,
                'total_services': len(services_status),
                'healthy_services': sum(1 for s in services_status.values() if s['status'] == 'healthy')
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_service_health(self, request: Request) -> Response:
        """Get health status of specific service"""
        service_name = request.match_info['service_name']
        
        try:
            result = await self.monitoring_system.health_checker.run_check(service_name)
            
            return json_response({
                'service': service_name,
                'status': result.status.value,
                'message': result.message,
                'response_time_ms': result.response_time_ms,
                'timestamp': result.timestamp.isoformat(),
                'metadata': result.metadata
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_service_metrics(self, request: Request) -> Response:
        """Get metrics for specific service"""
        service_name = request.match_info['service_name']
        
        try:
            # This would get metrics from the specific service
            # For now, return placeholder data
            return json_response({
                'service': service_name,
                'metrics': {
                    'requests_total': 0,
                    'requests_per_minute': 0,
                    'error_rate': 0,
                    'response_time_avg': 0
                },
                'timestamp': datetime.now().isoformat()
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_alerts(self, request: Request) -> Response:
        """Get all alerts"""
        try:
            severity = request.query.get('severity')
            unresolved_only = request.query.get('unresolved', 'false').lower() == 'true'
            
            filtered_alerts = []
            for alert in self.alerts.values():
                if severity and alert.severity != severity:
                    continue
                if unresolved_only and alert.resolved:
                    continue
                filtered_alerts.append(asdict(alert))
            
            return json_response({
                'alerts': filtered_alerts,
                'total': len(filtered_alerts),
                'unresolved': len([a for a in filtered_alerts if not a['resolved']])
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def acknowledge_alert(self, request: Request) -> Response:
        """Acknowledge an alert"""
        alert_id = request.match_info['alert_id']
        
        try:
            if alert_id in self.alerts:
                self.alerts[alert_id].acknowledged = True
                return json_response({'message': 'Alert acknowledged'})
            else:
                return json_response({'error': 'Alert not found'}, status=404)
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def resolve_alert(self, request: Request) -> Response:
        """Resolve an alert"""
        alert_id = request.match_info['alert_id']
        
        try:
            if alert_id in self.alerts:
                self.alerts[alert_id].resolved = True
                return json_response({'message': 'Alert resolved'})
            else:
                return json_response({'error': 'Alert not found'}, status=404)
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def delete_alert(self, request: Request) -> Response:
        """Delete an alert"""
        alert_id = request.match_info['alert_id']
        
        try:
            if alert_id in self.alerts:
                del self.alerts[alert_id]
                return json_response({'message': 'Alert deleted'})
            else:
                return json_response({'error': 'Alert not found'}, status=404)
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_thresholds(self, request: Request) -> Response:
        """Get metric thresholds"""
        thresholds = {}
        for name, threshold in self.metric_thresholds.items():
            thresholds[name] = asdict(threshold)
        
        return json_response({'thresholds': thresholds})
    
    async def update_threshold(self, request: Request) -> Response:
        """Update metric threshold"""
        metric_name = request.match_info['metric_name']
        
        try:
            data = await request.json()
            
            if metric_name in self.metric_thresholds:
                threshold = self.metric_thresholds[metric_name]
                threshold.warning_threshold = data.get('warning_threshold', threshold.warning_threshold)
                threshold.critical_threshold = data.get('critical_threshold', threshold.critical_threshold)
                threshold.comparison = data.get('comparison', threshold.comparison)
                
                return json_response({'message': 'Threshold updated'})
            else:
                return json_response({'error': 'Metric not found'}, status=404)
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_daily_report(self, request: Request) -> Response:
        """Get daily monitoring report"""
        try:
            report = await self.monitoring_system.get_status_report()
            return json_response({
                'report': report,
                'generated_at': datetime.now().isoformat()
            })
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_performance_report(self, request: Request) -> Response:
        """Get performance report"""
        try:
            days = int(request.query.get('days', 7))
            
            # Get trading performance
            from app.database_integration import get_db_integration
            db_integration = get_db_integration()
            performance = db_integration.get_trading_performance(days)
            
            # Get system performance from history
            system_performance = self._calculate_system_performance(days)
            
            return json_response({
                'trading_performance': performance,
                'system_performance': system_performance,
                'period_days': days,
                'generated_at': datetime.now().isoformat()
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    # Internal methods
    async def _get_system_status_internal(self) -> Dict[str, Any]:
        """Get system status internally"""
        try:
            # Get health checks
            health_results = await self.monitoring_system.health_checker.run_all_checks()
            
            # Get system metrics
            system_metrics = self.monitoring_system.metrics_collector.collect_system_metrics()
            trading_metrics = self.monitoring_system.metrics_collector.collect_trading_metrics()
            
            # Calculate overall status
            overall_status = "healthy"
            critical_issues = []
            warnings = []
            
            for name, result in health_results.items():
                if result.status == HealthStatus.CRITICAL:
                    overall_status = "critical"
                    critical_issues.append(f"{name}: {result.message}")
                elif result.status == HealthStatus.WARNING and overall_status != "critical":
                    overall_status = "warning"
                    warnings.append(f"{name}: {result.message}")
            
            return {
                'overall_status': overall_status,
                'health_checks': {name: result.status.value for name, result in health_results.items()},
                'system_metrics': asdict(system_metrics),
                'trading_metrics': asdict(trading_metrics),
                'critical_issues': critical_issues,
                'warnings': warnings,
                'active_alerts': len([a for a in self.alerts.values() if not a.resolved]),
                'timestamp': datetime.now().isoformat()
            }
        
        except Exception as e:
            self.logger.error(f"Failed to get system status: {e}")
            return {'error': str(e)}
    
    def _get_alerts_internal(self) -> Dict[str, Any]:
        """Get alerts internally"""
        return {
            'alerts': [asdict(alert) for alert in self.alerts.values()],
            'total': len(self.alerts),
            'unresolved': len([a for a in self.alerts.values() if not a.resolved])
        }
    
    def _create_alert_internal(self, alert_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create alert internally"""
        self.alert_counter += 1
        alert_id = f"alert_{self.alert_counter}_{int(datetime.now().timestamp())}"
        
        alert = Alert(
            id=alert_id,
            severity=alert_data.get('severity', 'info'),
            title=alert_data.get('title', 'System Alert'),
            message=alert_data.get('message', ''),
            service=alert_data.get('service', 'system'),
            timestamp=datetime.now().isoformat()
        )
        
        self.alerts[alert_id] = alert
        
        self.logger.warning(f"Alert created: {alert.title} - {alert.message}")
        
        return {'alert_id': alert_id, 'message': 'Alert created'}
    
    async def _collect_system_metrics(self) -> Dict[str, Any]:
        """Collect current system metrics"""
        try:
            system_metrics = self.monitoring_system.metrics_collector.collect_system_metrics()
            trading_metrics = self.monitoring_system.metrics_collector.collect_trading_metrics()
            
            return {
                'system': asdict(system_metrics),
                'trading': asdict(trading_metrics),
                'timestamp': datetime.now().isoformat()
            }
        
        except Exception as e:
            self.logger.error(f"Failed to collect metrics: {e}")
            return {'error': str(e)}
    
    def _calculate_system_performance(self, days: int) -> Dict[str, Any]:
        """Calculate system performance over time period"""
        try:
            # Calculate averages from historical data
            cutoff_time = datetime.now() - timedelta(days=days)
            
            performance = {
                'avg_cpu_usage': 0,
                'avg_memory_usage': 0,
                'avg_response_time': 0,
                'uptime_percentage': 100,
                'total_alerts': len(self.alerts)
            }
            
            # This would calculate from actual historical data
            # For now, return placeholder values
            
            return performance
        
        except Exception as e:
            self.logger.error(f"Failed to calculate performance: {e}")
            return {'error': str(e)}
    
    async def _metrics_collection_loop(self):
        """Collect metrics periodically"""
        while self.is_running:
            try:
                metrics = await self._collect_system_metrics()
                
                # Store in history
                timestamp = datetime.now().isoformat()
                
                if 'system' in metrics:
                    for key, value in metrics['system'].items():
                        if key not in self.metrics_history:
                            self.metrics_history[key] = []
                        
                        self.metrics_history[key].append({
                            'timestamp': timestamp,
                            'value': value
                        })
                        
                        # Limit history size
                        if len(self.metrics_history[key]) > self.max_history_points:
                            self.metrics_history[key] = self.metrics_history[key][-self.max_history_points:]
                
                await asyncio.sleep(60)  # Collect every minute
            
            except Exception as e:
                self.logger.error(f"Metrics collection loop error: {e}")
                await asyncio.sleep(60)
    
    async def _alert_processing_loop(self):
        """Process alerts based on thresholds"""
        while self.is_running:
            try:
                metrics = await self._collect_system_metrics()
                
                if 'system' in metrics:
                    await self._check_metric_thresholds(metrics['system'])
                
                await asyncio.sleep(30)  # Check every 30 seconds
            
            except Exception as e:
                self.logger.error(f"Alert processing loop error: {e}")
                await asyncio.sleep(30)
    
    async def _check_metric_thresholds(self, system_metrics: Dict[str, Any]):
        """Check metrics against thresholds and create alerts"""
        for metric_name, threshold in self.metric_thresholds.items():
            if metric_name in system_metrics:
                value = system_metrics[metric_name]
                
                # Check thresholds
                if self._exceeds_threshold(value, threshold.critical_threshold, threshold.comparison):
                    await self._create_threshold_alert(metric_name, value, 'critical', threshold)
                elif self._exceeds_threshold(value, threshold.warning_threshold, threshold.comparison):
                    await self._create_threshold_alert(metric_name, value, 'warning', threshold)
    
    def _exceeds_threshold(self, value: float, threshold: float, comparison: str) -> bool:
        """Check if value exceeds threshold"""
        if comparison == 'greater':
            return value > threshold
        elif comparison == 'less':
            return value < threshold
        elif comparison == 'equal':
            return value == threshold
        return False
    
    async def _create_threshold_alert(self, metric_name: str, value: float, severity: str, threshold: MetricThreshold):
        """Create alert for threshold violation"""
        # Check if similar alert already exists
        existing_alert = None
        for alert in self.alerts.values():
            if (alert.service == 'system' and 
                metric_name in alert.message and 
                not alert.resolved):
                existing_alert = alert
                break
        
        if not existing_alert:
            alert_data = {
                'severity': severity,
                'title': f'{metric_name.replace("_", " ").title()} Threshold Exceeded',
                'message': f'{metric_name}: {value:.2f} (threshold: {threshold.warning_threshold if severity == "warning" else threshold.critical_threshold})',
                'service': 'system'
            }
            
            self._create_alert_internal(alert_data)
    
    async def _cleanup_loop(self):
        """Cleanup old data periodically"""
        while self.is_running:
            try:
                # Clean up old alerts (older than 7 days)
                cutoff_time = datetime.now() - timedelta(days=7)
                
                alerts_to_remove = []
                for alert_id, alert in self.alerts.items():
                    alert_time = datetime.fromisoformat(alert.timestamp)
                    if alert_time < cutoff_time and alert.resolved:
                        alerts_to_remove.append(alert_id)
                
                for alert_id in alerts_to_remove:
                    del self.alerts[alert_id]
                
                if alerts_to_remove:
                    self.logger.info(f"Cleaned up {len(alerts_to_remove)} old alerts")
                
                await asyncio.sleep(3600)  # Cleanup every hour
            
            except Exception as e:
                self.logger.error(f"Cleanup loop error: {e}")
                await asyncio.sleep(3600)
    
    async def service_health_check(self) -> Dict[str, Any]:
        """Monitoring service specific health check"""
        return {
            'active_alerts': len([a for a in self.alerts.values() if not a.resolved]),
            'total_alerts': len(self.alerts),
            'metrics_history_size': sum(len(history) for history in self.metrics_history.values()),
            'thresholds_configured': len(self.metric_thresholds)
        }


if __name__ == "__main__":
    # Test monitoring service
    async def test_monitoring_service():
        service = MonitoringService(port=8082)
        
        try:
            await service.start()
        except KeyboardInterrupt:
            await service.stop()
    
    asyncio.run(test_monitoring_service())