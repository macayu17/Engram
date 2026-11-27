import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";

import { chromium } from "../dashboard/node_modules/playwright/index.mjs";

const dashboardUrl = process.env.ENGRAM_TEST_DASHBOARD_URL || "http://localhost:3001";
const apiUrl = process.env.ENGRAM_TEST_API_URL || "http://localhost:8000";
for (const url of [dashboardUrl, apiUrl]) {
  assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(url).hostname), "Browser verification requires local test services");
}

const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined });
const context = await browser.newContext();
context.setDefaultTimeout(15000);
const pageErrors = [];
context.on("page", (page) => page.on("pageerror", (error) => pageErrors.push(error.message)));
const page = await context.newPage();
const accounts = [];
const checks = {};

async function apiRequest(method, path, body, apiKey) {
  const response = await context.request.fetch(`${apiUrl}${path}`, {
    method,
    data: body,
    headers: apiKey ? { "X-Engram-Key": apiKey } : {},
  });
  assert.ok(response.ok(), `${method} ${path}: ${response.status()} ${await response.text()}`);
  return response.status() === 204 ? undefined : response.json();
}

async function openAccount(target, apiKey) {
  await target.goto(dashboardUrl);
  await target.evaluate((key) => {
    localStorage.setItem("engram_api_key", key);
    window.dispatchEvent(new Event("engram-api-key-changed"));
  }, apiKey);
  await target.goto(`${dashboardUrl}/chat`);
}

