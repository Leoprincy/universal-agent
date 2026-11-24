import { expect, test } from "@playwright/test";

const API = "http://localhost:8010";
const KEY = { "X-API-Key": "e2e-dummy-key", "Content-Type": "application/json" };

async function mkProject(request: import("@playwright/test").APIRequestContext, name: string) {
  const r = await request.post(`${API}/api/v1/projects`, {
    headers: KEY,
    data: { name },
  });
  expect(r.status()).toBe(201);
  return (await r.json()).id as string;
}

async function mkSandboxAction(
  request: import("@playwright/test").APIRequestContext,
  pid: string,
  key: string,
) {
  // provider + credential + pending action, all via the real API
  const prov = await request.post(`${API}/api/v1/projects/${pid}/integrations/providers`, {
    headers: KEY,
    data: { name: `prov-${key}`, adapter_type: "sandbox", sandbox_only: true },
  });
  expect(prov.status()).toBe(201);
  const providerId = (await prov.json()).id as string;
  const cred = await request.put(
    `${API}/api/v1/projects/${pid}/integrations/providers/${providerId}/credential`,
    { headers: KEY, data: { credential: `e2e-secret-${key}` } },
  );
  expect(cred.status()).toBeLessThan(300);
  const act = await request.post(
    `${API}/api/v1/projects/${pid}/integrations/providers/${providerId}/actions`,
    { headers: KEY, data: { action_type: "sandbox_action", payload: { probe: key } } },
  );
  expect(act.status()).toBe(201);
  const action = await act.json();
  expect(action.status).toBe("pending_approval");
  return { providerId, actionId: action.id as string };
}

test("approval workflow: UI approve → execute → audit; UI reject", async ({ page, request }) => {
  const name = `E2E Approvals ${Date.now()}`;
  const pid = await mkProject(request, name);
  const ok = await mkSandboxAction(request, pid, "ok");
  const bad = await mkSandboxAction(request, pid, "bad");

  await page.goto("/");
  await expect(page.getByText("All systems operational")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Integrations", exact: true }).click();

  // select our project in the console picker
  await page.locator("select").first().selectOption({ label: name });

  // both actions show pending_approval
  await expect(page.getByText("pending approval").first()).toBeVisible({ timeout: 15_000 });

  // APPROVE the "ok" action through the UI — scope to its provider row so
  // the click cannot land on the sibling "bad" action.
  const okRow = page.locator("tr", { hasText: "prov-ok" });
  await okRow.getByRole("button", { name: /Approve/ }).click();
  await expect
    .poll(async () => {
      const r = await request.get(`${API}/api/v1/projects/${pid}/integrations/actions/${ok.actionId}`, { headers: KEY });
      return (await r.json()).status;
    }, { timeout: 10_000 })
    .toBe("approved");

  // EXECUTE it through the UI (same row scoping)
  await okRow.getByRole("button", { name: /Execute/ }).click();
  await expect
    .poll(async () => {
      const r = await request.get(`${API}/api/v1/projects/${pid}/integrations/actions/${ok.actionId}`, { headers: KEY });
      return (await r.json()).status;
    }, { timeout: 10_000 })
    .toBe("succeeded");

  // audit trail persisted: events + call log
  const events = await (await request.get(
    `${API}/api/v1/projects/${pid}/integrations/actions/${ok.actionId}/events`, { headers: KEY })).json();
  const calls = await (await request.get(
    `${API}/api/v1/projects/${pid}/integrations/actions/${ok.actionId}/calls`, { headers: KEY })).json();
  expect(events.length).toBeGreaterThanOrEqual(3); // created, approved, executed
  expect(calls.length).toBe(1);
  expect(calls[0].mode).toBe("sandbox");

  // REJECT the second action via UI (reject prompts for a reason)
  const badRow = page.locator("tr", { hasText: "prov-bad" });
  page.once("dialog", (d) => d.accept("e2e rejection"));
  await badRow.getByRole("button", { name: /Reject/ }).click();
  await expect
    .poll(async () => {
      const r = await request.get(`${API}/api/v1/projects/${pid}/integrations/actions/${bad.actionId}`, { headers: KEY });
      return (await r.json()).status;
    }, { timeout: 10_000 })
    .toBe("rejected");

  // rejected action can never execute — API enforces it too
  const ex = await request.post(
    `${API}/api/v1/projects/${pid}/integrations/actions/${bad.actionId}/execute`,
    { headers: KEY });
  expect([403, 409]).toContain(ex.status());

  // repeated approve on an already-approved-then-executed action → conflict
  const reApprove = await request.post(
    `${API}/api/v1/projects/${pid}/integrations/actions/${ok.actionId}/approve`,
    { headers: KEY });
  expect([403, 409]).toContain(reApprove.status());
});

test("approval decisions require authentication", async ({ request }) => {
  const r = await request.post(
    `${API}/api/v1/projects/whatever/integrations/actions/fake/approve`);
  expect(r.status()).toBe(401);
});
