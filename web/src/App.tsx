import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";

type SystemInfo = {
  name: string;
  version: string;
  ready: boolean;
  features: { ocr: boolean; ai: boolean };
};

type Item = {
  id: number;
  item_key: string;
  source_type: "file" | "url";
  source_uri: string | null;
  original_filename: string;
  media_type: string | null;
  size_bytes: number;
  sha256: string;
  title: string | null;
  status: string;
  created_at: string;
  processing: Processing | null;
  tags: string[];
  text_preview: string | null;
  item_path: string;
  original_path: string;
  qa_status: "passed" | "warning" | "failed" | null;
  qa_report_path: string | null;
};

type Processing = {
  status: "queued" | "running" | "succeeded" | "failed";
  stage: string | null;
  progress_current: number | null;
  progress_total: number | null;
  method: string | null;
  page_count: number | null;
  text_chars: number | null;
  error_message: string | null;
};

type UploadStatus = "waiting" | "uploading" | "success" | "failed" | "stopped";

type UploadTask = {
  id: string;
  file: File;
  progress: number;
  status: UploadStatus;
  error?: string;
};

const uploadStatusText: Record<UploadStatus, string> = {
  waiting: "等待",
  uploading: "上传中",
  success: "成功",
  failed: "失败",
  stopped: "已停止",
};

const processingStatusText: Record<string, string> = {
  queued: "排队中",
  running: "处理中",
  succeeded: "处理完成",
  failed: "处理失败",
};

const processingStageText: Record<string, string> = {
  queued: "等待处理",
  preparing: "准备中",
  extracting: "提取正文",
  extracting_text: "提取正文",
  ocr: "OCR 识别",
  tagging: "生成标签",
  finalizing: "整理结果",
  completed: "处理完成",
};

const extractionMethodText: Record<string, string> = {
  text: "原生文本",
  native: "原生提取",
  plain_text: "纯文本",
  pdf_text: "PDF 文本层",
  ocr: "OCR 识别",
  hybrid: "原生文本 + OCR",
};

const qaStatusText: Record<string, string> = {
  passed: "QA 通过",
  warning: "QA 有警告",
  failed: "QA 未通过",
};

function qaStatus(status: Item["qa_status"]) {
  return status ? (qaStatusText[status] ?? status) : "QA 待执行";
}

function processingStatus(processing: Processing | null) {
  if (!processing) return "尚未处理";
  return processingStatusText[processing.status] ?? processing.status;
}

function processingStage(processing: Processing) {
  if (!processing.stage) return null;
  return processingStageText[processing.stage] ?? processing.stage;
}

function processingProgress(processing: Processing) {
  const { progress_current: current, progress_total: total } = processing;
  if (current == null && total == null) return null;
  if (current != null && total != null) return `${current} / ${total}`;
  return String(current ?? total);
}

function extractionMethod(method: string | null) {
  if (!method) return "—";
  return extractionMethodText[method] ?? method;
}

function uploadFile(file: File, title: string, onProgress: (progress: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/v1/items/upload");
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    });
    request.addEventListener("load", () => {
      if (request.status >= 200 && request.status < 300) {
        onProgress(100);
        resolve();
        return;
      }
      let detail = "上传失败";
      try {
        detail = JSON.parse(request.responseText).detail || detail;
      } catch {
        // 非 JSON 错误响应使用默认消息。
      }
      reject(new Error(detail));
    });
    request.addEventListener("error", () => reject(new Error("网络错误，上传失败")));
    request.addEventListener("abort", () => reject(new Error("上传已取消")));
    const data = new FormData();
    data.append("file", file);
    if (title) data.append("title", title);
    request.send(data);
  });
}

