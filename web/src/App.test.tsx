import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

class MockEventTarget {
  listeners = new Map<string, EventListener[]>();

  addEventListener(type: string, listener: EventListener) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  emit(type: string, event = new Event(type)) {
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }
}

class MockXMLHttpRequest extends MockEventTarget {
  static instances: MockXMLHttpRequest[] = [];
  upload = new MockEventTarget();
  status = 0;
  responseText = "";
  body: Document | XMLHttpRequestBodyInit | null = null;

  constructor() {
    super();
    MockXMLHttpRequest.instances.push(this);
  }

  open() {}

  send(body: Document | XMLHttpRequestBodyInit | null) {
    this.body = body;
  }

  finish(status: number, responseText = "") {
    this.status = status;
    this.responseText = responseText;
    this.emit("load");
  }
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  MockXMLHttpRequest.instances = [];
});

test("renders ready system state", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve(String(input).endsWith("/items")
            ? { items: [], total: 0 }
            : {
                name: "Personal Archive",
                version: "0.1.0",
                ready: true,
                features: { ocr: true, ai: false },
              }),
      }),
    ),
  );

  render(<App />);

  expect(await screen.findByText("系统已就绪")).toBeInTheDocument();
  expect(screen.getByText(/离线 OCR 已启用.*AI 尚未启用/)).toBeInTheDocument();
  expect(screen.getByText("仅保存网址，不会联网抓取网页内容。")).toBeInTheDocument();
  expect(screen.getByText(/尚无内容/)).toBeInTheDocument();
});

test("records a URL and refreshes inbox", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve({ ready: true, version: "0.1.0", features: { ocr: false, ai: false } }) })
    .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve({ items: [], total: 0 }) })
    .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve({ id: 1 }) })
    .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve({ items: [], total: 0 }) });
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);

  const urlInput = screen.getByPlaceholderText("https://example.com");
  fireEvent.change(urlInput, { target: { value: "https://example.com/page" } });
  fireEvent.submit(urlInput.closest("form")!);

  expect(await screen.findByText(/当前版本不会联网抓取内容/)).toBeInTheDocument();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/items/url",
    expect.objectContaining({ method: "POST" }),
  ));
});

test("shows an ordered queue and supports moving and removing files", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve(String(input).endsWith("/items")
            ? { items: [], total: 0 }
            : { ready: true, version: "0.1.0", features: { ocr: false, ai: false } }),
      }),
    ),
  );
  render(<App />);
  await screen.findByText("系统已就绪");

  const files = [
    new File(["photo"], "photo.png", { type: "image/png" }),
    new File(["notes"], "notes.txt", { type: "text/plain" }),
    new File(["data"], "data.csv", { type: "text/csv" }),
  ];
  fireEvent.change(screen.getByLabelText("选择文件"), { target: { files } });

  let rows = within(screen.getByRole("list", { name: "上传队列" })).getAllByRole("listitem");
  expect(rows.map((row) => within(row).getByRole("strong").textContent)).toEqual([
    "photo.png",
    "notes.txt",
    "data.csv",
  ]);

  fireEvent.click(screen.getByRole("button", { name: "上移 notes.txt" }));
  rows = within(screen.getByRole("list", { name: "上传队列" })).getAllByRole("listitem");
  expect(rows.map((row) => row.textContent)).toEqual([
    expect.stringContaining("notes.txt"),
    expect.stringContaining("photo.png"),
    expect.stringContaining("data.csv"),
  ]);

  fireEvent.click(screen.getByRole("button", { name: "移除 photo.png" }));
  expect(screen.queryByText("photo.png")).not.toBeInTheDocument();
  expect(screen.getAllByText("等待")).toHaveLength(2);
});

