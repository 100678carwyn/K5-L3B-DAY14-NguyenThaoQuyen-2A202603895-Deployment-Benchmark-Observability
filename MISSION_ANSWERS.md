# Day 14 Lab - Mission Answers

> Môi trường chạy: macOS (Darwin 23.5), Python 3.12.6 trong `.venv` (`os.name == "posix"`), Docker 28.0.4.
> Mọi output dưới đây là output thật của các lệnh đã chạy ngày 2026-11-26.

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns tìm thấy trong `01-localhost-vs-production/develop/app.py`

| # | Anti-pattern | Dòng | Vì sao nguy hiểm |
|---|---|---|---|
| 1 | **API key hardcode** `OPENAI_API_KEY = "sk-hardcoded-..."` | 17 | Push lên GitHub là lộ key ngay, kể cả xoá sau đó key vẫn nằm trong lịch sử git. Muốn đổi key phải sửa code và deploy lại |
| 2 | **Mật khẩu DB hardcode** trong `DATABASE_URL = "postgresql://admin:password123@..."` | 18 | Lộ thông tin đăng nhập DB. Mỗi môi trường (dev/staging/prod) cần DB khác nhau nhưng URL bị gắn chết vào code |
| 3 | **Log ra secret**: `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` | 34 | Đã xác nhận ở Exercise 1.2: key xuất hiện nguyên văn trong log. Log thường được gửi sang hệ thống khác (Loki, Datadog...) và nhiều người đọc được |
| 4 | **Config cứng trong code**: `DEBUG = True`, `MAX_TOKENS = 500` | 21–22 | Không đổi được hành vi theo môi trường nếu không sửa code. Vi phạm 12-Factor "Config in env" |
| 5 | **`print()` thay vì logging có cấu trúc**, và log cả nội dung câu hỏi/câu trả lời | 33, 38 | Không có level, timestamp, không parse được bằng máy. Ghi nguyên văn input của người dùng vào log có thể lộ dữ liệu cá nhân |
| 6 | **Không có health check** `/health` | 42–43 | Đã xác nhận: `GET /health` trả **404**. Platform (Railway, Render, Docker, K8s) không biết process còn sống hay đã treo để restart |
| 7 | **Bind `host="localhost"`** | 51 | Đã xác nhận: server chỉ lắng nghe `127.0.0.1:8000`. Chạy trong container thì bên ngoài không gọi vào được, cần `0.0.0.0` |
| 8 | **Port cố định `port=8000`** | 52 | Railway/Render cấp port qua biến `PORT`. Nếu app không đọc biến này thì platform không route được traffic tới app |
| 9 | **`reload=True` bật cứng** | 53 | Đã xác nhận: có 2 process (reloader `PID 25448` + worker `PID 25477`). Tốn tài nguyên để theo dõi file, và tự restart khi file thay đổi là hành vi không mong muốn trên production |
| 10 | **Không xử lý shutdown** (không có lifespan / SIGTERM handler) | cả file | Không có chỗ để đóng kết nối DB, flush log, đánh dấu "not ready" trước khi tắt |
| 11 | **Nhận `question` qua query string, không validate** (`def ask_agent(question: str)`) | 31 | Client gửi JSON body (như hầu hết API) sẽ bị **422**. Không giới hạn độ dài input |

### Exercise 1.2: Chạy bản develop

```bash
cd 01-localhost-vs-production/develop
pip install -r requirements.txt
python app.py
```

Gọi thử (bản develop nhận `question` qua query, theo lưu ý số 3 trong README):

```text
$ curl -i -X POST "http://localhost:8000/ask?question=Hello"
HTTP/1.1 200 OK
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}

$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 422 Unprocessable Entity
{"detail":[{"type":"missing","loc":["query","question"],"msg":"Field required","input":null}]}

$ curl -i http://localhost:8000/health
HTTP/1.1 404 Not Found
{"detail":"Not Found"}

$ lsof -nP -iTCP:8000 -sTCP:LISTEN
Python  25448 ...  TCP 127.0.0.1:8000 (LISTEN)
Python  25477 ...  TCP 127.0.0.1:8000 (LISTEN)
```

Log của server, secret bị in ra nguyên văn:

```text
INFO:     Uvicorn running on http://localhost:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [25448] using WatchFiles
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Đây là câu trả lời từ AI agent (mock). ...
```

**Quan sát:** app chạy được, nhưng chưa sẵn sàng cho production. Nó lộ secret trong log, không có health check, chỉ nhận kết nối từ chính máy đó, và port bị gắn cứng.

### Exercise 1.3: So sánh develop với production

Chạy bản production, truyền cấu hình bằng biến môi trường:

```bash
cd 01-localhost-vs-production/production
pip install -r requirements.txt
PORT=8000 ENVIRONMENT=staging APP_NAME="Day14 Agent" python app.py
```

```text
$ curl http://localhost:8000/
{"app":"Day14 Agent","version":"1.0.0","environment":"staging","status":"running"}   [HTTP 200]
$ curl http://localhost:8000/health
{"status":"ok","uptime_seconds":0.7,"version":"1.0.0","environment":"staging",...}  [HTTP 200]
$ curl http://localhost:8000/ready
{"ready":true}                                                                        [HTTP 200]
$ curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). ...","model":"gpt-4o-mini"}  [HTTP 200]
$ curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{}'
{"detail":"question field is required"}                                               [HTTP 422]
$ lsof -nP -iTCP:8000 -sTCP:LISTEN
Python  25948 ...  TCP *:8000 (LISTEN)        ← bind 0.0.0.0
```

`APP_NAME` và `ENVIRONMENT` lấy đúng từ biến môi trường, không phải sửa code.

**Graceful shutdown:** gửi một request `/ask`, sau 30 ms gửi `SIGTERM` cho process.

```text
in-flight request HTTP: 200          ← request đang chạy vẫn được trả lời
process đã thoát
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     Application shutdown complete.
INFO:     Finished server process [25948]
```

**Fail-fast:** chạy với `ENVIRONMENT=production` mà không đặt `AGENT_API_KEY` thì app dừng ngay lúc khởi động (exit code 1):

```text
ValueError: AGENT_API_KEY must be set in production!
```

#### Bảng so sánh

| Feature | Develop | Production | Tại sao quan trọng? |
|---|---|---|---|
| Config | Hardcode (`DEBUG = True`, `MAX_TOKENS = 500`) | Đọc từ env qua `config.py` (`os.getenv`) | Một image/một bản code chạy được ở mọi môi trường, chỉ đổi biến môi trường |
| Secrets | `OPENAI_API_KEY = "sk-..."` trong code, còn in ra log | `os.getenv("OPENAI_API_KEY")`, không log secret | Không lộ key qua git hay log. Đổi key không cần deploy lại code |
| Host | `localhost` (chỉ `127.0.0.1`) | `0.0.0.0` (đọc từ `HOST`) | Trong container phải bind `0.0.0.0` thì traffic từ ngoài mới vào được |
| Port | Cố định `8000` | Đọc từ `PORT` | Railway/Render cấp port động qua `PORT` |
| Health check | Không có (`/health` → 404) | `GET /health` → 200, kèm uptime và version | Platform dùng để biết app còn sống, nếu không thì tự restart |
| Readiness | Không có | `GET /ready` → 200 khi sẵn sàng, 503 khi chưa | Load balancer chỉ gửi traffic vào instance đã sẵn sàng |
| Logging | `print()`, có cả secret | `logging` dạng JSON, không log secret | Log aggregator lọc, tìm kiếm được theo field. Không lộ dữ liệu nhạy cảm |
| Shutdown | Đột ngột, không có hook dọn dẹp | Graceful: `lifespan` dọn dẹp, request đang chạy vẫn trả 200 (đã kiểm chứng) | Khi deploy bản mới hoặc scale down, người dùng không bị cắt ngang request |
| Debug / reload | `reload=True` luôn bật | `reload` chỉ bật khi `DEBUG=true` | Production không cần theo dõi file, chạy 1 process gọn |
| Validate config | Không | `validate()` dừng ngay nếu thiếu `AGENT_API_KEY` trên production | Fail fast lúc deploy, tốt hơn là chạy với cấu hình sai rồi lỗi lúc có người dùng |
| Input | Query string, gửi JSON → 422 | JSON body, thiếu `question` → 422 có thông báo rõ | API chuẩn, client dễ dùng, lỗi dễ hiểu |
| CORS | Không cấu hình | `ALLOWED_ORIGINS` từ env | Chỉ cho phép frontend được cấu hình gọi vào |

#### Quan sát thêm: bản production vẫn còn lỗi (rút ra để làm Part 6)

Khi chạy thật mình thấy bản "production" vẫn có 4 điểm chưa đúng:

1. **`.env` không được nạp.** `requirements.txt` có `python-dotenv` nhưng không file `.py` nào gọi `load_dotenv()` (đã `grep`). Vì vậy lệnh `cp .env.example .env` trong `CODE_LAB.md` không có tác dụng. Cấu hình chỉ đến được app qua biến môi trường thật (đó cũng là cách Railway/Render làm).
2. **Log JSON bị mất hết khi `OPENAI_API_KEY` để trống.** `config.py` gọi `logging.warning(...)` ngay lúc import, trước khi `app.py` gọi `logging.basicConfig(...)`. Lần gọi `logging.warning` đầu tiên tự cấu hình root logger với level `WARNING`, nên `basicConfig` sau đó không còn tác dụng và mọi `logger.info(...)` bị bỏ qua. Kiểm chứng:
   - Lần chạy không có `OPENAI_API_KEY`: chỉ thấy `WARNING:root:OPENAI_API_KEY not set — using mock LLM`, không có dòng startup hay `agent_request` nào.
   - Lần chạy có `OPENAI_API_KEY=placeholder-not-real`: các dòng log JSON xuất hiện.
