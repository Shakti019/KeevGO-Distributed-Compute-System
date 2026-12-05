FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir fastapi uvicorn[standard] websockets psycopg2-binary python-dotenv pydantic requests

COPY database/ ./database/
COPY vps/ ./vps/

EXPOSE 8080
CMD ["uvicorn", "vps.relay_server:app", "--host", "0.0.0.0", "--port", "8080"]
