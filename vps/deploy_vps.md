# Deploying KeevGO Global Relay on Any VPS

## 1. Run with Docker (Recommended)
```bash
docker build -f vps/Dockerfile -t keevgo-relay .
docker run -d --name keevgo-relay -p 8080:8080 --env-file .env keevgo-relay
```

## 2. Run Directly with Python
```bash
pip install fastapi uvicorn[standard] websockets psycopg2-binary python-dotenv
uvicorn vps.relay_server:app --host 0.0.0.0 --port 8080
```

## 3. Reverse Proxy with HTTPS / WSS (Caddy)
```caddyfile
relay.yourdomain.com {
    reverse_proxy 127.0.0.1:8080
}
```
Set `KEEVGO_RELAY_URL=https://relay.yourdomain.com` in `.env` and any device anywhere can join with:
- Linux / VPS: `curl -sL https://relay.yourdomain.com/join/KV-XXXX | python3 -`
- Windows: `irm https://relay.yourdomain.com/ps/KV-XXXX | iex`
- CLI: `python -m vps.node_runner join KV-XXXX --relay https://relay.yourdomain.com`