3. **Dòng log "JSON" không phải JSON hợp lệ.** Format là `'{"msg":"%(message)s"}'`, nhưng message lại là `json.dumps(...)` nên dấu `"` lồng nhau không được escape:
   ```text
   {"time":"2026-11-26 14:31:32,481","level":"INFO","msg":"{"event": "startup", "app": "AI Agent", ...}"}
   ```
   Parse từng dòng bắt đầu bằng `{` thì **3/8 dòng lỗi** (startup, `agent_request`, `agent_response`). Với Part 6, phải viết `logging.Formatter` riêng, gọi `json.dumps` cho **cả bản ghi**.
4. **`handle_sigterm` không phải thứ làm cho shutdown "graceful".** Dòng `Received SIGTERM — initiating graceful shutdown` xuất hiện **sau** `Finished server process`. Uvicorn tự bắt SIGTERM, tắt êm, chạy phần shutdown của `lifespan`, rồi mới gọi lại handler cũ. Phần thật sự làm việc là uvicorn và `lifespan`. Handler tự viết mà không trả quyền lại cho uvicorn có thể khiến process không tắt (lưu ý trong TODO của Part 6).

### Checkpoint 1

- **Vì sao hardcode secret nguy hiểm?** Secret nằm trong code thì nằm trong mọi bản copy của repo và trong lịch sử git mãi mãi. Bot quét GitHub tìm key `sk-...` trong vài phút sau khi push, và key bị dùng để gọi API bằng tiền của mình. Xoá file chưa đủ, phải thu hồi key. Ngoài ra, mỗi môi trường cần key khác nhau, nên đổi key không được phải sửa code.
- **Biết dùng biến môi trường:** đọc bằng `os.getenv("PORT", "8000")`, gom vào một chỗ (`config.py`), liệt kê tên biến trong `.env.example` (không có giá trị thật), đặt giá trị thật trên platform hoặc trong `.env` đã nằm trong `.gitignore`.
- **Vì sao cần health check?** Platform chỉ nhìn thấy process từ bên ngoài. `/health` cho biết process còn sống hay không (nếu không thì restart). `/ready` cho biết đã sẵn sàng nhận traffic chưa (nếu chưa thì load balancer tạm thời không gửi request vào).
- **Vì sao cần graceful shutdown?** Mỗi lần deploy, scale down hay restart, platform gửi SIGTERM rồi chờ một khoảng thời gian (Docker mặc định 10 giây) trước khi SIGKILL. Xử lý SIGTERM đúng cách giúp request đang chạy được trả lời xong và kết nối được đóng sạch, thay vì người dùng nhận lỗi giữa chừng.

---

## Part 2: Docker

> Docker 28.0.4, Docker Desktop 8 CPU / ~3.8 GB RAM, kiến trúc `aarch64`. Build từ **gốc repo** (lưu ý số 4 trong README).
> Ghi chú môi trường: lần build đầu, Docker Hub trả `429 Too Many Requests` (hết hạn mức pull ẩn danh). Mình kéo các base image chính thức qua `mirror.gcr.io` (mirror công khai của Docker Hub do Google vận hành, cùng nội dung image) rồi gắn lại tag gốc, ví dụ `docker pull mirror.gcr.io/library/python:3.11 && docker tag mirror.gcr.io/library/python:3.11 python:3.11`. Dockerfile và compose giữ nguyên, không sửa.

### Exercise 2.1: Câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11`, bản Python đầy đủ trên Debian (có sẵn gcc, git, header để build...). Image này khi kéo về nặng **1.12 GB**. Bản production ở Exercise 2.3 mới dùng `python:3.11-slim` (khoảng 150 MB).
2. **Working directory:** `/app` (`WORKDIR /app`). Mọi lệnh `COPY`, `RUN`, `CMD` sau đó đều chạy trong thư mục này. Kiểm chứng bằng `docker exec ... pwd` → `/app`.
3. **Vì sao `COPY requirements.txt` trước rồi mới `RUN pip install`, sau cùng mới copy code?** Docker lưu cache cho từng lệnh thành một *layer*. Khi input của một lệnh thay đổi, layer đó và **mọi layer phía sau** phải build lại. `requirements.txt` hiếm khi đổi, còn code thì đổi liên tục. Đặt `pip install` trước bước copy code thì sửa code không phải cài lại dependency.
   **Mình đã thử:** thêm một dòng comment vào `02-docker/production/main.py` (sau đó đã trả lại như cũ) rồi build lại:

   ```text
   CACHED     [builder 3] RUN apt-get update && apt-get install -y gcc libpq-dev ...   ← lần đầu mất 23.9s
   CACHED     [builder 5] RUN pip install --no-cache-dir --user -r requirements.txt     ← lần đầu mất 11.6s
   CACHED     [runtime 4] COPY --from=builder /root/.local /home/appuser/.local
   DONE 0.1s  [runtime 5] COPY 02-docker/production/main.py .                          ← từ đây mới build lại
   DONE 1.3s  [runtime 6] RUN mkdir -p /app/utils
   DONE 0.1s  [runtime 7] COPY utils/mock_llm.py /app/utils/mock_llm.py
   DONE 0.2s  [runtime 8] RUN chown -R appuser:appuser /app
   ```
   Build lần đầu mất **39s**, build lại sau khi sửa code chỉ mất **6s**. Nếu viết `COPY . .` trước `pip install` thì mỗi lần sửa code đều phải cài lại toàn bộ dependency.
4. **CMD và ENTRYPOINT khác nhau thế nào?**
   - `ENTRYPOINT` là chương trình luôn được chạy. Muốn đổi phải dùng `docker run --entrypoint ...`.
   - `CMD` là lệnh (hoặc tham số) mặc định, bị ghi đè khi gọi `docker run <image> <lệnh khác>`. Khi có cả hai, `CMD` trở thành tham số truyền cho `ENTRYPOINT`.
   - Ngoài ra còn khác biệt giữa **exec form** và **shell form**. Mình đã đo trên cùng image `my-agent:develop`:

   | Cách viết | PID 1 trong container | `docker stop` | Exit code |
   |---|---|---|---|
   | Exec form `CMD ["python", "app.py"]` (Dockerfile gốc) | `python app.py` | **0.9s** | **0** |
   | Shell form, tương đương `CMD python app.py` (chạy bằng `--entrypoint sh ... -c "python app.py"`) | `sh -c python app.py` | **10.4s** | **137** (bị SIGKILL) |

   Với shell form, `sh` là PID 1 và không chuyển SIGTERM cho Python. Docker chờ hết 10s rồi `SIGKILL`, nên request đang chạy bị cắt ngang. Đây cũng là lý do Part 6 yêu cầu uvicorn phải là PID 1. Dockerfile khung của Part 6 đang viết `CMD uvicorn ...` dạng shell form nên phải sửa.

### Exercise 2.2: Build và chạy image develop

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --name cp2-develop -p 8000:8000 my-agent:develop
```

```text
$ docker ps
NAMES         IMAGE              STATUS        PORTS
cp2-develop   my-agent:develop   Up 1 second   0.0.0.0:8000->8000/tcp

$ curl http://localhost:8000/health
{"status":"ok","uptime_seconds":0.4,"container":true}                                  [HTTP 200]

$ curl -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}  [HTTP 200]

$ curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "What is Docker?"}'
{"detail":[{"type":"missing","loc":["query","question"],"msg":"Field required","input":null}]}  [HTTP 422]

$ docker exec cp2-develop sh -c 'whoami; pwd; python --version'
root
/app
Python 3.11.18

