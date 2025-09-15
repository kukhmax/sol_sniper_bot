import asyncio
import json
from typing import Dict, Any, Optional, List
from datetime import datetime
from aiohttp import web, ClientSession, ClientTimeout
from aiohttp.web import Request, Response, json_response
import aiohttp_cors
from dataclasses import dataclass
import time

from services.base_service import BaseService, get_service_registry
from app.enhanced_logging import get_enhanced_logger
from app.config_manager import get_config_manager


@dataclass
class ServiceEndpoint:
    """Service endpoint configuration"""
    name: str
    host: str
    port: int
    health_path: str = "/health"
    timeout: int = 30
    
    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


class LoadBalancer:
    """Simple round-robin load balancer"""
    
    def __init__(self):
        self.service_instances: Dict[str, List[ServiceEndpoint]] = {}
        self.current_index: Dict[str, int] = {}
        self.logger = get_enhanced_logger("LoadBalancer")
    
    def add_service_instance(self, service_name: str, endpoint: ServiceEndpoint):
        """Add service instance"""
        if service_name not in self.service_instances:
            self.service_instances[service_name] = []
            self.current_index[service_name] = 0
        
        self.service_instances[service_name].append(endpoint)
        self.logger.info(f"Added instance for {service_name}: {endpoint.base_url}")
    
    def get_next_instance(self, service_name: str) -> Optional[ServiceEndpoint]:
        """Get next available instance using round-robin"""
        if service_name not in self.service_instances or not self.service_instances[service_name]:
            return None
        
        instances = self.service_instances[service_name]
        current_idx = self.current_index[service_name]
        
        # Get current instance and update index
        instance = instances[current_idx]
        self.current_index[service_name] = (current_idx + 1) % len(instances)
        
        return instance
    
    def remove_service_instance(self, service_name: str, endpoint: ServiceEndpoint):
        """Remove service instance"""
        if service_name in self.service_instances:
            try:
                self.service_instances[service_name].remove(endpoint)
                self.logger.info(f"Removed instance for {service_name}: {endpoint.base_url}")
            except ValueError:
                pass


