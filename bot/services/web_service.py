import asyncio
import os
from typing import Dict, Any, Optional
from datetime import datetime
from aiohttp import web, WSMsgType
from aiohttp.web import Request, Response, WebSocketResponse
import aiohttp_cors
import json
from pathlib import Path

from services.base_service import BaseService, get_service_registry
from app.enhanced_logging import get_enhanced_logger
from app.config_manager import get_config_manager


class WebSocketManager:
    """WebSocket connection manager"""
    
    def __init__(self):
        self.connections: Dict[str, WebSocketResponse] = {}
        self.logger = get_enhanced_logger("WebSocketManager")
    
    def add_connection(self, connection_id: str, ws: WebSocketResponse):
        """Add WebSocket connection"""
        self.connections[connection_id] = ws
        self.logger.info(f"WebSocket connection added: {connection_id}")
    
    def remove_connection(self, connection_id: str):
        """Remove WebSocket connection"""
        if connection_id in self.connections:
            del self.connections[connection_id]
            self.logger.info(f"WebSocket connection removed: {connection_id}")
    
    async def broadcast(self, message: Dict[str, Any]):
        """Broadcast message to all connections"""
        if not self.connections:
            return
        
        message_str = json.dumps(message)
        disconnected = []
        
        for connection_id, ws in self.connections.items():
            try:
                if ws.closed:
                    disconnected.append(connection_id)
                else:
                    await ws.send_str(message_str)
            except Exception as e:
                self.logger.error(f"Failed to send message to {connection_id}: {e}")
                disconnected.append(connection_id)
        
        # Remove disconnected connections
        for connection_id in disconnected:
            self.remove_connection(connection_id)
    
    async def send_to_connection(self, connection_id: str, message: Dict[str, Any]):
        """Send message to specific connection"""
        if connection_id in self.connections:
            ws = self.connections[connection_id]
            try:
                if not ws.closed:
                    await ws.send_str(json.dumps(message))
                else:
                    self.remove_connection(connection_id)
            except Exception as e:
                self.logger.error(f"Failed to send message to {connection_id}: {e}")
                self.remove_connection(connection_id)
    
    def get_connection_count(self) -> int:
        """Get number of active connections"""
        return len(self.connections)


