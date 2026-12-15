import { expect, test } from "@playwright/test";
import { dayKey } from "../lib/format";
import { evidence, mode, read, timezone } from "./support";

// Runs against the full Compose stack: E2E_TARGET=running. A real local SIP call per scenario.
test.beforeEach(async ({ request }) => {
  test.skip(!(await mode(request)).simulator, "Needs the full demo stack: docker compose up, then E2E_TARGET=running");
  test.setTimeout(120_000);
});

async function place(page: import("@playwright/test").Page, scenario: RegExp) {
  await page.goto("/test-call");
  await page.getByRole("radio", { name: scenario }).check();
  await page.getByRole("button", { name: "Place simulated call" }).click();
  await expect(page.getByText("Receptionist answered")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("link", { name: "Open the call trace" })).toBeVisible({ timeout: 80_000 });
}

test("FAQ call: the caller talks over the greeting and the agent stops", async ({ page }) => {
  await place(page, /interruption/);
  await page.getByRole("link", { name: "Open the call trace" }).click();
  await expect(page.getByText("Simulated call.", { exact: true })).toBeVisible();
  await expect(page.locator(".call-detail-heading")).toContainText("FAQ answered");
  await expect(page.getByRole("heading", { name: "Stand-in timings" })).toBeVisible();
  await expect(page.locator(".stage-grid").getByText("Local stand-in")).toHaveCount(3);
  await expect(page.getByText("open Monday through Friday", { exact: false })).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Activity" }).getByText("Caller interrupted")).toBeVisible();
});

test("booking call: the appointment reaches the calendar and Today", async ({ page, request }) => {
  const before = (await read(request, "appointments?days=15")).length;
  await place(page, /Book a cleaning/);
  await evidence(page, "demo-simulated-call");
  const appointments = await read(request, "appointments?days=15");
  expect(appointments.length).toBe(before + 1);
  await page.getByRole("link", { name: "Open the call trace" }).click();
  await expect(page.locator(".call-detail-heading")).toContainText("Booked");
  await evidence(page, "demo-simulated-trace");
  const call = (await read(request, "traces"))[0];
  const trace = await read(request, `traces/${call.id}`);
  const start = trace.tool_calls.find((tool: { name: string }) => tool.name === "book").args.start;
  const booked = appointments.find((item: { start: string; phone: string }) => Date.parse(item.start) === Date.parse(start) && item.phone === call.caller_phone);
  await page.goto(`/?date=${dayKey(start, timezone)}`);
  await expect(page.getByTestId(`appointment-${booked.id}`)).toContainText("Maya Thornton");
});

test("toothache call: no advice, one callback request in the queue", async ({ page, request }) => {
  const before = (await read(request, "callbacks")).length;
  await place(page, /Toothache/);
  expect((await read(request, "callbacks")).length).toBe(before + 1);
  await page.getByRole("link", { name: "Open the call trace" }).click();
  await expect(page.locator(".call-detail-heading")).toContainText("Callback requested");
});
