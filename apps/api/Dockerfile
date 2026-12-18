FROM python:3.11-slim

WORKDIR /app

COPY apps/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# The distribution is split across the documented monorepo layout, so the
# image has to carry every package root, not just apps/api.
COPY packages /app/packages
COPY services /app/services
COPY apps/api /app

ENV PYTHONPATH=/app:/app/packages/common:/app/packages/config:/app/packages/contracts:/app/packages/logger:/app/packages/db:/app/services/data-ingest:/app/services/screener:/app/services/strategy-engine:/app/services/recommendation-engine:/app/services/backtest-engine:/app/services/paper-trading:/app/services/broker-adapter:/app/services/risk-engine:/app/services/notification-service
ENV PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
