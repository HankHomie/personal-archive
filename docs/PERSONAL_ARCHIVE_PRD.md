# Personal Archive

## 个人互联网全媒体原始资料归档系统

> Version: 1.0
> Status: Development Specification
> Runtime: Local / Self-hosted
> Source Code: GitHub
> Primary Storage: Local Disk / NAS
> Core Data Format: Markdown + Original Files + Metadata

---

# 1. 项目定义

Personal Archive 是一个**本地运行的个人互联网原始资料归档系统**。

它的核心目标不是做笔记，也不是做 AI 知识库，而是建立一个：

> **属于用户自己的、长期可保存、可迁移、与具体平台和 AI 服务无关的互联网原始资料资产库。**

用户日常浏览互联网时，可以将发现的有价值信息快速保存到系统。

系统负责：

1. 接收 URL / 文件 / 图片 / 视频 / 音频 / PDF 等资料
2. 保存原始资料
3. 自动获取 metadata
4. 自动解析网页
5. 自动 OCR
6. 自动 ASR
7. 自动翻译
8. 自动生成 Markdown
9. 自动建立索引
10. 自动归档到本地磁盘或 NAS
11. 提供全文搜索
12. 提供失败重试
13. 提供完整导出

---

# 2. 最重要的产品原则

## 2.1 Original First

**原始资料永远是最高优先级。**

任何 AI、OCR、ASR、翻译、摘要、分类等处理，都属于 Original 的衍生数据。

绝对禁止：

```text
Original
   ↓
AI Processing
   ↓
覆盖 Original
```

正确结构：

```text
Original
   ↓
Derived
   ├── OCR
   ├── Transcript
   ├── Translation
   ├── Markdown
   └── AI Analysis
```

---

# 3. 数据所有权原则

软件只是管理工具。

数据必须属于用户。

即使发生以下情况：

* 软件停止开发
* GitHub 项目消失
* 数据库损坏
* AI 服务停止
* 更换电脑
* 更换 NAS
* 更换操作系统
* 更换 AI 模型
* 更换 Personal Archive 软件

用户仍然能够直接从存储设备中读取自己的资料。

因此：

> **软件不能成为数据的唯一载体。**

---

# 4. GitHub 与本地运行

## 4.1 GitHub 是代码仓库

整个项目源码托管于 GitHub。

GitHub 保存：

```text
Source Code
Documentation
Configuration Templates
Docker Configuration
Migration Scripts
Tests
Release Information
```

GitHub **不是用户资料的主要存储位置**。

---

# 5. 本地运行原则

软件必须在用户自己的设备上运行。

例如：

```text
Windows
macOS
Linux
NAS
```

优先支持：

```text
Docker / Docker Compose
```

用户可以：

```bash
git clone <repository>
cd personal-archive
docker compose up -d
```

然后通过浏览器访问本地 Web UI。

例如：

```text
http://localhost:3000
```

---

# 6. 软件更新机制

软件运行在本地。

GitHub 用于获取最新版本。

更新流程：

```text
GitHub
   ↓
git pull / release update
   ↓
本地软件
   ↓
Migration
   ↓
Restart
```

更新代码时：

**绝对不能删除或覆盖用户 Original 数据。**

数据库升级必须提供 migration。

---

# 7. 更新原则

任何版本升级必须保证：

```text
Application Update
        ↓
Database Migration
        ↓
User Data Preserved
```

禁止：

```text
Update
 ↓
Delete database
 ↓
Rebuild
```

---

# 8. 数据存储架构

推荐：

```text
Application
    │
    ├── Database
    │
    └── Archive Storage
             │
             ├── Original
             ├── Documents
             ├── OCR
             ├── Transcript
             ├── Translation
             └── Metadata
```

数据库和文件存储分离。

---

# 9. 推荐目录

```text
archive/
│
├── 00_Inbox/
│
├── 01_Original/
│   ├── Web/
│   ├── Video/
│   ├── Audio/
│   ├── Image/
│   ├── PDF/
│   └── Other/
│
├── 02_Document/
│
├── 03_Transcript/
│
├── 04_OCR/
│
├── 05_Translation/
│
├── 06_Metadata/
│
└── 99_Export/
```

