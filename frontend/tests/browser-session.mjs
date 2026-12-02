import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

async function until(check, label, timeout = 10_000) {
  const end = Date.now() + timeout;
  do {
    if (await check()) return;
    await delay(75);
  } while (Date.now() < end);
  assert.fail(`Timed out waiting for ${label}`);
}

export async function verifyBrowserSession(host, revoke) {
  const browserPath = process.env.PAISAPILOT_BROWSER_PATH ??
    join(process.env["ProgramFiles(x86)"] ?? "C:/Program Files (x86)", "Microsoft/Edge/Application/msedge.exe");
  const temp = resolve(tmpdir());
  const profile = await mkdtemp(join(temp, "paisapilot-browser-"));
  const browser = spawn(browserPath, [
    "--headless=new", "--disable-gpu", "--no-first-run", "--disable-background-networking",
    "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank",
  ], { stdio: "ignore", windowsHide: true });
  let launchError;
  browser.on("error", (error) => { launchError = error; });
  let socket;

  try {
    let target;
    await until(async () => {
      if (launchError) throw launchError;
      try {
        const port = (await readFile(join(profile, "DevToolsActivePort"), "utf8")).split(/\r?\n/)[0];
        const response = await fetch(`http://127.0.0.1:${port}/json/list`);
        target = (await response.json()).find(({ type }) => type === "page");
        return Boolean(target);
      } catch (error) {
        if (error.code === "ENOENT" || error instanceof TypeError) return false;
        throw error;
      }
    }, "Edge DevTools");

    socket = new WebSocket(target.webSocketDebuggerUrl);
    await once(socket, "open");
    let sequence = 0;
    const pending = new Map();
    socket.addEventListener("message", ({ data }) => {
      const { id, error, result } = JSON.parse(data);
      const operation = pending.get(id);
      if (!operation) return;
      pending.delete(id);
      if (error) operation.reject(new Error(error.message));
      else operation.resolve(result);
    });
    const command = (method, params = {}) => new Promise((resolve, reject) => {
      const id = ++sequence;
      pending.set(id, { resolve, reject });
      socket.send(JSON.stringify({ id, method, params }));
    });
    await command("Emulation.setDeviceMetricsOverride", {
      width: 1440, height: 900, deviceScaleFactor: 1, mobile: false,
    });
    const evaluate = async (expression) => {
      const response = await command("Runtime.evaluate", { expression, returnByValue: true });
      if (response.exceptionDetails) throw new Error(response.exceptionDetails.text);
      return response.result.value;
    };
    const wait = (expression) => until(async () => {
      try {
        return await evaluate(expression);
      } catch (error) {
        if (/context|navigat/i.test(error.message)) return false;
        throw error;
      }
    }, expression);
    const go = (path) => command("Page.navigate", { url: host + path });
    const pathIs = (path) => `location.pathname === ${JSON.stringify(path)}`;
    const visible = (text) => `document.body?.innerText.includes(${JSON.stringify(text)})`;
    const click = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
    const loginReady = () => wait(`${pathIs("/login")} && !!document.querySelector("input[name=password]")`);
    async function login(name) {
      await loginReady();
      await evaluate(`(() => {
        const form = document.querySelector('input[name="email"]').form;
        form.elements.email.value = ${JSON.stringify(name.toLowerCase() + "@example.com")};
        form.elements.password.value = "sample-test";
        form.requestSubmit();
      })()`);
      await wait(`${pathIs("/dashboard")} && ${visible("Figures for")}`);
    }
    const privateContentAbsent = async () => {
      assert.equal(await evaluate(visible("Figures for")), false);
      assert.equal(await evaluate(visible("savings")), false);
    };

    await go("/login");
    await login("Browser");
    assert.equal(await evaluate('document.cookie.includes("paisapilot_session")'), false);
    const { cookies } = await command("Network.getCookies");
    assert.ok(cookies.find(({ name, httpOnly }) => name === "paisapilot_session" && httpOnly));

    await click('a[href="/settings"]');
    await wait(`${pathIs("/settings")} && ${visible("Browser savings")}`);
    await click('nav a[href="/dashboard"]');
    await wait(`${pathIs("/dashboard")} && ${visible("Figures for")}`);
    revoke("Browser");
    await click('a[href="/settings"]');
    await loginReady();
    await wait('location.search === "?expired=1"');
    await privateContentAbsent();

    await login("Short");
    await click('a[href="/settings"]');
    await wait(visible("Short savings"));
    await loginReady();
    await wait('location.search === "?expired=1"');
    await privateContentAbsent();

    await login("Asha");
    await evaluate(`[...document.querySelectorAll('button[type=submit]')]
      .find(button => button.textContent === 'Sign out' && button.getClientRects().length).click()`);
    await loginReady();
    await go("/settings");
    await loginReady();
    await privateContentAbsent();
    await evaluate("history.back()");
    await loginReady();
    await privateContentAbsent();
  } finally {
    socket?.close();
    if (browser.exitCode === null && browser.pid) {
      browser.kill();
      await once(browser, "exit");
    }
    assert.equal(dirname(resolve(profile)), temp);
    await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
}
