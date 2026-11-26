# Benchmark & Observability Report — Day 14

> Mọi con số lấy từ các file trong `reports/` và `benchmark-results/` (JSON do `load_test.py` và `run_eval.py`, CSV do Locust, `experiments_CDE.txt` do script theo dõi Prometheus).

**Họ tên:** Nguyen Thao Quyen (2A202603895)
**Ngày chạy:** 2026-11-26
**Môi trường:** MacBook (Apple Silicon, arm64), Python 3.12.6, agent chạy trực tiếp (không Docker) ở `localhost`; mock LLM mặc định (`MOCK_SLOW_RATE=0.03`, `MOCK_ERROR_RATE=0.01`)

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Latency cơ bản của mock khoảng 190 ms; 500 ms là hơn 2 lần mức bình thường, người dùng chưa thấy chậm rõ rệt (mặc định của `load_test.py`) |
| Error rate `/ask` | < 2 % | Mock cố ý lỗi khoảng 1 %; 2 % cho dư một chút nhưng vẫn bắt được sự cố thật (mặc định của `load_test.py`) |
| Accuracy trên golden dataset | ≥ 80 % (quality gate của `run_eval.py`); mục tiêu sau khi sửa: 100 % | 80 % là ngưỡng gate có sẵn; dataset chỉ có 23 câu nên mục tiêu thực tế là không sai câu nào |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2, 300 request mỗi mức)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.32 | 195.4 | 222.6 | 1687.5 | 1.67 % | ✅ PASS |
| 10 | 37.53 | 190.5 | 375.9 | 1693.8 | 0.33 % | ✅ PASS |
| 50 | 101.71 | 200.7 | 1670.3 | 1721.2 | 0.67 % | ❌ FAIL (p95) |
| 100 | 42.47 | 1031.0 | 4845.7 | 5260.2 | 0.33 % | ❌ FAIL (p95) |

(file: `reports/load_v2_c1.json`, `c10`, `c50`, `c100`)

**Nhận xét:** RPS **không** tăng tuyến tính. Từ 1 lên 10 request đồng thời, RPS tăng gần 9 lần (4.32 → 37.53), vì mỗi request chủ yếu là chờ LLM nên chạy song song được. Từ 10 lên 50, RPS chỉ tăng 2.7 lần (101.71) và p95 vọt từ 376 ms lên 1670 ms. Ở 100, RPS **giảm** còn 42.47 và p50 lên 1031 ms: request bị xếp hàng nhiều hơn khả năng xử lý. Mình chưa kiểm chứng nút thắt cụ thể (có thể là một process uvicorn duy nhất, hoặc chính máy chạy load test), nên chỉ kết luận được là hệ thống bão hoà trong khoảng 50 đến 100 request đồng thời. Chú ý thêm: p99 ≈ 1.7 s ở mọi mức, kể cả khi chỉ có 1 request đồng thời, vì đó là các request bị "chậm bất thường" (+1500 ms) của mock, không do tải.

### 2.2 Tail latency (v2, 300 request, concurrency 20)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 189.5 | 218.3 | 226.4 |
| 0.03 (mặc định) | 246.1 | 233.0 | 1703.7 |
| 0.1 | 307.5 | 1683.6 | 1711.1 |

(file: `reports/load_v2_slow_0.json`, `slow_0.03`, `slow_0.1`)

**Nhận xét:** từ 0 lên 0.1, avg tăng 62 % (189.5 → 307.5) nhưng **p99 tăng gần 7.6 lần** (226.4 → 1711.1) và p95 tăng 7.7 lần. Ở mức 0.03, avg đã lên 246 ms (còn nghe ổn) trong khi p99 đã là 1.7 s, tức cứ 100 người thì khoảng 3 người chờ gần 2 giây. Percentile cao (p95, p99) nhạy nhất với request chậm. SLO không nên đặt theo average vì average trộn lẫn các request chậm với phần đông request nhanh nên che mất trải nghiệm của nhóm người dùng bị chậm.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3 % (1/23) | 91.3 % (21/23) | 100.0 % (23/23) |
| Avg tokens / câu | 56.9 | 108.8 | 113.9 |
| Tổng cost (USD) | 0.000402 | 0.000758 | 0.000793 |
| Cost / câu đúng (USD) | 0.00040155 | 0.00003607 | 0.00003446 |
| Quality gate | FAIL | PASS | PASS |

(file: `reports/eval_v1.json`, `eval_v2.json`, `eval_v2_fixed.json`)

