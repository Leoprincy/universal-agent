import { afterEach, describe, expect, it, vi } from "vitest";

const okJson = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

describe("api client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("getHealth returns parsed health payload", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      okJson({ status: "healthy", application: "running",
               database: { status: "connected", message: "ok" },
               redis: { status: "connected", message: "ok" } })));
    const { getHealth } = await import("./api");
    const h = await getHealth();
    expect(h.status).toBe("healthy");
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/health"), expect.anything());
  });

  it("propagates backend error message on non-OK responses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      okJson({ error: { code: "unauthorized", message: "Invalid or missing API key" } }, 401)));
    const { listProjects } = await import("./api");
    await expect(listProjects()).rejects.toThrow("Invalid or missing API key");
  });

  it("falls back to HTTP status text when body is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response("not-json", { status: 500 })));
    const { listProjects } = await import("./api");
    await expect(listProjects()).rejects.toThrow("HTTP 500");
  });

  it("attaches an abort timeout signal to every request", async () => {
    const spy = vi.fn(async (..._args: unknown[]) => okJson({ items: [], total: 0 }));
    vi.stubGlobal("fetch", spy);
    const { listProjects } = await import("./api");
    await listProjects();
    const init = spy.mock.calls[0][1] as { signal?: AbortSignal };
    expect(init.signal).toBeInstanceOf(AbortSignal);
    expect(init.signal?.aborted).toBe(false);
  });

  it("sends X-API-Key header when VITE_API_KEY is configured", async () => {
    vi.resetModules();
    vi.stubEnv("VITE_API_KEY", "test-dummy-key");
    const spy = vi.fn(async (..._args: unknown[]) => okJson({ items: [], total: 0 }));
    vi.stubGlobal("fetch", spy);
    const { listProjects } = await import("./api");
    await listProjects();
    const headers = (spy.mock.calls[0][1] as { headers: Record<string, string> }).headers;
    expect(headers["X-API-Key"]).toBe("test-dummy-key");
    vi.unstubAllEnvs();
  });

  it("does not send X-API-Key when VITE_API_KEY is unset", async () => {
    vi.resetModules();
    vi.stubEnv("VITE_API_KEY", "");
    const spy = vi.fn(async (..._args: unknown[]) => okJson({ items: [], total: 0 }));
    vi.stubGlobal("fetch", spy);
    const { listProjects } = await import("./api");
    await listProjects();
    const headers = (spy.mock.calls[0][1] as { headers: Record<string, string> }).headers;
    expect(headers["X-API-Key"]).toBeUndefined();
    vi.unstubAllEnvs();
  });
});
