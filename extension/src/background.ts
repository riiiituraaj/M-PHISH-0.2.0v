declare const __DEV__: boolean;
import {
  connect,
  isApprovalDocument,
  disconnect,
  endpoints,
  session,
  clearSession,
  effectiveSettings,
  resetSharing,
} from "./connection";
import {
  defaults,
  Settings,
  Result,
  VERSION,
  originOnly,
  backendOrigin,
  excluded,
  localCheck,
  cleanAction,
  cleanObservations,
} from "./policy";
const pending = new Set<AbortController>();
let generation = 0;
const actions = new Set([
  "password_focused",
  "card_focused",
  "otp_focused",
  "banking_focused",
  "form_focused",
  "form_submit",
  "download_attempt",
]);
const settings = async (): Promise<Settings> =>
  effectiveSettings({
    ...defaults,
    ...(await chrome.storage.local.get<Settings>(defaults)),
  });
const unavailable = (
  message = "Protection unavailable. No safety conclusion can be made.",
): Result => ({
  availability: "unavailable",
  message,
  requires_intervention: false,
});
const reportKey = (tabId: number) => `report:${tabId}`;
import {readTrust,tone} from "../../web/lib/trust";
const checks=new Map<number,number>();
let sequence=0;
const deepChecks=new Set<number>();
const badgeColors={danger:"#ad2638",positive:"#176751",caution:"#855712",neutral:"#46547a"};
async function badge(tabId:number,result:Result){
 const t=readTrust(result.report||result.quick);
 const critical=result.requires_intervention || (t?.state!=="stale" && !!t?.critical_actions.length);
 const text=critical?"!":result.availability==="pending"?"…":
   result.availability==="stale"||t?.state==="stale"?"↻":
   t?.state==="assessed"?String(t.score):result.availability==="excluded"?"":"?";
 await Promise.all([
   chrome.action.setBadgeText({tabId,text}),
   chrome.action.setBadgeBackgroundColor({tabId,color:badgeColors[critical?"danger":tone(t)]})
 ]);
}
async function savedStatus(tabId:number){
 const tab=await chrome.tabs.get(tabId);
 const key=reportKey(tabId);
 const stored=(await chrome.storage.session.get(key))[key];
 const pref=await settings();
 if(!pref.protectionEnabled)return {availability:"paused",message:"Protection paused."};
 if(tab.url && stored?.origin===originOnly(tab.url) && stored.documentId && stored.version===VERSION &&
    (!stored.cloud || (pref.cloudConsent && pref.protectionMode!=="local")) &&
    await validTab(tabId,tab.url,stored.documentId)){
   if(stored.expires>Date.now())return stored.value as Result;
   return {availability:"stale",message:"Stale Assessment. Run a fresh check."};
 }
 return {availability:"unknown",message:"No current assessment. Run a check to begin."};
}
chrome.alarms?.onAlarm.addListener(async alarm=>{
 if(!alarm.name.startsWith("report:"))return;
 const id=Number(alarm.name.slice(7));
 const key=reportKey(id);
 const saved=(await chrome.storage.session.get(key))[key];
 if(!saved)return;
 const status=await savedStatus(id).catch(()=>undefined);
 if(status && status.availability!=="paused")await badge(id,status).catch(()=>{});
});
async function api(
  path: string,
  body?: unknown,
  pairing = false,
): Promise<Record<string, unknown>> {
  const start = generation;
  const s = await settings();
  const base = endpoints(s).api;
  if (
    !pairing &&
    (!s.protectionEnabled || !s.cloudConsent || s.protectionMode === "local")
  )
    throw new Error("Cloud protection is paused or not consented.");
  if (!base)
    throw new Error("Account connection is unavailable in this build.");
  const auth = pairing ? undefined : await session(base);
  const controller = new AbortController();
  pending.add(controller);
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    if (start !== generation) throw new Error("Protection settings changed.");
    const send = (token?: string) =>
      fetch(`${base}${path}`, {
        method: body === undefined ? "GET" : "POST",
        headers: {
          "Content-Type": "application/json",
          ...(!pairing ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit",
        redirect: "error",
        signal: controller.signal,
      });
    let response = await send(auth?.token);
    if (response.status === 401 && auth?.refresh && start === generation) {
      const latest = (await chrome.storage.session.get("auth")).auth;
      if (latest?.token !== auth.token)
        throw Error("Account changed. Check again.");
      const renewed = await session(base, true);
      if (start !== generation) throw Error("Settings changed.");
      response = await send(renewed.token);
    }
    if (response.status === 401 && start === generation) await clearSession();
    if (!response.ok)
      throw new Error(
        response.status === 401
          ? "Reconnect in Settings. Local checks still work."
          : `Analysis service returned ${response.status}.`,
      );
    const payload = await response.json();
    if (payload?.success === false || !payload?.data)
      throw new Error("Invalid analysis response.");
    if (start !== generation) throw new Error("Protection settings changed.");
    return payload.data;
  } finally {
    clearTimeout(timer);
    pending.delete(controller);
  }
}
async function validTab(
  tabId: number,
  url: string,
  documentId?: string,
): Promise<boolean> {
  try {
    const tab = await chrome.tabs.get(tabId);
    if (tab.url !== url) return false;
    if (documentId) {
      const frame = await chrome.webNavigation.getFrame({ tabId, frameId: 0 });
      if (frame?.documentId !== documentId) return false;
    }
    return true;
  } catch {
    return false;
  }
}
async function inspect(tabId:number, exactUrl:string, deep=false, observations?:unknown,documentId?:string):Promise<Result>{
 if(!deep && observations && deepChecks.has(tabId))return savedStatus(tabId);
 const run=++sequence;
 checks.set(tabId,run);
 if(deep)deepChecks.add(tabId);
 try{return await runCheck(run,tabId,exactUrl,deep,observations,documentId);}
 finally{if(checks.get(tabId)===run)deepChecks.delete(tabId);}
}
async function runCheck(
  run:number,
  tabId: number,
  exactUrl: string,
  deep = false,
  observations?: unknown,
  documentId?: string,
): Promise<Result> {
  const start = generation;
  const s = await settings();
  const url = originOnly(exactUrl);
  if (!s.protectionEnabled)
    return { availability: "paused", message: "Protection paused." };
  if (!url || excluded(url, s))
    return {
      availability: "excluded",
      message: "This page is unsupported or temporarily excluded.",
    };
  const current=async()=>start===generation && checks.get(tabId)===run && !!documentId &&
    await validTab(tabId,exactUrl,documentId) && checks.get(tabId)===run && start===generation;
  const save=async(value:Result)=>{
    if(!await current())return false;
    const trust=readTrust(value.report||value.quick);
    const expires=trust?Date.parse(trust.expires_at):Date.now()+60000;
    const key=reportKey(tabId);
    value.checked_at=Date.now();
    await chrome.storage.session.set({[key]:{value,origin:url,documentId,expires,version:VERSION,cloud:!!trust}});
    if(!await current())return false;
    await badge(tabId,value);
    if(expires>Date.now())void chrome.alarms?.create(key,{when:expires});
    return true;
  };
  let result = localCheck(exactUrl);
  if (s.protectionMode !== "local" && s.cloudConsent) {
    if (start !== generation || !(await validTab(tabId, exactUrl, documentId)))
      return unavailable("Page changed.");
    try {
      await save({availability:"pending",message:"Checking the address…"});
      const obs = cleanObservations(observations);
      const quick = await api("/api/v1/quick-check", {
        url,
        context: obs ? { observations: obs } : {},
      });
      if(!readTrust(quick) || quick.url!==url)throw Error("No matching quick assessment.");
      result = {
        availability: "partial",
        message:
          "URL check completed. Redacted paths and queries and unobserved content limit coverage.",
        quick,
      };
      if (
        start !== generation ||
        !(await validTab(tabId, exactUrl, documentId))
      )
        throw Error("Page changed.");
      if (deep || (s.protectionMode === "deep" && quick.deep_required)) {
        deepChecks.add(tabId);
        await save({...result,availability:"pending",message:"Quick check complete. Investigating the public website…"});
        const job = await api("/api/v1/investigations", {
          url,
          context: obs ? { observations: obs } : {},
        });
        const deadline = Date.now() + 30000;
        while (Date.now() < deadline) {
          if (
            start !== generation ||
            !(await validTab(tabId, exactUrl, documentId))
          )
            throw new Error("Page or settings changed.");
          const report = await api(
            `/api/v1/investigations/${encodeURIComponent(String(job.id))}`,
          );
          if (report.status === "COMPLETED") {
            if(report.id!==job.id || report.url!==url || !readTrust(report)) throw Error("No matching report.");
            result = {
              availability: "partial",
              message: String(
                report.recommendation ||
                  "Review the completed checks and their limitations.",
              ),
              report,
            };
            break;
          }
          if (["FAILED", "CANCELLED"].includes(String(report.status)))
            throw new Error(
              `Investigation ${String(report.status).toLowerCase()}.`,
            );
          await new Promise((resolve) => setTimeout(resolve, 750));
        }
        if (!result.report)
          throw new Error(
            "Investigation still pending; open history in the dashboard.",
          );
      }
    } catch (error) {
      const local = localCheck(exactUrl);
      result = {
        ...unavailable(),
        message:
          (error instanceof TypeError
            ? "Cloud check offline."
            : error instanceof Error
              ? error.message
              : "Cloud check unavailable.") +
          " Local check · " +
          local.message,
        evidence: local.evidence,
      };
    }
  }
  if (await save(result)) {
    await chrome.tabs
      .sendMessage(
        tabId,
        {
          type: "assessment",
          url: exactUrl,
          result: { availability: result.availability },
        },
        { frameId: 0 },
      )
      .catch(() => {});
    if (
      chrome.notifications &&
      s.automaticNotifications &&
      result.report &&
      ["HIGH", "CRITICAL"].includes(String(result.report.classification))
    )
      chrome.notifications.create(`m-phish-${tabId}`, {
        type: "basic",
        iconUrl: "icons/icon128.png",
        title: "M-PHISH: review this page",
        message: String(
          result.report.recommendation || "Review the observed evidence.",
        ).slice(0, 300),
      });
  } else
    return {
      availability: "stale",
      message: "The page changed. Run a new check.",
    };
  return result;
}
function trustedPage(sender: chrome.runtime.MessageSender): boolean {
  return (
    sender.id === chrome.runtime.id &&
    (sender.frameId === undefined || sender.frameId === 0) &&
    !!sender.url &&
    ["popup.html", "options.html"].some(
      (page) => sender.url === chrome.runtime.getURL(page),
    )
  );
}
async function handle(
  message: Record<string, unknown>,
  sender: chrome.runtime.MessageSender,
): Promise<unknown> {
  if (sender.id !== chrome.runtime.id) return unavailable("Invalid sender.");
  if (message.type === "approval-document")
    return { approval: isApprovalDocument(sender) };
  if (trustedPage(sender)) {
    if (message.type === "connect") {await invalidate();return connect();}
    if (__DEV__ && message.type === "pair" && (await settings()).manual) {
      if (typeof message.code !== "string" || message.code.length > 256)
        return unavailable("Invalid pairing code.");
      await invalidate();
      const data = await api(
        "/api/v1/auth/pair/exchange",
        { code: message.code, extension_id: chrome.runtime.id },
        true,
      );
      const s = await settings();
      if (
        typeof data.access_token !== "string" ||
        typeof data.expires_in !== "number"
      )
        throw new Error("Invalid pairing response.");
      await chrome.storage.session.set({
        auth: {
          token: data.access_token,
          base: backendOrigin(s.backendUrl),
          expires: Date.now() + Math.min(data.expires_in, 1800) * 1000,
        },
      });
      return {
        availability: "paired",
        message:
          "Paired for up to 30 minutes. Browser restart clears this pairing.",
      };
    }
    if (message.type === "logout") {
      const s = await settings();
      await invalidate();

      return { availability: "unpaired", message: await disconnect(s) };
    }
    if (message.type === "inspect" && Number.isInteger(message.tabId)) {
      const tab = await chrome.tabs.get(Number(message.tabId));
      if (!tab.url) return unavailable();
      const documentId = (
        await chrome.webNavigation.getFrame({ tabId: tab.id!, frameId: 0 })
      )?.documentId;
      if (!documentId) return unavailable("Reload the website and try again.");
      return inspect(
        Number(message.tabId),
        tab.url,
        message.deep === true,
        undefined,
        documentId,
      );
    }
    if (message.type === "status" && Number.isInteger(message.tabId)) {
      return savedStatus(Number(message.tabId));
    }
    return unavailable("Unsupported extension command.");
  }
  const s = await settings();
  if (!s.protectionEnabled)
    return { availability: "paused", message: "Protection paused." };
  if (
    sender.frameId !== 0 ||
    sender.tab?.id === undefined ||
    typeof sender.url !== "string" ||
    message.url !== sender.url ||
    !originOnly(sender.url) ||
    !(await validTab(sender.tab.id, sender.url, sender.documentId))
  )
    return unavailable("Page context changed or is unsupported.");
  if (excluded(sender.url, s))
    return {
      availability: "excluded",
      message: "Origin temporarily excluded.",
    };
  if (message.type === "review" && sender.documentId) {
    await chrome.tabs.create({
      url:
        chrome.runtime.getURL("popup.html") +
        "?review=" +
        sender.tab.id +
        "&doc=" +
        encodeURIComponent(sender.documentId),
    });
    return { availability: "pending" };
  }
  if (message.type === "observations")
    return inspect(
      sender.tab.id,
      sender.url,
      false,
      message.observations,
      sender.documentId,
    );
  if (
    message.type !== "interaction-event" ||
    !actions.has(String(message.action_type))
  )
    return unavailable("Unsupported interaction.");
  if(["form_submit","download_attempt"].includes(String(message.action_type))){
    const tabId=sender.tab.id;
    await badge(tabId,{availability:"partial",message:"Review this action.",requires_intervention:true});
    void chrome.alarms?.create(reportKey(tabId),{when:Date.now()+60000});
  }
  if (s.protectionMode === "local" || !s.cloudConsent) {
    const details = cleanAction(message.action_details);
    const target = details.form_action || details.destination;
    const messageText = details.is_executable
      ? "This file type can run software. Its contents have not been scanned. Only continue if you expected the file."
      : !target
        ? "We could not determine where the form sends your details."
        : String(target).startsWith("http:")
          ? "This form sends details over an unencrypted connection. Avoid sharing sensitive details."
          : target !== originOnly(sender.url)
            ? "This form sends details to a different website. It may be a service provider. Check that you recognize the recipient."
            : "This form requests sensitive details. We could not verify who runs this site. Check the address before continuing.";
    return {
      ...localCheck(sender.url),
      requires_intervention: true,
      message: messageText,
    };
  }
  const start = generation;
  try {
    const data = await api("/api/v1/dynamic-trust/evaluate", {
      url: originOnly(sender.url),
      action_type: message.action_type,
      action_details: cleanAction(message.action_details),
      context: { observations: cleanObservations(message.observations) },
    });
    if (
      start !== generation ||
      !(await validTab(sender.tab.id, sender.url, sender.documentId))
    )
      return {
        availability: "stale",
        message: "Page changed; assessment discarded.",
      };
    return {
      availability: "partial",
      message: String(
        (data.intervention_modal as Record<string, unknown> | undefined)
          ?.message || "Review the observed interaction.",
      ),
      requires_intervention: data.requires_intervention === true,
    };
  } catch (error) {
    return unavailable(error instanceof Error ? error.message : undefined);
  }
}
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (!message || typeof message !== "object") return;
  handle(message, sender)
    .then(reply)
    .catch((error) =>
      reply(unavailable(error instanceof Error ? error.message : undefined)),
    );
  return true;
});
async function invalidate(auth = false) {
  generation++;
  checks.clear();deepChecks.clear();
  for (const controller of pending) controller.abort();
  pending.clear();
  const all = await chrome.storage.session.get(null);
  await chrome.storage.session.remove(
    Object.keys(all).filter((x) => auth || x.startsWith("report:")),
  );
  for (const tab of await chrome.tabs.query({})) {
    if (tab.id === undefined) continue;
    await chrome.action
      .setBadgeText({ tabId: tab.id, text: "" })
      .catch(() => {});
    chrome.tabs
      .sendMessage(tab.id, { type: "settings-changed" })
      .catch(() => {});
    chrome.notifications?.clear(`m-phish-${tab.id}`);
  }
}
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.auth?.oldValue && !changes.auth.newValue)
    void invalidate();
  if (area !== "local") return;
  if (Object.keys(changes).some((key) => key in defaults))
    void invalidate(!!changes.backendUrl || !!changes.manual);
});
async function navigation(details: {
  tabId: number;
  frameId: number;
  url: string;
  documentId?: string;
}) {
  if (details.frameId !== 0) return;
  checks.delete(details.tabId);deepChecks.delete(details.tabId);
  await chrome.storage.session.remove(reportKey(details.tabId));
  chrome.tabs
    .sendMessage(details.tabId, { type: "navigation" }, { frameId: 0 })
    .catch(() => {});
  await chrome.action.setBadgeText({ tabId: details.tabId, text: "" });
  if (originOnly(details.url))
    void inspect(
      details.tabId,
      details.url,
      false,
      undefined,
      details.documentId,
    );
}
chrome.webNavigation.onCommitted.addListener(navigation);
chrome.webNavigation.onHistoryStateUpdated.addListener(navigation);
chrome.webNavigation.onReferenceFragmentUpdated.addListener(navigation);
chrome.tabs.onRemoved.addListener((tabId) => {
  checks.delete(tabId);deepChecks.delete(tabId);
  void chrome.alarms?.clear(reportKey(tabId));
  void chrome.storage.session.remove(reportKey(tabId));
});
chrome.runtime.onStartup.addListener(async () => {
  if (!(await chrome.storage.session.get("auth")).auth) await resetSharing();
});
chrome.runtime.onInstalled.addListener(async (details) => {
  const current = await chrome.storage.local.get<Settings>(defaults);
  if (details.reason === "install" || details.reason === "update")
    await chrome.storage.local.set({
      ...defaults,
      ...current,
      protectionEnabled:
        details.reason === "install" ? false : current.protectionEnabled,
      protectionMode: "local",
      cloudConsent: false,
      manual: false,
      automaticNotifications: false,
    });
  await chrome.storage.session.setAccessLevel({
    accessLevel: "TRUSTED_CONTEXTS",
  });
  if (details.reason === "install") chrome.runtime.openOptionsPage();
});
