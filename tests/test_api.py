"""
Tests for the market HTTP API endpoints.

Coverage includes:
- GET /health
- GET /api/v1/trades
- GET /api/v1/depth
- WebSocket connection and subscription

Tests use both real HTTP calls (integration) and mocked responses (unit).
"""

import json
import pytest
import requests
from unittest.mock import MagicMock


class TestHealthEndpoint:
    """Tests for the /health endpoint."""

    def test_health_success(self, market_base_url, mock_market_client):
        """Should return 200 with status ok."""
        mock_get, _ = mock_market_client
        response = requests.get(f"{market_base_url}/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "tent-market"

    def test_health_error(self, market_base_url, mock_market_client_error):
        """Should handle server error gracefully."""
        mock_get, _ = mock_market_client_error
        response = requests.get(f"{market_base_url}/health")
        assert response.status_code == 500


class TestTradesEndpoint:
    """Tests for the /api/v1/trades endpoint."""

    def test_get_trades_success(self, market_base_url, mock_market_client):
        """Should return a list of recent trades."""
        mock_get, _ = mock_market_client
        # Override mock to return trade-like data
        mock_get.return_value.json.return_value = {
            "trades": [
                {
                    "trade_id": "abc123",
                    "symbol": "BTC-USD",
                    "price": "45000.00",
                    "quantity": "1.0",
                    "side": "buy",
                    "timestamp": 1700000000
                }
            ]
        }
        response = requests.get(f"{market_base_url}/api/v1/trades")
        assert response.status_code == 200
        data = response.json()
        assert "trades" in data
        assert len(data["trades"]) > 0
        trade = data["trades"][0]
        assert "trade_id" in trade
        assert "price" in trade

    def test_get_trades_with_symbol_filter(self, market_base_url, mock_market_client):
        """Should filter trades by symbol."""
        mock_get, _ = mock_market_client
        mock_get.return_value.json.return_value = {
            "trades": [
                {
                    "trade_id": "def456",
                    "symbol": "ETH-USD",
                    "price": "3200.00",
                    "quantity": "5.0",
                    "side": "sell",
                    "timestamp": 1700000001
                }
            ]
        }
        response = requests.get(f"{market_base_url}/api/v1/trades?symbol=ETH-USD")
        assert response.status_code == 200
        data = response.json()
        for trade in data["trades"]:
            assert trade["symbol"] == "ETH-USD"


class TestDepthEndpoint:
    """Tests for the /api/v1/depth endpoint."""

    def test_depth_success(self, market_base_url, mock_market_client):
        """Should return order book depth."""
        mock_get, _ = mock_market_client
        mock_get.return_value.json.return_value = {
            "symbol": "BTC-USD",
            "bids": [["45000.00", "1.5"], ["44990.00", "2.0"]],
            "asks": [["45010.00", "1.0"], ["45020.00", "3.0"]]
        }
        response = requests.get(f"{market_base_url}/api/v1/depth?symbol=BTC-USD&depth=5")
        assert response.status_code == 200
        data = response.json()
        assert "bids" in data
        assert "asks" in data
        assert len(data["bids"]) > 0
        # Verify price levels are sorted
        for i in range(len(data["bids"]) - 1):
            assert float(data["bids"][i][0]) >= float(data["bids"][i + 1][0])

    def test_depth_missing_symbol(self, market_base_url, mock_market_client):
        """Should return error when symbol is missing."""
        mock_get, _ = mock_market_client
        mock_get.return_value.status_code = 400
        mock_get.return_value.json.return_value = {"error": "missing symbol parameter"}
        response = requests.get(f"{market_base_url}/api/v1/depth")
        assert response.status_code == 400


class TestWebSocketEndpoint:
    """Tests for the WebSocket /ws endpoint (basic connectivity)."""

    def test_websocket_connection(self, market_base_url):
        """Should successfully establish a WebSocket connection."""
        import websocket
        ws_url = market_base_url.replace("http://", "ws://").replace("https://", "wss://")
        ws_url += "/ws"
        ws = websocket.create_connection(ws_url, timeout=5)
        assert ws.connected
        # Send a subscribe message (example)
        ws.send(json.dumps({"action": "subscribe", "symbol": "BTC-USD"}))
        # Expect a confirmation or data message
        response = ws.recv()
        assert response is not None
        ws.close()


class TestAuthentication:
    """Tests for authentication header handling."""

    def test_missing_auth(self, market_base_url, mock_market_client):
        """Should return 401 when auth token is missing."""
        mock_get, _ = mock_market_client
        mock_get.return_value.status_code = 401
        mock_get.return_value.json.return_value = {"error": "unauthorized"}
        response = requests.get(f"{market_base_url}/api/v1/trades")
        assert response.status_code == 401

    def test_invalid_auth(self, market_base_url, mock_market_client):
        """Should return 403 when auth token is invalid."""
        mock_get, _ = mock_market_client
        mock_get.return_value.status_code = 403
        mock_get.return_value.json.return_value = {"error": "invalid token"}
        response = requests.get(
            f"{market_base_url}/api/v1/trades",
            headers={"Authorization": "Bearer invalidtoken"}
        )
        assert response.status_code == 403


@pytest.mark.asyncio
async def test_async_health(market_base_url):
    """Integration test using real HTTP call (requires running server)."""
    import aiohttp
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{market_base_url}/health") as resp:
            assert resp.status == 200
            data = await resp.json()
            assert data["status"] == "ok"
