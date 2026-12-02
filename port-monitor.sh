#!/bin/bash
echo "=== Checking Services ==="

echo -e "\n1. Docker Containers:"
docker compose ps --format "table {{.Name}}\t{{.Status}}"

echo -e "\n2. Health Check:"
curl -s http://localhost:8000/health/ | python3 -m json.tool | head -10

echo -e "\n3. Prometheus Targets:"
curl -s http://localhost:9090/api/v1/targets | python3 -c "import sys, json; data=json.load(sys.stdin); [print(f\"{t['job']}: {t['health']}\") for t in data['data']['activeTargets']]"

echo -e "\n4. Metrics Query:"
curl -s http://localhost:9090/api/v1/query?query=wakulima_api_requests_total | python3 -c "import sys, json; data=json.load(sys.stdin); print(f\"Total requests: {data['data']['result'][0]['value'][1] if data['data']['result'] else 0}\")"