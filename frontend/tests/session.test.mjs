import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:http";
import { createServer as createSocket } from "node:net";
import { setTimeout as delay } from "node:timers/promises";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { verifyBrowserSession } from "./browser-session.mjs";

const frontend = fileURLToPath(new URL("..", import.meta.url));

async function listen(server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return server.address().port;
}

function dashboard(income) {
  return {
    asOf: "2026-11-20",
    currency: "INR",
    availability: {
      healthScore: false, upcomingBills: false, leaks: false,
      reasons: {
        healthScore: "insufficient_data",
        upcomingBills: "no_tracked_recurring_payments",
        leaks: "insufficient_history",
      },
    },
    healthScore: null,
    thisMonth: { month: "2026-11", income, expenses: "0.00", investments: "0.00", savingsRate: 1 },
    netSurplusThisMonth: income,
    cashflow: [{ month: "2026-11", income, expenses: "0.00" }],
    spendingByCategory: [], upcomingBills: [], upcomingBillsTotal: null,
    leaks: [], leaksMonthlyTotal: null, algorithmVersion: "dashboard-1.1",
  };
}

function makeApi() {
  const users = new Map();
  const sessions = new Map();
  const revoked = new Set();
  const server = createServer(async (request, response) => {
    const reply = (status, data) => {
      response.writeHead(status, { "Content-Type": "application/json" });
      response.end(JSON.stringify(data));
    };
    const path = request.url.replace(/^\/api\/v1/, "");
    if (path === "/auth/register" || path === "/auth/login") {
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      const { fullName, email, password } = JSON.parse(Buffer.concat(chunks));
      if (path === "/auth/register") {
        if (users.has(email)) return reply(409, {});
        const user = { id: email, fullName, email, createdAt: "2026-11-20" };
        users.set(email, { user, password });
        return reply(201, user);
      }
      const record = users.get(email);
      if (!record || record.password !== password) return reply(401, {});
      const expiresIn = record.user.fullName === "Short" ? 6 : 3600;
      const exp = Math.floor(Date.now() / 1000) + expiresIn;
      const payload = Buffer.from(JSON.stringify({ sub: email, exp })).toString("base64url");
      const accessToken = `fixture.${payload}.signature`;
      sessions.set(accessToken, { user: record.user, exp });
      return reply(200, { accessToken, expiresIn, tokenType: "bearer" });
    }

    const session = sessions.get(request.headers.authorization?.replace(/^Bearer /, ""));
    if (!session || session.exp * 1000 <= Date.now() || revoked.has(session.user.fullName)) {
      return reply(401, {});
    }
    const { user } = session;
    if (path === "/auth/me") return reply(200, user);
    if (path === "/dashboard/overview") {
      if (user.fullName === "Expired") return reply(401, {});
      if (user.fullName === "Offline") return reply(503, {});
      return reply(200, dashboard(user.fullName === "Asha" ? "1000.25" : "20.00"));
    }
    if (path === "/accounts") {
      return reply(200, { items: [{
        id: user.id, name: `${user.fullName} savings`, accountType: "savings",
        institution: null, last4: null, isActive: true, currentBalance: null, balanceAsOf: null,
      }] });
    }
    if (path === "/profile") {
      return reply(200, {
        exists: user.fullName === "Asha",
        monthlyIncome: "2500.50", incomeType: "salaried", dependents: 1, cityTier: 2,
        taxRegime: null, riskAppetite: null, emergencyFundTargetMonths: 6, lowBalanceThreshold: null,
        createdAt: null, updatedAt: null,
      });
    }
    return reply(404, {});
  });
  return { server, revoke: (name) => revoked.add(name) };
}

function decodeAttribute(value) {
  const entities = { amp: "&", quot: '"', lt: "<", gt: ">", "#x27": "'" };
  return value.replace(/&(amp|quot|lt|gt|#x27);/g, (_, entity) => entities[entity]);
}

function formAction(html, fields) {
  // Submit the progressive-enhancement form the same way a browser without JavaScript does.
  const body = new FormData();
  for (const input of html.matchAll(/<input\b[^>]*>/g)) {
    const name = input[0].match(/\bname="([^"]+)"/)?.[1];
    if (!name?.startsWith("$ACTION_")) continue;
    const value = input[0].match(/\bvalue="([^"]*)"/)?.[1] ?? "";
    body.append(decodeAttribute(name), decodeAttribute(value));
  }
  assert.ok([...body.keys()].length, "expected a rendered Next form action");
  for (const [key, value] of Object.entries(fields)) body.append(key, value);
  return body;
}

async function assertLoginRedirect(response, expired = false) {
  const target = expired ? "/login?expired=1" : "/login";
  const location = response.headers.get("location");
  if (location) {
    assert.equal(location, target);
    return;
  }
  // With a streamed shell, Next sends the redirect in the HTML.
  const html = await response.text();
  assert.ok(html.includes(`NEXT_REDIRECT;replace;${target};`) || html.includes(`url=${target}"`));
  assert.doesNotMatch(html, /Financial health score unavailable|Where your money went/);
}

