const { test, expect } = require("@playwright/test");

test("local dashboard serves a page", async ({ page, context }) => {
  await context.route("**/*", async route => {
    const req = route.request();
    if (new URL(req.url()).origin !== "http://127.0.0.1:8000" ||
        !["GET", "HEAD"].includes(req.method())) return route.abort();
    return route.continue();
  });
  const response = await page.goto("/dashboard");
  expect(response?.ok()).toBeTruthy();
  await expect(page.locator("body")).not.toBeEmpty();
});
