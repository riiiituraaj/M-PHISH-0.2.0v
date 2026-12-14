import {
  defaults,
  Settings,
  Result,
  escapeHtml as esc,
  originOnly,
  excluded,
} from "./policy";
import { configured, endpoints, effectiveSettings } from "./connection";
const root = document.getElementById("app")!;
const query = new URLSearchParams(location.search);
let tabId: number | undefined,
  address = "",
  doc = "",
  seq = 0;
let prefs: Settings = { ...defaults };
const header =
  '<header><img alt="" width="28" height="28" src="icons/icon32.png"> M-PHISH X <button class="link" id="settings">Settings</button></header>';
function settings() {
  document.getElementById("settings")!.onclick = () =>
    chrome.runtime.openOptionsPage();
}
let linked = false;
function render(result: Result) {
  const report = result.report;
  const reasons = (report?.evidence || result.evidence || []) as {
    title: string;
    description: string;
    id: string;
  }[];
  const cloud = prefs.cloudConsent && prefs.protectionMode !== "local";
  const state = !prefs.protectionEnabled
    ? "Protection paused"
    : cloud
      ? "Cloud checks enabled"
      : "Local protection is on";
  const warning = ["HIGH", "MEDIUM", "CRITICAL"].includes(
    String(report?.classification || result.quick?.tier),
  );
  const title = !prefs.protectionEnabled
    ? "Checks are off"
    : result.availability === "pending"
      ? "Checking…"
      : result.availability === "unavailable"
        ? "Check unavailable"
        : result.availability === "excluded"
          ? "Checks skipped"
          : warning
            ? "Review recommended"
            : report?.classification === "LOW"
              ? "No specific concern detected"
              : "Not enough information";
  const canCheck =
    prefs.protectionEnabled && tabId !== undefined && !excluded(address, prefs);
  root.innerHTML = `<main class="popup">${header}<p class="state">${state}</p>
    <small>Current website</small><strong class="host">${esc(address || "No supported website")}</strong>
    <h1>${title}</h1><p role="status">${esc(!prefs.protectionEnabled ? "Resume protection to check this page." : result.message)}</p>
    ${
      canCheck
        ? `<button id="check" ${result.availability === "pending" ? "disabled" : ""}>Check this website</button>
    ${cloud ? `<button class="quiet" id="deep" ${result.availability === "pending" ? "disabled" : ""}>Request investigation</button>` : ""}`
        : ""
    }
    ${report?.id && endpoints(prefs).web ? '<button id="report" class="quiet">View full report</button>' : ""}
    ${
      prefs.explanationLevel !== "simple" && canCheck
        ? `<details><summary>What was checked</summary>
    ${reasons
      .slice(0, 6)
      .map(
        (e) =>
          `<p><strong>${esc(e.title)}</strong> ${esc(e.description)}${prefs.explanationLevel === "technical" ? " · " + esc(e.id) : ""}</p>`,
      )
      .join("")}
    <p>Address checks omit private paths and queries. They cannot verify the owner or every action on the page.</p></details>`
        : ""
    }
    ${canCheck && result.availability !== "pending" ? `<details><summary>Recent activity</summary><p>${result.availability === "unknown" ? "No current check in this tab." : "Latest check in this tab · " + esc(result.message)}</p><p>Only the current tab’s latest result is shown. Other visits aren’t listed.</p></details>` : ""}
    ${configured && !linked && !prefs.manual ? '<button class="quiet" id="connect">Connect account</button><small>Open settings to approve private investigations.</small>' : ""}
    <button class="link" id="toggle">${prefs.protectionEnabled ? "Pause" : "Resume"} protection</button></main>`;
  settings();
  document
    .getElementById("connect")
    ?.addEventListener("click", () => chrome.runtime.openOptionsPage());
  document.getElementById("toggle")!.onclick = async () => {
    await chrome.storage.local.set({
      protectionEnabled: !prefs.protectionEnabled,
    });
  };
  for (const id of ["check", "deep"])
    document
      .getElementById(id)
      ?.addEventListener("click", () => void inspect(id === "deep"));
  document.getElementById("report")?.addEventListener("click", () =>
    chrome.tabs.create({
      url:
        endpoints(prefs).web +
        "/investigations/" +
        encodeURIComponent(String(report?.id)),
    }),
  );
}
async function inspect(deep: boolean) {
  const run = ++seq;
  render({ availability: "pending", message: "Waiting for your check." });
  const result = await chrome.runtime
    .sendMessage({ type: "inspect", tabId, deep })
    .catch(() => ({
      availability: "unavailable",
      message: "Could not finish this check.",
    }));
  if (run === seq) render(result);
}
async function review() {
  if (tabId === undefined || !doc) return false;
  const send = (type: string, id?: string) =>
    chrome.tabs
      .sendMessage(tabId!, { type, id }, { documentId: doc })
      .catch(() => null);
  const info = await send("pending");
  if (!info || info.until <= Date.now() || info.origin !== address)
    return false;
  root.innerHTML = `<main class="popup warning">${header}<p class="state">Action paused</p><h1>Review before continuing</h1>
    <p>${esc(info.message)}</p><small>From</small><strong class="host">${esc(info.origin)}</strong>
    <small>To</small><strong class="host">${esc(info.destination || "Unknown recipient")}</strong>
    <p>${info.fields.length ? "Requested information · " + esc(info.fields.join(", ")) : "Software download"}</p>
    <button id="cancel">Cancel action</button>${info.destination ? '<button class="quiet" id="continue">Continue once</button>' : ""}
    <p>Only this action can continue. Other ways the site shares data may go unseen.</p></main>`;
  settings();
  for (const id of ["cancel", "continue"])
    document.getElementById(id)?.addEventListener(
      "click",
      async (e) => {
        if (!e.isTrusted) return;
        const done = await send(id, info.id);
        root.textContent = done
          ? id === "cancel"
            ? "Action cancelled."
            : "Review complete. Return to the website."
          : "This request is no longer current.";
      },
      { once: false },
    );
  return true;
}
async function init() {
  const run = ++seq;
  prefs = await effectiveSettings({
    ...defaults,
    ...(await chrome.storage.local.get<Settings>(defaults)),
  });
  const { auth } = await chrome.storage.session.get("auth");
  linked =
    !!auth &&
    auth.base === endpoints(prefs).api &&
    (auth.until || auth.expires) > Date.now();
  const dedicated = query.has("review");
  const tab = dedicated
    ? await chrome.tabs.get(Number(query.get("review"))).catch(() => undefined)
    : (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  address = originOnly(tab?.url) || "";
  tabId = address ? tab?.id : undefined;
  doc =
    tabId === undefined
      ? ""
      : (await chrome.webNavigation.getFrame({ tabId, frameId: 0 }))
          ?.documentId || "";
  if (run !== seq) return;
  if (
    prefs.protectionEnabled &&
    (!dedicated || query.get("doc") === doc) &&
    (await review())
  )
    return;
  if (dedicated) {
    root.textContent = "This request is no longer current.";
    return;
  }
  const result =
    tabId === undefined
      ? { availability: "unknown", message: "Open a website to run a check." }
      : await chrome.runtime.sendMessage({ type: "status", tabId });
  if (run === seq) render(result);
}
chrome.storage.onChanged.addListener((_changes, area) => {
  if (area === "local" || (area === "session" && _changes.auth)) void init();
});
void init();
