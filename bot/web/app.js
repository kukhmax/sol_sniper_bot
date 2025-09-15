// Solana Sniper Bot Web Interface
const { createApp } = Vue;

// API Configuration
const API_BASE_URL = 'http://localhost:8080/api';
const WS_URL = 'ws://localhost:8080/ws';

// Utility Functions
function formatTime(timestamp) {
    const date = new Date(timestamp);
    const now = new Date();
    const diff = now - date;
    
    if (diff < 60000) {
        return 'Just now';
    } else if (diff < 3600000) {
        return `${Math.floor(diff / 60000)}m ago`;
    } else if (diff < 86400000) {
        return `${Math.floor(diff / 3600000)}h ago`;
    } else {
        return date.toLocaleDateString();
    }
}

function formatNumber(num, decimals = 2) {
    if (num >= 1e9) {
        return (num / 1e9).toFixed(decimals) + 'B';
    } else if (num >= 1e6) {
        return (num / 1e6).toFixed(decimals) + 'M';
    } else if (num >= 1e3) {
        return (num / 1e3).toFixed(decimals) + 'K';
    }
    return num.toFixed(decimals);
}

// API Service
class ApiService {
    static async request(endpoint, options = {}) {
        try {
            const response = await fetch(`${API_BASE_URL}${endpoint}`, {
                headers: {
                    'Content-Type': 'application/json',
                    ...options.headers
                },
                ...options
            });
            
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            
            return await response.json();
        } catch (error) {
            console.error('API request failed:', error);
            throw error;
        }
    }
    
    static async get(endpoint) {
        return this.request(endpoint);
    }
    
    static async post(endpoint, data) {
        return this.request(endpoint, {
            method: 'POST',
            body: JSON.stringify(data)
        });
    }
    
    static async put(endpoint, data) {
        return this.request(endpoint, {
            method: 'PUT',
            body: JSON.stringify(data)
        });
    }
    
    static async delete(endpoint) {
        return this.request(endpoint, {
            method: 'DELETE'
        });
    }
}

// WebSocket Service
class WebSocketService {
    constructor() {
        this.ws = null;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectDelay = 1000;
        this.listeners = new Map();
    }
    
    connect() {
        try {
            this.ws = new WebSocket(WS_URL);
            
            this.ws.onopen = () => {
                console.log('WebSocket connected');
                this.reconnectAttempts = 0;
                this.emit('connected');
            };
            
            this.ws.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    this.emit('message', data);
                    
                    if (data.type) {
                        this.emit(data.type, data);
                    }
                } catch (error) {
                    console.error('WebSocket message parse error:', error);
                }
            };
            
            this.ws.onclose = () => {
                console.log('WebSocket disconnected');
                this.emit('disconnected');
                this.reconnect();
            };
            
            this.ws.onerror = (error) => {
                console.error('WebSocket error:', error);
                this.emit('error', error);
            };
        } catch (error) {
            console.error('WebSocket connection failed:', error);
            this.reconnect();
        }
    }
    
    reconnect() {
        if (this.reconnectAttempts < this.maxReconnectAttempts) {
            this.reconnectAttempts++;
            console.log(`Reconnecting... Attempt ${this.reconnectAttempts}`);
            
            setTimeout(() => {
                this.connect();
            }, this.reconnectDelay * this.reconnectAttempts);
        }
    }
    
    send(data) {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify(data));
        }
    }
    
    on(event, callback) {
        if (!this.listeners.has(event)) {
            this.listeners.set(event, []);
        }
        this.listeners.get(event).push(callback);
    }
    
    off(event, callback) {
        if (this.listeners.has(event)) {
            const callbacks = this.listeners.get(event);
            const index = callbacks.indexOf(callback);
            if (index > -1) {
                callbacks.splice(index, 1);
            }
        }
    }
    
    emit(event, data) {
        if (this.listeners.has(event)) {
            this.listeners.get(event).forEach(callback => {
                try {
                    callback(data);
                } catch (error) {
                    console.error('WebSocket event callback error:', error);
                }
            });
        }
    }
    
    disconnect() {
        if (this.ws) {
            this.ws.close();
            this.ws = null;
        }
    }
}

