import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { dayKey, nextDay } from "../lib/format";

const timezone = parse(readFileSync(process.env.CLINIC_CONFIG || "../clinic.yaml", "utf8")).timezone;

test("real appointments, trace detail, callback completion and all four pages", async ({ page, request }) => {
  const api = process.env.API_URL || "http://127.0.0.1:8000";
  const headers = { Authorization: `Bearer ${process.env.API_TOKEN}` };
  const appointmentsResponse = await request.get(`${api}/api/appointments?date=${dayKey(new Date(), timezone)}&days=30`, { headers });
  expect(appointmentsResponse.ok()).toBeTruthy();
  const appointments = await appointmentsResponse.json();
  expect(appointments.length).toBeGreaterThan(0);
  const appointment = appointments[0];
  const tracesResponse = await request.get(`${api}/api/traces`, { headers });
  expect(tracesResponse.ok()).toBeTruthy();
  const call = (await tracesResponse.json()).find((trace: { outcome: string }) => trace.outcome === "booked");
  expect(call).toBeTruthy();
  const callbackResponse = await request.post(`${api}/api/callbacks`, {
    headers, data: {
      request_id: randomUUID(), name: "Dashboard QA", phone: "+15555550114",
      reason: "Synthetic dashboard completion check",
      transcript: "Synthetic caller requested a callback. No real patient information.",
    },
  });
  expect(callbackResponse.ok()).toBeTruthy();
  const callback = await callbackResponse.json();
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));

  await page.goto(`/?date=${appointment.start.slice(0, 10)}`);
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  await expect(page.getByTestId(`appointment-${appointment.id}`)).toContainText(appointment.name);
  expect((await page.getByLabel("Starting", { exact: true }).boundingBox())!.width).toBeGreaterThanOrEqual(130);
  await page.screenshot({ path: "../docs/evidence/dashboard-today.png", fullPage: true });
  await page.getByRole("link", { name: "Calls", exact: true }).click();
  await page.getByTestId(`call-${call.id}`).click();
  await expect(page.getByRole("heading", { name: "Transcript", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Activity", exact: true })).toBeVisible();
  await expect(page.getByText("LLM TTFT", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("agent.book", { exact: true })).toBeVisible();
  await page.screenshot({ path: "../docs/evidence/dashboard-trace.png", fullPage: true });
  await page.getByRole("link", { name: "Callbacks", exact: true }).click();
  const row = page.getByTestId(`callback-${callback.id}`);
  await expect(row).toContainText("Dashboard QA");
  await page.screenshot({ path: "../docs/evidence/dashboard-callbacks.png", fullPage: true });
  await row.getByRole("button", { name: "Mark done" }).click();
  await expect(row).toHaveCount(0);
  await expect.poll(async () => {
    const response = await request.get(`${api}/api/callbacks`, { headers });
    return (await response.json()).some((item: { id: string }) => item.id === callback.id);
  }).toBe(false);
  const proof = execFileSync("uv", ["run", "--directory", "../api", "python", "-c", "import sys; from config import Settings; from services.google import GoogleStore; s=GoogleStore(Settings()); s.assert_demo_resources(); r=next(r for r in s.rows('callbacks') if r['id']==sys.argv[1]); assert r['phone']=='+15555550114' and r['status']=='done'; s.close(); print('Real Google Sheet: synthetic callback marked done')", callback.id], { encoding: "utf8" });
  console.log(proof.trim());

  await page.getByRole("link", { name: "Test call", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Test call", exact: true })).toBeVisible();
  await expect(page.getByLabel("Caller phone number")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start call", exact: true })).toBeEnabled();
  await page.screenshot({ path: "../docs/evidence/dashboard-test-call.png", fullPage: true });
  await page.getByLabel("Caller phone number").fill("invalid");
  // Bypass the native constraint once to exercise the server's validation too.
  await page.getByLabel("Caller phone number").evaluate(input => input.removeAttribute("pattern"));
  await page.getByRole("button", { name: "Start call", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Call needs attention" })).toContainText("country code");
  expect(errors).toEqual([]);
});

test("a real booking appears automatically within five seconds", async ({ page, request }) => {
  const api = process.env.API_URL || "http://127.0.0.1:8000";
  const headers = { Authorization: `Bearer ${process.env.API_TOKEN}` };
  let day = nextDay(dayKey(new Date(), timezone));
  let slot: { start: string } | undefined;
  for (let attempt = 0; attempt < 10; attempt++) {
    const response = await request.get(`${api}/api/availability?date=${day}&window=afternoon`, { headers });
    expect(response.ok()).toBeTruthy();
    slot = (await response.json()).slots.at(-1);
    if (slot) break;
    day = nextDay(day);
  }
  expect(slot, "Seed calendar needs a free slot in the next ten days").toBeTruthy();
  await page.goto(`/?date=${day}`);
  const response = await request.post(`${api}/api/appointments`, { headers, data: {
    request_id: randomUUID(), name: "Dashboard QA", phone: "+15555550114", reason: "Synthetic refresh check", start: slot!.start,
  } });
  expect(response.ok()).toBeTruthy();
  const appointment = await response.json();
  const saved = Date.now();
  await expect(page.getByTestId(`appointment-${appointment.id}`)).toContainText("Dashboard QA", { timeout: 5000 });
  console.log(`Calendar-backed appointment appeared after ${Date.now() - saved} ms without reloading`);
});

test("phone layout stays usable across all four pages", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [path, heading] of [["/", "Today"], ["/calls", "Calls"], ["/callbacks", "Callbacks"], ["/test-call", "Test call"]]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    if (path === "/") expect((await page.getByLabel("Starting", { exact: true }).boundingBox())!.width).toBeGreaterThanOrEqual(130);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await expect(page.getByRole("link", { name: "Today", exact: true })).toBeVisible();
    if (path === "/test-call") await page.screenshot({ path: "../docs/evidence/dashboard-mobile.png", fullPage: true });
  }
});

test("the local dashboard rejects a remote Host header", async ({ request }) => {
  const response = await request.get("/", { headers: { Host: "example.invalid" } });
  expect(response.status()).toBe(403);
  expect(await response.text()).toContain("localhost only");
});