---

# 10. 单条资料目录

每个 Item 使用唯一 ID。

例如：

```text
20260920-001A7F
```

目录：

```text
20260920-001A7F/
│
├── original/
│   └── video.mp4
│
├── document/
│   ├── document.md
│   └── transcript.md
│
├── ocr/
│
├── translation/
│
├── metadata/
│   └── metadata.json
│
└── preview/
    └── thumbnail.jpg
```

---

# 11. Markdown 是核心标准格式

Markdown 是整个系统的长期标准文档格式。

不要让数据依赖：

* Notion
* Obsidian
* Evernote
* Cubox
* 某个 AI 服务
* 某个数据库
* 某个 SaaS

这些都只能作为上层应用。

---

# 12. 标准 Markdown

每一个 Item 尽可能生成：

```markdown
# Title

## Metadata

- ID:
- Source:
- URL:
- Platform:
- Author:
- Published:
- Captured:
- Language:
- Type:

---

## Original Content

原始内容。

---

## Translation

中文翻译。

---

## Transcript

视频 / 音频转录。

---

## OCR

图片 / PDF OCR 内容。

---

## Attachments

- original/video.mp4
- original/image.jpg
- original/file.pdf
```

根据资料类型动态生成章节。

不需要的章节不要生成。

---

# 13. 支持的资料类型

V1 至少支持：

| 类型         | 原始资料               | Derived               |
| ---------- | ------------------ | --------------------- |
| URL        | URL / HTML         | Markdown              |
| Web        | HTML / Snapshot    | Markdown              |
| PDF        | PDF                | OCR / Markdown        |
| Image      | JPG / PNG / WEBP   | OCR / Markdown        |
| Video      | MP4 / MKV / WEBM   | Transcript / Markdown |
| Audio      | MP3 / M4A / WAV    | Transcript / Markdown |
| Text       | TXT                | Markdown              |
| Screenshot | JPG / PNG          | OCR / Markdown        |
| Office     | DOCX / PPTX / XLSX | Markdown              |

---

# 14. 核心用户流程

用户看到互联网中的有价值内容：

```text
看到内容
   ↓
点击 Share / Save
   ↓
Personal Archive
   ↓
立即显示：
"已保存"
   ↓
后台自动处理
```

用户不需要等待。

---

# 15. Inbox

所有新资料首先进入：

```text
00_Inbox
```

数据库状态：

```text
CAPTURED
PROCESSING
COMPLETED
PARTIAL
FAILED
NEEDS_RETRY
```

---

# 16. URL 保存

用户粘贴：

```text
https://example.com/article
```

系统自动：

1. 获取 URL
2. 获取 Title
3. 获取 Description
4. 获取 Author
5. 获取发布时间
6. 获取封面
7. 获取正文
8. 保存 HTML / Snapshot
9. 转换 Markdown
10. 建立全文索引

---

# 17. 网页处理

网页处理必须尽量去除：

* 广告
* 导航
* 评论区
* 推荐内容
* 无关 UI
* JavaScript UI

保留：

* 标题
* 作者
* 发布时间
* 正文
* 图片
* 视频引用
* 链接
* 原始 URL

---

# 18. 视频处理

视频是核心功能之一。

处理流程：

```text
URL
 ↓
Platform Detection
 ↓
Metadata
 ↓
Download
 ↓
Original Video
 ↓
Extract Audio
 ↓
ASR
 ↓
Transcript
 ↓
Markdown
```

---

# 19. 视频下载

V1 推荐使用：

```text
yt-dlp
```

但必须通过 Adapter / Provider 封装。

不要让业务代码直接依赖 yt-dlp。

结构：

```text
VideoDownloader
       │
       └── YtDlpProvider
```

未来可以替换其他下载方案。

---

# 20. 平台兼容原则

互联网平台经常修改：

* API
* 页面结构
* 下载机制
* 登录机制
* DRM
* 访问规则

因此：

> **平台适配必须模块化。**

不要把平台逻辑散落在系统各处。

---

# 21. 视频下载失败

如果视频无法下载：

不要让整个 Item 失败。

例如：