class APIGateway(BaseService):
    """API Gateway for microservices"""
    
    def __init__(self, port: int = 8080):
        super().__init__("api_gateway", port)
        self.app = web.Application()
        self.load_balancer = LoadBalancer()
        self.client_session: Optional[ClientSession] = None
        
        # Rate limiting
        self.rate_limits: Dict[str, List[float]] = {}
        self.rate_limit_window = 60  # 1 minute
        self.rate_limit_max_requests = 100  # per minute
        
        # Circuit breaker
        self.circuit_breaker_failures: Dict[str, int] = {}
        self.circuit_breaker_threshold = 5
        self.circuit_breaker_timeout = 60  # seconds
        self.circuit_breaker_last_failure: Dict[str, float] = {}
        
        self._setup_routes()
        self._setup_cors()
    
    def _setup_routes(self):
        """Setup API routes"""
        # Health check
        self.app.router.add_get('/health', self.health_endpoint)
        
        # Service discovery
        self.app.router.add_get('/services', self.list_services)
        self.app.router.add_get('/services/{service_name}/health', self.service_health)
        
        # Metrics
        self.app.router.add_get('/metrics', self.metrics_endpoint)
        self.app.router.add_get('/metrics/{service_name}', self.service_metrics)
        
        # Service proxy routes
        self.app.router.add_route('*', '/api/{service_name}/{path:.*}', self.proxy_request)
        
        # Admin routes
        self.app.router.add_post('/admin/reload', self.reload_config)
        self.app.router.add_post('/admin/circuit-breaker/reset', self.reset_circuit_breaker)
    
    def _setup_cors(self):
        """Setup CORS for web interface"""
        cors = aiohttp_cors.setup(self.app, defaults={
            "*": aiohttp_cors.ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods="*"
            )
        })
        
        # Add CORS to all routes
        for route in list(self.app.router.routes()):
            cors.add(route)
    
    async def initialize(self):
        """Initialize API Gateway"""
        # Create HTTP client session
        timeout = ClientTimeout(total=30)
        self.client_session = ClientSession(timeout=timeout)
        
        # Register default service endpoints
        await self._register_default_services()
        
        self.logger.info("API Gateway initialized")
    
    async def _register_default_services(self):
        """Register default service endpoints"""
        # Register local services
        services_config = {
            'trading_service': {'host': 'localhost', 'port': 8081},
            'monitoring_service': {'host': 'localhost', 'port': 8082},
            'notification_service': {'host': 'localhost', 'port': 8083},
            'analytics_service': {'host': 'localhost', 'port': 8084}
        }
        
        for service_name, config in services_config.items():
            endpoint = ServiceEndpoint(
                name=service_name,
                host=config['host'],
                port=config['port']
            )
            self.load_balancer.add_service_instance(service_name, endpoint)
    
    async def run(self):
        """Run API Gateway server"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        
        self.logger.info(f"API Gateway running on port {self.port}")
        
        # Keep running
        while self.is_running:
            await asyncio.sleep(1)
        
        await runner.cleanup()
    
    async def shutdown(self):
        """Shutdown API Gateway"""
        if self.client_session:
            await self.client_session.close()
        
        self.logger.info("API Gateway shutdown complete")
    
    async def process_request(self, request_data: Dict[str, Any]) -> Any:
        """Process API Gateway request"""
        return {"message": "API Gateway is running", "services": list(self.load_balancer.service_instances.keys())}
    
    # Route handlers
    async def health_endpoint(self, request: Request) -> Response:
        """Health check endpoint"""
        try:
            health_data = await self.health_check()
            return json_response(health_data)
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def list_services(self, request: Request) -> Response:
        """List all available services"""
        try:
            registry = get_service_registry()
            services = registry.list_services()
            
            # Add external service instances
            for service_name, instances in self.load_balancer.service_instances.items():
                if service_name not in services:
                    services[service_name] = f"external ({len(instances)} instances)"
            
            return json_response({
                'services': services,
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def service_health(self, request: Request) -> Response:
        """Get health status of specific service"""
        service_name = request.match_info['service_name']
        
        try:
            # Check local service first
            registry = get_service_registry()
            service = registry.get_service(service_name)
            
            if service:
                health_data = await service.health_check()
                return json_response(health_data)
            
            # Check external service
            endpoint = self.load_balancer.get_next_instance(service_name)
            if endpoint:
                health_url = f"{endpoint.base_url}{endpoint.health_path}"
                async with self.client_session.get(health_url) as response:
                    if response.status == 200:
                        data = await response.json()
                        return json_response(data)
                    else:
                        return json_response({'error': f'Service unhealthy: {response.status}'}, status=503)
            
            return json_response({'error': 'Service not found'}, status=404)
            
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def metrics_endpoint(self, request: Request) -> Response:
        """Get metrics from all services"""
        try:
            registry = get_service_registry()
            all_metrics = await registry.get_all_metrics()
            
            # Add gateway metrics
            all_metrics['api_gateway'] = self.get_metrics()
            
            return json_response({
                'metrics': all_metrics,
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def service_metrics(self, request: Request) -> Response:
        """Get metrics from specific service"""
        service_name = request.match_info['service_name']
        
        try:
            registry = get_service_registry()
            service = registry.get_service(service_name)
            
            if service:
                metrics = service.get_metrics()
                return json_response(metrics)
            
            return json_response({'error': 'Service not found'}, status=404)
            
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def proxy_request(self, request: Request) -> Response:
        """Proxy request to appropriate service"""
        service_name = request.match_info['service_name']
        path = request.match_info['path']
        
        try:
            # Rate limiting
            if not await self._check_rate_limit(request):
                return json_response({'error': 'Rate limit exceeded'}, status=429)
            
            # Circuit breaker check
            if self._is_circuit_breaker_open(service_name):
                return json_response({'error': 'Service temporarily unavailable'}, status=503)
            
            # Get service endpoint
            endpoint = self.load_balancer.get_next_instance(service_name)
            if not endpoint:
                return json_response({'error': 'Service not available'}, status=503)
            
            # Prepare request
            url = f"{endpoint.base_url}/{path}"
            headers = dict(request.headers)
            headers.pop('Host', None)  # Remove host header
            
            # Forward request
            async with self.client_session.request(
                method=request.method,
                url=url,
                headers=headers,
                params=request.query,
                data=await request.read() if request.can_read_body else None
            ) as response:
                
                # Reset circuit breaker on success
                if response.status < 500:
                    self._reset_circuit_breaker_failures(service_name)
                else:
                    self._record_circuit_breaker_failure(service_name)
                
                # Forward response
                body = await response.read()
                return Response(
                    body=body,
                    status=response.status,
                    headers=response.headers
                )
        
        except Exception as e:
            self.logger.error(f"Proxy request failed for {service_name}: {e}")
            self._record_circuit_breaker_failure(service_name)
            return json_response({'error': 'Internal server error'}, status=500)
    
    async def reload_config(self, request: Request) -> Response:
        """Reload configuration"""
        try:
            # Reload service endpoints from config
            await self._register_default_services()
            return json_response({'message': 'Configuration reloaded'})
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def reset_circuit_breaker(self, request: Request) -> Response:
        """Reset circuit breaker for all services"""
        try:
            self.circuit_breaker_failures.clear()
            self.circuit_breaker_last_failure.clear()
            return json_response({'message': 'Circuit breakers reset'})
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    # Helper methods
    async def _check_rate_limit(self, request: Request) -> bool:
        """Check rate limiting"""
        client_ip = request.remote
        current_time = time.time()
        
        if client_ip not in self.rate_limits:
            self.rate_limits[client_ip] = []
        
        # Clean old requests
        self.rate_limits[client_ip] = [
            req_time for req_time in self.rate_limits[client_ip]
            if current_time - req_time < self.rate_limit_window
        ]
        
        # Check limit
        if len(self.rate_limits[client_ip]) >= self.rate_limit_max_requests:
            return False
        
        # Add current request
        self.rate_limits[client_ip].append(current_time)
        return True
    
    def _is_circuit_breaker_open(self, service_name: str) -> bool:
        """Check if circuit breaker is open for service"""
        failures = self.circuit_breaker_failures.get(service_name, 0)
        
        if failures < self.circuit_breaker_threshold:
            return False
        
        last_failure = self.circuit_breaker_last_failure.get(service_name, 0)
        return time.time() - last_failure < self.circuit_breaker_timeout
    
    def _record_circuit_breaker_failure(self, service_name: str):
        """Record circuit breaker failure"""
        self.circuit_breaker_failures[service_name] = self.circuit_breaker_failures.get(service_name, 0) + 1
        self.circuit_breaker_last_failure[service_name] = time.time()
    
    def _reset_circuit_breaker_failures(self, service_name: str):
        """Reset circuit breaker failures"""
        self.circuit_breaker_failures[service_name] = 0
    
    async def service_health_check(self) -> Dict[str, Any]:
        """API Gateway specific health check"""
        return {
            'port': self.port,
            'registered_services': len(self.load_balancer.service_instances),
            'active_connections': len(self.rate_limits),
            'circuit_breaker_failures': dict(self.circuit_breaker_failures)
        }


if __name__ == "__main__":
    # Test API Gateway
    async def test_gateway():
        gateway = APIGateway(port=8080)
        
        try:
            await gateway.start()
        except KeyboardInterrupt:
            await gateway.stop()
    
    asyncio.run(test_gateway())