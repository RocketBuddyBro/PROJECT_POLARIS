"""Test backend API endpoints."""

import asyncio
import httpx


async def test_api():
    """Test API endpoints."""
    base_url = "http://localhost:8001"
    
    async with httpx.AsyncClient() as client:
        # Test health endpoint
        response = await client.get(f"{base_url}/health")
        print(f"Health check: {response.status_code}")
        print(f"Response: {response.json()}")
        
        # Test shipments endpoint
        response = await client.get(f"{base_url}/api/shipments")
        print(f"\nShipments: {response.status_code}")
        print(f"Response: {response.json()}")
        
        # Test simulation scenarios
        response = await client.get(f"{base_url}/api/simulation/scenarios")
        print(f"\nScenarios: {response.status_code}")
        print(f"Response: {response.json()}")


if __name__ == "__main__":
    asyncio.run(test_api())