// Chart Service
class ChartService {
    static createPnLChart(ctx, data) {
        return new Chart(ctx, {
            type: 'line',
            data: {
                labels: data.labels,
                datasets: [{
                    label: 'PnL %',
                    data: data.values,
                    borderColor: '#3b82f6',
                    backgroundColor: 'rgba(59, 130, 246, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false
                    }
                },
                scales: {
                    x: {
                        grid: {
                            color: 'rgba(255, 255, 255, 0.1)'
                        },
                        ticks: {
                            color: '#94a3b8'
                        }
                    },
                    y: {
                        grid: {
                            color: 'rgba(255, 255, 255, 0.1)'
                        },
                        ticks: {
                            color: '#94a3b8',
                            callback: function(value) {
                                return value + '%';
                            }
                        }
                    }
                }
            }
        });
    }
    
    static createVolumeChart(ctx, data) {
        return new Chart(ctx, {
            type: 'bar',
            data: {
                labels: data.labels,
                datasets: [{
                    label: 'Volume (SOL)',
                    data: data.values,
                    backgroundColor: 'rgba(16, 185, 129, 0.6)',
                    borderColor: '#10b981',
                    borderWidth: 1
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false
                    }
                },
                scales: {
                    x: {
                        grid: {
                            color: 'rgba(255, 255, 255, 0.1)'
                        },
                        ticks: {
                            color: '#94a3b8'
                        }
                    },
                    y: {
                        grid: {
                            color: 'rgba(255, 255, 255, 0.1)'
                        },
                        ticks: {
                            color: '#94a3b8',
                            callback: function(value) {
                                return formatNumber(value) + ' SOL';
                            }
                        }
                    }
                }
            }
        });
    }
}

