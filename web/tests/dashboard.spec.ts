import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import { dayKey, nextDay } from "../lib/format";
import { api, fits, headers, mode, read, timezone } from "./support";

const pages = [["/", "Today"], ["/calls", "Calls"], ["/callbacks", "Callbacks"], ["/test-call", "Test call"]] as const;

test("appointments, trace detail, callback completion and all four pages", async ({ page, request }) => {
  const { mode: running } = await mode(request);
  const appointments = await read(request, `appointments?date=${dayKey(new Date(), timezone)}&days=30`);
  expect(appointments.length).toBeGreaterThan(0);
  const appointment = appointments[0];
  const call = (await read(request, "traces")).find((trace: { outcome: string; origin: string }) => trace.outcome === "booked" && trace.origin !== "simulated");
  expect(call).toBeTruthy();
  const callbackResponse = await request.post(`${api}/callbacks`, {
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

  await page.goto(`/?date=${dayKey(appointment.start, timezone)}`);
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  await expect(page.getByTestId(`appointment-${appointment.id}`)).toContainText(appointment.name);
  await expect(page.getByLabel("Starting", { exact: true })).toBeVisible();
  expect((await page.getByLabel("Starting", { exact: true }).boundingBox())!.width).toBeGreaterThanOrEqual(130);

  await page.getByRole("link", { name: "Calls", exact: true }).click();
  await page.getByTestId(`call-${call.id}`).click();
  await expect(page.getByRole("heading", { name: "Transcript", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Response times", exact: true })).toBeVisible();
  await expect(page.locator(".latency", { hasText: "LLM TTFT" }).first()).toContainText(/\d ms/);
  const activity = page.getByRole("complementary", { name: "Activity" });
  await activity.getByText("agent.book", { exact: true }).click();
  await expect(activity.getByText("API request book", { exact: false })).toBeVisible();

  await page.getByRole("link", { name: "Callbacks", exact: true }).click();
  const row = page.getByTestId(`callback-${callback.id}`);
  await expect(row).toContainText("Dashboard QA");
  await row.getByRole("button", { name: "Mark done" }).click();
  await expect(row).toHaveCount(0);
  await expect.poll(async () => (await read(request, "callbacks")).some((item: { id: string }) => item.id === callback.id)).toBe(false);
  if (running === "live") {
    const proof = execFileSync("uv", ["run", "--directory", "../api", "python", "-c", "import sys; from config import Settings; from services.google import GoogleStore; s=GoogleStore(Settings()); s.assert_demo_resources(); r=next(r for r in s.rows('callbacks') if r['id']==sys.argv[1]); assert r['phone']=='+15555550114' and r['status']=='done'; s.close(); print('Real Google Sheet: synthetic callback marked done')", callback.id], { encoding: "utf8" });
    console.log(proof.trim());
  }

  await page.getByRole("link", { name: "Test call", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Test call", exact: true })).toBeVisible();
  if (running === "live") {
    await expect(page.getByRole("button", { name: "Start call", exact: true })).toBeEnabled();
    await page.getByLabel("Caller phone number").fill("invalid");
    // Bypass the native constraint once to exercise the server's validation too.
    await page.getByLabel("Caller phone number").evaluate(input => input.removeAttribute("pattern"));
    await page.getByRole("button", { name: "Start call", exact: true }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Call needs attention" })).toContainText("country code");
  }
  expect(errors).toEqual([]);
});

test("a booking appears automatically within five seconds", async ({ page, request }) => {
  let day = nextDay(dayKey(new Date(), timezone));
  let slot: { start: string } | undefined;
  for (let attempt = 0; attempt < 10; attempt++) {
    slot = (await read(request, `availability?date=${day}&window=afternoon`)).slots.at(-1);
    if (slot) break;
    day = nextDay(day);
  }
  expect(slot, "The calendar needs a free slot in the next ten days").toBeTruthy();
  await page.goto(`/?date=${day}`);
  const response = await request.post(`${api}/appointments`, { headers, data: {
    request_id: randomUUID(), name: "Dashboard QA", phone: "+15555550114", reason: "Synthetic refresh check", start: slot!.start,
  } });
  expect(response.ok()).toBeTruthy();
  const appointment = await response.json();
  const saved = Date.now();
  await expect(page.getByTestId(`appointment-${appointment.id}`)).toContainText("Dashboard QA", { timeout: 5000 });
  console.log(`Appointment appeared after ${Date.now() - saved} ms without reloading`);
});

test("phone layout stays usable across every page", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [path, heading] of pages) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    if (path === "/") expect((await page.getByLabel("Starting", { exact: true }).boundingBox())!.width).toBeGreaterThanOrEqual(130);
    expect(await fits(page), `${path} scrolls sideways`).toBe(true);
    const tab = (await page.getByRole("link", { name: "Today", exact: true }).boundingBox())!;
    expect(tab.height).toBeGreaterThanOrEqual(44);
    expect(tab.y + tab.height).toBeLessThanOrEqual(845);
  }
  const call = (await read(request, "traces")).find((trace: { outcome: string }) => trace.outcome === "booked");
  await page.goto(`/calls/${call.id}`);
  await expect(page.getByRole("heading", { name: "Activity", exact: true })).toBeVisible();
  expect(await fits(page), "The call detail scrolls sideways").toBe(true);
});

test("the local dashboard rejects a remote Host header", async ({ request }) => {
  const response = await request.get("/", { headers: { Host: "example.invalid" } });
  expect(response.status()).toBe(403);
  expect(await response.text()).toContain("localhost only");
});
