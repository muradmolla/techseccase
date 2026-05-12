FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV BANK_PORT=8001
EXPOSE ${BANK_PORT}

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${BANK_PORT}"]