$ docker images my-agent:develop
REPOSITORY   TAG       IMAGE ID       CREATED        SIZE
my-agent     develop   c088db27079d   1 second ago   1.17GB
```

**Quan sát:**
- Image develop nặng **1.17 GB**.
- Container chạy bằng **root**. Nếu app bị khai thác lỗ hổng, kẻ tấn công có luôn quyền root trong container.
- Bản develop nhận `question` qua query string, nên gửi JSON sẽ bị 422 (lưu ý số 3 trong README).

### Exercise 2.3: Multi-stage build (`02-docker/production/Dockerfile`)

```bash
docker build -f 02-docker/production/Dockerfile -t my-agent:advanced .
docker build --target builder -f 02-docker/production/Dockerfile -t my-agent:builder-stage .   # build riêng stage 1 để so sánh
```

- **Stage 1 (`builder`)** dùng `python:3.11-slim`, cài `gcc` và `libpq-dev` bằng `apt-get` (công cụ để compile những package có phần C), rồi `pip install --user` vào `/root/.local`. Stage này **không dùng để deploy**. Build riêng ra thì nặng **405 MB**, có `/usr/bin/gcc`.
- **Stage 2 (`runtime`)** bắt đầu lại từ một `python:3.11-slim` sạch:
  - tạo user `appuser`;
  - **chỉ copy** thư mục `/root/.local` từ builder sang (layer **38.2 MB**), cùng `main.py` và `utils/mock_llm.py`;
  - `chown`, chuyển sang `USER appuser`, khai báo `HEALTHCHECK`;
  - `CMD` exec form chạy uvicorn với 2 worker.
- **Vì sao image nhỏ hơn:**
  1. Base `slim` chỉ khoảng **150 MB**, so với **1.12 GB** của `python:3.11` đầy đủ. Đây là phần giảm lớn nhất.
  2. Multi-stage bỏ lại ở builder toàn bộ `gcc`, `libpq-dev` và cache apt. Builder nặng 405 MB, runtime chỉ còn 188 MB. Kiểm chứng: chạy `command -v gcc` trong image cuối thì báo *không có gcc*.
  3. Dùng `pip --no-cache-dir`, và chỉ copy đúng những file cần để chạy.

**So sánh kích thước (`docker images my-agent`):**

```text
REPOSITORY   TAG             IMAGE ID       CREATED         SIZE
my-agent     advanced        628200aa0500   4 minutes ago   188MB
my-agent     builder-stage   3024560d8f3b   4 minutes ago   405MB
my-agent     develop         c088db27079d   5 minutes ago   1.17GB
```

| Image | `docker images` | Byte (`docker image inspect -f '{{.Size}}'`) |
|---|---|---|
| Develop (`python:3.11`, single-stage) | **1.17 GB** | 1,169,510,072 |
| Production (`python:3.11-slim`, multi-stage) | **188 MB** | 188,415,952 |
| **Chênh lệch** | **giảm 83.9%** | develop lớn gấp **6.2 lần** |

Chạy thử image production:

```text
$ docker run -d --name cp2-advanced -p 8000:8000 -e ENVIRONMENT=production my-agent:advanced
$ curl http://localhost:8000/health                          → 200 {"status":"ok",...,"version":"2.0.0"}
$ curl -X POST http://localhost:8000/ask -d '{"question": "What is Docker?"}'   → 200
$ docker inspect -f '{{.State.Health.Status}}' cp2-advanced  → healthy      (HEALTHCHECK của Dockerfile)
PID 1  = /usr/local/bin/python3.11 /home/appuser/.local/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
whoami = appuser                                              (uid=999, không phải root)
$ docker stop cp2-advanced                                    → 0.8s, exit code 0
```

### Exercise 2.4: Docker Compose stack (`02-docker/production/docker-compose.yml`)

```bash
touch 02-docker/production/.env.local            # file bắt buộc của env_file, đã nằm trong .gitignore
cd 02-docker/production
docker compose -p k5-day14-docker up -d --build
```

**Sơ đồ kiến trúc:**

```text
                    Máy host (laptop)
                          │  chỉ cổng 80 (và 443) được mở ra ngoài
                          ▼
              ┌───────────────────────┐
              │  nginx  (nginx:alpine)│  reverse proxy + rate limit 10 r/s/IP (burst 20)
              │  :80 → proxy_pass     │  thêm security headers, ẩn version
              └───────────┬───────────┘
   network "internal"     │ http://agent:8000   (gọi bằng tên service, Docker DNS)
   (bridge, 172.20.0.0/16)▼
              ┌───────────────────────┐
              │  agent  (build từ     │  FastAPI + uvicorn, non-root, có healthcheck
              │  Dockerfile, stage    │  không publish cổng ra host
              │  runtime)  :8000      │
              └─────┬───────────┬─────┘
       REDIS_URL    │           │   QDRANT_URL
   redis://redis:6379/0         http://qdrant:6333
              ▼                           ▼
   ┌────────────────────┐     ┌────────────────────────┐
   │ redis:7-alpine     │     │ qdrant/qdrant:v1.9.0   │
   │ cache / rate limit │     │ vector DB cho RAG      │
   │ volume redis_data  │     │ volume qdrant_data     │
   └────────────────────┘     └────────────────────────┘
   depends_on: agent chỉ khởi động khi redis và qdrant đã "healthy"
```

**Những service được khởi động:** 4 service.

```text
SERVICE   IMAGE                   STATUS                    PORTS
agent     k5-day14-docker-agent   Up 7 seconds (healthy)    8000/tcp
nginx     nginx:alpine            Up 7 seconds              0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp
qdrant    qdrant/qdrant:v1.9.0    Up 18 seconds (healthy)   6333-6334/tcp
redis     redis:7-alpine          Up 18 seconds (healthy)   6379/tcp
```

Log `up` cho thấy đúng thứ tự `depends_on: condition: service_healthy`: `redis Healthy`, `qdrant Healthy`, rồi mới đến `agent Starting`, và sau cùng là `nginx Starting`.

**Các service giao tiếp với nhau thế nào:**
- Cả 4 cùng nằm trong network bridge `internal`, gọi nhau **bằng tên service** nhờ DNS nội bộ của Docker:
  ```text
  k5-day14-docker-redis-1  → 172.20.0.2      redis:6379  → 172.20.0.2 OK   (thử từ trong container agent)
  k5-day14-docker-qdrant-1 → 172.20.0.3      qdrant:6333 → 172.20.0.3 OK
  k5-day14-docker-agent-1  → 172.20.0.4
  k5-day14-docker-nginx-1  → 172.20.0.5
  ```
- **Chỉ nginx publish cổng ra host.** Agent không mở cổng ra ngoài: gọi `curl http://localhost:8000/health` từ host thì **không kết nối được** (`HTTP 000`). Mọi traffic phải đi qua nginx.
- Agent nhận địa chỉ Redis và Qdrant qua biến môi trường `REDIS_URL` và `QDRANT_URL`, không hardcode.

**Test qua Nginx:**

```text
$ curl -i http://localhost/health
HTTP/1.1 200 OK
Server: nginx                          ← server_tokens off: không lộ version
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block
{"status":"ok","uptime_seconds":18.3,"version":"2.0.0","timestamp":"2026-11-26T08:05:12.161923"}

$ curl -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question": "Explain microservices"}'
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}        [HTTP 200]

$ for i in $(seq 1 40); do curl -s -o /dev/null -w '%{http_code}\n' http://localhost/; done | sort | uniq -c
  25 200
  15 429                               ← rate limit của nginx (10 r/s, burst 20) hoạt động
```

**Nhận xét thêm:**
- `main.py` hiện **chưa thật sự dùng** Redis hay Qdrant: nó chỉ nhận biến `REDIS_URL` và `QDRANT_URL`, không có lệnh gọi nào tới hai service đó. Stack này dùng để minh hoạ kiến trúc. Mình kiểm chứng đường mạng bằng cách mở socket từ container agent tới hai service. Việc dùng Redis thật (rate limit, cost guard) sẽ làm ở Part 6.
- Cổng `443` có được map, nhưng `nginx.conf` chỉ `listen 80` và không có chứng chỉ, nên `https://localhost` không kết nối được.
- Compose báo `the attribute 'version' is obsolete`: Compose v2 bỏ qua trường `version: "3.9"`, có thể xoá dòng đó đi.
- Đã dọn stack bằng `docker compose -p k5-day14-docker down -v`.

### Checkpoint 2

- **Cấu trúc Dockerfile:** `FROM` (base) → `WORKDIR` → `COPY` file dependency → `RUN` cài đặt → `COPY` code → `USER` → `EXPOSE` / `HEALTHCHECK` → `CMD`. Mỗi lệnh tạo ra một layer có cache. Nên xếp từ phần ít thay đổi đến phần hay thay đổi.
- **Lợi ích của multi-stage:** công cụ build (gcc, header, cache) chỉ nằm ở stage builder. Image deploy nhỏ hơn (188 MB so với 405 MB của builder), kéo về và khởi động nhanh hơn, ít phần mềm hơn nên bề mặt tấn công nhỏ hơn.
- **Docker Compose:** một file mô tả nhiều service, network, volume, healthcheck và thứ tự khởi động (`depends_on` + `service_healthy`). Chạy cả stack bằng **1 lệnh**. Các service gọi nhau bằng tên service.

---

## Part 3: Cloud Deployment

### Exercise 3.1: Deploy agent Part 6 lên Railway

- **Platform:** Railway (project `calm-youth`, environment `production`, Root Directory `06-lab-complete`, kèm service `Redis` kết nối qua `${{Redis.REDIS_URL}}`).
- **Public URL:** https://k5-l3b-day14-nguyenthaoquyen-2a202603895-deploym-production.up.railway.app
- **Chi tiết & biến môi trường:** xem [DEPLOYMENT.md](DEPLOYMENT.md) (các biến `AGENT_API_KEY`, `REDIS_URL`, `ENVIRONMENT=production`, `RATE_LIMIT_PER_MINUTE=10`, `DAILY_BUDGET_USD=1.0`, `LOG_LEVEL=INFO`, `PORT` đặt trên Railway Variables, không ghi secret vào repo).
- **Screenshots:**
  - [Dashboard (agent + Redis Online)](screenshots/dashboard.png)
  - [Deploy Logs đang chạy trên cổng 8080](screenshots/running.png)
  - [Kết quả test 4 lệnh curl CP6](screenshots/test.png)

**Kiểm tra URL public:**

```text
$ curl -sS -w '\nHTTP %{http_code}\n' "$BASE/health"
{"status":"ok","environment":"production"}
HTTP 200

$ curl -sS -w '\nHTTP %{http_code}\n' "$BASE/ready"
{"ready":true}
HTTP 200

$ curl -sS -w '\nHTTP %{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'
{"detail":"Invalid or missing API key."}
HTTP 401

$ curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'
200
```

### So sánh `06-lab-complete/railway.toml` và `06-lab-complete/render.yaml`

