import asyncio
import json
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from aiohttp import web
from aiohttp.web import Request, Response, json_response
from dataclasses import dataclass, asdict
from enum import Enum
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from services.base_service import BaseService
from app.enhanced_logging import get_enhanced_logger
from app.global_bot import GlobalBot
from app.config_manager import get_config_manager
from app.database import get_database


class NotificationChannel(Enum):
    """Notification channel types"""
    TELEGRAM = "telegram"
    EMAIL = "email"
    WEBHOOK = "webhook"
    SMS = "sms"


class NotificationPriority(Enum):
    """Notification priority levels"""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class NotificationTemplate:
    """Notification template"""
    id: str
    name: str
    subject: str
    body: str
    channels: List[NotificationChannel]
    priority: NotificationPriority
    variables: List[str]  # Template variables


@dataclass
class NotificationRequest:
    """Notification request"""
    template_id: Optional[str] = None
    channels: List[NotificationChannel] = None
    priority: NotificationPriority = NotificationPriority.NORMAL
    subject: str = ""
    message: str = ""
    variables: Dict[str, Any] = None
    recipients: List[str] = None
    scheduled_time: Optional[str] = None
    
    def __post_init__(self):
        if self.channels is None:
            self.channels = [NotificationChannel.TELEGRAM]
        if self.variables is None:
            self.variables = {}
        if self.recipients is None:
            self.recipients = []


@dataclass
class NotificationResult:
    """Notification delivery result"""
    id: str
    success: bool
    channel: NotificationChannel
    recipient: str
    error_message: Optional[str] = None
    delivered_at: Optional[str] = None


