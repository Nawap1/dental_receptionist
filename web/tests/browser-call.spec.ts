import { test, expect } from "@playwright/test";
import path from "node:path";
import { existsSync } from "node:fs";

const waveform = path.resolve(process.cwd(), "../.data/web-faq-input.wav");
test.use({
  permissions: ["microphone"],
  launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", `--use-file-for-fake-audio-capture=${waveform}%noloop`] },
});

test("browser microphone carries the real FAQ through LiveKit, Azure and Luna", async ({ page, request }) => {
  test.skip(process.env.RUN_BROWSER_VOICE_TEST !== "1", "Opt in to the real provider call with RUN_BROWSER_VOICE_TEST=1");
  test.setTimeout(90_000);
  expect(existsSync(waveform), "Prepare the padded FAQ waveform first").toBe(true);
  const started = Date.now();
  const api = process.env.API_URL || "http://127.0.0.1:8000";
  const headers = { Authorization: `Bearer ${process.env.API_TOKEN}` };
  await page.goto("/test-call");
  await page.getByRole("button", { name: "Start call", exact: true }).click();
  await expect(page.getByRole("button", { name: "End call", exact: true })).toBeVisible();
  await expect(page.locator("audio")).toHaveCount(1, { timeout: 30_000 });
  const audioProof = await page.locator("audio").evaluate(async element => {
    const audio = element as HTMLAudioElement;
    const context = new AudioContext();
    const source = context.createMediaStreamSource(audio.srcObject as MediaStream);
    const analyser = context.createAnalyser();
    source.connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    let peak = 0;
    const start = performance.now();
    while (performance.now() - start < 10_000 && peak < 0.005) {
      analyser.getFloatTimeDomainData(samples);
      peak = Math.max(peak, Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length));
      await new Promise(resolve => setTimeout(resolve, 40));
    }
    source.disconnect();
    await context.close();
    return { audible: peak >= 0.005, playing: !audio.paused };
  });
  expect(audioProof).toEqual({ audible: true, playing: true });
  await expect(page.getByText("Our demo clinic is open Monday through Friday, 9 AM to 5 PM, Nepal time.", { exact: true })).toBeVisible({ timeout: 50_000 });
  await expect(page.getByRole("status")).toHaveText("Listening", { timeout: 15_000 });
  await page.getByRole("button", { name: "End call", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Call ended");
  await expect(page.locator("audio")).toHaveCount(0);
  let call: { id: string; outcome: string; source: string; caller_phone: string; started_at: string; ended_at: string } | undefined;
  await expect.poll(async () => {
    const response = await request.get(`${api}/api/traces`, { headers });
    call = (await response.json()).find((item: { caller_phone: string; started_at: string; ended_at: string }) => item.caller_phone === "+15555550101" && Date.parse(item.started_at) >= started && item.ended_at);
    return call?.outcome;
  }, { timeout: 15_000 }).toBe("faq-only");
  expect(call?.source).toBe("browser");
  console.log(`Real browser mic, received audio and finalized FAQ trace: ${call?.id}`);
});