| Tiêu chí | `railway.toml` | `render.yaml` | Vì sao khác nhau? |
|---|---|---|---|
| **Định dạng & vai trò** | TOML (`[build]`, `[deploy]`), cấu hình cho **1 service** hiện tại | YAML (`services:`), là **Blueprint** khai báo cả kiến trúc (multi-service) | Railway quản lý từng service trong project riêng và nối biến qua UI/CLI; Render Blueprint mô tả toàn bộ stack (web + Redis) trong một file |
| **Build & Context** | `builder = "DOCKERFILE"`, `dockerfilePath = "Dockerfile"` (tương đối trong `06-lab-complete/`) | `runtime: docker`, `dockerfilePath: ./06-lab-complete/Dockerfile`, `dockerContext: ./06-lab-complete` | `railway up` chạy trực tiếp từ `06-lab-complete/`; còn Render đọc `render.yaml` từ gốc repo nên phải chỉ đường dẫn vào thư mục con |
| **Health check & restart** | `healthcheckPath = "/health"`, `healthcheckTimeout = 100`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries = 3` | `healthCheckPath: /health` | Railway cho phép cấu hình timeout và số lần thử restart ngay trong TOML; Render giữ đơn giản và tự xử lý restart policy |
| **Redis & Biến môi trường** | **Không** khai báo trong `railway.toml`; tự tạo Redis service trên Railway và set `AGENT_API_KEY`, `REDIS_URL` qua Dashboard/CLI | Khai báo **trực tiếp** trong `envVars` (`ENVIRONMENT`, `AGENT_API_KEY` với `generateValue: true`, `REDIS_URL` `fromService` trỏ sang service `type: keyvalue` tên `agent-redis`) | Render Blueprint hỗ trợ provisioning kèm Key Value (Redis) và tự sinh secret (`generateValue: true`) không lộ trong Git; Railway tách phần code config khỏi phần infra/secret |
| **Cổng (`PORT`)** | Cả hai đều cấp biến `PORT` động lúc runtime; `Dockerfile` dùng `exec uvicorn ... --port ${PORT:-8000}` nên tương thích cả hai | | Không hardcode port giúp cùng một image chạy được trên mọi PaaS |

### Exercise 3.3: GCP Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Đọc `cloudbuild.yaml` và `service.yaml`, pipeline CI/CD tự động khi push lên `main` gồm 4 bước tuần tự (`waitFor`) và cấu hình vận hành trên Cloud Run:

1. **`test`** (`python:3.11-slim`): cài dependencies từ `requirements.txt` cùng `pytest`, chạy `pytest tests/ -v --tb=short` để chặn build nếu test fail.
2. **`build`** (`gcr.io/cloud-builders/docker`): build Docker image gắn 2 tag `$COMMIT_SHA` và `latest`, tận dụng `--cache-from=...:latest` để tăng tốc layer cache.
3. **`push`**: đẩy cả 2 tag lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy`** (`gcloud run deploy ai-agent`): triển khai image theo `$COMMIT_SHA` lên Cloud Run (`asia-southeast1`), cấu hình public (`--allow-unauthenticated`), scale 1–10 instance (`--min-instances=1` tránh cold start), 512Mi RAM / 1 CPU, nạp secret `OPENAI_API_KEY` từ Secret Manager.
- Ngoài ra, `service.yaml` (Knative Service IaC) định nghĩa thêm `containerConcurrency: 80`, secret `AGENT_API_KEY` từ `secretKeyRef`, `livenessProbe` gọi `/health` và `startupProbe` gọi `/ready`.

---

## Part 4: API Security

> Chạy bằng `.venv` (Python 3.12.6, FastAPI 0.115.0, PyJWT 2.15.1). Mọi token trong bài đã được che (`eyJhbGciOi...<TOKEN ĐÃ CHE>`).
> Bản develop và production dùng chung cổng 8000, nên tắt bản này rồi mới bật bản kia (lưu ý số 6 trong README).

### Exercise 4.1: API Key authentication (`04-api-gateway/develop/app.py`)

```bash
cd 04-api-gateway/develop
AGENT_API_KEY=secret-key-123 python app.py
```

**API key được kiểm tra ở đâu?**
- Hàm `verify_api_key` (dòng 39–54) đọc header `X-API-Key` thông qua `APIKeyHeader(name="X-API-Key", auto_error=False)` (dòng 36).
- Hàm này được gắn vào `/ask` dưới dạng dependency: `_key: str = Depends(verify_api_key)` (dòng 70). FastAPI chạy hàm kiểm tra **trước** khi vào thân hàm `/ask`, nên request không có key sẽ không bao giờ tới được LLM.
- `/` và `/health` không gắn dependency nên vẫn public. Platform cần gọi `/health` mà không có key.

**Sai key thì sao?** Kết quả chạy thật:

```text
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid API key."}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}

$ curl http://localhost:8000/health
{"status":"ok"}                                                [HTTP 200, không cần key]
```

Thiếu key thì trả **401**, sai key thì trả **403**.
- Về ngữ nghĩa: 401 là "chưa xác thực", còn 403 là "biết bạn là ai nhưng không cho phép".
- Với key sai, trả 401 hợp lý hơn, vì một key sai đồng nghĩa với chưa xác thực được. Part 6 cũng yêu cầu **cả thiếu lẫn sai đều trả 401**.

**Làm sao để rotate (đổi) key?** Key chỉ đọc từ biến môi trường `AGENT_API_KEY` (dòng 35), nên không cần sửa code. Chỉ cần đặt giá trị mới rồi restart:

```text
AGENT_API_KEY=new-key-456 python app.py
key cũ secret-key-123 → 403
key mới new-key-456    → 200
```

Nhược điểm: app chỉ nhận **một** key, nên khi đổi key mọi client đang dùng key cũ bị chặn ngay. Rotate không gián đoạn thì cần nhận cùng lúc nhiều key (vd `AGENT_API_KEYS=old,new`), báo client chuyển sang key mới, rồi mới gỡ key cũ.

**Lỗi bảo mật còn lại trong bản develop (đã kiểm chứng):**

| Vấn đề | Bằng chứng | Nên làm |
|---|---|---|
| Không đặt `AGENT_API_KEY` thì app **vẫn chạy với key mặc định ghi trong code** | `env -u AGENT_API_KEY python app.py`, dùng key `demo-key-change-in-production` → **200** | Thiếu key thì dừng ngay lúc khởi động (fail fast), như `config.validate()` ở Part 1 |
| In key ra log lúc khởi động (dòng 91) | Log: `API Key: secret-key-123` | Không bao giờ log secret |
| So sánh `api_key != API_KEY` bằng toán tử thường (dòng 49) | (đọc code, không đo) | Dùng `secrets.compare_digest()` để thời gian so sánh không để lộ key đúng được mấy ký tự đầu (timing attack) |
| `reload=True` bật cứng (dòng 93) | Log: `Started reloader process` | Chỉ bật khi dev |

### Exercise 4.2: JWT authentication (`04-api-gateway/production/`)

Theo lưu ý số 6 trong README: endpoint là `POST /auth/token`, tài khoản `student` / `demo123`.

```bash
cd 04-api-gateway/production
pip install -r requirements.txt
python app.py
```

**Luồng JWT (đọc `auth.py`):**

```text
 Client                                  Server (auth.py)
   │ POST /auth/token {student, demo123}    │
   │──────────────────────────────────────▶ │ authenticate_user(): so với DEMO_USERS
   │                                        │ create_token(): payload {sub, role, iat, exp}
   │                                        │   ký HS256 bằng SECRET_KEY (JWT_SECRET)
   │ ◀────────────── access_token ───────── │
   │                                        │
   │ POST /ask  Authorization: Bearer <tok> │
   │──────────────────────────────────────▶ │ verify_token(): kiểm chữ ký + hạn (exp)
   │                                        │   → {username, role}  (KHÔNG cần tra DB)
   │                                        │ rate_limiter theo role → cost_guard → LLM
   │ ◀────────────── 200 answer ─────────── │
```

**Lấy token:**

```text
$ curl -i -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" -d '{"username": "student", "password": "wrong"}'
HTTP/1.1 401 Unauthorized
{"detail":"Invalid credentials"}

$ curl -i -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" -d '{"username": "student", "password": "demo123"}'
HTTP/1.1 200 OK
{"access_token":"eyJhbGciOi...<TOKEN ĐÃ CHE>","token_type":"bearer","expires_in_minutes":60,"hint":"Include in header: Authorization: Bearer eyJ...<đã che>..."}
```

**Bên trong token có gì?** JWT gồm `header.payload.signature`. Payload chỉ là base64, **ai cũng giải mã được mà không cần secret**:

```text
header : {'alg': 'HS256', 'typ': 'JWT'}
payload: {'sub': 'student', 'role': 'user', 'iat': 1795681915, 'exp': 1795685515}
iat = 2026-11-26T08:31:55+00:00 | exp = 2026-11-26T09:31:55+00:00 | sống 60 phút
signature: <43 ký tự, đã che>
```

Vì vậy không được bỏ thông tin bí mật vào payload. Chữ ký không giấu nội dung, nó chỉ đảm bảo **nội dung không bị sửa**.

**Dùng token gọi API:**

```text
$ TOKEN="<token ở bước trên>"
$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"question": "Explain JWT"}'
HTTP/1.1 200 OK
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin
{"question":"Explain JWT","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{"requests_remaining":9,"budget_remaining_usd":1.6e-05}}

$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Explain JWT"}'
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}
```

**Thử tấn công token:**

| Thử | Kết quả | Ý nghĩa |
|---|---|---|
| Sửa payload `role: user → admin`, giữ nguyên chữ ký cũ, gọi `/admin/stats` | **403** `Invalid token.` | Chữ ký HS256 không còn khớp, server phát hiện token bị sửa |
| Dùng token student thật gọi `/admin/stats` | **403** `Admin only` | Phân quyền theo `role` trong token hoạt động |
| **Tự ký** token `{sub: hacker, role: admin}` bằng secret mặc định `super-secret-change-in-production-please` (dòng 22 `auth.py`) | **200**, xem được `/admin/stats` | Không đặt `JWT_SECRET` thì **ai đọc được source code cũng tự cấp được token admin**. Secret phải bắt buộc lấy từ biến môi trường, không được có giá trị mặc định |

**So sánh API key và JWT:**

