# AGENTS.md｜给接手开发的 AI / 开发者

本文件是开发入口，先读这里，再按顺序读其余文档。

## 1. 必读顺序

1. `docs/PERSONAL_ARCHIVE_PRD.md`：原始产品需求与长期愿景，V1/V2 边界以它为准。
2. `docs/LLM交接文档-完整上下文.md`：历次讨论、用户原话、已交付范围、故障经验、未完成事项，信息最完整。
3. `README.md`：当前实现与运行方式；如与交接文档冲突，以源码实际行为和用户最新确认为准。

## 2. 项目是什么

Personal Archive 是本地优先的个人资料归档系统：保存原件，后台把 PDF、图片等整理成统一 Markdown，长期可迁移、可备份、可换 AI。它不是笔记软件，也不是 AI 知识库。

用户主要阅读每份资料的 `99_document/document.md`，JSON、OCR 草稿、QA 报告都是后台辅助文件。

## 3. 不可违背的红线

1. **Original First**：原件字节永不被覆盖、改写或删除；所有识别结果都是衍生数据。
2. 每份原件计算 SHA-256，用于去重、迁移、备份与完整性校验。
3. 默认本地运行，仅监听 `127.0.0.1`；私人资料默认不发送第三方，云端能力必须用户主动配置。
4. 升级/迁移必须：先备份 → 再执行 → 再核对原件 SHA-256；禁止删库重建。
5. 私人数据绝不入库 Git：`archive/`、`data/`、`backups/`、`.env`、数据库、Token 均已在 `.gitignore` 排除，提交前必须再次核对暂存区。
6. 没有视觉 AI 时，不得猜测纯设计图中的人物、场景、物体或事件。
7. V1 不做 RAG、向量库、知识图谱、强制 AI 摘要/分类（见 PRD 第 32 节）。
8. 优先级：数据安全 > 可迁移 > 可靠性 > 正确性 > 自动化 > UI > 高级 AI。

## 4. 仓库结构

```text
personal-archive/
├── AGENTS.md                 本文件
├── README.md                 实现说明与 API
├── compose.yaml              Docker 方式（仍保留，日常交付以 Windows 独立版为主）
├── 启动MVP.bat / 停止MVP.bat  Docker 一键脚本
├── Windows版使用说明.txt
├── docs/
│   ├── PERSONAL_ARCHIVE_PRD.md
│   └── LLM交接文档-完整上下文.md
├── backend/
│   ├── app/                  FastAPI 后端（main/processing/archive/layout/qa/...）
│   ├── worker/               独立后台处理进程
│   ├── migrations/versions/  Alembic 迁移（当前 0001-0005）
│   ├── tests/                pytest 测试
│   ├── PersonalArchive.spec  PyInstaller 打包配置
│   ├── windows_launcher.py   EXE 入口：单实例锁、迁移闸门、拉起 Worker
│   └── pyproject.toml
└── web/                      React + TypeScript + Vite 前端
```

## 5. 常用命令

```powershell
# 后端测试（在 backend/ 下）
python -m pytest -q

# 数据库迁移
alembic upgrade head
alembic check

# 前端（在 web/ 下）
npm install
npm test
npm run check
npm run build

# Windows 独立包构建（在 backend/ 下，产物在 backend/dist/，不入库）
python -m PyInstaller PersonalArchive.spec --clean --noconfirm
```

## 6. 当前实现状态（截至 2026-11-23）

- 版本号：`0.3.3`（后期去重与时分命名修复未升版本号，不能只靠版本号判断修复内容）。
- 已交付：Windows 独立 EXE、10 GB 内大文件上传、多文件排队、PDF 原生文字+OCR 混合处理、表格转 Markdown、图片离线 OCR 与基础视觉信息、统一 `document.md`、自动 QA、可读目录（`YYYY-MM-DD_HHMM_标题_短ID`）、同 SHA-256 重复上传复用旧条目并重排队。
- 已知待处理：目录时分按 UTC 生成未转北京时间；OCR 的 `antlr4` 依赖靠打包后人工补复制，未纳入可复现构建；备份目录尚未收敛；界面独立“重新处理”按钮未做。
- 未交付：音视频 ASR、网页抓取、翻译、全文搜索、NAS 产品化、完整导出、删除/回收站、浏览器扩展、移动端分享、AI 知识库。

## 7. 工作方式要求

- 中文沟通，先结论后原因，用白话；先确认方案再写代码，小步交付可运行版本。
- 用户不逐页验收长文档，自动 QA 必须由开发者完成并报告证据。
- 每个里程碑：设计 → 实现 → 测试 → 运行 → 验证 → 提交 → 下一里程碑。
- 新功能先补/改测试；涉及存储结构变化必须新增 Alembic 迁移，不得改旧迁移文件。
- Git 提交前运行 `git status` 与 `git ls-files` 复核，确认没有私人数据和构建产物。
- 未经用户明确授权，不要自动删除资料、清理备份或推送发布。