export function App() {
  const [system, setSystem] = useState<SystemInfo | null>(null);
  const [error, setError] = useState(false);
  const [items, setItems] = useState<Item[]>([]);
  const [selected, setSelected] = useState<Item | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const [documentText, setDocumentText] = useState<string | null>(null);
  const [fullText, setFullText] = useState<string | null>(null);
  const [loadingText, setLoadingText] = useState(false);
  const [loadingDocument, setLoadingDocument] = useState(false);
  const [contentView, setContentView] = useState<"document" | "original">("document");
  const [uploadQueue, setUploadQueue] = useState<UploadTask[]>([]);
  const stopRequested = useRef(false);

  const loadItems = async () => {
    const response = await fetch("/api/v1/items");
    if (!response.ok) throw new Error("无法载入 Inbox");
    const data = (await response.json()) as { items?: Item[] };
    const nextItems = Array.isArray(data.items) ? data.items : [];
    setItems(nextItems);
    setSelected((current) => {
      if (!current) return null;
      return nextItems.find((item) => item.id === current.id) ?? current;
    });
  };

  useEffect(() => {
    fetch("/api/v1/system/info")
      .then((response) => {
        if (!response.ok) throw new Error("API unavailable");
        return response.json() as Promise<SystemInfo>;
      })
      .then(setSystem)
      .catch(() => setError(true));
    loadItems().catch(() => setError(true));
  }, []);

  const hasActiveProcessing = items.some(
    (item) => item.processing?.status === "queued" || item.processing?.status === "running",
  );

  useEffect(() => {
    if (!hasActiveProcessing) return;
    const timer = window.setInterval(() => {
      loadItems().catch(() => setError(true));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [hasActiveProcessing]);

  function selectFiles(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    if (!files.length) return;
    setUploadQueue((queue) => [
      ...queue.filter((task) => task.status === "waiting"),
      ...files.map((file, index) => ({
        id: `${Date.now()}-${index}-${file.name}`,
        file,
        progress: 0,
        status: "waiting" as const,
      })),
    ]);
    event.target.value = "";
    setMessage("");
  }

  function moveUpload(id: string, direction: -1 | 1) {
    setUploadQueue((queue) => {
      const index = queue.findIndex((task) => task.id === id);
      const target = index + direction;
      if (
        index < 0 ||
        target < 0 ||
        target >= queue.length ||
        queue[index].status !== "waiting" ||
        queue[target].status !== "waiting"
      ) {
        return queue;
      }
      const next = [...queue];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }

  function removeUpload(id: string) {
    setUploadQueue((queue) =>
      queue.filter((task) => task.id !== id || task.status !== "waiting"),
    );
  }

  function updateUpload(id: string, patch: Partial<UploadTask>) {
    setUploadQueue((queue) =>
      queue.map((task) => (task.id === id ? { ...task, ...patch } : task)),
    );
  }

  function stopPendingUploads() {
    stopRequested.current = true;
    setUploadQueue((queue) =>
      queue.map((task) =>
        task.status === "waiting" ? { ...task, status: "stopped" } : task,
      ),
    );
    setMessage("已停止所有未开始的上传；当前文件将继续完成。");
  }

  async function submitUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const pendingTasks = uploadQueue.filter((task) => task.status === "waiting");
    if (!pendingTasks.length) return;
    setBusy(true);
    setMessage("");
    stopRequested.current = false;
    const titleInput = event.currentTarget.elements.namedItem("title") as HTMLInputElement;
    let successCount = 0;
    let failedCount = 0;

    for (const task of pendingTasks) {
      if (stopRequested.current) break;
      updateUpload(task.id, { status: "uploading", progress: 0, error: undefined });
      try {
        await uploadFile(task.file, titleInput.value.trim(), (progress) => {
          updateUpload(task.id, { progress });
        });
        successCount += 1;
        updateUpload(task.id, { status: "success", progress: 100 });
      } catch (reason) {
        failedCount += 1;
        updateUpload(task.id, {
          status: "failed",
          error: reason instanceof Error ? reason.message : "上传失败",
        });
      }
    }

    try {
      await loadItems();
      if (!stopRequested.current) {
        setMessage(`队列处理完成：成功 ${successCount} 个，失败 ${failedCount} 个。`);
      }
    } catch {
      setMessage("上传已结束，但 Inbox 刷新失败。");
    } finally {
      setBusy(false);
    }
  }

  async function submitUrl(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const response = await fetch("/api/v1/items/url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: data.get("url"), title: data.get("title") || null }),
      });
      if (!response.ok) throw new Error("网址格式无效或记录失败");
      form.reset();
      setMessage("网址已记录；当前版本不会联网抓取内容。");
      await loadItems();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "记录失败");
    } finally {
      setBusy(false);
    }
  }

  async function openItem(id: number) {
    const response = await fetch(`/api/v1/items/${id}`);
    if (response.ok) {
      setDocumentText(null);
      setFullText(null);
      setContentView("document");
      setSelected((await response.json()) as Item);
      setLoadingDocument(true);
      try {
        const documentResponse = await fetch(`/api/v1/items/${id}/document`);
        if (!documentResponse.ok) throw new Error("无法读取标准 Markdown");
        setDocumentText(await documentResponse.text());
      } catch (reason) {
        setMessage(reason instanceof Error ? reason.message : "无法读取标准 Markdown");
      } finally {
        setLoadingDocument(false);
      }
    }
  }

  async function loadFullText(id: number) {
    setLoadingText(true);
    try {
      const response = await fetch(`/api/v1/items/${id}/text`);
      if (!response.ok) throw new Error("无法读取完整文字");
      setFullText(await response.text());
      setContentView("original");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "无法读取完整文字");
    } finally {
      setLoadingText(false);
    }
  }

  async function retryProcessing(id: number) {
    setRetryingId(id);
    setMessage("");
    try {
      const response = await fetch(`/api/v1/items/${id}/processing/retry`, {
        method: "POST",
      });
      if (!response.ok) throw new Error("重试处理失败");
      await loadItems();
      await openItem(id);
      setMessage("已重新加入处理队列。");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "重试处理失败");
    } finally {
      setRetryingId(null);
    }
  }

  return (
    <main>
      <header>
        <p className="eyebrow">LOCAL · ORIGINAL FIRST</p>
        <h1>Personal Archive</h1>
        <p className="lead">你的资料，保存在你自己的设备上。</p>
      </header>
      <section className="status-card" aria-live="polite">
        <span className={`dot ${system?.ready ? "ok" : ""}`} />
        <div>
          <strong>
            {error ? "API 未连接" : system?.ready ? "系统已就绪" : "正在检查系统"}
          </strong>
          <p>
            {system
              ? `版本 ${system.version} · ${system.features.ocr ? "离线 OCR 已启用" : "OCR 尚未启用"} · AI 尚未启用`
              : "正在连接本地服务…"}
          </p>
        </div>
      </section>

      <section className="capture-grid" aria-label="新增归档">
        <form className="capture-card" onSubmit={submitUpload}>
          <span className="step">文件</span>
          <h2>保留原件</h2>
          <label>
            选择文件
            <input
              aria-label="选择文件"
              type="file"
              multiple
              disabled={busy}
              onChange={selectFiles}
            />
          </label>
          <p className="notice">可混合选择多种文件；单个文件最大 10 GB。</p>
          <label>
            统一标题（可选）
            <input name="title" type="text" maxLength={300} disabled={busy} />
          </label>
          {uploadQueue.length > 0 && (
            <ol className="upload-queue" aria-label="上传队列">
              {uploadQueue.map((task, index) => (
                <li key={task.id} className={`upload-item ${task.status}`}>
                  <div className="upload-summary">
                    <span className="queue-index">{index + 1}</span>
                    <span className="upload-name">
                      <strong>{task.file.name}</strong>
                      <small>{task.file.type || "未知类型"}</small>
                    </span>
                    <span className="upload-status">{uploadStatusText[task.status]}</span>
                  </div>
                  <div className="progress-track" aria-label={`${task.file.name} 上传进度`}>
                    <span style={{ width: `${task.progress}%` }} />
                  </div>
                  {task.error && <p className="upload-error">{task.error}</p>}
                  {task.status === "waiting" && !busy && (
                    <div className="queue-actions">
                      <button
                        type="button"
                        aria-label={`上移 ${task.file.name}`}
                        disabled={index === 0}
                        onClick={() => moveUpload(task.id, -1)}
                      >
                        上移
                      </button>
                      <button
                        type="button"
                        aria-label={`下移 ${task.file.name}`}
                        disabled={index === uploadQueue.length - 1}
                        onClick={() => moveUpload(task.id, 1)}
                      >
                        下移
                      </button>
                      <button
                        type="button"
                        aria-label={`移除 ${task.file.name}`}
                        onClick={() => removeUpload(task.id)}
                      >
                        移除
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ol>
          )}
          <div className="upload-controls">
            <button
              type="submit"
              disabled={busy || !uploadQueue.some((task) => task.status === "waiting")}
            >
              开始上传
            </button>
            {busy && (
              <button type="button" className="secondary" onClick={stopPendingUploads}>
                停止未开始任务
              </button>
            )}
          </div>
        </form>

        <form className="capture-card" onSubmit={submitUrl}>
          <span className="step">网址</span>
          <h2>记录链接</h2>
          <label>
            URL
            <input name="url" type="url" placeholder="https://example.com" required />
          </label>
          <label>
            标题（可选）
            <input name="title" type="text" maxLength={300} />
          </label>
          <button disabled={busy}>记录网址</button>
          <p className="notice">仅保存网址，不会联网抓取网页内容。</p>
        </form>
      </section>

      {message && <p className="flash" role="status">{message}</p>}

      <section className="inbox">
        <div className="section-heading">
          <div><span className="step">INBOX</span><h2>最近归档</h2></div>
          <span>{items.length} 项</span>
        </div>
        {items.length === 0 ? (
          <p className="empty">尚无内容。上传文件或记录一个网址开始归档。</p>
        ) : (
          <ul className="item-list">
            {items.map((item) => (
              <li key={item.id}>
                <button className="item-row" onClick={() => openItem(item.id)}>
                  <span className="type">{item.source_type === "file" ? "FILE" : "URL"}</span>
                  <span className="item-main">
                    <strong>{item.title || item.original_filename}</strong>
                    <small>{item.original_filename}</small>
                    {item.tags?.length > 0 && (
                      <span className="tags" aria-label="标签">
                        {item.tags.map((tag) => <span className="tag" key={tag}>{tag}</span>)}
                      </span>
                    )}
                  </span>
                  <span className={`processing-summary ${item.processing?.status ?? "none"}`}>
                    <strong>{processingStatus(item.processing)}</strong>
                    <small className={`qa-status ${item.qa_status ?? "pending"}`}>
                      {qaStatus(item.qa_status)}
                    </small>
                    {item.processing && processingStage(item.processing) && (
                      <small>{processingStage(item.processing)}</small>
                    )}
                    {item.processing && processingProgress(item.processing) && (
                      <small className="processing-progress">
                        进度 {processingProgress(item.processing)}
                      </small>
                    )}
                  </span>
                  <time>{new Date(item.created_at).toLocaleString()}</time>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected && (
        <div className="modal-backdrop" role="presentation" onClick={() => setSelected(null)}>
          <article className="detail" role="dialog" aria-modal="true" aria-labelledby="detail-title" onClick={(event) => event.stopPropagation()}>
            <button className="close" aria-label="关闭详情" onClick={() => setSelected(null)}>×</button>
            <span className="step">{selected.source_type}</span>
            <h2 id="detail-title">{selected.title}</h2>
            {selected.source_type === "url" && <p className="notice">此条目仅记录网址，未联网抓取内容。</p>}
            <dl>
              <dt>处理状态</dt><dd>{processingStatus(selected.processing)}</dd>
              {selected.processing?.stage && <><dt>处理阶段</dt><dd>{processingStage(selected.processing)}</dd></>}
              {selected.processing && processingProgress(selected.processing) && (
                <><dt>处理进度</dt><dd>{processingProgress(selected.processing)}</dd></>
              )}
              <dt>提取方式</dt><dd>{extractionMethod(selected.processing?.method ?? null)}</dd>
              <dt>页数</dt><dd>{selected.processing?.page_count ?? "—"}</dd>
              <dt>字数</dt><dd>{selected.processing?.text_chars?.toLocaleString() ?? "—"}</dd>
              <dt>QA 状态</dt><dd>{qaStatus(selected.qa_status)}</dd>
              <dt>条目路径</dt><dd>{selected.item_path}</dd>
              <dt>标签</dt>
              <dd>
                {selected.tags?.length > 0
                  ? <span className="tags">{selected.tags.map((tag) => <span className="tag" key={tag}>{tag}</span>)}</span>
                  : "—"}
              </dd>
              <dt>原件</dt><dd>{selected.original_filename}</dd>
              <dt>大小</dt><dd>{selected.size_bytes} bytes</dd>
              <dt>SHA-256</dt><dd className="hash">{selected.sha256}</dd>
              {selected.source_uri && <><dt>网址</dt><dd><a href={selected.source_uri} target="_blank" rel="noreferrer">{selected.source_uri}</a></dd></>}
              <dt>归档时间</dt><dd>{new Date(selected.created_at).toLocaleString()}</dd>
            </dl>
            <section className="text-preview" aria-labelledby="preview-title">
              <div className="preview-heading">
                <h3 id="preview-title">
                  {contentView === "document" ? "标准 Markdown" : "原始正文"}
                </h3>
                <div className="preview-actions">
                  {contentView === "original" && (
                    <button type="button" className="secondary" onClick={() => setContentView("document")}>
                      查看标准 Markdown
                    </button>
                  )}
                  {selected.processing?.status === "succeeded" && selected.text_preview && contentView === "document" && (
                    <button type="button" className="secondary" disabled={loadingText} onClick={() => loadFullText(selected.id)}>
                      {loadingText ? "正在读取…" : "查看原始正文"}
                    </button>
                  )}
                </div>
              </div>
              {contentView === "document" ? (
                documentText
                  ? <pre>{documentText}</pre>
                  : <p className="empty-preview">{loadingDocument ? "正在读取标准 Markdown…" : "暂无标准 Markdown"}</p>
              ) : (
                fullText
                  ? <pre>{fullText}</pre>
                  : <p className="empty-preview">暂无原始正文</p>
              )}
            </section>
            {selected.processing?.status === "failed" && (
              <section className="processing-error" role="alert">
                <strong>处理失败</strong>
                {selected.processing.error_message && <p>{selected.processing.error_message}</p>}
                <button
                  type="button"
                  disabled={retryingId === selected.id}
                  onClick={() => retryProcessing(selected.id)}
                >
                  {retryingId === selected.id ? "正在重试…" : "重试处理"}
                </button>
              </section>
            )}
          </article>
        </div>
      )}
    </main>
  );
}