try {
  for (let index = 0; index < 2; index++) {
    accounts.push(await apiRequest("POST", "/users", { external_id: `browser-verification-${randomUUID()}` }));
  }
  const [first, second] = accounts;
  await apiRequest("PATCH", "/users/me/provider", { extraction_provider: "ollama", extraction_model: "second-workspace-model" }, second.api_key);
  await apiRequest("PATCH", "/users/me/config", { retrieval_threshold: 0 }, first.api_key);
  await openAccount(page, first.api_key);
  await page.goto(`${dashboardUrl}/settings`);
  const providerForm = page.getByRole("heading", { name: "Extraction", exact: true }).locator("..");
  await providerForm.locator("select").selectOption("gemini");
  await providerForm.getByLabel("Model", { exact: true }).fill("workspace-gemini-model");
  await providerForm.locator('input[type="password"]').fill("browser-verification-key");
  const saved = page.waitForResponse((response) => response.url().endsWith("/users/me/provider") && response.request().method() === "PATCH");
  await providerForm.getByRole("button", { name: "Save Provider", exact: true }).click();
  assert.equal((await saved).status(), 200);
  const tested = page.waitForResponse((response) => response.url().endsWith("/users/me/provider/test"));
  await providerForm.getByRole("button", { name: "Test saved settings", exact: true }).click();
  assert.equal((await tested).status(), 200);
  await providerForm.getByRole("status").filter({ hasText: "Connected to gemini / workspace-gemini-model" }).waitFor();
  await page.route("**/users/me/provider/test", (route) => route.fulfill({ status: 422, json: { detail: "The saved provider key was rejected." } }), { times: 1 });
  await providerForm.getByRole("button", { name: "Test saved settings", exact: true }).click();
  await providerForm.getByRole("alert").filter({ hasText: "The saved provider key was rejected." }).waitFor();
  checks.optInProviderTest = true;
  await page.getByLabel("Maximum memory tokens").fill("0");
  const budgetSaved = page.waitForResponse((response) => response.url().endsWith("/users/me/config") && response.request().method() === "PATCH");
  await page.getByRole("button", { name: "Save budget", exact: true }).click();
  assert.equal((await budgetSaved).status(), 200);
  await page.getByRole("link", { name: "Playground", exact: true }).first().click();
  await page.waitForFunction(() => document.querySelector('[aria-label="Model name"]')?.value === "workspace-gemini-model");
  assert.equal(await page.getByLabel("Model provider").inputValue(), "gemini");
  checks.savedWorkspaceProvider = true;

  await page.getByLabel("Model provider").selectOption("openai");
  await page.getByLabel("Model name").fill("temporary-model");
  await page.getByLabel("Model provider").selectOption("gemini");
  assert.equal(await page.getByLabel("Model name").inputValue(), "workspace-gemini-model");
  await page.getByLabel("Model name").fill("custom-chat-model");
  const message = "I prefer FastAPI for backend development and TypeScript for frontend work.";
  await page.getByLabel("Playground message").fill(message);
  const proxy = page.waitForResponse((response) => response.url().endsWith("/v1/chat") && response.request().method() === "POST");
  await page.getByLabel("Playground message").press("Enter");
  const reply = await proxy;
  assert.equal(reply.status(), 200);
  assert.equal(reply.request().headers()["x-engram-provider"], "gemini");
  assert.equal(reply.request().postDataJSON().model, "custom-chat-model");
  assert.deepEqual(reply.request().postDataJSON().messages, [{ role: "user", content: message }]);
  await page.getByText("I recorded your preferences.", { exact: true }).waitFor();
  checks.proxyUsesChosenConfiguration = true;

  await page.getByLabel("New project name").fill("browser-project");
  await page.getByRole("button", { name: "Switch", exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[aria-label="Model name"]')?.value === "workspace-gemini-model");
  assert.equal(await page.getByText(message, { exact: true }).count(), 0);
  await page.getByLabel("Active project").selectOption("default");
  checks.projectSwitchClearsConversation = true;

  await page.goto(`${dashboardUrl}/review`);
  await page.getByRole("button", { name: "Approve", exact: true }).first().waitFor();
  assert.equal(await page.locator("blockquote").filter({ hasText: message }).count(), 2);
  checks.reviewSourceQuotes = true;
  for (let index = 0; index < 2; index++) {
    const approved = page.waitForResponse((response) => response.request().method() === "PATCH" && response.url().includes("/memories/"));
    await page.getByRole("button", { name: "Approve", exact: true }).first().click();
    assert.equal((await approved).status(), 200);
  }
  await page.getByText("Nothing waiting. New facts from conversations will appear here for review.").waitFor();
  const approved = await apiRequest("GET", "/memories?status=approved&namespace=default", undefined, first.api_key);
  assert.equal(approved.total, 2);
  await page.goto(`${dashboardUrl}/chat`);
  await page.getByLabel("Playground message").fill(message);
  const withoutMemory = page.waitForResponse((response) => response.url().endsWith("/v1/chat") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  assert.equal(Number((await withoutMemory).headers()["x-engram-memories-injected"]), 0);
  await page.goto(`${dashboardUrl}/settings`);
  await page.getByLabel("Maximum memory tokens").fill("512");
  const budgetUpdated = page.waitForResponse((response) => response.url().endsWith("/users/me/config") && response.request().method() === "PATCH");
  await page.getByRole("button", { name: "Save budget", exact: true }).click();
  assert.equal((await budgetUpdated).status(), 200);
  await page.goto(`${dashboardUrl}/chat`);
  await page.getByLabel("Playground message").fill(message);
  const recalled = page.waitForResponse((response) => response.url().endsWith("/v1/chat") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  assert.ok(Number((await recalled).headers()["x-engram-memories-injected"]) > 0);
  checks.reviewAndRecall = true;
  checks.savedMemoryBudget = true;

  await page.evaluate((key) => {
    localStorage.setItem("engram_api_key", key);
    window.dispatchEvent(new Event("engram-api-key-changed"));
  }, second.api_key);
  await page.waitForFunction(() => document.querySelector('[aria-label="Model name"]')?.value === "second-workspace-model");
  assert.equal(await page.getByLabel("Model provider").inputValue(), "ollama");
  assert.equal(await page.getByText(message, { exact: true }).count(), 0);
  checks.accountSwitchClearsConversation = true;

  await page.goto(`${dashboardUrl}/settings`);
  await providerForm.locator("select").selectOption("openai");
  await providerForm.locator('input[type="password"]').fill("unsaved-key-from-another-account");
  await page.evaluate((key) => {
    localStorage.setItem("engram_api_key", key);
    window.dispatchEvent(new Event("engram-api-key-changed"));
  }, first.api_key);
  await page.waitForFunction(() => document.querySelector('input[placeholder="gpt-4o-mini"]')?.value === "workspace-gemini-model");
  assert.equal(await providerForm.locator('input[type="password"]').inputValue(), "");
  checks.accountSwitchClearsProviderDraft = true;

  const unavailable = await context.newPage();
  let proxyRequests = 0;
  unavailable.on("request", (request) => { if (request.url().endsWith("/v1/chat")) proxyRequests++; });
  await unavailable.route("**/users/me/provider", (route) => route.fulfill({ status: 503, json: { detail: "Workspace provider unavailable" } }));
  await openAccount(unavailable, second.api_key);
  await unavailable.getByRole("alert").filter({ hasText: "Workspace provider unavailable" }).waitFor();
  await unavailable.getByLabel("Playground message").fill("Do not send without configuration");
  await unavailable.getByLabel("Playground message").press("Enter");
  assert.ok(await unavailable.getByRole("button", { name: "Send", exact: true }).isDisabled());
  assert.equal(await unavailable.getByLabel("Playground message").inputValue(), "Do not send without configuration");
  assert.equal(proxyRequests, 0);
  checks.configurationFailureBlocksSubmission = true;
  await unavailable.close();

  for (const theme of ["riso", "cobalt"]) {
    await page.evaluate((value) => localStorage.setItem("engram_theme", value), theme);
    for (const width of [390, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      for (const motion of ["reduce", "no-preference"]) {
        await page.emulateMedia({ reducedMotion: motion });
        for (const path of ["/", "/docs", "/about", "/review", "/settings", "/chat"]) {
          assert.equal((await page.goto(`${dashboardUrl}${path}`)).status(), 200);
          await page.locator("main").waitFor();
          await page.evaluate(() => document.fonts.ready);
          assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${path} overflows at ${width}px in ${theme}`);
          assert.equal(await page.locator('[aria-hidden="true"].fixed.inset-0').count(), 0);
        }
      }
    }
  }
  checks.themesMobileReducedMotion = true;
  assert.deepEqual(pageErrors, []);
  checks.noBrowserExceptions = true;
} finally {
  const cleanup = await Promise.allSettled(accounts.map((account) => apiRequest("DELETE", "/users/me", undefined, account.api_key)));
  await browser.close();
  assert.equal(cleanup.filter((result) => result.status === "rejected").length, 0, "Test account cleanup failed");
}
checks.deletedTestAccounts = true;
process.stdout.write(`${JSON.stringify(checks)}\n`);