| | API key | JWT |
|---|---|---|
| Server kiểm tra thế nào | So với key đã lưu | Kiểm tra chữ ký, không cần tra DB (stateless) |
| Mang thông tin người dùng | Không | Có (`sub`, `role`) → phân quyền và rate limit theo vai trò |
| Hết hạn | Không, trừ khi đổi key | Có `exp` (60 phút) |
| Thu hồi sớm | Đổi key là xong | Khó, vì token vẫn hợp lệ tới `exp` (cần blacklist) |
| Hợp với | Server-to-server, B2B | Ứng dụng có đăng nhập, nhiều người dùng |

**Lỗi nhỏ phát hiện thêm:**
- Response `/ask` trả `"budget_remaining_usd": 1.6e-05`, nhưng `/me/usage` cùng lúc trả `"budget_remaining_usd": 0.999984`. Nguyên nhân: `app.py` dòng 160 gán `usage.total_cost_usd` (số **đã dùng**) cho trường "remaining".
- Middleware `security_headers` cố xoá header `server`, nhưng response vẫn có `server: uvicorn`. Header này do uvicorn thêm vào **sau** middleware của app. Muốn tắt phải chạy uvicorn với `--no-server-header`.

### Exercise 4.3: Rate limiting (`rate_limiter.py`)

- **Thuật toán:** **sliding window**. Mỗi user có một `deque` lưu **timestamp từng request**. Mỗi lần gọi, hàm xoá các timestamp cũ hơn 60 giây (dòng 39–40), rồi đếm số còn lại. Docstring ghi "Sliding Window Counter", nhưng thực chất đây là **sliding window log**, vì lưu từng timestamp chứ không chỉ một con số đếm. Cách này chính xác, nhưng tốn bộ nhớ tỉ lệ với số request.
- **Giới hạn:** user thường **10 request/60 giây** (`rate_limiter_user`), admin **100 request/60 giây** (`rate_limiter_admin`) (dòng 86–87).
- **"Bypass" cho admin:** `app.py` dòng 141 chọn limiter theo `role` lấy từ JWT: `rate_limiter_admin if role == "admin" else rate_limiter_user`. Admin không được bỏ qua hoàn toàn, chỉ có hạn mức cao hơn (100/phút). Muốn bỏ qua hẳn thì không gọi `limiter.check()` khi `role == "admin"`, nhưng làm vậy không an toàn: lỡ lộ token admin là không còn gì chặn.

**Test bằng vòng lặp 20 request, dùng cùng token student (đã dùng 1 request ở bài 4.2):**

```text
Request  1: 200  (requests_remaining=8)
Request  2: 200  (requests_remaining=7)
...
Request  9: 200  (requests_remaining=0)
Request 10: 429  {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":44}}
Request 11: 429  ...
...
Request 20: 429  ...
```

1 request ở 4.2 cộng 9 request ở đây là đủ 10 → request thứ 10 của vòng lặp bị chặn. `curl -i` của request 429 đầu tiên:

```text
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795682008
retry-after: 44
content-type: application/json
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":44}}
```

Header `Retry-After: 44` báo client chờ 44 giây (đến khi timestamp cũ nhất ra khỏi cửa sổ 60 giây) rồi mới gọi lại.

**Thử thêm:**

```text
teacher (role=admin) gửi 15 request liên tiếp →  15 × 200       (hạn mức 100/phút)
student cùng lúc                              →  429
--- kill app rồi bật lại, dùng LẠI token student cũ ---
student sau restart                           →  200             ← bộ đếm rate limit đã bị xoá
/me/usage sau restart                         →  {"requests":1, "cost_usd":1.6e-05, ...}   ← usage cũ cũng mất, chỉ còn request vừa gửi
```

Token cũ vẫn dùng được sau restart, vì JWT stateless và secret không đổi. Nhưng **bộ đếm rate limit và cost nằm trong RAM của process** nên mất sạch khi restart. Chạy nhiều instance cũng vậy: mỗi instance có bộ đếm riêng, nên 3 instance thực tế cho phép 30 request/phút. Vì thế Part 6 bắt buộc lưu state trong **Redis**, và script chấm có bài "restart agent vẫn phải bị 429".

### Exercise 4.4: Cost guard

**Cách `cost_guard.py` hiện tại hoạt động:**

```text
/ask ─▶ check_budget(user)            ← TRƯỚC khi gọi LLM
          ├─ global đã dùng ≥ $10/ngày     → 503 (cả service tạm dừng)
          ├─ user đã dùng ≥ $1/ngày        → 402 Payment Required
          └─ user đã dùng ≥ 80% budget     → log WARNING (cảnh báo sớm)
      ─▶ gọi LLM
      ─▶ record_usage(user, in_tok, out_tok)   ← SAU khi gọi: cộng token, tính tiền
          cost = in/1000 × $0.00015 + out/1000 × $0.0006   (giá gpt-4o-mini)
```

- Mỗi user có một `UsageRecord` gắn với ngày `day` (YYYY-MM-DD). Sang ngày mới thì `_get_record()` tạo bản ghi mới, tức là **reset theo ngày**.
- Token được ước lượng thô: `số từ × 2` (`app.py` dòng 151–152).

**Kiểm chứng 402 và 503.** Budget đang hardcode $1/ngày, mỗi request tốn khoảng $0.000016, và rate limit chỉ cho 10 request/phút, nên không thể chạm 402 bằng `curl`. Mình gọi trực tiếp class `CostGuard` có sẵn với budget nhỏ (không sửa file):

```text
===== Per-user budget = $0.0001, mỗi request 4 input + 26 output token
request 1: 200  đã dùng $0.000016
...
request 6: 200  đã dùng $0.000097      [log WARNING] User student at 81% budget / at 97% budget
request 7: 200  đã dùng $0.000113      ← vẫn được cho qua vì lúc kiểm tra mới dùng $0.000097 < $0.0001
request 8: HTTP 402 {'error': 'Daily budget exceeded', 'used_usd': 0.000113, 'budget_usd': 0.0001, 'resets_at': 'midnight UTC'}

===== Global budget = $0.00005 (tổng mọi user)
user1..user4: 200
user5: HTTP 503 Service temporarily unavailable due to budget limits. Try again tomorrow.   [log CRITICAL] GLOBAL BUDGET EXCEEDED
```

**Nhận xét về cách làm hiện tại:**
1. **Có thể vượt budget một request.** `check_budget` chỉ so số *đã dùng* với budget, không tính chi phí của request sắp chạy. Thực tế đã vượt: $0.000113 > $0.0001. Cách tốt hơn là truyền vào `estimated_cost` như đề bài 4.4 gợi ý: `if used + estimated_cost > budget: 402`.
2. **Lưu trong RAM**: mất khi restart, không dùng chung được giữa nhiều instance (giống rate limiter).
3. Hết budget toàn hệ thống trả **503**, để phân biệt với **402** là lỗi của riêng một user.

**Cách mình sẽ làm với Redis (đề bài 4.4: $10/tháng mỗi user, reset đầu tháng; dùng lại ở Part 6):**

```python
import redis
from datetime import datetime, timezone

r = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)   # không hardcode

def check_budget(user_id: str, estimated_cost: float, budget: float = 10.0) -> bool:
    month = datetime.now(timezone.utc).strftime("%Y-%m")       # key đổi theo tháng → tự "reset đầu tháng"
    key = f"budget:{user_id}:{month}"
    new_total = r.incrbyfloat(key, estimated_cost)             # cộng NGUYÊN TỬ trong Redis (an toàn khi nhiều worker)
    r.expire(key, 32 * 24 * 3600)                              # tự xoá sau ~1 tháng
    if new_total > budget:
        r.incrbyfloat(key, -estimated_cost)                    # hoàn lại phần vừa giữ chỗ
        return False                                           # → endpoint trả 402
    return True
```

- **Vì sao tốt hơn lời giải mẫu** (`get` rồi mới `incrbyfloat`)? Lời giải mẫu đọc rồi mới cộng, nên khi 2 request đến cùng lúc, cả hai cùng đọc thấy "còn tiền" rồi cùng cộng, và tổng vượt budget (race condition). `INCRBYFLOAT` cộng rồi trả về tổng mới trong **một lệnh nguyên tử**, nên không có khoảng hở đó.
- Sau khi gọi LLM xong, nên điều chỉnh lại theo chi phí **thật**: `incrbyfloat(key, actual - estimated)`.

### Checkpoint 4

- **Implement API key authentication:** header `X-API-Key` → dependency `Depends(verify_api_key)` → so với key lấy từ env → 401.
- **Hiểu luồng JWT:** đăng nhập → server ký payload `{sub, role, exp}` → client gửi `Authorization: Bearer` → server kiểm tra chữ ký và hạn mà không cần tra DB. Payload đọc được nhưng không sửa được. Secret bị lộ (hoặc dùng mặc định) thì ai cũng tự cấp token được.
- **Rate limit:** sliding window theo user, vượt thì 429 kèm `Retry-After`. Phải lưu trong Redis mới bền qua restart và dùng chung được khi nhiều instance.
- **Cost guard:** kiểm tra budget trước khi gọi LLM, ghi lại chi phí sau khi gọi, vượt thì 402. Dùng Redis với key theo tháng và `INCRBYFLOAT` nguyên tử.
- **Vì sao cần cả rate limit lẫn cost guard?** **Rate limit bảo vệ tốc độ** (số request mỗi phút: chống spam, chống DoS, chia đều tài nguyên). **Cost guard bảo vệ tiền** (tổng chi phí theo ngày/tháng). Hai thứ không thay thế được cho nhau. Ví dụ: một user gửi đều 10 request/phút với prompt dài thì không bao giờ bị rate limit, nhưng chạy suốt 24 giờ là 14.400 request/ngày, và chỉ cost guard mới chặn được hoá đơn đó. Ngược lại, 1.000 request rất rẻ trong 1 giây không làm tốn bao nhiêu tiền nhưng vẫn làm sập server, và chỉ rate limit chặn được.