**Những câu v2 trả lời sai ban đầu và cách sửa:**

| ID | Keyword bị thiếu | Đã sửa gì |
|---|---|---|
| `security-02` ("JWT khác gì API key...") | `token`, `hết hạn`, `chữ ký` | Thêm vào `KNOWLEDGE_BASE` (`develop/utils/mock_llm.py`) một tài liệu kích hoạt bởi từ khoá `jwt`, nội dung nói JWT là token tự chứa thông tin và thời điểm hết hạn, xác thực bằng chữ ký |
| `scaling-03` ("Kubernetes HPA scale dựa trên...") | `cpu`, `memory`, `custom metrics` | Thêm tài liệu kích hoạt bởi từ khoá `hpa`, nội dung nói HPA scale theo CPU, memory hoặc custom metrics |

Trước khi thêm mình đã `grep` golden dataset: chỉ hai câu này chứa `jwt` / `hpa`, nên không thể gây regression cho câu khác. Kết quả eval cuối: 23/23, 0 regression, 2 câu được cải thiện, exit code 0. Không sửa `golden_dataset.jsonl`.

**Quality gate trong CI:** `run_eval.py` thoát với exit code 1 khi accuracy dưới `--min-accuracy` hoặc có regression so với `--baseline`. Mình đã kiểm chứng: chạy v1 với `--baseline reports/eval_v2.json` thì 20 câu bị regression và exit code = 1. Trong CI, một bước chạy lệnh này làm job fail nên PR không merge được (bật "required status check" cho job đó):

```yaml
- name: Quality gate
  run: python eval/run_eval.py --url http://localhost:8002 --min-accuracy 0.8 --baseline reports/eval_baseline.json
```

**Nhận xét trade-off v1 và v2:** v2 tốn nhiều token hơn gần gấp đôi (108.8 so với 56.9 mỗi câu), tổng cost cao hơn 1.9 lần, p95 chậm hơn khoảng 37 ms (175.7 → 212.6 trên eval). Nhưng accuracy tăng từ 4.3 % lên 91.3 %, nên **cost mỗi câu đúng giảm khoảng 11 lần** (0.00040155 → 0.00003607). Đổi lại một chút chi phí và latency lấy chất lượng là đáng giá. Lưu ý chỉ số p95 của eval chỉ dựa trên 23 mẫu nên không dùng để kết luận về latency; latency phải lấy từ load test.

---

## 4. Observability stack (production)

> Stack chạy bằng `docker compose -p k5-day14-observability` (agent, nginx, Prometheus, Grafana, Jaeger, Locust). Ảnh chụp ở lượt chạy thứ hai; thời gian firing ở mục 4.2 đo ở lượt chạy đầu bằng API của Prometheus.

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải: `screenshots/grafana-dashboard.png` (Traffic 14.2 req/s, Error rate 19.70 %, Latency p95 1.93 s, 2 instance up)
- [x] Một trace chậm trong Jaeger: `screenshots/jaeger-slow-trace.png`
- [x] Một trace lỗi trong Jaeger (có event `exception`): `screenshots/jaeger-error-trace.png`
- [x] Trang Alerts của Prometheus với 2 alert đang **firing**: `screenshots/prometheus-alert-firing.png` (`AgentHighErrorRate` và `AgentHighLatencyP95` FIRING)

### 4.2 Thí nghiệm "phá hệ thống"

