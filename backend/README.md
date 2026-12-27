# POLARIS Backend

Space-Powered Intelligent Cold-Chain Resilience Platform

## Quick Start

### Prerequisites
- Python 3.12+
- Node.js 18+ (for frontend)

### Installation

```bash
# Create virtual environment
py -3.12 -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Running the Backend

```bash
# Start the server
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

The API will be available at `http://localhost:8001`

### API Documentation

Once running, visit:
- Swagger UI: `http://localhost:8001/docs`
- ReDoc: `http://localhost:8001/redoc`

### Testing

```bash
# Run all tests
pytest

# Run specific test file
pytest tests/test_thermal.py -v

# Run with coverage
pytest --cov=app tests/
```

### Project Structure

```
backend/
├── app/
│   ├── main.py              # FastAPI application
│   ├── config.py            # Configuration
│   ├── api/                 # API routes
│   ├── core/                # Core logic
│   │   ├── simulation/      # Simulation engine
│   │   ├── intelligence/    # AI/ML models
│   │   ├── security/        # Security & trust
│   │   └── external/        # External APIs
│   ├── models/              # Pydantic models
│   ├── db/                  # Database
│   └── utils/               # Utilities
├── tests/                   # Test suite
├── requirements.txt         # Dependencies
└── pyproject.toml          # Project config
```

### Environment Variables

Copy `.env.example` to `.env` and configure:

```bash
SECRET_KEY=your-secret-key
TELEMETRY_SIGNING_KEY=your-signing-key
DATABASE_URL=sqlite:///./polaris.db
```

### API Endpoints

#### Health
- `GET /health` — Health check

#### Shipments
- `GET /api/shipments` — List shipments
- `GET /api/shipments/{id}` — Get shipment details
- `POST /api/shipments` — Create shipment
- `GET /api/shipments/{id}/history` — Get shipment history

#### Simulation
- `GET /api/simulation/scenarios` — List scenarios
- `POST /api/simulation/start` — Start simulation
- `POST /api/simulation/stop` — Stop simulation
- `POST /api/simulation/scenario` — Trigger scenario

#### Alerts
- `GET /api/alerts` — List alerts
- `POST /api/alerts/{id}/acknowledge` — Acknowledge alert

#### Audit
- `GET /api/audit/log` — Get audit trail
- `GET /api/audit/verify` — Verify audit chain

#### WebSocket
- `/ws/shipments/{id}` — Shipment telemetry stream
- `/ws/alerts` — Alert stream
- `/ws/simulation` — Simulation events

## Development

### Code Style

```bash
# Format code
black app/ tests/

# Lint code
ruff check app/ tests/

# Type checking
mypy app/
```

### Adding New Endpoints

1. Define Pydantic models in `app/models/`
2. Create route handler in `app/api/routes/`
3. Register router in `app/main.py`
4. Add tests in `tests/`

### Thermal Model

The simulation uses a lumped thermal model:

```
C_eff × dT/dt = UA(T_ambient - T) - Q_cooling + Q_door
```

Parameters are configured in `app/core/simulation/thermal.py`

## Deployment

### Docker

```bash
# Build image
docker build -t polaris-backend .

# Run container
docker run -p 8001:8001 polaris-backend
```

### AWS Deployment

See `docs/DEPLOYMENT.md` for AWS deployment instructions.

## License

[Specify license]

## Team

Built for KAIROS 2027 hackathon.