```text
URL          ✅
Title        ✅
Author       ✅
Thumbnail    ✅
Metadata     ✅
Video        ❌
Transcript   ❌
```

状态：

```text
PARTIAL
```

以后允许重新处理。

---

# 22. ASR

视频 / 音频使用：

```text
Whisper
```

或兼容 Whisper 的 Provider。

支持：

```text
Local Model
API Model
```

接口：

```text
ASRProvider
```

实现：

```text
WhisperProvider
```

未来允许替换其他 ASR。

---

# 23. Transcript

Transcript 必须独立保存。

例如：

```text
transcript.md
```

如果 ASR 能提供时间戳，保留：

```text
00:00:00
内容……

00:00:12
内容……
```

不要只保存 AI 摘要。

---

# 24. OCR

图片、截图、PDF 支持 OCR。

重点语言：

```text
Simplified Chinese
Traditional Chinese
English
Chinese + English Mixed
```

OCR 原始结果必须保存。

---

# 25. 翻译

翻译是 Derived Data。

例如：

```text
original/
    article.html

translation/
    zh-CN.md
```

禁止：

```text
original
 ↓
translation
 ↓
覆盖原文
```

---

# 26. 翻译 Provider

设计：

```text
TranslationProvider
```

例如：

```text
OpenAITranslationProvider
LocalLLMTranslationProvider
```

未来允许替换。

---

# 27. Metadata

每个 Item 至少保存：

```json
{
  "id": "",
  "title": "",
  "source_url": "",
  "source_platform": "",
  "author": "",
  "published_at": "",
  "captured_at": "",
  "language": "",
  "content_type": "",
  "original_file": "",
  "document_file": "",
  "transcript_file": "",
  "ocr_file": "",
  "status": "",
  "hash": ""
}
```

---

# 28. 去重

所有原始文件计算：

```text
SHA-256
```

如果 Hash 相同：

```text
Duplicate
```

默认不重复保存。

URL 去重不能只判断 URL。

因为：

```text
同一个 URL
```

可能在不同时间对应不同内容。

因此应考虑：

```text
URL + Content Hash + Capture Time
```

---

# 29. 搜索

V1 必须支持全文搜索。

搜索范围：

```text
Title
Metadata
Markdown
OCR
Transcript
Translation
```

例如：

```text
搜索："AI Agent"
```

应该可以找到：

* 网页
* PDF
* 图片
* 视频
* 音频

---

# 30. 标签

V1 支持手动 Tag。

例如：

```text
AI
投资
科技
设计
工作
人生
```

V1 不要求 AI 自动分类。

---

# 31. AI 的定位

V1 中：

> AI 是 Processing Provider，而不是产品核心。

AI 可以用于：

```text
OCR
ASR
Translation
```

但不能决定系统的数据结构。

---

# 32. V1 不做 AI 知识库

明确禁止在 V1 强制加入：

```text
RAG
Embedding
Vector Database
Knowledge Graph
AI Summary
AI Classification
AI Agent
Automatic Knowledge Graph
```

这些全部属于 V2+。

---

# 33. 第二阶段

未来：

```text
Original Archive
       ↓
LLM
       ↓
Summarization
       ↓
Classification
       ↓
Deduplication
       ↓
Concept Extraction
       ↓
Knowledge Graph
       ↓
Personal Knowledge Base
```

但：

> 所有 AI 结果都必须是 Derived Data。

---

# 34. 第三阶段

第三阶段不是软件功能。

第三阶段属于用户本人：

```text
Information
   ↓
AI Analysis
   ↓
Principles
   ↓
Human Decision
   ↓
Real Life
```

软件只负责保存和提供资料。

---

# 35. 数据库

V1 推荐：

```text
SQLite
```

主要表：

```text
items
files
tags
item_tags
jobs
sources
processing_logs
```

文件本体不要直接塞进 SQLite。

---

# 36. Backend

推荐：

```text
Python
FastAPI
```

原因：

Python 生态适合：

* OCR
* ASR
* PDF
* Video
* AI
* Text Processing

---

# 37. Frontend

推荐：

```text
React / Next.js
```

要求：

* 简洁
* 快速
* Desktop First
* Mobile Friendly
* 深色模式
* 搜索优先

---