Mình làm một thí nghiệm gộp A và B cùng lúc: `MOCK_ERROR_RATE=0.2` và `MOCK_SLOW_RATE=0.3` trong `.env`, `docker compose up -d --scale agent=2`, rồi Locust 30 user (ramp 5). Thời gian đo từ lúc bật tải; Prometheus được hỏi `/api/v1/alerts` mỗi khoảng 10 giây nên sai số ±10 giây (file `reports/alert_timeline.txt`).

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` (pending lúc ~21 s) | ~82 s (rule `for: 1m`) | Error rate |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` (pending lúc ~21 s) | ~151 s (rule `for: 2m`) | p95/p99 theo thời gian |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` (pending trước giây 41) | ~144 s (rule `for: 2m`) | Cost burn rate (USD/giờ), LLM cost (1h) |
| D | `docker pause` 1 instance | `AgentInstanceDown` (pending sau ~16 s) | ~47 s (rule `for: 30s`) | Instances up (từ 2 xuống 1) |
| E | `AGENT_VERSION=v1` | **không có alert nào** (theo dõi 4 phút) | không firing | Retrieval hit ratio mất, tokens/s thay đổi |

Lưu ý: `LLMCostBurnRateHigh` đã firing từ giây 0, do hai lần benchmark Locust 100 user trước đó làm cost/giờ vượt ngưỡng (cửa sổ `rate(...[5m])`). Nó **không** do thí nghiệm này nên không tính. Unit test alert: `promtool test rules` báo SUCCESS.

Chi tiết đã đo (file `reports/experiments_CDE.txt`):

- **C:** chi phí ước tính tăng từ khoảng 1.17 USD/giờ (v2, model small) lên 16.7 USD/giờ khi chuyển sang `mock-llm-large` (cửa sổ `rate(...[5m])` nên số còn tăng dần), vượt ngưỡng 2 USD/giờ.
- **D** (log gốc ở cuối `reports/experiments_CDE.txt`, đo mỗi 5 s, chạy riêng): sau `docker pause agent-1`, `up` của riêng agent đó về 0 trong vòng 11 s (agent còn lại vẫn 1); `AgentInstanceDown` pending ở ~16 s và firing ở ~47 s (đúng `for: 30s` cộng chu kỳ scrape). Sau `docker unpause`, `up` hồi phục về 2 và alert tắt trong 5 s. Vì Prometheus tìm agent qua DNS nên container bị pause vẫn còn trong DNS nhưng không trả lời (`up == 0`); nếu dùng `docker stop` thì container biến khỏi DNS và sẽ không có alert.
- **E:** với agent v1, 24 lần lấy mẫu (4 phút, tải 30 user) đều là `no alerts`, trong khi chất lượng giảm nặng (accuracy 4.3 % ở mục 3). Metric `agent_retrieval_total{result="hit"}` không có dữ liệu ở v1, còn khi chuyển sang v2 nó lên khoảng 9 đến 17 lượt/giây, và tokens đầu ra tăng từ khoảng 370/s (v1) lên 435 đến 730/s (v2).

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?** Alert hạ tầng (error rate, latency, instance down, cost) chỉ nhìn thấy latency, lỗi và cost, không biết câu trả lời có đúng không. Cần chạy eval trên golden dataset định kỳ hoặc trong CI (như mục 3, accuracy v1 chỉ 4.3 %), theo dõi phản hồi của người dùng, và nếu có thì lấy mẫu một phần câu trả lời thật để chấm điểm.

### 4.3 Debug bằng trace

Trace chậm (ảnh `jaeger-slow-trace.png`):

- `trace_id`: `8a11bc83d1bf375ba8a8b92f4e3f83db`
- Tổng thời gian: 1.7 s (log `http_request`: 1720.7 ms)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (khoảng 1.7 s, gần như toàn bộ); `agent.retrieve_context` chỉ 23.8 ms. Nghĩa là chậm do LLM (mock), không phải code của agent.
- Dòng log tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T10:53:40.446575+00:00", "level": "INFO", "service": "observable-agent", "instance": "da67144cc1e1", "event": "llm_call", "trace_id": "8a11bc83d1bf375ba8a8b92f4e3f83db", "span_id": "801b7c618ed663c7", "request_id": "99f0f23d1886", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 76, "output_tokens": 39, "cost_usd": 3.5e-05, "llm_ms": 1692.5}
```

Trace lỗi (ảnh `jaeger-error-trace.png`): `trace_id` `edfc663e1a534eb20132f92d7ebc21dc`, 127 ms. Span `chat mock-llm-small` (98.1 ms) có event `exception` ("Upstream LLM error: 503 Service Unavailable (mock)", `exception.type = utils.mock_llm.LLMError`), lỗi lan lên `agent.run` và `POST /ask` (status 503). Log tương ứng:

```json
{"ts": "2026-11-26T10:53:43.839799+00:00", "level": "INFO", "service": "observable-agent", "instance": "da67144cc1e1", "event": "llm_error", "trace_id": "edfc663e1a534eb20132f92d7ebc21dc", "span_id": "791a631399672478", "request_id": "a6255e9866da", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
```

### 4.4 Trả lời Exercise 7.4

Chạy Locust 30 user, ramp 5, rồi mở dashboard "Day 14 — AI Agent Overview". Số liệu lấy từ `screenshots/grafana-dashboard.png` (Traffic 14.2 req/s, Error rate 19.70 %, Latency p95 1.93 s, Instances up 2, LLM cost (1h) $0.3015).