---

## Part 5: Scaling & Reliability

> Cổng 8000 đang bận (một server khác của mình chạy ở đó), nên bản develop Part 5 chạy ở `PORT=8001`; app đọc cổng từ biến `PORT` (`develop/app.py:191`).
> Stack Docker chạy theo lưu ý số 7 trong README: cổng **8080**, endpoint **`POST /chat`**, project `-p k5-day14-scaling`.
> Lưu ý quan trọng: mock LLM của Part 5 chờ **3 giây** mỗi lần gọi (`05-scaling-reliability/develop/utils/mock_llm.py:21`, `delay: float = 3.0`) để giả lập "Long task"; Part 1 chỉ chờ 0.1 giây.

### Exercise 5.1: Health checks (`05-scaling-reliability/develop/app.py`)

Đề yêu cầu có 2 endpoint. Bản develop đã có sẵn cả hai, mình đọc code và chạy thử:

| Endpoint | Code | Trả lời câu hỏi | Trả lỗi khi |
|---|---|---|---|
| `GET /health`, **liveness** | dòng 104–144 | "Process còn sống không?" | Không bao giờ trả lỗi chủ động. Nếu RAM máy ≥ 90% thì chỉ báo `"status":"degraded"` (dòng 127), vẫn trả 200. Platform chỉ restart khi không nhận được phản hồi hoặc nhận mã khác 200 |
| `GET /ready`, **readiness** | dòng 147–168 | "Đã sẵn sàng nhận traffic chưa?" | Trả **503** khi `_is_ready = False` (dòng 160–164), tức là lúc đang khởi động hoặc đang tắt |

Cờ `_is_ready` được bật ở `lifespan` sau khi "load model" xong (dòng 48–49), và tắt khi bắt đầu shutdown (dòng 55).

```text
$ PORT=8001 python app.py
$ curl http://localhost:8001/health
{"status":"ok","uptime_seconds":2.1,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:54:54.391636+00:00","checks":{"memory":{"status":"ok","used_percent":86.0}}}   [HTTP 200]
$ curl http://localhost:8001/ready
{"ready":true,"in_flight_requests":1}                                                                 [HTTP 200]
$ curl -X POST "http://localhost:8001/ask?question=Hello"
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}   [HTTP 200]
```

- `in_flight_requests: 1` là vì middleware `track_requests` (dòng 72–81) đếm luôn chính request `/ready` đang được xử lý.
- Ở bản develop, `/ready` hầu như không bao giờ trả được 503 ra ngoài. Uvicorn chỉ bắt đầu nhận kết nối **sau khi** `lifespan` khởi động xong (lúc đó `_is_ready` đã là `True`), và khi shutdown thì uvicorn ngừng nhận kết nối **trước khi** `lifespan` đặt lại `False`.
- Bản production (`production/app.py:208-215`) có `/ready` hữu ích hơn: nó `ping` Redis, và trả 503 khi Redis mất. Kết quả kiểm chứng nằm ở Exercise 5.5.

### Exercise 5.2: Graceful shutdown

**Code liên quan (`develop/app.py`):**

| Dòng | Làm gì |
|---|---|
| 193–199 | `uvicorn.run(..., timeout_graceful_shutdown=30)`: khi nhận SIGTERM, uvicorn ngừng nhận kết nối mới, chờ tối đa 30 giây cho các request đang chạy, rồi mới thoát |
| 54–66 | Phần shutdown của `lifespan`: đặt `_is_ready = False`, chờ `_in_flight_requests` về 0 (tối đa 30s), ghi log "Shutdown complete". Đây là chỗ để đóng kết nối DB, Redis |
| 72–81 | Middleware tăng và giảm biến đếm `_in_flight_requests` cho mỗi request |
| 175–187 | `handle_sigterm` chỉ ghi log. Chính uvicorn mới xử lý SIGTERM |

**Thử nghiệm 1: 1 request dài, rồi SIGTERM, rồi 1 request mới** (đúng kịch bản của đề). Mình dùng một script Python nhỏ để đo chính xác thời điểm:

```text
     34 ms  gửi SIGTERM
   3274 ms  process thoát, exit code = 0

in-flight 1                gửi lúc 1 ms   → xong lúc 3037 ms  HTTP 200
MỚI (sau SIGTERM 200ms)    gửi lúc 237 ms → xong lúc 3037 ms  HTTP LỖI ConnectionResetError
```

Log server:

```text
INFO:     Shutting down                                         ← nhận SIGTERM, ngừng nhận kết nối mới
INFO:     127.0.0.1:50667 - "POST /ask?question=Long%20task%201 HTTP/1.1" 200 OK   ← request đang chạy vẫn xong
INFO:     Waiting for application shutdown.
2026-11-26 15:57:20,821 INFO 🔄 Graceful shutdown initiated...    ← lifespan shutdown (dòng 56)
2026-11-26 15:57:20,822 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [82831]
2026-11-26 15:57:20,824 INFO Received signal 15 — uvicorn will handle graceful shutdown   ← handle_sigterm chạy SAU CÙNG
```

👉 **Request đang chạy vẫn trả 200, request mới bị từ chối, process tự thoát với exit code 0.** Đó chính là graceful shutdown.

- Vòng chờ `Waiting for N in-flight requests...` ở dòng 61–64 **không bao giờ in ra**, vì uvicorn đã tự chờ request xong **trước khi** gọi phần shutdown của `lifespan`. Lúc đó biến đếm đã về 0.
- `handle_sigterm` chạy sau `Finished server process`: uvicorn tạm thay handler này bằng handler của mình, đến cuối mới gọi lại handler cũ. Giống hệt điều đã thấy ở Part 1.

**Thử nghiệm 2: phát hiện event loop bị chặn.** Gửi 5 request cùng lúc rồi SIGTERM: chỉ 3 request nhận 200, 2 request bị `Connection reset`, và process mất **9.3 giây** mới thoát. Mình kiểm tra nguyên nhân:

```text
3 request gửi CÙNG LÚC:
request 1: HTTP 200, xong sau 9.100510s
request 2: HTTP 200, xong sau 9.100801s
request 3: HTTP 200, xong sau 9.100127s       ← 3 × 3s = 9s: xử lý TUẦN TỰ, không song song

Trong lúc 1 request /ask đang chạy, gọi /health:
/health: HTTP 200, mất 2.904267s              ← health check phải chờ cả LLM call
```

- **Nguyên nhân:** `/ask` khai báo `async def` (dòng 94), nhưng bên trong lại gọi `ask()` có `time.sleep(3)` (`utils/mock_llm.py:25`). Đây là lệnh **chặn**, nên nó làm đứng **toàn bộ event loop**: trong 3 giây đó server không làm được việc gì khác, kể cả trả lời `/health`.
- **Hậu quả khi lên production:** chỉ cần vài request xếp hàng là `/health` vượt timeout của healthcheck (5s trong `production/docker-compose.yml:35`). Platform sẽ tưởng container đã chết rồi restart nó, đúng vào lúc đang tải nặng.
- **Cách sửa:**
  - khai báo `def` thường thay vì `async def`, để FastAPI tự chạy hàm trong threadpool; hoặc
  - dùng thư viện async thật (`await asyncio.sleep`, `httpx.AsyncClient`); hoặc
  - chạy nhiều worker (`--workers N`).

### Exercise 5.3: Stateless design (`05-scaling-reliability/production/app.py`)

**Anti-pattern:** lưu state (lịch sử hội thoại) trong biến Python, tức trong RAM của process. Mỗi instance có RAM riêng, nên nếu request sau rơi vào instance khác thì instance đó không biết gì về request trước.

**Bản production lưu state trong Redis:**

| Dòng | Làm gì | Vì sao cần |
|---|---|---|
| 35–40 | Kết nối Redis theo `REDIS_URL` lấy từ env, `ping()` thử | Mọi instance dùng chung **một** Redis |
| 59–65 | `save_session` dùng `setex("session:<id>", 3600, json)` | Lưu session dạng JSON, **tự hết hạn sau 1 giờ** (TTL) để Redis không đầy dần |
| 68–73 | `load_session` dùng `get("session:<id>")` | Instance nào cũng đọc được |
| 76–90 | `append_to_history`: đọc session, thêm message, giữ tối đa 20 message, ghi lại | Lịch sử có giới hạn (dòng 86–87), prompt không dài vô hạn |
| 128–157 | `/chat` nhận `session_id`, thêm câu hỏi vào lịch sử, gọi LLM, thêm câu trả lời, trả `served_by` | `served_by` (dòng 155) cho thấy instance nào phục vụ |

**Thí nghiệm: 2 instance chạy trên máy (A ở cổng 8011, B ở cổng 8012), cùng một `session_id`:**

```text
################ LẦN 1: KHÔNG có Redis (mỗi instance giữ state trong RAM riêng)
1) → A  'My name is Alice'   served_by=instance-A  storage=in-memory
2) → B  'What is my name?'   served_by=instance-B  storage=in-memory  (cùng session_id)
   history đọc từ A: 2 messages: [user] My name is Alice | [assistant] ...
   history đọc từ B: 2 messages: [user] What is my name? | [assistant] ...      ← cuộc trò chuyện BỊ TÁCH ĐÔI
⚠️  Redis not available — using in-memory store (not scalable!)

################ LẦN 2: CÓ Redis dùng chung
1) → A  'My name is Alice'   served_by=instance-A  storage=redis
2) → B  'What is my name?'   served_by=instance-B  storage=redis  (cùng session_id)
   history đọc từ A: 4 messages: [user] My name is Alice | [assistant] ... | [user] What is my name? | [assistant] ...
   history đọc từ B: 4 messages: (giống hệt)                                    ← cả 2 instance thấy đủ
--- trong Redis có gì:
session:24eafe48-2f9d-46ae-b783-ed95dc7b4c7f  TTL=3599s
```

