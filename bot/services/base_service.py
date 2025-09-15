import asyncio
import logging
import signal
import sys
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from datetime import datetime
import threading
import time

from app.enhanced_logging import get_enhanced_logger
from app.database import get_database
from app.config_manager import get_config_manager


class BaseService(ABC):
    """Base class for all microservices"""
    
    def __init__(self, service_name: str, port: Optional[int] = None):
        self.service_name = service_name
        self.port = port
        self.logger = get_enhanced_logger(service_name)
        self.db = get_database()
        self.config = get_config_manager()
        
        # Service state
        self.is_running = False
        self.start_time = None
        self.health_status = "unknown"
        self.last_health_check = None
        
        # Metrics
        self.metrics = {
            'requests_total': 0,
            'requests_successful': 0,
            'requests_failed': 0,
            'uptime_seconds': 0,
            'last_activity': None
        }
        
        # Setup signal handlers
        self._setup_signal_handlers()
    
    def _setup_signal_handlers(self):
        """Setup graceful shutdown signal handlers"""
        def signal_handler(signum, frame):
            self.logger.info(f"Received signal {signum}, initiating graceful shutdown")
            asyncio.create_task(self.stop())
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
    
    async def start(self):
        """Start the service"""
        if self.is_running:
            self.logger.warning(f"Service {self.service_name} is already running")
            return
        
        self.logger.info(f"Starting service: {self.service_name}")
        self.is_running = True
        self.start_time = datetime.now()
        self.health_status = "starting"
        
        try:
            # Initialize service
            await self.initialize()
            
            # Start health check task
            health_task = asyncio.create_task(self._health_check_loop())
            
            # Start metrics update task
            metrics_task = asyncio.create_task(self._metrics_update_loop())
            
            # Start main service logic
            main_task = asyncio.create_task(self.run())
            
            self.health_status = "healthy"
            self.logger.info(f"Service {self.service_name} started successfully")
            
            # Wait for all tasks
            await asyncio.gather(health_task, metrics_task, main_task)
            
        except Exception as e:
            self.logger.error(f"Error starting service {self.service_name}: {e}", exc_info=True)
            self.health_status = "unhealthy"
            raise
        finally:
            await self.cleanup()
    
    async def stop(self):
        """Stop the service gracefully"""
        if not self.is_running:
            return
        
        self.logger.info(f"Stopping service: {self.service_name}")
        self.is_running = False
        self.health_status = "stopping"
        
        try:
            await self.shutdown()
            self.health_status = "stopped"
            self.logger.info(f"Service {self.service_name} stopped successfully")
        except Exception as e:
            self.logger.error(f"Error stopping service {self.service_name}: {e}", exc_info=True)
    
    @abstractmethod
    async def initialize(self):
        """Initialize service-specific resources"""
        pass
    
    @abstractmethod
    async def run(self):
        """Main service logic"""
        pass
    
    @abstractmethod
    async def shutdown(self):
        """Cleanup service-specific resources"""
        pass
    
    async def cleanup(self):
        """General cleanup"""
        self.logger.info(f"Cleaning up service: {self.service_name}")
    
    async def health_check(self) -> Dict[str, Any]:
        """Perform health check"""
        try:
            # Basic health checks
            uptime = (datetime.now() - self.start_time).total_seconds() if self.start_time else 0
            
            # Service-specific health check
            service_health = await self.service_health_check()
            
            health_data = {
                'service_name': self.service_name,
                'status': self.health_status,
                'uptime_seconds': uptime,
                'is_running': self.is_running,
                'last_check': datetime.now().isoformat(),
                'metrics': self.metrics.copy(),
                **service_health
            }
            
            self.last_health_check = datetime.now()
            return health_data
            
        except Exception as e:
            self.logger.error(f"Health check failed: {e}")
            return {
                'service_name': self.service_name,
                'status': 'unhealthy',
                'error': str(e),
                'last_check': datetime.now().isoformat()
            }
    
    async def service_health_check(self) -> Dict[str, Any]:
        """Service-specific health check - override in subclasses"""
        return {'custom_checks': 'none'}
    
    async def _health_check_loop(self):
        """Periodic health check loop"""
        while self.is_running:
            try:
                await self.health_check()
                await asyncio.sleep(30)  # Health check every 30 seconds
            except Exception as e:
                self.logger.error(f"Health check loop error: {e}")
                await asyncio.sleep(30)
    
    async def _metrics_update_loop(self):
        """Periodic metrics update loop"""
        while self.is_running:
            try:
                if self.start_time:
                    self.metrics['uptime_seconds'] = (datetime.now() - self.start_time).total_seconds()
                
                # Update service-specific metrics
                await self.update_metrics()
                
                await asyncio.sleep(60)  # Update metrics every minute
            except Exception as e:
                self.logger.error(f"Metrics update loop error: {e}")
                await asyncio.sleep(60)
    
    async def update_metrics(self):
        """Update service-specific metrics - override in subclasses"""
        pass
    
    def increment_request_counter(self, success: bool = True):
        """Increment request counters"""
        self.metrics['requests_total'] += 1
        if success:
            self.metrics['requests_successful'] += 1
        else:
            self.metrics['requests_failed'] += 1
        self.metrics['last_activity'] = datetime.now().isoformat()
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get current service metrics"""
        return {
            'service_name': self.service_name,
            'metrics': self.metrics.copy(),
            'health_status': self.health_status,
            'uptime_seconds': (datetime.now() - self.start_time).total_seconds() if self.start_time else 0
        }
    
    async def handle_request(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle incoming request - override in subclasses"""
        try:
            result = await self.process_request(request_data)
            self.increment_request_counter(success=True)
            return {
                'success': True,
                'data': result,
                'service': self.service_name,
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            self.increment_request_counter(success=False)
            self.logger.error(f"Request processing failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'service': self.service_name,
                'timestamp': datetime.now().isoformat()
            }
    
    @abstractmethod
    async def process_request(self, request_data: Dict[str, Any]) -> Any:
        """Process service-specific request"""
        pass
    
    def log_activity(self, activity: str, **kwargs):
        """Log service activity with context"""
        with self.logger.correlation_context():
            self.logger.info(f"[{self.service_name}] {activity}", extra=kwargs)


class ServiceRegistry:
    """Registry for managing microservices"""
    
    def __init__(self):
        self.services: Dict[str, BaseService] = {}
        self.logger = get_enhanced_logger("ServiceRegistry")
    
    def register_service(self, service: BaseService):
        """Register a service"""
        self.services[service.service_name] = service
        self.logger.info(f"Registered service: {service.service_name}")
    
    def unregister_service(self, service_name: str):
        """Unregister a service"""
        if service_name in self.services:
            del self.services[service_name]
            self.logger.info(f"Unregistered service: {service_name}")
    
    def get_service(self, service_name: str) -> Optional[BaseService]:
        """Get service by name"""
        return self.services.get(service_name)
    
    def list_services(self) -> Dict[str, str]:
        """List all registered services"""
        return {
            name: service.health_status 
            for name, service in self.services.items()
        }
    
    async def start_all_services(self):
        """Start all registered services"""
        tasks = []
        for service in self.services.values():
            task = asyncio.create_task(service.start())
            tasks.append(task)
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def stop_all_services(self):
        """Stop all registered services"""
        tasks = []
        for service in self.services.values():
            if service.is_running:
                task = asyncio.create_task(service.stop())
                tasks.append(task)
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def get_all_health_status(self) -> Dict[str, Dict[str, Any]]:
        """Get health status of all services"""
        health_data = {}
        
        for name, service in self.services.items():
            try:
                health_data[name] = await service.health_check()
            except Exception as e:
                health_data[name] = {
                    'service_name': name,
                    'status': 'error',
                    'error': str(e)
                }
        
        return health_data
    
    async def get_all_metrics(self) -> Dict[str, Dict[str, Any]]:
        """Get metrics from all services"""
        metrics_data = {}
        
        for name, service in self.services.items():
            try:
                metrics_data[name] = service.get_metrics()
            except Exception as e:
                self.logger.error(f"Failed to get metrics from {name}: {e}")
        
        return metrics_data


# Global service registry
_service_registry = ServiceRegistry()


def get_service_registry() -> ServiceRegistry:
    """Get global service registry"""
    return _service_registry


if __name__ == "__main__":
    # Example service implementation
    class ExampleService(BaseService):
        async def initialize(self):
            self.logger.info("Initializing example service")
        
        async def run(self):
            while self.is_running:
                self.log_activity("Processing example task")
                await asyncio.sleep(10)
        
        async def shutdown(self):
            self.logger.info("Shutting down example service")
        
        async def process_request(self, request_data):
            return {"message": "Hello from example service", "data": request_data}
    
    # Test the service
    async def test_service():
        service = ExampleService("example_service")
        registry = get_service_registry()
        registry.register_service(service)
        
        # Start service
        await service.start()
    
    asyncio.run(test_service())