# 38. API

至少提供：

```text
POST   /api/items
GET    /api/items
GET    /api/items/:id
DELETE /api/items/:id

POST   /api/items/:id/process
POST   /api/items/:id/retry

GET    /api/search
GET    /api/tags

POST   /api/upload
```

---

# 39. Browser Extension

需要支持：

```text
Chrome
Edge
Firefox
Safari
```

核心功能：

```text
Save Page
Save URL
Save Selection
```

---

# 40. Mobile Share

优先支持：

```text
iOS Share Sheet
```

用户在：

* Safari
* 微信
* 小红书
* 抖音
* B站
* YouTube
* X
* 其他 App

看到内容后：

```text
Share
 ↓
Personal Archive
```

---

# 41. 第三方平台兼容原则

对于任何平台：

> 不保证永远能够直接下载平台内容。

软件必须做到：

```text
能下载 → 下载 Original

不能下载 → 保存 URL + Metadata + 可获得内容

以后恢复 → Retry
```

不能因为平台限制破坏整个归档系统。

---

# 42. NAS

系统必须允许用户指定：

```text
ARCHIVE_ROOT
```

例如：

```text
/mnt/nas/personal-archive
```

或者：

```text
/Volumes/NAS/PersonalArchive
```

所有资料最终写入：

```text
ARCHIVE_ROOT
```

---

# 43. 本地缓存

可以使用本地 SSD 作为：

```text
Temporary Processing Storage
```

例如：

```text
Local SSD
    ↓
Processing
    ↓
NAS
```

处理完成后可以清理临时文件。

但 Original 写入 NAS 后不得自动删除，除非用户明确配置。

---

# 44. Job Queue

所有耗时操作必须异步。

例如：

```text
Download
OCR
ASR
Translation
Indexing
```

流程：

```text
API
 ↓
Create Job
 ↓
Worker
 ↓
Process
 ↓
Update Status
```

---

# 45. Retry

每个 Job 必须支持：

```text
Retry
```

失败原因必须记录：

```text
error_type
error_message
timestamp
provider
```

---

# 46. 日志

系统必须提供：

```text
Application Log
Processing Log
Download Log
OCR Log
ASR Log
Translation Log
```

用户应该能够看到：

```text
为什么失败
```

而不是只显示：

```text
Error
```

---

# 47. 安全

V1 默认：

```text
Local Only
```

不要求公网暴露。

默认监听：

```text
127.0.0.1
```

如果用户需要局域网访问，再允许配置。

---

# 48. 隐私

用户资料默认：

> 永远不上传第三方服务器。

如果用户主动配置：

```text
OpenAI API
Cloud ASR
Cloud Translation
```

才允许相关 Derived Data 出站。

Original 不得默认上传。

---

# 49. GitHub Repository

建议：

```text
personal-archive/
│
├── apps/
│   ├── web/
│   └── api/
│
├── workers/
│   ├── web/
│   ├── video/
│   ├── audio/
│   ├── ocr/
│   ├── asr/
│   └── translation/
│
├── packages/
│   ├── core/
│   ├── database/
│   ├── storage/
│   ├── providers/
│   └── markdown/
│
├── extensions/
│   ├── chrome/
│   └── safari/
│
├── mobile/
│
├── migrations/
│
├── scripts/
│
├── tests/
│
├── docs/
│
├── docker-compose.yml
├── .env.example
├── README.md
└── LICENSE
```

---

# 50. GitHub Repository 原则

GitHub 中：

可以保存：

```text
Source Code
Tests
Docker
Configuration Template
Documentation
Migration
Scripts
```

禁止提交：

```text
User Original Files
Private Documents
Videos
Photos
API Keys
Passwords
Personal Database
NAS Credentials
```

必须提供：

```text
.gitignore
```

---

# 51. Configuration

提供：

```text
.env.example
```

例如：

```env
ARCHIVE_ROOT=/data/archive

DATABASE_URL=sqlite:///data/app.db

ASR_PROVIDER=whisper
OCR_PROVIDER=tesseract
TRANSLATION_PROVIDER=none

NAS_ENABLED=true

MAX_FILE_SIZE=10GB
```

真实 `.env`：

