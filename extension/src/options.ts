declare const __DEV__: boolean;
import { defaults, Settings, backendOrigin, escapeHtml as esc } from "./policy";
import { configured, service, endpoints } from "./connection";
const root = document.getElementById("options")!;
const input = (id: string) => document.getElementById(id) as HTMLInputElement;
const checked = (value: boolean) => (value ? "checked" : "");
function status(message: string) {
  input("status").textContent = message;
}
async function render(message = "") {
  const p: Settings = {
    ...defaults,
    ...(await chrome.storage.local.get<Settings>(defaults)),
  };
  const { auth } = await chrome.storage.session.get("auth");
  const { welcomed } = await chrome.storage.local.get("welcomed");
  const connected =
    auth?.base === endpoints(p).api &&
    (auth?.until || auth?.expires) > Date.now();
  root.innerHTML = `<div class="shell">
    <header><img width="32" height="32" alt="" src="icons/icon48.png">M-PHISH X</header>
    <h1>${welcomed ? "Protection settings" : "Know before you trust."}</h1>
    <p>M-PHISH X helps you check where sensitive details are going before you share them.</p>
    <section><h2>${!welcomed ? "Start on this device" : p.protectionEnabled ? "Protection is on" : "Protection is paused"}</h2>
    <p>Local checks run on this device, even offline. They check the address and can pause sensitive forms and direct software links on the main page. Other ways a page sends data may go unseen.</p>
    ${!welcomed ? '<button id="start">Use local protection</button>' : '<label><input type="checkbox" id="enabled" ' + checked(p.protectionEnabled) + "> Enable protection</label>"}
    </section>
    ${
      configured || __DEV__ || connected || auth
        ? `<section><h2>${connected ? "Connected" : "Optional account"}</h2>
    <p>${connected ? "Your connection lasts up to eight hours or until you restart the browser." : "Connect to request additional checks from your account. You can keep using local protection without signing in."}</p>
    ${connected || auth || p.manual ? '<button id="logout" class="quiet">Disconnect account</button>' : configured ? '<button class="quiet" id="connect">Connect account</button>' : "<p>Account connection is unavailable in this build.</p>"}
    ${
      connected
        ? `<p>Cloud checks share each website’s address up to the first slash after the host, form destinations, field categories and counts. This can reveal which sites you visit. Private paths, queries, typed values and cookies stay out of these requests. Investigations use your account history settings.</p>
    <label><input type="checkbox" id="consent" ${checked(p.cloudConsent)}> Allow these details to be sent for cloud checks</label>
    <label><input type="checkbox" id="deep" ${checked(p.protectionMode === "deep")}> Automatically request investigations when suggested</label>
    <label><input type="checkbox" id="notifications" ${checked(p.automaticNotifications)}> Show desktop warnings for high risk reports</label>
    <button id="save">Save sharing preferences</button>`
        : ""
    }
    </section>`
        : ""
    }<p role="status" id="status" aria-live="polite">${esc(message)}</p>
    <details><summary>Display and temporary exclusions</summary>
    <label><input type="checkbox" id="badge" ${checked(p.showLowRisk)}> Show a badge for partial checks</label>
    <label>Explanation detail <select id="level"><option value="simple">Simple</option><option value="standard">Standard</option><option value="technical">Technical</option></select></label>
    <p>Skip checks and warnings for one website for an hour.</p>
    <label>Website address<input id="exclude" type="url" placeholder="https://example.com"></label>
    <button class="quiet" id="add">Exclude for one hour</button>
    <ul>${p.exclusions
      .filter((x) => x.expires > Date.now())
      .map(
        (x) =>
          `<li>${esc(x.origin)} · until ${esc(new Date(x.expires).toLocaleTimeString())}</li>`,
      )
      .join("")}</ul>
    <button class="quiet" id="clear">Clear exclusions</button></details>
    ${
      __DEV__ && !auth
        ? `<details><summary>Advanced developer mode</summary>
    <p>Developer builds only. Default service · ${esc(service.api)}. Extension ID · <code>${chrome.runtime.id}</code></p>
    <label>API origin<input id="backend" type="url" value="${esc(p.backendUrl)}"></label>
    <label>Dashboard origin<input id="dashboard" type="url" value="${esc(p.dashboardUrl)}"></label>
    <label>One-time pairing code<input id="code" autocomplete="off"></label>
    <button class="quiet" id="pair">Pair</button></details>`
        : ""
    }
  </div>`;
  const bind = (id: string, fn: () => Promise<void>) => {
    const button = input(id);
    if (button)
      button.onclick = async () => {
        button.disabled = true;
        try {
          await fn();
        } catch {
          status("Could not save this change. Try again.");
        } finally {
          button.disabled = false;
        }
      };
  };
  bind("start", async () => {
    await chrome.storage.local.set({
      welcomed: true,
      protectionEnabled: true,
      cloudConsent: false,
      protectionMode: "local",
    });
    await render("You're ready. Open M-PHISH X on any supported website.");
  });
  bind("enabled", async () => {
    await chrome.storage.local.set({
      protectionEnabled: input("enabled").checked,
    });
    await render("Preference saved.");
  });
  bind("connect", async () => {
    status("Waiting for you to approve the connection…");
    const result = await chrome.runtime.sendMessage({ type: "connect" });
    if (result.availability === "connected")
      await chrome.storage.local.set({
        welcomed: true,
        manual: false,
        cloudConsent: false,
        protectionMode: "local",
      });
    await render(result.message);
  });
  bind("logout", async () => {
    const result = await chrome.runtime.sendMessage({ type: "logout" });
    await chrome.storage.local.set({ manual: false });
    await render(result.message);
  });
  bind("save", async () => {
    const current = (await chrome.storage.session.get("auth")).auth;
    if (
      !auth ||
      current?.token !== auth.token ||
      (current.until || current.expires) <= Date.now()
    )
      return render("Your connection changed. Review your preferences again.");
    const consent = input("consent").checked;
    await chrome.storage.local.set({
      cloudConsent: consent,
      protectionMode: consent
        ? input("deep").checked
          ? "deep"
          : "standard"
        : "local",
      automaticNotifications: consent && input("notifications").checked,
    });
    await render(consent ? "Cloud checks enabled." : "Local checks only.");
  });
  input("level").value = p.explanationLevel;
  input("level").onchange = () =>
    chrome.storage.local.set({ explanationLevel: input("level").value });
  input("badge").onchange = () =>
    chrome.storage.local.set({ showLowRisk: input("badge").checked });
  bind("add", async () => {
    const origin = backendOrigin(input("exclude").value);
    if (!origin) return status("Enter a website origin without a path.");
    await chrome.storage.local.set({
      exclusions: [
        ...p.exclusions.filter(
          (x) => x.expires > Date.now() && x.origin !== origin,
        ),
        { origin, expires: Date.now() + 3600000 },
      ].slice(-30),
    });
    await render("Website excluded for one hour.");
  });
  bind("clear", async () => {
    await chrome.storage.local.set({ exclusions: [] });
    await render("Exclusions cleared.");
  });
  if (__DEV__)
    bind("pair", async () => {
      const api = backendOrigin(input("backend").value),
        web = backendOrigin(input("dashboard").value);
      if (!api || !web)
        return status("Use exact HTTPS origins or HTTP loopback addresses.");
      if (!(await chrome.permissions.request({ origins: [api + "/*"] })))
        return status("Permission declined.");
      const code = input("code").value.trim();
      input("code").value = "";
      await chrome.storage.local.set({
        manual: true,
        backendUrl: api,
        dashboardUrl: web,
        cloudConsent: false,
        protectionMode: "local",
      });
      const result = await chrome.runtime.sendMessage({ type: "pair", code });
      await render(result.message);
    });
}
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.auth?.oldValue && !changes.auth.newValue)
    void render("Account disconnected. Local checks still work.");
});
void render();