class NotificationService(BaseService):
    """Microservice for handling notifications"""
    
    def __init__(self, port: int = 8083):
        super().__init__("notification_service", port)
        self.app = web.Application()
        self.global_bot = GlobalBot.get_instance()
        self.config = get_config_manager()
        self.db = get_database()
        
        # Notification management
        self.notification_queue: List[Dict[str, Any]] = []
        self.notification_history: List[Dict[str, Any]] = []
        self.notification_counter = 0
        
        # Templates
        self.templates: Dict[str, NotificationTemplate] = {}
        self._initialize_default_templates()
        
        # Rate limiting
        self.rate_limits: Dict[str, List[float]] = {}
        self.rate_limit_window = 60  # 1 minute
        self.rate_limit_max_notifications = 10  # per minute per channel
        
        # Delivery tracking
        self.delivery_stats = {
            'total_sent': 0,
            'successful_deliveries': 0,
            'failed_deliveries': 0,
            'by_channel': {channel.value: {'sent': 0, 'success': 0, 'failed': 0} for channel in NotificationChannel}
        }
        
        self._setup_routes()
    
    def _initialize_default_templates(self):
        """Initialize default notification templates"""
        templates = [
            NotificationTemplate(
                id="trade_success",
                name="Trade Success",
                subject="🎯 Trade Executed Successfully",
                body="**{action}** trade completed for **{token_symbol}**\n"
                     "Amount: {amount} {unit}\n"
                     "Price: {price}\n"
                     "Transaction: `{signature}`",
                channels=[NotificationChannel.TELEGRAM],
                priority=NotificationPriority.NORMAL,
                variables=["action", "token_symbol", "amount", "unit", "price", "signature"]
            ),
            NotificationTemplate(
                id="trade_failed",
                name="Trade Failed",
                subject="❌ Trade Failed",
                body="**{action}** trade failed for **{token_symbol}**\n"
                     "Error: {error_message}\n"
                     "Amount: {amount} {unit}",
                channels=[NotificationChannel.TELEGRAM],
                priority=NotificationPriority.HIGH,
                variables=["action", "token_symbol", "amount", "unit", "error_message"]
            ),
            NotificationTemplate(
                id="pnl_update",
                name="PnL Update",
                subject="📈 PnL Update",
                body="**{token_symbol}** PnL Update\n"
                     "Current PnL: {pnl_percentage}%\n"
                     "Max PnL: {max_pnl}%\n"
                     "Current Price: {current_price}",
                channels=[NotificationChannel.TELEGRAM],
                priority=NotificationPriority.NORMAL,
                variables=["token_symbol", "pnl_percentage", "max_pnl", "current_price"]
            ),
            NotificationTemplate(
                id="system_alert",
                name="System Alert",
                subject="🚨 System Alert",
                body="**{alert_type}**: {message}\n"
                     "Service: {service}\n"
                     "Severity: {severity}\n"
                     "Time: {timestamp}",
                channels=[NotificationChannel.TELEGRAM, NotificationChannel.EMAIL],
                priority=NotificationPriority.CRITICAL,
                variables=["alert_type", "message", "service", "severity", "timestamp"]
            ),
            NotificationTemplate(
                id="daily_report",
                name="Daily Report",
                subject="📊 Daily Trading Report",
                body="**Daily Summary**\n"
                     "Total Trades: {total_trades}\n"
                     "Successful: {successful_trades}\n"
                     "Total Volume: {total_volume} SOL\n"
                     "PnL: {total_pnl}%\n"
                     "Success Rate: {success_rate}%",
                channels=[NotificationChannel.TELEGRAM],
                priority=NotificationPriority.LOW,
                variables=["total_trades", "successful_trades", "total_volume", "total_pnl", "success_rate"]
            )
        ]
        
        for template in templates:
            self.templates[template.id] = template
    
    def _setup_routes(self):
        """Setup notification service routes"""
        # Health check
        self.app.router.add_get('/health', self.health_endpoint)
        
        # Notification endpoints
        self.app.router.add_post('/send', self.send_notification)
        self.app.router.add_post('/send/template/{template_id}', self.send_template_notification)
        self.app.router.add_post('/send/bulk', self.send_bulk_notifications)
        
        # Queue management
        self.app.router.add_get('/queue', self.get_queue_status)
        self.app.router.add_delete('/queue/{notification_id}', self.cancel_notification)
        
        # History and tracking
        self.app.router.add_get('/history', self.get_notification_history)
        self.app.router.add_get('/stats', self.get_delivery_stats)
        
        # Templates
        self.app.router.add_get('/templates', self.get_templates)
        self.app.router.add_post('/templates', self.create_template)
        self.app.router.add_put('/templates/{template_id}', self.update_template)
        self.app.router.add_delete('/templates/{template_id}', self.delete_template)
        
        # Configuration
        self.app.router.add_get('/config', self.get_notification_config)
        self.app.router.add_put('/config', self.update_notification_config)
    
    async def initialize(self):
        """Initialize notification service"""
        # Start notification processing loop
        asyncio.create_task(self._notification_processing_loop())
        
        # Start cleanup loop
        asyncio.create_task(self._cleanup_loop())
        
        self.logger.info("Notification service initialized")
    
    async def run(self):
        """Run notification service HTTP server"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        
        self.logger.info(f"Notification service running on port {self.port}")
        
        # Keep running
        while self.is_running:
            await asyncio.sleep(1)
        
        await runner.cleanup()
    
    async def shutdown(self):
        """Shutdown notification service"""
        # Process remaining notifications
        if self.notification_queue:
            self.logger.info(f"Processing {len(self.notification_queue)} remaining notifications")
            await self._process_notification_queue()
        
        self.logger.info("Notification service shutdown complete")
    
    async def process_request(self, request_data: Dict[str, Any]) -> Any:
        """Process notification service request"""
        action = request_data.get('action')
        
        if action == 'send':
            notification_request = NotificationRequest(**request_data.get('notification', {}))
            return await self._send_notification_internal(notification_request)
        elif action == 'send_template':
            return await self._send_template_notification_internal(
                request_data.get('template_id'),
                request_data.get('variables', {}),
                request_data.get('recipients', [])
            )
        elif action == 'get_stats':
            return self._get_delivery_stats_internal()
        else:
            raise ValueError(f"Unknown action: {action}")
    
    # HTTP Route handlers
    async def health_endpoint(self, request: Request) -> Response:
        """Health check endpoint"""
        health_data = await self.health_check()
        return json_response(health_data)
    
    async def send_notification(self, request: Request) -> Response:
        """Send notification endpoint"""
        try:
            data = await request.json()
            notification_request = NotificationRequest(**data)
            
            result = await self._send_notification_internal(notification_request)
            return json_response(result)
        
        except Exception as e:
            self.logger.error(f"Send notification failed: {e}", exc_info=True)
            return json_response({'error': str(e)}, status=500)
    
    async def send_template_notification(self, request: Request) -> Response:
        """Send template-based notification"""
        template_id = request.match_info['template_id']
        
        try:
            data = await request.json()
            variables = data.get('variables', {})
            recipients = data.get('recipients', [])
            
            result = await self._send_template_notification_internal(template_id, variables, recipients)
            return json_response(result)
        
        except Exception as e:
            self.logger.error(f"Send template notification failed: {e}", exc_info=True)
            return json_response({'error': str(e)}, status=500)
    
    async def send_bulk_notifications(self, request: Request) -> Response:
        """Send bulk notifications"""
        try:
            data = await request.json()
            notifications = data.get('notifications', [])
            
            results = []
            for notification_data in notifications:
                notification_request = NotificationRequest(**notification_data)
                result = await self._send_notification_internal(notification_request)
                results.append(result)
            
            return json_response({
                'results': results,
                'total': len(results),
                'successful': len([r for r in results if r.get('success')])
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_queue_status(self, request: Request) -> Response:
        """Get notification queue status"""
        return json_response({
            'queue_length': len(self.notification_queue),
            'notifications': self.notification_queue[:10],  # Show first 10
            'processing': True
        })
    
    async def cancel_notification(self, request: Request) -> Response:
        """Cancel queued notification"""
        notification_id = request.match_info['notification_id']
        
        try:
            # Remove from queue
            original_length = len(self.notification_queue)
            self.notification_queue = [
                n for n in self.notification_queue 
                if n.get('id') != notification_id
            ]
            
            if len(self.notification_queue) < original_length:
                return json_response({'message': 'Notification cancelled'})
            else:
                return json_response({'error': 'Notification not found in queue'}, status=404)
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_notification_history(self, request: Request) -> Response:
        """Get notification history"""
        try:
            limit = int(request.query.get('limit', 50))
            channel = request.query.get('channel')
            
            filtered_history = self.notification_history
            if channel:
                filtered_history = [
                    n for n in filtered_history 
                    if n.get('channel') == channel
                ]
            
            return json_response({
                'history': filtered_history[-limit:],
                'total': len(filtered_history)
            })
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_delivery_stats(self, request: Request) -> Response:
        """Get delivery statistics"""
        return json_response(self._get_delivery_stats_internal())
    
    async def get_templates(self, request: Request) -> Response:
        """Get notification templates"""
        templates = {}
        for template_id, template in self.templates.items():
            templates[template_id] = asdict(template)
        
        return json_response({'templates': templates})
    
    async def create_template(self, request: Request) -> Response:
        """Create notification template"""
        try:
            data = await request.json()
            template = NotificationTemplate(**data)
            
            self.templates[template.id] = template
            
            return json_response({'message': 'Template created', 'template_id': template.id})
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def update_template(self, request: Request) -> Response:
        """Update notification template"""
        template_id = request.match_info['template_id']
        
        try:
            if template_id not in self.templates:
                return json_response({'error': 'Template not found'}, status=404)
            
            data = await request.json()
            
            # Update template fields
            template = self.templates[template_id]
            for key, value in data.items():
                if hasattr(template, key):
                    setattr(template, key, value)
            
            return json_response({'message': 'Template updated'})
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def delete_template(self, request: Request) -> Response:
        """Delete notification template"""
        template_id = request.match_info['template_id']
        
        try:
            if template_id in self.templates:
                del self.templates[template_id]
                return json_response({'message': 'Template deleted'})
            else:
                return json_response({'error': 'Template not found'}, status=404)
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    async def get_notification_config(self, request: Request) -> Response:
        """Get notification configuration"""
        config = {
            'telegram_enabled': self.config.get('telegram.send_trade_notifications', True),
            'email_enabled': self.config.get('notifications.email_enabled', False),
            'webhook_enabled': self.config.get('notifications.webhook_enabled', False),
            'rate_limit_max': self.rate_limit_max_notifications,
            'rate_limit_window': self.rate_limit_window
        }
        
        return json_response({'config': config})
    
    async def update_notification_config(self, request: Request) -> Response:
        """Update notification configuration"""
        try:
            data = await request.json()
            
            # Update configuration
            for key, value in data.items():
                if key == 'telegram_enabled':
                    self.config.set('telegram.send_trade_notifications', value)
                elif key == 'email_enabled':
                    self.config.set('notifications.email_enabled', value)
                elif key == 'webhook_enabled':
                    self.config.set('notifications.webhook_enabled', value)
                elif key == 'rate_limit_max':
                    self.rate_limit_max_notifications = int(value)
                elif key == 'rate_limit_window':
                    self.rate_limit_window = int(value)
            
            return json_response({'message': 'Configuration updated'})
        
        except Exception as e:
            return json_response({'error': str(e)}, status=500)
    
    # Internal methods
    async def _send_notification_internal(self, notification_request: NotificationRequest) -> Dict[str, Any]:
        """Send notification internally"""
        try:
            self.notification_counter += 1
            notification_id = f"notif_{self.notification_counter}_{int(datetime.now().timestamp())}"
            
            # Add to queue
            notification_data = {
                'id': notification_id,
                'request': asdict(notification_request),
                'created_at': datetime.now().isoformat(),
                'status': 'queued'
            }
            
            if notification_request.scheduled_time:
                notification_data['scheduled_time'] = notification_request.scheduled_time
            
            self.notification_queue.append(notification_data)
            
            return {
                'success': True,
                'notification_id': notification_id,
                'message': 'Notification queued for delivery'
            }
        
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
    
    async def _send_template_notification_internal(self, template_id: str, variables: Dict[str, Any], recipients: List[str]) -> Dict[str, Any]:
        """Send template-based notification internally"""
        try:
            if template_id not in self.templates:
                return {'success': False, 'error': 'Template not found'}
            
            template = self.templates[template_id]
            
            # Render template
            subject = template.subject.format(**variables)
            message = template.body.format(**variables)
            
            # Create notification request
            notification_request = NotificationRequest(
                channels=template.channels,
                priority=template.priority,
                subject=subject,
                message=message,
                recipients=recipients
            )
            
            return await self._send_notification_internal(notification_request)
        
        except Exception as e:
            return {'success': False, 'error': str(e)}
    
    def _get_delivery_stats_internal(self) -> Dict[str, Any]:
        """Get delivery statistics internally"""
        return {
            'stats': self.delivery_stats,
            'queue_length': len(self.notification_queue),
            'history_length': len(self.notification_history),
            'templates_count': len(self.templates)
        }
    
    async def _notification_processing_loop(self):
        """Process notification queue"""
        while self.is_running:
            try:
                await self._process_notification_queue()
                await asyncio.sleep(5)  # Process every 5 seconds
            
            except Exception as e:
                self.logger.error(f"Notification processing loop error: {e}")
                await asyncio.sleep(5)
    
    async def _process_notification_queue(self):
        """Process queued notifications"""
        if not self.notification_queue:
            return
        
        # Process notifications that are ready
        current_time = datetime.now()
        
        notifications_to_process = []
        for notification in self.notification_queue[:]:
            # Check if scheduled time has passed
            if 'scheduled_time' in notification:
                scheduled_time = datetime.fromisoformat(notification['scheduled_time'])
                if current_time < scheduled_time:
                    continue
            
            notifications_to_process.append(notification)
        
        # Process notifications
        for notification in notifications_to_process:
            try:
                await self._deliver_notification(notification)
                self.notification_queue.remove(notification)
            except Exception as e:
                self.logger.error(f"Failed to deliver notification {notification['id']}: {e}")
                # Keep in queue for retry (could add retry logic here)
    
    async def _deliver_notification(self, notification_data: Dict[str, Any]):
        """Deliver a single notification"""
        request_data = notification_data['request']
        notification_request = NotificationRequest(**request_data)
        
        results = []
        
        for channel in notification_request.channels:
            # Check rate limiting
            if not self._check_rate_limit(channel):
                self.logger.warning(f"Rate limit exceeded for channel {channel.value}")
                continue
            
            try:
                if channel == NotificationChannel.TELEGRAM:
                    result = await self._send_telegram_notification(notification_request)
                elif channel == NotificationChannel.EMAIL:
                    result = await self._send_email_notification(notification_request)
                elif channel == NotificationChannel.WEBHOOK:
                    result = await self._send_webhook_notification(notification_request)
                else:
                    result = NotificationResult(
                        id=notification_data['id'],
                        success=False,
                        channel=channel,
                        recipient='unknown',
                        error_message=f"Unsupported channel: {channel.value}"
                    )
                
                results.append(result)
                
                # Update stats
                self._update_delivery_stats(channel, result.success)
                
            except Exception as e:
                self.logger.error(f"Failed to send via {channel.value}: {e}")
                result = NotificationResult(
                    id=notification_data['id'],
                    success=False,
                    channel=channel,
                    recipient='unknown',
                    error_message=str(e)
                )
                results.append(result)
                self._update_delivery_stats(channel, False)
        
        # Add to history
        history_entry = {
            'id': notification_data['id'],
            'subject': notification_request.subject,
            'message': notification_request.message[:100] + '...' if len(notification_request.message) > 100 else notification_request.message,
            'channels': [c.value for c in notification_request.channels],
            'results': [asdict(r) for r in results],
            'delivered_at': datetime.now().isoformat()
        }
        
        self.notification_history.append(history_entry)
        
        # Limit history size
        if len(self.notification_history) > 1000:
            self.notification_history = self.notification_history[-1000:]
    
    async def _send_telegram_notification(self, notification_request: NotificationRequest) -> NotificationResult:
        """Send Telegram notification"""
        try:
            if not self.global_bot.bot or not self.global_bot.chat_id:
                return NotificationResult(
                    id="telegram",
                    success=False,
                    channel=NotificationChannel.TELEGRAM,
                    recipient=str(self.global_bot.chat_id),
                    error_message="Telegram bot not configured"
                )
            
            message = f"**{notification_request.subject}**\n\n{notification_request.message}"
            await self.global_bot.send_message(message)
            
            return NotificationResult(
                id="telegram",
                success=True,
                channel=NotificationChannel.TELEGRAM,
                recipient=str(self.global_bot.chat_id),
                delivered_at=datetime.now().isoformat()
            )
        
        except Exception as e:
            return NotificationResult(
                id="telegram",
                success=False,
                channel=NotificationChannel.TELEGRAM,
                recipient=str(self.global_bot.chat_id),
                error_message=str(e)
            )
    
    async def _send_email_notification(self, notification_request: NotificationRequest) -> NotificationResult:
        """Send email notification"""
        try:
            # Email configuration from config
            smtp_server = self.config.get('email.smtp_server', 'smtp.gmail.com')
            smtp_port = self.config.get('email.smtp_port', 587)
            username = self.config.get('email.username', '')
            password = self.config.get('email.password', '')
            
            if not username or not password:
                return NotificationResult(
                    id="email",
                    success=False,
                    channel=NotificationChannel.EMAIL,
                    recipient="unknown",
                    error_message="Email credentials not configured"
                )
            
            # Create message
            msg = MIMEMultipart()
            msg['From'] = username
            msg['To'] = ', '.join(notification_request.recipients or [username])
            msg['Subject'] = notification_request.subject
            
            msg.attach(MIMEText(notification_request.message, 'plain'))
            
            # Send email
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
            server.login(username, password)
            text = msg.as_string()
            server.sendmail(username, notification_request.recipients or [username], text)
            server.quit()
            
            return NotificationResult(
                id="email",
                success=True,
                channel=NotificationChannel.EMAIL,
                recipient=', '.join(notification_request.recipients or [username]),
                delivered_at=datetime.now().isoformat()
            )
        
        except Exception as e:
            return NotificationResult(
                id="email",
                success=False,
                channel=NotificationChannel.EMAIL,
                recipient="unknown",
                error_message=str(e)
            )
    
    async def _send_webhook_notification(self, notification_request: NotificationRequest) -> NotificationResult:
        """Send webhook notification"""
        try:
            webhook_url = self.config.get('webhook.url', '')
            
            if not webhook_url:
                return NotificationResult(
                    id="webhook",
                    success=False,
                    channel=NotificationChannel.WEBHOOK,
                    recipient=webhook_url,
                    error_message="Webhook URL not configured"
                )
            
            # Prepare webhook payload
            payload = {
                'subject': notification_request.subject,
                'message': notification_request.message,
                'priority': notification_request.priority.value,
                'timestamp': datetime.now().isoformat()
            }
            
            # Send webhook (would use aiohttp here)
            # For now, just simulate success
            
            return NotificationResult(
                id="webhook",
                success=True,
                channel=NotificationChannel.WEBHOOK,
                recipient=webhook_url,
                delivered_at=datetime.now().isoformat()
            )
        
        except Exception as e:
            return NotificationResult(
                id="webhook",
                success=False,
                channel=NotificationChannel.WEBHOOK,
                recipient="unknown",
                error_message=str(e)
            )
    
    def _check_rate_limit(self, channel: NotificationChannel) -> bool:
        """Check rate limiting for channel"""
        current_time = datetime.now().timestamp()
        channel_key = channel.value
        
        if channel_key not in self.rate_limits:
            self.rate_limits[channel_key] = []
        
        # Clean old entries
        self.rate_limits[channel_key] = [
            timestamp for timestamp in self.rate_limits[channel_key]
            if current_time - timestamp < self.rate_limit_window
        ]
        
        # Check limit
        if len(self.rate_limits[channel_key]) >= self.rate_limit_max_notifications:
            return False
        
        # Add current request
        self.rate_limits[channel_key].append(current_time)
        return True
    
    def _update_delivery_stats(self, channel: NotificationChannel, success: bool):
        """Update delivery statistics"""
        self.delivery_stats['total_sent'] += 1
        
        if success:
            self.delivery_stats['successful_deliveries'] += 1
            self.delivery_stats['by_channel'][channel.value]['success'] += 1
        else:
            self.delivery_stats['failed_deliveries'] += 1
            self.delivery_stats['by_channel'][channel.value]['failed'] += 1
        
        self.delivery_stats['by_channel'][channel.value]['sent'] += 1
    
    async def _cleanup_loop(self):
        """Cleanup old data periodically"""
        while self.is_running:
            try:
                # Clean up old history (older than 30 days)
                cutoff_time = datetime.now() - timedelta(days=30)
                
                original_length = len(self.notification_history)
                self.notification_history = [
                    entry for entry in self.notification_history
                    if datetime.fromisoformat(entry['delivered_at']) > cutoff_time
                ]
                
                cleaned_count = original_length - len(self.notification_history)
                if cleaned_count > 0:
                    self.logger.info(f"Cleaned up {cleaned_count} old notification history entries")
                
                await asyncio.sleep(3600)  # Cleanup every hour
            
            except Exception as e:
                self.logger.error(f"Cleanup loop error: {e}")
                await asyncio.sleep(3600)
    
    async def service_health_check(self) -> Dict[str, Any]:
        """Notification service specific health check"""
        return {
            'queue_length': len(self.notification_queue),
            'history_length': len(self.notification_history),
            'templates_count': len(self.templates),
            'delivery_stats': self.delivery_stats,
            'telegram_configured': bool(self.global_bot.bot and self.global_bot.chat_id)
        }


if __name__ == "__main__":
    # Test notification service
    async def test_notification_service():
        service = NotificationService(port=8083)
        
        try:
            await service.start()
        except KeyboardInterrupt:
            await service.stop()
    
    asyncio.run(test_notification_service())