test("uploads sequentially, reports progress, continues after failure, and refreshes Inbox", async () => {
  const fetchMock = vi.fn((input: RequestInfo | URL) =>
    Promise.resolve({
      ok: true,
      json: () =>
        Promise.resolve(String(input).endsWith("/items")
          ? { items: [], total: 0 }
          : { ready: true, version: "0.1.0", features: { ocr: false, ai: false } }),
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("XMLHttpRequest", MockXMLHttpRequest);
  render(<App />);
  await screen.findByText("系统已就绪");

  fireEvent.change(screen.getByLabelText("选择文件"), {
    target: {
      files: [
        new File(["first"], "first.pdf", { type: "application/pdf" }),
        new File(["second"], "second.mp3", { type: "audio/mpeg" }),
      ],
    },
  });
  fireEvent.click(screen.getByRole("button", { name: "开始上传" }));

  await waitFor(() => expect(MockXMLHttpRequest.instances).toHaveLength(1));
  expect(screen.getByText("上传中")).toBeInTheDocument();
  act(() => {
    const progress = new ProgressEvent("progress", {
      lengthComputable: true,
      loaded: 40,
      total: 100,
    });
    MockXMLHttpRequest.instances[0].upload.emit("progress", progress);
  });
  expect(screen.getByLabelText("first.pdf 上传进度").firstElementChild).toHaveStyle({ width: "40%" });

  act(() => MockXMLHttpRequest.instances[0].finish(422, '{"detail":"不支持此文件"}'));
  await waitFor(() => expect(MockXMLHttpRequest.instances).toHaveLength(2));
  expect(screen.getByText("不支持此文件")).toBeInTheDocument();

  act(() => MockXMLHttpRequest.instances[1].finish(201));
  expect(await screen.findByText("队列处理完成：成功 1 个，失败 1 个。")).toBeInTheDocument();
  expect(screen.getByText("成功")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(3);
});

test("stops tasks that have not started without aborting the active upload", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) =>
      Promise.resolve({
        ok: true,
        json: () =>
          Promise.resolve(String(input).endsWith("/items")
            ? { items: [], total: 0 }
            : { ready: true, version: "0.1.0", features: { ocr: false, ai: false } }),
      }),
    ),
  );
  vi.stubGlobal("XMLHttpRequest", MockXMLHttpRequest);
  render(<App />);
  await screen.findByText("系统已就绪");

  fireEvent.change(screen.getByLabelText("选择文件"), {
    target: {
      files: [
        new File(["one"], "one.txt", { type: "text/plain" }),
        new File(["two"], "two.jpg", { type: "image/jpeg" }),
      ],
    },
  });
  fireEvent.click(screen.getByRole("button", { name: "开始上传" }));
  await waitFor(() => expect(MockXMLHttpRequest.instances).toHaveLength(1));
  fireEvent.click(screen.getByRole("button", { name: "停止未开始任务" }));

  expect(screen.getByText("已停止")).toBeInTheDocument();
  expect(screen.getByText("上传中")).toBeInTheDocument();
  act(() => MockXMLHttpRequest.instances[0].finish(201));
  await waitFor(() => expect(screen.queryByText("上传中")).not.toBeInTheDocument());
  expect(MockXMLHttpRequest.instances).toHaveLength(1);
  expect(screen.getByText(/已停止所有未开始的上传/)).toBeInTheDocument();
});

test("shows Chinese processing state, progress, tags, and extraction details", async () => {
  const item = {
    id: 7,
    item_key: "item-7",
    source_type: "file",
    source_uri: null,
    original_filename: "研究报告.pdf",
    media_type: "application/pdf",
    size_bytes: 2048,
    sha256: "abc123",
    title: "研究报告",
    status: "stored",
    created_at: "2026-09-21T08:00:00Z",
    processing: {
      status: "running",
      stage: "extracting_text",
      progress_current: 3,
      progress_total: 10,
      method: null,
      page_count: null,
      text_chars: null,
      error_message: null,
    },
    tags: ["研究", "PDF"],
    text_preview: null,
    item_path: "2026-09-21_研究报告_12345678",
    original_path: "01_original/研究报告.pdf",
    qa_status: "warning",
    qa_report_path: "03_metadata/qa-report.json",
  };
  const detail = {
    ...item,
    processing: {
      ...item.processing,
      status: "succeeded",
      stage: "finalizing",
      progress_current: 10,
      method: "pdf_text",
      page_count: 10,
      text_chars: 12345,
    },
    text_preview: "这是提取后的正文预览。",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/system/info")) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({ ready: true, version: "0.3.0", features: { ocr: true, ai: false } }),
        });
      }
      if (url.endsWith("/items/7/text")) {
        return Promise.resolve({
          ok: true,
          text: () => Promise.resolve("这是完整文字，长度超过正文预览。"),
        });
      }
      if (url.endsWith("/items/7/document")) {
        return Promise.resolve({
          ok: true,
          text: () => Promise.resolve("# 研究报告\n\n## Metadata\n\n## Original Content"),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(url.endsWith("/items") ? { items: [item], total: 1 } : detail),
      });
    }),
  );

  render(<App />);

  expect(await screen.findByText("处理中")).toBeInTheDocument();
  expect(screen.getByText("提取正文")).toBeInTheDocument();
  expect(screen.getByText("进度 3 / 10")).toBeInTheDocument();
  expect(screen.getByText("QA 有警告")).toBeInTheDocument();
  expect(screen.getByText("研究")).toBeInTheDocument();
  expect(screen.getByText("PDF")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /研究报告/ }));

  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(screen.getByText("PDF 文本层")).toBeInTheDocument();
  expect(screen.getByText("12,345")).toBeInTheDocument();
  expect(within(screen.getByRole("dialog")).getByText("2026-09-21_研究报告_12345678")).toBeInTheDocument();
  expect(await screen.findByText(/# 研究报告/)).toBeInTheDocument();
  expect(screen.getByText("标准 Markdown")).toBeInTheDocument();
  expect(within(screen.getByRole("dialog")).getByText("10")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "查看原始正文" }));
  expect(await screen.findByText("这是完整文字，长度超过正文预览。")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "查看标准 Markdown" })).toBeInTheDocument();
});

