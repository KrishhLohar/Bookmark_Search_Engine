const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { mkdtempSync, rmSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join, resolve } = require("node:path");
const { createInterface } = require("node:readline");
const { once } = require("node:events");
const { chromium } = require("playwright-core");
const { AxeBuilder } = require("@axe-core/playwright");

const root = resolve(__dirname, "../..");
const directory = mkdtempSync(join(tmpdir(), "bookmark-browser-"));
const data = join(directory, "test.json");

async function start() {
  const server = spawn(process.env.BOOKMARK_PYTHON || "python3.12",
    ["-m", "bookmarks", "--port", "0", "--data", data], {
      cwd: root, stdio: ["ignore", "pipe", "inherit"]
    });
  try {
    const lines = createInterface({ input: server.stdout });
    const [line] = await Promise.race([
      once(lines, "line"),
      once(server, "exit").then(() => { throw new Error("Local server exited early"); })
    ]);
    return { server, url: line.match(/http:\/\/127\.0\.0\.1:\d+/)[0] };
  } catch (error) {
    server.kill();
    throw error;
  }
}

async function stop(server) {
  const done = once(server, "exit");
  server.kill("SIGINT");
  await done;
}

async function check() {
  let application;
  let browser;
  try {
    application = await start();
    browser = await chromium.launch({
      executablePath: process.env.BOOKMARK_CHROME || undefined
    });
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    const unexpectedRequests = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (new URL(request.url()).origin !== application.url) unexpectedRequests.push(request.url());
    });
    await page.goto(application.url);
    await page.getByRole("heading", { name: "No bookmarks here yet" }).waitFor();

    const picker = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Import bookmarks" }).click();
    await (await picker).setFiles(join(root, "bookmarks/fixtures/bookmarks.html"));
    await page.getByText("Added 12 bookmarks. Ignored 0 duplicates.").waitFor();
    await page.getByText("12 bookmarks", { exact: true }).waitFor();
    assert.equal(await page.locator(".card").count(), 12);
    if (process.env.BOOKMARK_SCREENSHOT) {
      await page.screenshot({ path: process.env.BOOKMARK_SCREENSHOT, fullPage: true });
    }

    const enter = async (text) => {
      await page.getByRole("searchbox").fill(text);
      await page.getByRole("button", { name: "Search", exact: true }).click();
    };
    await enter("design missing");
    await page.getByText("0 bookmarks matching design AND missing").waitFor();
    await page.getByText("OR Any term").click();
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await page.getByText("4 bookmarks matching design OR missing").waitFor();
    await page.getByText("Match score 3").click();
    await page.getByText("design × 3").waitFor();
    const desktop = await new AxeBuilder({ page }).analyze();
    assert.deepEqual(desktop.violations.map(({ id }) => id), []);

    await enter("!!");
    await page.getByText("Enter at least one letter or number to search.").waitFor();
    assert.equal(await page.locator(".card").count(), 4);
    await page.getByRole("button", { name: "Clear search" }).click();
    await page.getByText("12 bookmarks", { exact: true }).waitFor();

    await page.locator("#file").setInputFiles({
      name: "bad.html", mimeType: "text/html", buffer: Buffer.from("<title>Bad file</title>")
    });
    await page.getByText("Choose a Netscape HTML bookmark export from your browser.").waitFor();
    assert.equal(await page.locator(".card").count(), 12);
    await page.locator("#file").setInputFiles({
      name: "partial.html", mimeType: "text/html", buffer: Buffer.from(
        '<!DOCTYPE NETSCAPE-Bookmark-file-1><DL><A HREF="https://escape.example">' +
        '&lt;img src="https://image.example"&gt;</A><A>Missing link</A></DL>'
      )
    });
    await page.getByText("Skipped 1 invalid or unsupported entries.", { exact: false }).waitFor();
    await page.getByText("13 bookmarks", { exact: true }).waitFor();
    assert.equal(await page.locator(".card img").count(), 0);
    await page.getByRole("button", { name: "Rebuild index" }).click();
    await page.getByText("Index rebuilt from 13 saved bookmarks.").waitFor();
    await page.getByRole("button", { name: "Reading / Research" }).click();
    await page.getByText("2 bookmarks", { exact: true }).waitFor();

    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    const mobile = await new AxeBuilder({ page }).analyze();
    assert.deepEqual(mobile.violations.map(({ id }) => id), []);
    const browserVersion = browser.version();
    await stop(application.server);
    application = await start();
    await page.goto(application.url);
    await page.getByText("13 bookmarks", { exact: true }).waitFor();
    await enter("CAFÉ");
    await page.getByText("1 bookmark matching café").waitFor();
    assert.deepEqual(errors, []);
    assert.deepEqual(unexpectedRequests, []);
    console.log(`PASS Chromium ${browserVersion}. Desktop and mobile, import/validation/recovery, AND/OR, score, rebuild, restart, Unicode, 0 axe violations, 0 non-local requests.`);
  } finally {
    if (browser) await browser.close();
    if (application) await stop(application.server);
    rmSync(directory, { recursive: true, force: true });
  }
}

check().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
