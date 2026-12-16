import { expect, test } from "@playwright/test";
import { dayKey, nextDay, weekday } from "../lib/format";
import { evidence, fits, mode, read, timezone } from "./support";

test.beforeEach(async ({ request }) => {
  test.skip((await mode(request)).mode !== "demo", "Demo mode only");
});

type Call = { id: string; origin: string; outcome: string };
const sample = async (request: Parameters<typeof read>[0], outcome: string) =>
  (await read(request, "traces?limit=200")).find((call: Call) => call.origin === "sample" && call.outcome === outcome) as Call;

test("every page says it is a demo, and sample calls say where they came from", async ({ page, request }) => {
  for (const path of ["/", "/calls", "/callbacks", "/test-call"]) {
    await page.goto(path);
    await expect(page.locator(".demo-banner")).toContainText("synthetic");
  }
  await page.goto("/calls");
  const call = await sample(request, "booked");
  await expect(page.getByTestId(`call-${call.id}`)).toContainText("Sample call");
  await page.goto(`/calls/${call.id}`);
  await expect(page.getByText("Adapted from a measured call", { exact: false })).toBeVisible();
});

test("the interrupted FAQ call shows its measured stop time and the stage over target", async ({ page, request }) => {
  await page.goto(`/calls/${(await sample(request, "faq-only")).id}`);
  const activity = page.getByRole("complementary", { name: "Activity" });
  await expect(activity.getByRole("listitem").filter({ hasText: "Caller interrupted" })).toContainText("115 ms");
  await expect(page.locator(".transcript-turn").first()).toContainText("Interrupted");
  const over = page.locator(".stage-grid [data-over]");
  await expect(over).toHaveCount(1);
  await expect(over).toContainText("1,187 ms");
  await expect(over).toContainText("187 ms over the 1,000 ms target");
  // The greeting's first audio and the model reply were both over target in this call, and both say so.
  await expect(page.locator(".latency[data-over]")).toHaveText([/^TTS595 ms, over the 500 ms target$/, /^LLM TTFT1,187 ms, over the 1,000 ms target$/]);
});

test("latency figures use tabular numerals", async ({ page, request }) => {
  await page.goto(`/calls/${(await sample(request, "booked")).id}`);
  for (const selector of [".latency b", ".turn-time", ".stage-grid dd", ".event-line .num"])
    expect(await page.locator(selector).first().evaluate(node => getComputedStyle(node).fontVariantNumeric)).toBe("tabular-nums");
});

test("a callback summary links to the same appointment in the doctor's calendar", async ({ page }) => {
  await page.goto("/callbacks");
  const row = page.getByTestId(/^callback-/).filter({ hasText: "Elena Petrova" }).first();
  await expect(row.getByRole("heading", { name: "Summary" })).toBeVisible();
  await expect(row.locator(".callback-summary")).toContainText("toothache");
  const opening = row.getByRole("link", { name: /Dr. Shah/ });
  const id = (await opening.getAttribute("href"))!.split("#")[1];
  expect(id).toMatch(/^appointment-/);
  await opening.click();
  const event = page.getByTestId(id);
  await expect(event).toContainText("Elena Petrova");
  await expect(event).toContainText("Doctor callback");
  await expect(event).toHaveAttribute("id", id);
  expect(page.url()).toContain(`#${id}`);
});

test("a closed day explains itself and links to the next appointments", async ({ page }) => {
  let saturday = nextDay(dayKey(new Date(), timezone));
  while (weekday(saturday) !== "Saturday") saturday = nextDay(saturday);
  // With seeded data the first Saturday always has appointments after it.
  // Repeated because a loading.tsx boundary once made Next drop some of these query-only navigations.
  for (let round = 0; round < 4; round++) {
    await page.goto(`/?date=${saturday}`);
    await expect(page.getByText("Closed on Saturdays")).toBeVisible();
    await page.getByRole("link", { name: /^Go to Monday/ }).first().click();
    await expect(page.getByTestId(/^appointment-/).first()).toBeVisible({ timeout: 5000 });
  }
});

test("a slow page shows its skeleton, then the page", async ({ page }) => {
  await page.goto("/");
  await page.waitForTimeout(500); // Let prefetching finish, so the next request is the navigation itself.
  await page.route(/\/calls\?/, async route => { await new Promise(done => setTimeout(done, 1200)); await route.continue(); });
  await page.getByRole("link", { name: "Calls", exact: true }).click();
  await expect(page.getByRole("status", { name: "Loading" })).toBeVisible({ timeout: 1000 });
  await expect(page.getByRole("heading", { name: "Calls", exact: true })).toBeVisible();
  await expect(page.locator(".page-skeleton")).toBeHidden();
});

test("simulated calls show the scenario and what is a stand-in", async ({ page, request }) => {
  const { simulator } = await mode(request);
  await page.goto("/test-call");
  await expect(page.getByRole("radio")).toHaveCount(3);
  await page.getByRole("radio", { name: /Toothache/ }).check();
  await expect(page.getByText("My tooth has been hurting since yesterday.", { exact: false })).toBeVisible();
  await expect(page.getByText("Talking by microphone needs the real providers", { exact: false })).toBeVisible();
  const button = page.getByRole("button", { name: "Place simulated call" });
  if (simulator) await expect(button).toBeEnabled();
  else {
    await expect(button).toBeDisabled();
    await expect(page.locator(".call-setup-action")).toContainText("docker compose up");
  }
});

test("page screenshots", async ({ page, request }) => {
  test.skip(process.env.SAVE_SCREENSHOTS !== "1", "Set SAVE_SCREENSHOTS=1 to refresh docs/evidence");
  const faq = await sample(request, "faq-only"), booking = await sample(request, "booked");
  const first = (await read(request, `appointments?date=${dayKey(new Date(), timezone)}&days=15`))[0];
  const shots = [[`/?date=${dayKey(first.start, timezone)}`, "today"], ["/calls", "calls"], [`/calls/${booking.id}`, "trace"], [`/calls/${faq.id}`, "trace-interruption"],
    ["/callbacks", "callbacks"], ["/test-call", "test-call"]];
  for (const [width, height, suffix] of [[1440, 900, ""], [390, 844, "-mobile"]] as const) {
    await page.setViewportSize({ width, height });
    for (const [path, name] of shots) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      expect(await fits(page)).toBe(true);
      await evidence(page, `demo-${name}${suffix}`);
    }
  }
});