```text
禁止进入 GitHub
```

---

# 52. Docker

必须支持：

```bash
docker compose up -d
```

停止：

```bash
docker compose down
```

更新：

```bash
git pull
docker compose pull
docker compose up -d
```

如果使用源码构建，则：

```bash
git pull
docker compose build
docker compose up -d
```

具体方案由开发阶段确定。

---

# 53. Migration

数据库每次结构变化必须：

```text
Migration
```

例如：

```text
001_initial.sql
002_add_tags.sql
003_add_jobs.sql
004_add_translation.sql
```

禁止通过删除数据库解决升级问题。

---

# 54. Backup

软件本身至少提供：

```text
Database Backup
Archive Backup
Export
```

推荐最终使用：

```text
Primary NAS
+
External HDD / Secondary NAS
```

形成：

```text
3-2-1 Backup
```

---

# 55. Export

用户可以执行：

```text
Export All
```

生成：

```text
ZIP
```

结构保持：

```text
Original
Document
Transcript
OCR
Translation
Metadata
```

导出的内容必须脱离软件仍然可读。

---

# 56. UI 核心页面

V1：

```text
Dashboard
Inbox
Archive
Search
Item Detail
Jobs
Settings
```

---

# 57. Dashboard

显示：

```text
Total Items
Processing
Failed
Completed
Storage Used
Recent Items
```

不要做复杂数据可视化。

---

# 58. Inbox

显示：

```text
Recently Captured
Processing
Failed
Partial
```

支持：

```text
Retry
Open
Delete
Move
```

---

# 59. Archive

按：

```text
时间
类型
平台
Tag
```

浏览。

---

# 60. Item Detail

必须显示：

```text
Title
Source
URL
Metadata
Original
Markdown
Transcript
OCR
Translation
Attachments
Processing Status
```

---

# 61. 搜索体验

搜索框应该是整个系统的核心 UI。

支持：

```text
关键词
标题
全文
平台
类型
Tag
日期
```

未来再加入：

```text
Semantic Search
```

---

# 62. 删除机制

删除 Original 是高风险操作。

建议：

```text
Soft Delete
```

先进入：

```text
Trash
```

之后再永久删除。

删除时明确提示：

> 删除 Original 后，该资料可能无法恢复。

---

# 63. 原始文件 Hash

每一个 Original：

```text
SHA-256
```

用于：

* 去重
* 完整性检查
* 数据迁移
* Backup Verification

---

# 64. 完整性检查

未来支持：

```text
Verify Archive
```

检查：

```text
Database Record
        ↓
File Exists
        ↓
SHA256 Match
```

如果发现：

```text
Missing
Corrupted
Changed
```

必须提示用户。

---

# 65. 开发阶段

严格采用以下开发顺序：

## Phase 1

项目基础：

```text
Repository
Docker
Backend
Frontend
SQLite
Storage
```

目标：

> 软件能够启动。

---

## Phase 2

基础归档：

```text
Upload
URL
Inbox
Metadata
Original Storage
Markdown
```

目标：

> 可以真正保存资料。

---

## Phase 3

Document Processing：

```text
PDF
Image
OCR
```

目标：

> 图片/PDF 自动转成可搜索资料。

---

## Phase 4

Media Processing：

```text
Video
Audio
yt-dlp
Whisper
Transcript
```

目标：

> 视频/音频自动转成可搜索资料。

---

## Phase 5

Web Processing：

```text
Web Parser
HTML Snapshot
Article Extraction
Markdown
```

---

## Phase 6

Search：

```text
Full Text Search
Filter
Tag
```

---

## Phase 7

NAS：

```text
NAS Storage
Local Cache
Backup
```

---

## Phase 8

Capture：

```text
Browser Extension
iOS Share
```

---

## Phase 9

Reliability：

```text
Retry
Logging
Migration
Backup
Integrity Check
Export
```

---

# 66. V1 Definition of Done

V1 只有满足以下条件才算完成：

### Capture

可以快速保存：

```text
URL
PDF
Image
Video
Audio
File
```

### Storage

可以：

```text
保存 Original
保存 Metadata
保存 Derived
```

### Processing

可以：

```text
OCR
ASR
Markdown
```