test("retries failed processing with the retry endpoint", async () => {
  const failedItem = {
    id: 9,
    item_key: "item-9",
    source_type: "file",
    source_uri: null,
    original_filename: "scan.pdf",
    media_type: "application/pdf",
    size_bytes: 1024,
    sha256: "def456",
    title: "扫描件",
    status: "stored",
    created_at: "2026-09-21T08:00:00Z",
    processing: {
      status: "failed",
      stage: "ocr",
      progress_current: 2,
      progress_total: 8,
      method: "ocr",
      page_count: 8,
      text_chars: null,
      error_message: "OCR 引擎不可用",
    },
    tags: [],
    text_preview: null,
  };
  const queuedItem = {
    ...failedItem,
    processing: {
      ...failedItem.processing,
      status: "queued",
      stage: "queued",
      progress_current: 0,
      error_message: null,
    },
  };
  let retried = false;
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/system/info")) {
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ ready: true, version: "0.3.0", features: { ocr: true, ai: false } }),
      });
    }
    if (url.endsWith("/processing/retry") && init?.method === "POST") {
      retried = true;
      return Promise.resolve({ ok: true, json: () => Promise.resolve(queuedItem) });
    }
    if (url.endsWith("/items/9/document")) {
      return Promise.resolve({
        ok: true,
        text: () => Promise.resolve("# 扫描件\n\n## Metadata"),
      });
    }
    const current = retried ? queuedItem : failedItem;
    return Promise.resolve({
      ok: true,
      json: () => Promise.resolve(url.endsWith("/items") ? { items: [current], total: 1 } : current),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);

  fireEvent.click(await screen.findByRole("button", { name: /扫描件/ }));
  expect(await screen.findByText("OCR 引擎不可用")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "重试处理" }));

  expect(await screen.findByText("已重新加入处理队列。")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/items/9/processing/retry",
    { method: "POST" },
  );
  expect(within(screen.getByRole("dialog")).getByText("排队中")).toBeInTheDocument();
});

test("polls the Inbox while processing is queued or running", async () => {
  vi.useFakeTimers();
  let itemRequests = 0;
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/system/info")) {
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ ready: true, version: "0.3.0", features: { ocr: true, ai: false } }),
      });
    }
    itemRequests += 1;
    return Promise.resolve({
      ok: true,
      json: () => Promise.resolve({
        items: [{
          id: 11,
          title: "队列项目",
          original_filename: "queued.txt",
          source_type: "file",
          created_at: "2026-09-21T08:00:00Z",
          processing: { status: itemRequests === 1 ? "queued" : "succeeded", stage: null },
          tags: [],
        }],
        total: 1,
      }),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);

  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
  expect(screen.getByText("排队中")).toBeInTheDocument();

  await act(async () => {
    vi.advanceTimersByTime(2000);
    await Promise.resolve();
    await Promise.resolve();
  });

  expect(itemRequests).toBe(2);
  expect(screen.getByText("处理完成")).toBeInTheDocument();
});
