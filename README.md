# Personal Archive

本地优先的个人资料归档系统。MVP 0.3.3 支持安全上传、混合类型多文件队列、PDF 版面提取、JPG/PNG 离线 OCR、统一 Markdown、自动标签、处理后 QA、URL 记录、Inbox 和条目详情。坚持 **Original First**：原件字节永不改写。

URL 在此版本中只记录地址，**不会联网抓取网页内容**。当前也不提供删除能力。

## 组成

- `web/`：React + TypeScript + Vite Web
- `backend/app/`：FastAPI API
- `backend/worker/`：独立后台 Worker 进程
- `backend/migrations/`：SQLite 的 Alembic 迁移
- `runtime/data/`：运行元数据与 SQLite（被 Git 忽略）
- `archive/`：原始归档文件（被 Git 忽略）

数据库与归档目录故意分离，便于分别备份、迁移或将归档目录挂载到 NAS。

每个条目位于 `archive/YYYY-MM-DD_HHMM_安全标题_UUID前8位/`（时分当前按 UTC 生成，见交接文档待办），目录可独立搬运：

```text
YYYY-MM-DD_HHMM_安全标题_UUID前8位/
├── 01_original/
│   └── <原文件名>     # URL 条目为 url.txt
├── 02_ocr/            # 可选，仅实际使用 OCR 时生成
│   └── ocr.txt        # 仅在实际使用 OCR 时生成
├── 03_metadata/
│   ├── metadata.json  # 标准元数据、状态与派生路径
│   ├── processing.json
│   ├── pdf-analysis.json / image-analysis.json # 按文件类型生成
│   ├── qa-report.json # 哈希、页数、重复/空页、乱码和结构检查
│   └── legacy/        # 旧版兼容文件（包括识别原始正文）
└── 99_document/
    ├── document.md    # 标准 Markdown
    └── assets/        # PDF 内嵌图片与扫描/复杂矢量页快照
```

文件条目的摘要按上传的原始字节计算，URL 条目按 `url.txt` 的 UTF-8 字节计算。上传文件名和目录标题会被规整为 Windows 安全名称，默认单文件上限为 10 GiB，可用 `PA_MAX_UPLOAD_BYTES` 调整。启动时会幂等迁移旧布局并同步数据库路径；若某条目原件缺失，会按数据库 SHA-256 从其他条目的同内容原件复制恢复。

PDF 由 PyMuPDF 逐页处理：按坐标排序文字，普通表格转 Markdown，内嵌图片保存到 `99_document/assets` 并在正文引用；扫描页和复杂矢量页保存页面快照后离线 OCR。JPG/PNG 会在 Markdown 引用原图，并把 OCR、尺寸、宽高比、方向、主色和“文字型/视觉型”启发式判断写入 `image-analysis.json`。MVP 默认没有视觉 AI，`VisionProvider` 为禁用实现，明确不猜测图片语义。

处理成功后自动执行 QA。`passed` 表示全部通过，`warning` 表示发现重复页、空页或疑似乱码，`failed` 表示哈希、页数、目录结构、Markdown 图片引用或图片可读性不一致。状态通过条目 API 的 `qa_status` 返回，并在 Inbox 与详情页显示。

## Docker Compose 启动

要求 Docker Compose v2。

Windows 用户可以直接双击 `启动MVP.bat`，停止时双击 `停止MVP.bat`。第一次体验请先阅读 `MVP测试说明.md`。

```bash
cp .env.example .env
docker compose up --build
```

访问：

- Web：<http://localhost:3000>
- API 文档：<http://localhost:8000/api/docs>
- 存活检查：<http://localhost:8000/api/v1/health/live>
- 就绪检查：<http://localhost:8000/api/v1/health/ready>
- 系统信息：<http://localhost:8000/api/v1/system/info>
- 条目列表：<http://localhost:8000/api/v1/items>

Compose 端口默认只绑定 `127.0.0.1`。如需局域网访问，请在理解安全影响后显式修改 `compose.yaml`。

## 本地开发

### API

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy ..\.env.example .env
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Worker

在已安装后端依赖且完成迁移的另一个终端中运行：

```bash
cd backend
.venv\Scripts\python -m worker.main
```

Worker 使用 SQLite 持久队列依次处理 PDF 和图片；意外关闭后，下次启动会自动恢复未完成任务。

### Web

```bash
cd web
npm install
npm run dev
```

Vite 开发服务器会把 `/api` 代理到 `127.0.0.1:8000`。

## MVP 0.3.3 API

- `POST /api/v1/items/upload`：`multipart/form-data`，字段 `file`（必填）、`title`（可选）
- `POST /api/v1/items/url`：JSON，字段 `url`（仅 HTTP/HTTPS）、`title`（可选）
- `GET /api/v1/items?limit=50&offset=0`：按最新优先列出 Inbox
- `GET /api/v1/items/{id}`：读取条目详情
- `GET /api/v1/items/{id}/document`：读取标准 Markdown
- `GET /api/v1/items/{id}/text`：读取识别全文
- `POST /api/v1/items/{id}/processing/retry`：重新排队处理任务（失败或已完成的 PDF/图片均可重新处理；排队或运行中的任务会返回 409）

上传同一原件（SHA-256 与大小相同）时不会新建条目：系统复用既有条目与目录，原件已存在则不覆盖，并将支持的处理任务重新排队。

URL 创建响应的 `notice` 以及条目的 `status=recorded_not_fetched` 会明确说明未抓取内容。

## 测试与检查

```bash
cd backend
pytest
alembic upgrade head
alembic check

cd ..\web
npm test
npm run check
npm run build

cd ..
docker compose config
```

## API 响应示例

```json
GET /api/v1/health/live
{"status":"alive"}
```

```json
GET /api/v1/health/ready
{"status":"ready","database":"ok","archive":"ok"}
```

`/api/v1/system/info` 返回应用版本、Python/平台信息和组件状态；`ocr` 为 `true`，`ai` 仍为 `false`。

## 明确不在 MVP 0.3 范围内

- AI 摘要、向量化与全文搜索
- MP3/MP4 语音转写
- URL 联网抓取、网页快照
- 删除归档条目或原件