**Những điểm còn chưa ổn trong bản production (đọc code và chạy thử):**
1. **Lặng lẽ chuyển sang lưu trong RAM** (dòng 42–45). Nếu lúc khởi động Redis chưa sẵn sàng, app không báo lỗi mà tự dùng RAM. Nguy hiểm hơn, ở chế độ này `/health` vẫn báo `"ok"` (dòng 197) và `/ready` vẫn trả 200 (dòng 210 chỉ kiểm tra khi `USE_REDIS`), nên load balancer không biết instance này đang làm vỡ session. Production nên **fail fast** hoặc cho `/ready` trả 503 trong trường hợp này.
2. **`turn` bị đếm dư 1** (dòng 154). Lịch sử được đọc **sau khi** đã thêm câu hỏi hiện tại (dòng 140–144), rồi lại `+ 1`, nên tin đầu tiên báo `turn=2`.
3. **Đọc, sửa, ghi không nguyên tử** (dòng 78–89). Hai request cùng session đến cùng lúc có thể cùng đọc lịch sử cũ, và message của request ghi trước bị request ghi sau đè mất. Cách an toàn hơn là `RPUSH` vào một Redis list, kèm `LTRIM` để giới hạn độ dài.
4. Redis chạy `--maxmemory 128mb --maxmemory-policy allkeys-lru` (`docker-compose.yml:53`): khi đầy bộ nhớ, Redis **tự xoá** những session lâu không dùng. Chấp nhận được với cache, nhưng không ổn nếu session là dữ liệu quan trọng.

### Exercise 5.4: Load balancing (`05-scaling-reliability/production/`)

```bash
cd 05-scaling-reliability/production
touch .env.local                         # env_file bắt buộc (docker-compose.yml:26-27), đã nằm trong .gitignore
docker compose -p k5-day14-scaling up -d --build --scale agent=3
```

```text
NAME                       SERVICE   STATUS                    PORTS
k5-day14-scaling-agent-1   agent     Up 8 seconds (healthy)    8000/tcp
k5-day14-scaling-agent-2   agent     Up 8 seconds (healthy)    8000/tcp
k5-day14-scaling-agent-3   agent     Up 8 seconds (healthy)    8000/tcp
k5-day14-scaling-nginx-1   nginx     Up 7 seconds              0.0.0.0:8080->80/tcp
k5-day14-scaling-redis-1   redis     Up 19 seconds (healthy)   6379/tcp
```

**Kiến trúc:**

```text
                      curl / test_stateless.py
                                │ :8080
                    ┌───────────▼────────────┐
                    │ nginx (round-robin)    │  upstream agent_cluster { server agent:8000; }
                    │ proxy_next_upstream    │  agent lỗi → thử agent khác (tối đa 3 lần)
                    └──┬─────────┬────────┬──┘
           172.21.0.4  │         │ .0.3   │ 172.21.0.5
              ┌────────▼──┐ ┌────▼─────┐ ┌▼─────────┐
              │ agent-1   │ │ agent-2  │ │ agent-3  │   không mở cổng ra host, mỗi agent ≤ 0.5 CPU / 256 MB
              └────────┬──┘ └────┬─────┘ └┬─────────┘
                       └─────────┼────────┘
                          ┌──────▼──────┐
                          │ redis:7     │   session:<id> (TTL 1h) — STATE DUY NHẤT nằm ở đây
                          └─────────────┘
```

Các dòng cấu hình liên quan:
- `nginx.conf:7-11`: `upstream agent_cluster { server agent:8000; }`. Tên `agent` được DNS của Docker trả về cả 3 IP, và Nginx chia request xoay vòng (round-robin) giữa chúng.
- `nginx.conf:17`: thêm header `X-Served-By` để thấy request đã đi tới instance nào.
- `nginx.conf:23-24`: `proxy_next_upstream error timeout http_503;` và `proxy_next_upstream_tries 3;`. Agent nào lỗi, timeout hoặc trả 503 thì Nginx thử agent khác.
- `docker-compose.yml:28-30`: agent chờ Redis `service_healthy` rồi mới khởi động. `docker-compose.yml:41-46`: `replicas: 3` và giới hạn tài nguyên.

**10 request qua Nginx:**

```text
--- IP của từng agent
agent-1 → 172.21.0.4
agent-2 → 172.21.0.3
agent-3 → 172.21.0.5
Request  1: X-Served-By=172.21.0.4:8000  served_by=instance-8e22da redis
Request  2: X-Served-By=172.21.0.3:8000  served_by=instance-a87061 redis
Request  3: X-Served-By=172.21.0.5:8000  served_by=instance-e8da81 redis
Request  4: X-Served-By=172.21.0.4:8000  served_by=instance-8e22da redis
Request  5: X-Served-By=172.21.0.3:8000  served_by=instance-a87061 redis
Request  6: X-Served-By=172.21.0.5:8000  served_by=instance-e8da81 redis
Request  7: X-Served-By=172.21.0.4:8000  served_by=instance-8e22da redis
Request  8: X-Served-By=172.21.0.3:8000  served_by=instance-a87061 redis
Request  9: X-Served-By=172.21.0.5:8000  served_by=instance-e8da81 redis
Request 10: X-Served-By=172.21.0.4:8000  served_by=instance-8e22da redis

$ docker compose -p k5-day14-scaling logs agent | grep "POST /chat"   (đếm theo container)
   4 agent-1
   3 agent-2
   3 agent-3
```

Nginx chia **xoay vòng đúng thứ tự** agent-1 → agent-2 → agent-3 → agent-1…, được 4/3/3 request.

### Exercise 5.5: Test stateless

```text
$ python test_stateless.py
Session ID: b08fd161-5c68-4112-8f4e-3d1e856b896b

Request 1: [instance-a87061]   Q: What is Docker?
Request 2: [instance-e8da81]   Q: Why do we need containers?
Request 3: [instance-8e22da]   Q: What is Kubernetes?
Request 4: [instance-a87061]   Q: How does load balancing work?
Request 5: [instance-e8da81]   Q: What is Redis used for?
------------------------------------------------------------
Total requests: 5
Instances used: {'instance-e8da81', 'instance-8e22da', 'instance-a87061'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
  [user]: What is Docker?...
  [assistant]: Container là cách đóng gói app để chạy ở mọi nơi. Build once...
  ... (đủ 5 cặp hỏi–đáp)
✅ Session history preserved across all instances via Redis!
```

**Giải thích:** 5 câu hỏi trong **cùng một session** được **cả 3 instance** phục vụ luân phiên, nhưng lịch sử vẫn đủ **10 message** (5 câu hỏi + 5 câu trả lời) theo đúng thứ tự. Instance nào cũng đọc và ghi vào cùng key `session:<id>` trong Redis, không instance nào giữ state riêng. Đó là **stateless**: instance nào trả lời cũng như nhau, nên thêm hay bớt instance tuỳ ý.

**Thử thêm 1: tắt một instance giữa cuộc trò chuyện.** README ghi chú rằng script không tự tắt instance, nên mình làm thủ công:

```text
Turn 1: HTTP 200 served_by=instance-a87061  session=9fd86460-...    ← a87061 chính là agent-2 (172.21.0.3)
--- docker stop k5-day14-scaling-agent-2                             ← tắt CHÍNH instance vừa phục vụ turn 1
Turn 2: HTTP 200 served_by=instance-e8da81
Turn 3: HTTP 200 served_by=instance-8e22da
Turn 4: HTTP 200 served_by=instance-e8da81
Turn 5: HTTP 200 served_by=instance-e8da81
Turn 6: HTTP 200 served_by=instance-8e22da
Turn 7: HTTP 200 served_by=instance-e8da81
--- history: count = 14                                              ← đủ 7 turn × 2, không mất gì
--- nginx log:
[error] connect() failed (113: Host is unreachable) while connecting to upstream ... upstream: "http://172.21.0.3:8000..."
```

Nginx thử gửi vào agent-2 đã tắt, nhận lỗi `connect() failed`, rồi theo `proxy_next_upstream error` (`nginx.conf:23`) **tự chuyển sang agent khác**. Người dùng không thấy lỗi nào. Lịch sử nằm trong Redis nên không mất gì, dù instance giữ turn đầu tiên đã chết.

**Thử thêm 2: Redis chết thì `/health` và `/ready` khác nhau thế nào.**

```text
===== Redis đang chạy
GET /health → {"status":"ok",...,"redis_connected":true}           [HTTP 200]
GET /ready  → {"ready":true,"instance":"instance-8e22da"}          [HTTP 200]
===== docker compose -p k5-day14-scaling stop redis
GET /health → {"status":"degraded",...,"redis_connected":false}    [HTTP 200]   ← process vẫn sống → KHÔNG restart
GET /ready  → {"detail":"Redis not available"}                     [HTTP 503]   ← chưa sẵn sàng phục vụ
POST /chat  → Internal Server Error                                [HTTP 500]
--- sau 20s: agent-1/2/3 vẫn "(healthy)"                            ← Docker healthcheck dùng /health, đúng là không nên restart
===== docker compose -p k5-day14-scaling start redis
GET /ready  → {"ready":true,...}                                    [HTTP 200]   ← tự hồi phục, không cần restart agent
POST /chat  → {..."storage":"redis"}                                [HTTP 200]
```

