# Deployment Information

## Public URL
https://k5-l3b-day14-nguyenthaoquyen-2a202603895-deploym-production.up.railway.app

## Platform
Railway (`06-lab-complete/`, builder `DOCKERFILE`, có kèm service `Redis` trên Railway)

## Test Commands

### Health Check
```bash
curl https://k5-l3b-day14-nguyenthaoquyen-2a202603895-deploym-production.up.railway.app/health
# Expected: {"status":"ok","environment":"production"} (HTTP 200)
```

### Readiness Check
```bash
curl https://k5-l3b-day14-nguyenthaoquyen-2a202603895-deploym-production.up.railway.app/ready
# Expected: {"ready":true} (HTTP 200)
```

### API Test (CP6 self-check)
```bash
export BASE="https://k5-l3b-day14-nguyenthaoquyen-2a202603895-deploym-production.up.railway.app"

# Không có API key -> 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "Hello"}'
# Expected: 401

# Có API key hợp lệ -> 200
curl -X POST "$BASE/ask" \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# Expected: HTTP 200 với JSON {"question": ..., "answer": ..., "usage": ...}
```

## Environment Variables Set
- `PORT` (do Railway cấp lúc runtime, e.g. `8080`)
- `REDIS_URL` (tham chiếu tới service `Redis`: `${{Redis.REDIS_URL}}`)
- `AGENT_API_KEY` (khóa ngẫu nhiên cấu hình trên Railway Variables, không lưu trong code/Git)
- `ENVIRONMENT` (`production`)
- `RATE_LIMIT_PER_MINUTE` (`10`)
- `DAILY_BUDGET_USD` (`1.0`)
- `LOG_LEVEL` (`INFO`)

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