### Search

可以搜索：

```text
Original Metadata
Markdown
OCR
Transcript
```

### Reliability

支持：

```text
Retry
Failure Status
Hash
Backup
Export
```

### Deployment

可以：

```text
GitHub
 ↓
Local
 ↓
Docker
 ↓
Run
```

### Update

可以：

```text
GitHub
 ↓
Update
 ↓
Migration
 ↓
Existing User Data Preserved
```

---

# 67. 开发模型必须遵守

开发 AI Agent 在实现过程中：

## 不要一次生成整个系统。

必须采用：

```text
Design
 ↓
Implement
 ↓
Test
 ↓
Run
 ↓
Verify
 ↓
Commit
 ↓
Next Milestone
```

每个 Milestone 都必须可运行。

---

# 68. AI Coding Agent 的工作要求

在开始编码之前，先输出：

1. 技术架构
2. Repository Structure
3. Database Schema
4. API Specification
5. Storage Specification
6. Provider Interfaces
7. Processing Pipeline
8. Docker Architecture
9. Development Milestones
10. Test Strategy

得到确认后再开始编码。

---

# 69. Coding Agent 的核心约束

任何实现都必须遵循：

```text
Data Safety
>
Data Portability
>
Reliability
>
Correctness
>
Automation
>
UI
>
Advanced AI Features
```

---

# 70. 最终产品模型

最终系统：

```text
                         INTERNET
                            │
             ┌──────────────┼──────────────┐
             │              │              │
          Browser         iPhone        Other Apps
             │              │              │
             └──────────────┼──────────────┘
                            ↓
                         CAPTURE
                            ↓
                          INBOX
                            ↓
                    PROCESSING ENGINE
                            │
        ┌───────────────────┼───────────────────┐
        ↓                   ↓                   ↓
       WEB                FILE                MEDIA
        ↓                   ↓                   ↓
     Parser               OCR              Download
                                             ASR
        └───────────────────┼───────────────────┘
                            ↓
                       MARKDOWN
                            ↓
                    PERSONAL ARCHIVE
                            │
             ┌──────────────┼──────────────┐
             ↓              ↓              ↓
         ORIGINAL        DOCUMENT       METADATA
             │              │              │
             └──────────────┼──────────────┘
                            ↓
                           NAS
                            ↓
                         BACKUP
                            ↓
                           LLM
                            ↓
                     ANALYSIS LAYER
                            ↓
                    PERSONAL PRINCIPLES
                            ↓
                       REAL LIFE
```

---

# 71. 最终愿景

Personal Archive 最终应该成为用户自己的：

> **Personal Information Infrastructure**

而不是一个普通的笔记软件。

核心飞轮：

```text
互联网
   ↓
发现信息
   ↓
一键保存
   ↓
原始资料归档
   ↓
标准化 Markdown
   ↓
个人资料库
   ↓
AI 分析
   ↓
知识 / 原则
   ↓
现实生活
   ↓
新的信息
   ↓
再次归档
```

其中最重要的一层始终是：

```text
             ┌─────────────────────┐
             │   PERSONAL ARCHIVE  │
             │                     │
             │      ORIGINAL       │
             │          +          │
             │      MARKDOWN       │
             │          +          │
             │      METADATA       │
             └─────────────────────┘
```

**只要这一层长期可靠，未来使用什么 AI、什么知识库、什么搜索引擎、什么客户端，都可以更换。**

---

# 72. 给开发 Agent 的第一条指令

现在不要直接开始实现所有功能。

首先阅读本文件，并完成：

```text
1. 分析需求
2. 指出技术风险
3. 设计最终架构
4. 设计 Repository
5. 设计 Database Schema
6. 设计 Storage Schema
7. 设计 API
8. 设计 Provider Interface
9. 设计 Processing Pipeline
10. 制定 Phase 1 开发计划
```

**然后只实现：**

> **Phase 1：能够在本地通过 Docker 启动，并完成“文件 / URL → Inbox → Original Storage → Metadata → Markdown”的最小闭环。**

**完成并测试 Phase 1 后，再进入 Phase 2。**

**不要提前实现 V2 的 AI 知识库功能。**

---

# END
