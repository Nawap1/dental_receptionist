import { expect, type APIRequestContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { parse } from "yaml";

export const timezone = parse(readFileSync(process.env.CLINIC_CONFIG || "../clinic.yaml", "utf8")).timezone;
export const api = `${process.env.API_URL || "http://127.0.0.1:8000"}/api`;
export const headers = { Authorization: `Bearer ${process.env.API_TOKEN}` };

export async function read(request: APIRequestContext, path: string) {
  const response = await request.get(`${api}/${path}`, { headers });
  expect(response.ok(), `${path} returned ${response.status()}`).toBeTruthy();
  return response.json();
}

export const mode = async (request: APIRequestContext): Promise<{ mode: "demo" | "live"; simulator: boolean }> => read(request, "status");

/** Opt in with SAVE_SCREENSHOTS=1, so an ordinary test run never rewrites the evidence. */
export async function evidence(page: Page, name: string) {
  if (process.env.SAVE_SCREENSHOTS !== "1") return;
  const size = page.viewportSize()!;
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.setViewportSize({ width: size.width, height: Math.max(size.height, height) }); // Keeps the fixed navigation in place.
  await page.waitForTimeout(400);
  await page.screenshot({ path: `../docs/evidence/${name}.png` });
  await page.setViewportSize(size);
}

export const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
