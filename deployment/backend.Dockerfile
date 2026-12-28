FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# NOTE: `COPY backend/app ./app` would copy the package *contents* into
# /app (flattened), breaking `uvicorn app.main:app`. The destination must
# be /app/app so the Python package lands at /app/app/.
COPY backend/app /app/app/
COPY data /app/data/
COPY scenarios /app/scenarios/
RUN mkdir -p /app/runtime
ENV DATABASE_URL=sqlite:///./runtime/polaris.db
EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