test("session forms, private routes, per-user financial data and sign-out", { timeout: 90_000 }, async (t) => {
  const { server: api, revoke } = makeApi();
  const apiPort = await listen(api);
  t.after(() => api.close());
  const socket = createSocket();
  const nextPort = await listen(socket);
  await new Promise((resolve) => socket.close(resolve));
  const host = `http://127.0.0.1:${nextPort}`;
  const next = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start",
    "--hostname", "127.0.0.1", "--port", String(nextPort)], {
    cwd: frontend,
    env: { ...process.env, PAISAPILOT_API_BASE_URL: `http://127.0.0.1:${apiPort}/api/v1`,
      NEXT_TELEMETRY_DISABLED: "1" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  t.after(() => next.kill());
  let output = "";
  next.stdout.on("data", (chunk) => { output += chunk; });
  next.stderr.on("data", (chunk) => { output += chunk; });

  const request = (path, init) => fetch(host + path, { redirect: "manual", ...init });
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await request("/register");
      await response.text();
      if (response.ok) break;
    } catch {}
    assert.ok(attempt < 100 && next.exitCode === null, output);
    await delay(200);
  }

  async function submit(path, fields, cookie) {
    const headers = cookie ? { Cookie: cookie } : {};
    const html = await (await request(path, { headers })).text();
    return request(path, { method: "POST", headers, body: formAction(html, fields) });
  }

  await assertLoginRedirect(await request("/dashboard"));
  await assertLoginRedirect(await request("/settings"));
  await assertLoginRedirect(await request("/transactions"));
  await assertLoginRedirect(await request("/dashboard", {
    headers: { Cookie: "paisapilot_session=expired" },
  }), true);

  const invalid = await submit("/login", { email: "unknown@example.com", password: "sample-test" });
  assert.match(await invalid.text(), /Email or password is incorrect/);
  assert.equal(invalid.headers.get("set-cookie"), null);

  async function registerAndLogin(fullName) {
    const credentials = { email: `${fullName.toLowerCase()}@example.com`, password: "sample-test" };
    const registration = await submit("/register", { ...credentials, fullName });
    assert.equal(registration.headers.get("location"), "/login?registered=1");
    assert.equal(registration.headers.get("set-cookie"), null);
    const login = await submit("/login", credentials);
    assert.equal(login.headers.get("location"), "/dashboard");
    const session = login.headers.get("set-cookie");
    assert.ok(session);
    assert.match(session, /HttpOnly/i);
    assert.match(session, /Secure/i);
    assert.match(session, /SameSite=Lax/i);
    assert.match(session, /Max-Age=3600/i);
    return session.split(";")[0];
  }

  const asha = await registerAndLogin("Asha");
  const rohan = await registerAndLogin("Rohan");

  for (const [cookie, amount, own, other] of [
    [asha, /1,000\.25/, "Asha savings", "Rohan savings"],
    [rohan, /₹20/, "Rohan savings", "Asha savings"],
  ]) {
    const headers = { Cookie: cookie };
    const html = await (await request("/dashboard", { headers })).text();
    assert.match(html, amount);
    assert.match(html, /Financial health score unavailable/);
    assert.match(html, /No spending recorded this month/);
    assert.ok(!html.includes(cookie.split("=")[1]), "session token must stay on the server");
    const settings = await (await request("/settings", { headers })).text();
    assert.ok(settings.includes(own));
    assert.ok(!settings.includes(other));
    if (cookie === asha) {
      assert.match(settings, /2,500\.5/);
      assert.match(settings, /salaried/);
    } else {
      assert.match(settings, /No financial profile yet/);
      assert.doesNotMatch(settings, /2,500\.5/);
    }
  }

  const signedOut = await submit("/settings", {}, asha);
  assert.equal(signedOut.headers.get("location"), "/login");
  assert.match(signedOut.headers.get("set-cookie"), /paisapilot_session=;.*(?:Max-Age=0|Expires=Thu, 01 Jan 1970)/i);
  await assertLoginRedirect(await request("/dashboard"));

  const expired = await registerAndLogin("Expired");
  await assertLoginRedirect(await request("/dashboard", { headers: { Cookie: expired } }), true);

  const offline = await registerAndLogin("Offline");
  const error = await request("/dashboard", { headers: { Cookie: offline } });
  const errorPage = await error.text();
  assert.match(errorPage, /Could not load your dashboard/);
  assert.doesNotMatch(errorPage, /Sample data|Where your money went/);

  for (const fullName of ["Browser", "Short"]) {
    const registration = await submit("/register", {
      fullName, email: `${fullName.toLowerCase()}@example.com`, password: "sample-test",
    });
    assert.equal(registration.headers.get("location"), "/login?registered=1");
  }
  await t.test("hydrated Edge navigation and session expiry", () => verifyBrowserSession(host, revoke));
});