class WebService(BaseService):
    """Web interface service"""
    
    def __init__(self, port: int = 8080):
        super().__init__("web_service", port)
        self.app = web.Application()
        self.ws_manager = WebSocketManager()
        
        # Web root directory
        self.web_root = Path(__file__).parent.parent / "web"
        
        # Service registry for API proxying
        self.service_registry = get_service_registry()
        
        self._setup_routes()
        self._setup_cors()
    
    def _setup_routes(self):
        """Setup web service routes"""
        # Static file serving
        self.app.router.add_get('/', self.serve_index)
        self.app.router.add_get('/index.html', self.serve_index)
        self.app.router.add_get('/styles.css', self.serve_css)
        self.app.router.add_get('/app.js', self.serve_js)
        
        # WebSocket endpoint
        self.app.router.add_get('/ws', self.websocket_handler)
        
        # API proxy endpoints
        self.app.router.add_route('*', '/api/{service_name}/{path:.*}', self.api_proxy)
        
        # Health check
        self.app.router.add_get('/health', self.health_endpoint)
        
        # Web service specific endpoints
        self.app.router.add_get('/api/web/status', self.web_status)
        self.app.router.add_get('/api/web/connections', self.web_connections)
        self.app.router.add_post('/api/web/broadcast', self.web_broadcast)
    
    def _setup_cors(self):
        """Setup CORS for API endpoints"""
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
        """Initialize web service"""
        # Ensure web files exist
        if not self.web_root.exists():
            self.logger.warning(f"Web root directory not found: {self.web_root}")
        
        # Start WebSocket broadcast loop
        asyncio.create_task(self._websocket_broadcast_loop())
        
        self.logger.info("Web service initialized")
    
    async def run(self):
        """Run web service HTTP server"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        
        self.logger.info(f"Web service running on http://0.0.0.0:{self.port}")
        
        # Keep running
        while self.is_running:
            await asyncio.sleep(1)
        
        await runner.cleanup()
    
    async def shutdown(self):
        """Shutdown web service"""
        # Close all WebSocket connections
        for connection_id in list(self.ws_manager.connections.keys()):
            ws = self.ws_manager.connections[connection_id]
            if not ws.closed:
                await ws.close()
        
        self.logger.info("Web service shutdown complete")
    
    async def process_request(self, request_data: Dict[str, Any]) -> Any:
        """Process web service request"""
        action = request_data.get('action')
        
        if action == 'broadcast':
            message = request_data.get('message', {})
            await self.ws_manager.broadcast(message)
            return {'success': True, 'message': 'Message broadcasted'}
        elif action == 'get_connections':
            return {
                'connection_count': self.ws_manager.get_connection_count(),
                'connections': list(self.ws_manager.connections.keys())
            }
        else:
            raise ValueError(f"Unknown action: {action}")
    
    # Static file handlers
    async def serve_index(self, request: Request) -> Response:
        """Serve index.html"""
        try:
            index_path = self.web_root / "index.html"
            if index_path.exists():
                with open(index_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                return Response(text=content, content_type='text/html')
            else:
                return Response(text="Web interface not found", status=404)
        except Exception as e:
            self.logger.error(f"Failed to serve index.html: {e}")
            return Response(text="Internal server error", status=500)
    
    async def serve_css(self, request: Request) -> Response:
        """Serve styles.css"""
        try:
            css_path = self.web_root / "styles.css"
            if css_path.exists():
                with open(css_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                return Response(text=content, content_type='text/css')
            else:
                return Response(text="/* CSS not found */", status=404, content_type='text/css')
        except Exception as e:
            self.logger.error(f"Failed to serve styles.css: {e}")
            return Response(text="/* CSS error */", status=500, content_type='text/css')
    
    async def serve_js(self, request: Request) -> Response:
        """Serve app.js"""
        try:
            js_path = self.web_root / "app.js"
            if js_path.exists():
                with open(js_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                return Response(text=content, content_type='application/javascript')
            else:
                return Response(text="// JavaScript not found", status=404, content_type='application/javascript')
        except Exception as e:
            self.logger.error(f"Failed to serve app.js: {e}")
            return Response(text="// JavaScript error", status=500, content_type='application/javascript')
    
    # WebSocket handler
    async def websocket_handler(self, request: Request) -> WebSocketResponse:
        """Handle WebSocket connections"""
        ws = WebSocketResponse()
        await ws.prepare(request)
        
        connection_id = f"ws_{int(datetime.now().timestamp())}_{id(ws)}"
        self.ws_manager.add_connection(connection_id, ws)
        
        # Send welcome message
        await ws.send_str(json.dumps({
            'type': 'connected',
            'connection_id': connection_id,
            'message': 'Connected to Solana Sniper Bot'
        }))
        
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                        await self._handle_websocket_message(connection_id, data)
                    except json.JSONDecodeError:
                        await ws.send_str(json.dumps({
                            'type': 'error',
                            'message': 'Invalid JSON message'
                        }))
                elif msg.type == WSMsgType.ERROR:
                    self.logger.error(f'WebSocket error: {ws.exception()}')
                    break
        except Exception as e:
            self.logger.error(f"WebSocket handler error: {e}")
        finally:
            self.ws_manager.remove_connection(connection_id)
        
        return ws
    
    async def _handle_websocket_message(self, connection_id: str, data: Dict[str, Any]):
        """Handle incoming WebSocket message"""
        message_type = data.get('type')
        
        if message_type == 'ping':
            await self.ws_manager.send_to_connection(connection_id, {
                'type': 'pong',
                'timestamp': datetime.now().isoformat()
            })
        elif message_type == 'subscribe':
            # Handle subscription to specific data feeds
            feed = data.get('feed')
            self.logger.info(f"Connection {connection_id} subscribed to {feed}")
        elif message_type == 'unsubscribe':
            # Handle unsubscription
            feed = data.get('feed')
            self.logger.info(f"Connection {connection_id} unsubscribed from {feed}")
        else:
            self.logger.warning(f"Unknown WebSocket message type: {message_type}")
    
    # API proxy handler
    async def api_proxy(self, request: Request) -> Response:
        """Proxy API requests to appropriate microservices"""
        service_name = request.match_info['service_name']
        path = request.match_info['path']
        
        try:
            # Check if service exists in registry
            service = self.service_registry.get_service(service_name)
            
            if service:
                # Handle request internally
                if request.method == 'GET':
                    # For GET requests, we might need to call service methods
                    # This is a simplified implementation
                    result = await service.handle_request({
                        'action': 'get',
                        'path': path,
                        'query': dict(request.query)
                    })
                    return web.json_response(result)
                elif request.method == 'POST':
                    # For POST requests
                    try:
                        data = await request.json()
                    except:
                        data = {}
                    
                    result = await service.handle_request({
                        'action': 'post',
                        'path': path,
                        'data': data
                    })
                    return web.json_response(result)
                else:
                    return web.json_response({'error': 'Method not supported'}, status=405)
            else:
                # Service not found in registry
                return web.json_response({
                    'error': f'Service {service_name} not found'
                }, status=404)
        
        except Exception as e:
            self.logger.error(f"API proxy error for {service_name}/{path}: {e}")
            return web.json_response({
                'error': 'Internal server error',
                'message': str(e)
            }, status=500)
    
    # Web service endpoints
    async def health_endpoint(self, request: Request) -> Response:
        """Health check endpoint"""
        health_data = await self.health_check()
        return web.json_response(health_data)
    
    async def web_status(self, request: Request) -> Response:
        """Web service status"""
        return web.json_response({
            'service': 'web_service',
            'status': 'running',
            'port': self.port,
            'websocket_connections': self.ws_manager.get_connection_count(),
            'web_root': str(self.web_root),
            'timestamp': datetime.now().isoformat()
        })
    
    async def web_connections(self, request: Request) -> Response:
        """Get WebSocket connections info"""
        return web.json_response({
            'connection_count': self.ws_manager.get_connection_count(),
            'connections': list(self.ws_manager.connections.keys())
        })
    
    async def web_broadcast(self, request: Request) -> Response:
        """Broadcast message to all WebSocket connections"""
        try:
            data = await request.json()
            message = data.get('message', {})
            
            await self.ws_manager.broadcast(message)
            
            return web.json_response({
                'success': True,
                'message': 'Message broadcasted',
                'connections_notified': self.ws_manager.get_connection_count()
            })
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    # Background tasks
    async def _websocket_broadcast_loop(self):
        """Periodically broadcast system updates to WebSocket clients"""
        while self.is_running:
            try:
                if self.ws_manager.get_connection_count() > 0:
                    # Broadcast system status
                    system_status = {
                        'type': 'system_update',
                        'timestamp': datetime.now().isoformat(),
                        'services_status': self.service_registry.list_services(),
                        'connection_count': self.ws_manager.get_connection_count()
                    }
                    
                    await self.ws_manager.broadcast(system_status)
                
                await asyncio.sleep(30)  # Broadcast every 30 seconds
            
            except Exception as e:
                self.logger.error(f"WebSocket broadcast loop error: {e}")
                await asyncio.sleep(30)
    
    async def broadcast_trade_update(self, trade_data: Dict[str, Any]):
        """Broadcast trade update to WebSocket clients"""
        message = {
            'type': 'trade_update',
            'timestamp': datetime.now().isoformat(),
            'data': trade_data
        }
        await self.ws_manager.broadcast(message)
    
    async def broadcast_balance_update(self, balance: float):
        """Broadcast balance update to WebSocket clients"""
        message = {
            'type': 'balance_update',
            'timestamp': datetime.now().isoformat(),
            'balance': balance
        }
        await self.ws_manager.broadcast(message)
    
    async def broadcast_alert(self, alert_data: Dict[str, Any]):
        """Broadcast alert to WebSocket clients"""
        message = {
            'type': 'alert',
            'timestamp': datetime.now().isoformat(),
            'data': alert_data
        }
        await self.ws_manager.broadcast(message)
    
    async def broadcast_notification(self, notification_type: str, title: str, message: str):
        """Broadcast notification to WebSocket clients"""
        notification = {
            'type': 'notification',
            'timestamp': datetime.now().isoformat(),
            'notification_type': notification_type,
            'title': title,
            'message': message
        }
        await self.ws_manager.broadcast(notification)
    
    async def service_health_check(self) -> Dict[str, Any]:
        """Web service specific health check"""
        return {
            'port': self.port,
            'websocket_connections': self.ws_manager.get_connection_count(),
            'web_root_exists': self.web_root.exists(),
            'static_files': {
                'index.html': (self.web_root / 'index.html').exists(),
                'styles.css': (self.web_root / 'styles.css').exists(),
                'app.js': (self.web_root / 'app.js').exists()
            }
        }


if __name__ == "__main__":
    # Test web service
    async def test_web_service():
        service = WebService(port=8080)
        
        try:
            await service.start()
        except KeyboardInterrupt:
            await service.stop()
    
    asyncio.run(test_web_service())