// Main Vue Application
const app = createApp({
    data() {
        return {
            // UI State
            activeTab: 'dashboard',
            sidebarCollapsed: false,
            showNotifications: false,
            loading: false,
            loadingMessage: 'Loading...',
            
            // Bot Status
            botStatus: 'online',
            botStatusText: 'Online',
            
            // Balance
            balance: 0.0,
            
            // Dashboard Data
            stats: {
                totalTrades: 0,
                tradesChange: 0,
                successRate: 0,
                successRateChange: 0,
                totalPnL: 0,
                pnlChange: 0,
                activePositions: 0,
                positionsChange: 0
            },
            
            recentActivity: [],
            
            // Trading Data
            manualTrade: {
                tokenAddress: '',
                amount: 0.01,
                slippage: 10
            },
            
            autoTrading: {
                enabled: false,
                defaultAmount: 0.005,
                maxDailyTrades: 50,
                stopLoss: -10,
                takeProfit: 30
            },
            
            activeTrades: [],
            
            // Portfolio Data
            portfolio: {
                totalValue: 0,
                totalPnL: 0,
                positions: []
            },
            
            // Analytics Data
            predictions: [],
            sentiment: {
                score: 0,
                label: 'neutral',
                volumeTrend: 'stable',
                momentum: 0,
                volatility: 0
            },
            patterns: [],
            
            // Monitoring Data
            healthChecks: [],
            systemMetrics: {
                cpu: 0,
                memory: 0,
                disk: 0,
                network: 0
            },
            alerts: [],
            
            // Settings
            settings: {
                trading: {
                    defaultAmount: 0.005,
                    defaultSlippage: 10,
                    priorityFee: 0.00005,
                    maxDailyTrades: 50
                },
                risk: {
                    stopLoss: -10,
                    takeProfit: 30,
                    maxPositionSize: 0.1,
                    maxDailyLoss: 1.0
                },
                notifications: {
                    trades: true,
                    pnl: true,
                    alerts: true,
                    pnlThreshold: 30
                }
            },
            
            // Notifications
            notifications: [],
            
            // Charts
            pnlChart: null,
            volumeChart: null,
            
            // WebSocket
            ws: null
        };
    },
    
    computed: {
        canTrade() {
            return this.manualTrade.tokenAddress && 
                   this.manualTrade.amount > 0 && 
                   this.balance >= this.manualTrade.amount;
        }
    },
    
    methods: {
        // Navigation
        setActiveTab(tab) {
            this.activeTab = tab;
            this.$nextTick(() => {
                if (tab === 'dashboard') {
                    this.initializeCharts();
                }
            });
        },
        
        toggleSidebar() {
            this.sidebarCollapsed = !this.sidebarCollapsed;
        },
        
        getTabTitle() {
            const titles = {
                dashboard: 'Dashboard',
                trading: 'Trading',
                portfolio: 'Portfolio',
                analytics: 'Analytics',
                monitoring: 'System Monitoring',
                settings: 'Settings'
            };
            return titles[this.activeTab] || 'Dashboard';
        },
        
        // API Methods
        async loadDashboardData() {
            try {
                this.loading = true;
                this.loadingMessage = 'Loading dashboard data...';
                
                // Load stats
                const statsResponse = await ApiService.get('/trading_service/metrics');
                if (statsResponse.metrics) {
                    this.updateStats(statsResponse.metrics);
                }
                
                // Load recent activity
                const activityResponse = await ApiService.get('/trading_service/history?limit=10');
                if (activityResponse.transactions) {
                    this.updateRecentActivity(activityResponse.transactions);
                }
                
                // Load balance
                await this.loadBalance();
                
            } catch (error) {
                console.error('Failed to load dashboard data:', error);
                this.showNotification('error', 'Failed to load dashboard data', error.message);
            } finally {
                this.loading = false;
            }
        },
        
        async loadBalance() {
            try {
                const response = await ApiService.get('/trading_service/balance');
                if (response.sol_balance !== undefined) {
                    this.balance = response.sol_balance;
                }
            } catch (error) {
                console.error('Failed to load balance:', error);
            }
        },
        
        async loadTradingData() {
            try {
                // Load active trades
                const tradesResponse = await ApiService.get('/trading_service/trades/active');
                if (tradesResponse.active_trades) {
                    this.updateActiveTrades(tradesResponse.active_trades);
                }
            } catch (error) {
                console.error('Failed to load trading data:', error);
            }
        },
        
        async loadPortfolioData() {
            try {
                const response = await ApiService.get('/trading_service/portfolio');
                if (response.performance && response.active_positions) {
                    this.portfolio = {
                        totalValue: response.performance.total_value || 0,
                        totalPnL: response.performance.total_pnl_percentage || 0,
                        positions: response.active_positions || []
                    };
                }
            } catch (error) {
                console.error('Failed to load portfolio data:', error);
            }
        },
        
        async loadAnalyticsData() {
            try {
                // Load predictions
                const predictionsResponse = await ApiService.get('/analytics_service/predict/price');
                if (predictionsResponse.predictions) {
                    this.predictions = predictionsResponse.predictions;
                }
                
                // Load sentiment
                const sentimentResponse = await ApiService.get('/analytics_service/sentiment/market');
                if (sentimentResponse.sentiment_score !== undefined) {
                    this.sentiment = {
                        score: sentimentResponse.sentiment_score,
                        label: sentimentResponse.sentiment_label,
                        volumeTrend: sentimentResponse.volume_trend,
                        momentum: sentimentResponse.price_momentum,
                        volatility: sentimentResponse.volatility_index
                    };
                }
                
                // Load patterns
                const patternsResponse = await ApiService.get('/analytics_service/analyze/patterns');
                if (patternsResponse.patterns) {
                    this.patterns = patternsResponse.patterns;
                }
            } catch (error) {
                console.error('Failed to load analytics data:', error);
            }
        },
        
        async loadMonitoringData() {
            try {
                // Load health checks
                const healthResponse = await ApiService.get('/monitoring_service/services/status');
                if (healthResponse.services) {
                    this.updateHealthChecks(healthResponse.services);
                }
                
                // Load system metrics
                const metricsResponse = await ApiService.get('/monitoring_service/system/metrics');
                if (metricsResponse.system) {
                    this.systemMetrics = {
                        cpu: metricsResponse.system.cpu_usage || 0,
                        memory: metricsResponse.system.memory_usage || 0,
                        disk: metricsResponse.system.disk_usage || 0,
                        network: metricsResponse.system.network_latency || 0
                    };
                }
                
                // Load alerts
                const alertsResponse = await ApiService.get('/monitoring_service/alerts?unresolved=true');
                if (alertsResponse.alerts) {
                    this.alerts = alertsResponse.alerts;
                }
            } catch (error) {
                console.error('Failed to load monitoring data:', error);
            }
        },
        
        // Trading Methods
        async executeTrade(action) {
            try {
                this.loading = true;
                this.loadingMessage = `Executing ${action} order...`;
                
                const tradeData = {
                    action: action,
                    token_mint: this.manualTrade.tokenAddress,
                    amount: this.manualTrade.amount,
                    slippage: this.manualTrade.slippage
                };
                
                const response = await ApiService.post('/trading_service/trade', tradeData);
                
                if (response.success) {
                    this.showNotification('success', 'Trade Executed', 
                        `${action.toUpperCase()} order executed successfully`);
                    
                    // Reset form
                    this.manualTrade.tokenAddress = '';
                    this.manualTrade.amount = 0.01;
                    
                    // Refresh data
                    await this.loadBalance();
                    await this.loadTradingData();
                } else {
                    this.showNotification('error', 'Trade Failed', response.error_message);
                }
            } catch (error) {
                console.error('Trade execution failed:', error);
                this.showNotification('error', 'Trade Failed', error.message);
            } finally {
                this.loading = false;
            }
        },
        
        async closeTrade(tradeId) {
            try {
                this.loading = true;
                this.loadingMessage = 'Closing position...';
                
                const response = await ApiService.post(`/trading_service/trades/${tradeId}/close`);
                
                if (response.success) {
                    this.showNotification('success', 'Position Closed', 'Position closed successfully');
                    await this.loadTradingData();
                } else {
                    this.showNotification('error', 'Failed to Close Position', response.error);
                }
            } catch (error) {
                console.error('Failed to close trade:', error);
                this.showNotification('error', 'Failed to Close Position', error.message);
            } finally {
                this.loading = false;
            }
        },
        
        async sellPosition(tokenMint) {
            try {
                this.loading = true;
                this.loadingMessage = 'Selling position...';
                
                const response = await ApiService.post('/trading_service/sell', {
                    token_mint: tokenMint,
                    percentage: 100
                });
                
                if (response.success) {
                    this.showNotification('success', 'Position Sold', 'Position sold successfully');
                    await this.loadPortfolioData();
                } else {
                    this.showNotification('error', 'Failed to Sell Position', response.error_message);
                }
            } catch (error) {
                console.error('Failed to sell position:', error);
                this.showNotification('error', 'Failed to Sell Position', error.message);
            } finally {
                this.loading = false;
            }
        },
        
        // Settings Methods
        async saveSettings() {
            try {
                this.loading = true;
                this.loadingMessage = 'Saving settings...';
                
                // Save to different services
                await ApiService.put('/trading_service/config', this.settings.trading);
                await ApiService.put('/monitoring_service/config', this.settings.notifications);
                
                this.showNotification('success', 'Settings Saved', 'All settings have been saved successfully');
            } catch (error) {
                console.error('Failed to save settings:', error);
                this.showNotification('error', 'Failed to Save Settings', error.message);
            } finally {
                this.loading = false;
            }
        },
        
        resetSettings() {
            // Reset to default values
            this.settings = {
                trading: {
                    defaultAmount: 0.005,
                    defaultSlippage: 10,
                    priorityFee: 0.00005,
                    maxDailyTrades: 50
                },
                risk: {
                    stopLoss: -10,
                    takeProfit: 30,
                    maxPositionSize: 0.1,
                    maxDailyLoss: 1.0
                },
                notifications: {
                    trades: true,
                    pnl: true,
                    alerts: true,
                    pnlThreshold: 30
                }
            };
            
            this.showNotification('info', 'Settings Reset', 'Settings have been reset to defaults');
        },
        
        // Alert Methods
        async acknowledgeAlert(alertId) {
            try {
                await ApiService.post(`/monitoring_service/alerts/${alertId}/acknowledge`);
                
                // Update local alert
                const alert = this.alerts.find(a => a.id === alertId);
                if (alert) {
                    alert.acknowledged = true;
                }
                
                this.showNotification('info', 'Alert Acknowledged', 'Alert has been acknowledged');
            } catch (error) {
                console.error('Failed to acknowledge alert:', error);
            }
        },
        
        // Data Update Methods
        updateStats(metrics) {
            this.stats = {
                totalTrades: metrics.total_trades || 0,
                tradesChange: Math.random() * 10, // Placeholder
                successRate: ((metrics.successful_trades || 0) / Math.max(metrics.total_trades || 1, 1) * 100),
                successRateChange: Math.random() * 5 - 2.5, // Placeholder
                totalPnL: Math.random() * 20 - 10, // Placeholder
                pnlChange: Math.random() * 5 - 2.5, // Placeholder
                activePositions: metrics.active_positions || 0,
                positionsChange: Math.random() * 3 - 1.5 // Placeholder
            };
        },
        
        updateRecentActivity(transactions) {
            this.recentActivity = transactions.slice(0, 10).map(tx => ({
                id: tx.signature,
                type: tx.transaction_type,
                title: `${tx.transaction_type.toUpperCase()} ${tx.token_symbol}`,
                description: `${tx.transaction_type === 'buy' ? 'Bought' : 'Sold'} ${tx.token_symbol}`,
                amount: tx.transaction_type === 'buy' ? 
                    `${tx.sol_amount} SOL` : 
                    `${tx.token_amount} ${tx.token_symbol}`,
                timestamp: tx.created_at
            }));
        },
        
        updateActiveTrades(trades) {
            this.activeTrades = Object.values(trades).map(trade => ({
                id: trade.signature,
                symbol: trade.token_symbol,
                name: trade.token_symbol,
                type: trade.action,
                amount: trade.sol_amount || trade.token_amount || 0,
                pnl: Math.random() * 40 - 20 // Placeholder
            }));
        },
        
        updateHealthChecks(services) {
            this.healthChecks = Object.entries(services).map(([name, data]) => ({
                name: name.replace('_', ' ').replace(/\b\w/g, l => l.toUpperCase()),
                status: data.status,
                message: data.message || 'Service is running normally',
                responseTime: data.response_time_ms || 0
            }));
        },
        
        // Utility Methods
        formatTime,
        formatNumber,
        
        getActivityIcon(type) {
            const icons = {
                buy: 'fas fa-arrow-up',
                sell: 'fas fa-arrow-down',
                alert: 'fas fa-exclamation-triangle'
            };
            return icons[type] || 'fas fa-info-circle';
        },
        
        getHealthIcon(status) {
            const icons = {
                healthy: 'fas fa-check',
                warning: 'fas fa-exclamation-triangle',
                critical: 'fas fa-times'
            };
            return icons[status] || 'fas fa-question';
        },
        
        getAlertIcon(severity) {
            const icons = {
                info: 'fas fa-info-circle',
                warning: 'fas fa-exclamation-triangle',
                critical: 'fas fa-exclamation-circle'
            };
            return icons[severity] || 'fas fa-bell';
        },
        
        getNotificationIcon(type) {
            const icons = {
                success: 'fas fa-check-circle',
                error: 'fas fa-times-circle',
                info: 'fas fa-info-circle',
                warning: 'fas fa-exclamation-triangle'
            };
            return icons[type] || 'fas fa-bell';
        },
        
        getConfidenceClass(confidence) {
            if (confidence >= 0.8) return 'high';
            if (confidence >= 0.6) return 'medium';
            return 'low';
        },
        
        getSentimentAngle() {
            // Convert sentiment score (-1 to 1) to gauge angle (-90 to 90 degrees)
            return this.sentiment.score * 90;
        },
        
        // Notification System
        showNotification(type, title, message) {
            const notification = {
                id: Date.now(),
                type,
                title,
                message,
                timestamp: new Date().toISOString()
            };
            
            this.notifications.unshift(notification);
            
            // Auto-remove after 5 seconds for non-critical notifications
            if (type !== 'error') {
                setTimeout(() => {
                    this.removeNotification(notification.id);
                }, 5000);
            }
        },
        
        removeNotification(id) {
            const index = this.notifications.findIndex(n => n.id === id);
            if (index > -1) {
                this.notifications.splice(index, 1);
            }
        },
        
        // Chart Initialization
        initializeCharts() {
            this.$nextTick(() => {
                // PnL Chart
                const pnlCtx = document.getElementById('pnlChart');
                if (pnlCtx && !this.pnlChart) {
                    const pnlData = {
                        labels: ['1h', '2h', '3h', '4h', '5h', '6h'],
                        values: [0, 2.5, -1.2, 4.8, 3.1, 5.7]
                    };
                    this.pnlChart = ChartService.createPnLChart(pnlCtx, pnlData);
                }
                
                // Volume Chart
                const volumeCtx = document.getElementById('volumeChart');
                if (volumeCtx && !this.volumeChart) {
                    const volumeData = {
                        labels: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
                        values: [1.2, 2.8, 1.9, 3.4, 2.1, 1.7, 2.3]
                    };
                    this.volumeChart = ChartService.createVolumeChart(volumeCtx, volumeData);
                }
            });
        },
        
        // WebSocket Methods
        initializeWebSocket() {
            this.ws = new WebSocketService();
            
            this.ws.on('connected', () => {
                this.botStatus = 'online';
                this.botStatusText = 'Online';
            });
            
            this.ws.on('disconnected', () => {
                this.botStatus = 'offline';
                this.botStatusText = 'Offline';
            });
            
            this.ws.on('trade_update', (data) => {
                this.showNotification('info', 'Trade Update', data.message);
                this.loadTradingData();
            });
            
            this.ws.on('balance_update', (data) => {
                this.balance = data.balance;
            });
            
            this.ws.on('alert', (data) => {
                this.showNotification('warning', 'System Alert', data.message);
                this.alerts.unshift(data);
            });
            
            this.ws.connect();
        },
        
        // Data Refresh
        async refreshCurrentTab() {
            switch (this.activeTab) {
                case 'dashboard':
                    await this.loadDashboardData();
                    break;
                case 'trading':
                    await this.loadTradingData();
                    break;
                case 'portfolio':
                    await this.loadPortfolioData();
                    break;
                case 'analytics':
                    await this.loadAnalyticsData();
                    break;
                case 'monitoring':
                    await this.loadMonitoringData();
                    break;
            }
        }
    },
    
    async mounted() {
        // Initialize WebSocket
        this.initializeWebSocket();
        
        // Load initial data
        await this.loadDashboardData();
        
        // Initialize charts
        this.initializeCharts();
        
        // Set up periodic data refresh
        setInterval(() => {
            this.refreshCurrentTab();
        }, 30000); // Refresh every 30 seconds
        
        // Set up balance refresh
        setInterval(() => {
            this.loadBalance();
        }, 10000); // Refresh balance every 10 seconds
    },
    
    beforeUnmount() {
        // Cleanup
        if (this.ws) {
            this.ws.disconnect();
        }
        
        if (this.pnlChart) {
            this.pnlChart.destroy();
        }
        
        if (this.volumeChart) {
            this.volumeChart.destroy();
        }
    }
});

// Mount the application
app.mount('#app');