- **Vì sao `/health` phải trả 200 dù Redis chết?** Agent restart cũng không làm Redis sống lại. Nếu `/health` trả lỗi, platform sẽ restart **cả 3 agent liên tục** mà vô ích, và khi Redis quay lại thì agent lại đang dở khởi động.
- **Vì sao `/ready` phải trả 503?** Để load balancer hoặc platform **tạm ngừng gửi traffic** vào instance chưa phục vụ được.
- Nginx bản open-source trong stack này **không** dùng `/ready` để quyết định gửi traffic, nên `/chat` vẫn được chuyển tới agent và nhận 500. Trên Kubernetes, Cloud Run hay Railway, readiness probe mới thật sự làm việc này.

Đã dọn stack: `docker compose -p k5-day14-scaling down`.

### Checkpoint 5

- **Implement health và readiness:** `/health` (liveness) trả 200 khi process còn sống, có thể kèm `degraded`. `/ready` (readiness) kiểm tra các phụ thuộc như Redis và trả 503 khi chưa phục vụ được.
- **Liveness khác readiness ở đâu?** Liveness hỏi "có cần **restart** không?", readiness hỏi "có nên **gửi traffic** vào không?". Một instance có thể sống mà chưa sẵn sàng: đang khởi động, đang tắt, hoặc mất Redis. Gộp hai thứ làm một thì Redis chết một chút là toàn bộ agent bị restart vô ích.
- **Graceful shutdown:** nhận SIGTERM → ngừng nhận kết nối mới → xử lý xong request đang chạy → dọn dẹp trong `lifespan` → thoát với exit code 0. Uvicorn làm việc này qua `timeout_graceful_shutdown`. Đã kiểm chứng: request đang chạy trả 200, process thoát với exit code 0.
- **Vì sao state trong RAM hỏng khi chạy nhiều instance?** Mỗi instance có RAM riêng. Load balancer chia request xoay vòng, nên request sau của cùng một người dùng thường rơi vào instance khác, và instance đó không biết gì về các request trước. Thí nghiệm đã cho thấy session bị tách đôi (2 message ở A, 2 message ở B). Thêm nữa, restart hay scale down là mất sạch state.
- **Load balancing:** Nginx chia đều (4/3/3), và tự chuyển sang instance khác khi một instance chết (`proxy_next_upstream`).

---

## Part 6: Final Project — output `check_production_ready.py`

Chạy kiểm tra đầy đủ (có Docker) trong `06-lab-complete/`:

```bash
.venv/bin/python 06-lab-complete/check_production_ready.py
```

Kết quả đạt **12/12 tiêu chí (43/43 checks passed)**:
- Docker image `python:3.11-slim` multi-stage, user non-root `agent`: **207 MB** (< 500 MB), `docker stop` thoát êm với **exit code 0 trong 0.7s**.
- Rate limiting với `RATE_LIMIT_PER_MINUTE=5`: trả **429** sau 5 request thành công, giữ nguyên trạng thái 429 sau khi restart agent (state lưu trong Redis).
- Cost guard với `DAILY_BUDGET_USD=0.000001`: trả **402** khi vượt ngân sách; Redis down → `/ready` trả **503**, `/health` vẫn **200**.
- Structured logging: **12 dòng JSON** hợp lệ; Graceful shutdown: SIGTERM khi đang có request → request vẫn trả **200**, process thoát **exit code 0**.

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

---

## AI log

| # | Phần | Hỏi AI gì | AI làm / trả lời gì | Mình tự kiểm tra thế nào |
|---|---|---|---|---|
| 1 | Toàn repo | Dùng Claude Code (Claude Opus 5.5) đọc repo, tóm tắt mục đích, các checkpoint và tiêu chí chấm | Tóm tắt README, RUBRIC, CHECKPOINTS, script chấm `check_production_ready.py` | Đối chiếu tóm tắt với `RUBRIC.md` (tổng 120 điểm, đạt 84) và `CHECKPOINTS.md` (CP0–CP8); đọc lại `check_production_ready.py` để xác nhận 12 tiêu chí |
| 2 | Part 1 | Nhờ Claude Code chạy bản develop và production của Part 1, ghi lại output, soạn câu trả lời Exercise 1.1–1.3 | Chạy các lệnh `curl`, `lsof`, gửi SIGTERM, kiểm tra JSON log; soạn bảng anti-pattern và bảng so sánh. Phát hiện 4 lỗi còn lại trong bản production | Tự đọc lại `develop/app.py` (dòng 17, 18, 34, 51–53) đối chiếu bảng anti-pattern; chạy lại các lệnh `curl` của Part 1 trên máy mình và đối chiếu kết quả |
| 3 | Part 2 | Nhờ Claude Code build và chạy các image và stack Docker của Part 2, đo kích thước, soạn câu trả lời Exercise 2.1–2.4 | Xử lý lỗi `429` của Docker Hub bằng cách kéo image qua `mirror.gcr.io`. Build `my-agent:develop` (1.17 GB) và `my-agent:advanced` (188 MB). Thử layer cache (39s → 6s), so sánh exec form với shell form (`docker stop` 0.9s/exit 0 so với 10.4s/exit 137). Chạy compose 4 service, test qua nginx, vẽ sơ đồ | Chạy lại `docker images my-agent` để đối chiếu số đo (1.17 GB và 188 MB); đọc lại `02-docker/production/Dockerfile` và `docker-compose.yml` đối chiếu sơ đồ kiến trúc |
| 4 | Part 4 | Nhờ Claude Code chạy bản develop và production của Part 4, test API key, JWT, rate limit, cost guard và soạn câu trả lời Exercise 4.1–4.4 | Chạy `curl -i` cho các trường hợp 401/403/200/429. Thử rotate key và trường hợp quên đặt key, giải mã payload JWT, thử sửa token (403) và tự ký token bằng secret mặc định (200). Gọi class `CostGuard` với budget nhỏ để thấy 402/503. Đề xuất cost guard dùng Redis với `INCRBYFLOAT` | Chạy lại vòng lặp 20 request của Exercise 4.3 và thấy 429 ở request thứ 10; đọc lại `rate_limiter.py` và `cost_guard.py`; che token trước khi dán vào bài |
| 5 | Part 5 | Nhờ Claude Code chạy bản develop và stack 3 instance của Part 5, kiểm tra health/ready, graceful shutdown, stateless, load balancing, soạn câu trả lời Exercise 5.1–5.5 | Đo graceful shutdown bằng script (request đang chạy trả 200, exit code 0). Phát hiện `time.sleep` trong `async def` làm đứng event loop (3 request cùng lúc mất 9.1s, `/health` chờ 2.9s). So sánh 2 instance không có và có Redis. Đo round-robin 4/3/3. Tắt agent-2 giữa hội thoại (vẫn đủ 14 message). Tắt Redis (`/health` 200 degraded, `/ready` 503) | Chạy lại `python test_stateless.py` (5 request đi qua nhiều instance, history đủ 10 message); đọc lại `05-scaling-reliability/production/app.py` và `nginx.conf` |
| 6 | Part 6 & Part 3 (CP5–CP6) | Kiểm tra `06-lab-complete/` bằng `check_production_ready.py`, cập nhật kết quả CP5 và phần chuẩn bị CP6 (so sánh `railway.toml`/`render.yaml`, phân tích Cloud Run `cloudbuild.yaml`/`service.yaml`) | Chạy full `check_production_ready.py` đạt `PASS 12/12` (43/43 checks, image 207 MB, `docker stop` 0.7s). Điền output Checklist Deliverable và phần so sánh Railway/Render + Cloud Run vào `MISSION_ANSWERS.md` | Chạy lại `python check_production_ready.py` đầy đủ và thấy `PASS 12/12`; đọc lại từng file trong `06-lab-complete/app/` để giải thích được từng dòng. Đã tự deploy lên Railway, tạo Redis, đặt biến môi trường và chạy 4 lệnh curl của CP6 (ảnh `screenshots/test.png`) |
| 7 | Part 7 Bước 1 (CP7) | Nhờ Claude Code chạy agent v1/v2, load test 4 mức concurrency, so sánh `MOCK_SLOW_RATE`, eval v1/v2, sửa `KNOWLEDGE_BASE`, soạn `BENCHMARK_REPORT.md` mục 1–3 | Chạy `load_test.py` và `run_eval.py` với `--out`, thêm 2 entry (`jwt`, `hpa`) vào `KNOWLEDGE_BASE` để v2 đạt 23/23 không regression, kiểm tra quality gate (v1 so với baseline v2 cho exit code 1), điền bảng từ các file JSON | Đối chiếu từng số trong báo cáo với `reports/*.json`; không sửa `golden_dataset.jsonl` (`git diff` trống); lệnh eval cuối in `Quality gate ... ✅ PASS` |
| 8 | Part 7 Bước 2 (CP8) | Nhờ Claude Code bật stack Docker Compose (Prometheus, Grafana, Jaeger, Locust), chạy Locust headless 1 và 3 instance, tạo lỗi cố ý, lấy thời gian alert firing, tìm trace chậm/lỗi và log cùng `trace_id` | Sửa `production/Dockerfile` (thêm `ENV PYTHONUSERBASE=/home/agent/.local` vì agent lỗi `No module named 'uvicorn'`), lấy số liệu từ API Prometheus/Jaeger, điền `BENCHMARK_REPORT.md` mục 4–6 | Tự chụp 4 ảnh Part 7 (`screenshots/`), gặp và xử lý lỗi `AGENT_API_KEY` trong shell ghi đè `.env`; đối chiếu `trace_id` và `SpanID` trong ảnh với log; số trong báo cáo khớp `benchmark-results/*.csv` |

Lưu ý: toàn bộ code Part 6 (`06-lab-complete/app/`, `Dockerfile`, `docker-compose.yml`, `railway.toml`, `render.yaml`) do AI viết, mình đọc lại, chạy `check_production_ready.py` và tự deploy. Mọi số đo trong bài lấy từ lệnh đã chạy, không do AI bịa.