**1. p95 và avg đang là bao nhiêu? Khoảng cách giữa chúng nói lên điều gì?**
- p95 đang là **1.93 s** (ô Latency p95 trên dashboard).
- Avg: _[điền giá trị avg từ panel "Latency /ask — p50 / p95 / p99"]_.
- Khoảng cách: p50 nằm quanh 0.2 s, còn p95 và p99 vọt lên 2–5 s trong lúc có tải. Phần lớn request nhanh, nhưng một nhóm nhỏ rất chậm, và avg bị kéo xuống nên không phản ánh được nhóm chậm này. Vì vậy SLO nên đặt theo p95/p99 (xem mục 1).

**2. Panel "Requests/s theo instance": Nginx có chia đều traffic cho 2 instance không?**
- _[Chưa trả lời: ảnh `grafana-dashboard.png` cắt mất panel này. Cần mở Grafana, xem hai đường instance, rồi ghi nhận xét.]_
- Cơ sở từ cấu hình: `nginx/nginx.conf` dùng `upstream agent_cluster` với `server agent:8000 resolve;` và không khai báo `least_conn` hay `hash`, nên Nginx dùng mặc định round-robin. Với cấu hình này, hai instance sẽ nhận lượng request gần bằng nhau.

**3. Vì sao input tokens/s lớn hơn output tokens/s?**
- Trên ảnh, đường `input` và `output` của panel "Tokens/s" không rõ tách bạch, nên chưa đọc được giá trị từng đường. _[Điền sau khi đọc panel.]_
- Lý do chung: mỗi lần gọi LLM, input gồm câu hỏi, lịch sử hội thoại và context lấy từ retrieval, còn output chỉ là câu trả lời. Trace của một request trong mục 4.3 cho thấy đúng điều này: `input_tokens: 76`, `output_tokens: 39`.

**4. `curl http://localhost:8080/metrics` trả về gì? Vì sao?**
- Trả về **404**. Trong `nginx/nginx.conf` có `location = /metrics { return 404; }`: Nginx chặn `/metrics` từ bên ngoài, vì metric lộ thông tin về route và lưu lượng.
- Prometheus không đi qua Nginx mà scrape trực tiếp `agent:8000/metrics` trong mạng nội bộ Docker, nên vẫn lấy được metric (dashboard có số liệu).

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 65.65 | 190 | 270 | 1700 | 74 / 7848 (0.94 %) |
| 3 | 65.98 | 190 | 240 | 1700 | 88 / 7882 (1.12 %) |

(file: `benchmark-results/scale_1_stats.csv`, `scale_3_stats.csv`)

**Giải thích kết quả:** scale từ 1 lên 3 instance **gần như không đổi** RPS (65.65 → 65.98), p50 và p99 giống nhau; chỉ p95 giảm nhẹ (270 → 240 ms). Lý do khả dĩ nhất: tải bị giới hạn bởi chính Locust. Mỗi user chờ ngẫu nhiên 0.5 đến 2 giây giữa hai request (`locust/locustfile.py:36`, `between(0.5, 2)`), nên 100 user chỉ tạo tối đa khoảng 80 request/giây (100 / 1.25 s), và 1 instance đã đủ sức xử lý lượng này. Thêm instance không có thêm việc để làm. Còn p99 ≈ 1700 ms ở cả hai lần là do các request "chậm bất thường" của mock LLM (+1500 ms), nút thắt nằm ở LLM chứ không ở số instance. Mình chưa kiểm chứng giả thuyết bằng cách tăng số user.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. Average che mất tail: với `MOCK_SLOW_RATE=0.1`, avg tăng 62 % nhưng p99 tăng gần 7.6 lần, nên SLO phải đặt theo p95/p99.
  2. Cost mỗi câu đúng mới là thước đo để so hai phiên bản: v2 tốn token gấp đôi v1 nhưng rẻ hơn khoảng 11 lần cho mỗi câu đúng.
  3. Alert có độ trễ theo thiết kế (`for: 1m`, `for: 2m`): error rate firing sau ~82 giây, latency p95 sau ~151 giây; và trace + log chung `trace_id` cho biết ngay span nào chậm (LLM, 98 %).
- Nếu đưa agent này lên production thật, sẽ thêm: alert theo accuracy của eval định kỳ (bắt được sự cố kiểu thí nghiệm E), giám sát ở tầng load balancer / synthetic check (lỗi 504 của Nginx không hiện trong metric của agent), và alert khi `/ready` fail.
