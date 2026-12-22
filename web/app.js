"use strict";

const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const number = new Intl.NumberFormat("en-IN");
const day = new Intl.DateTimeFormat("en-IN", {dateStyle: "medium", timeZone: "Asia/Kolkata"});
const clock = new Intl.DateTimeFormat("en-IN", {timeStyle: "short", timeZone: "Asia/Kolkata"});
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

let token = sessionStorage.getItem("gold-token");
let state;
let events = [];
let view = "ledger";
let busy = false;
let retry;
let serverClock;

function node(tag, text = "", className = "") {
  const item = document.createElement(tag);
  item.textContent = text;
  if (className) item.className = className;
  return item;
}

function action(parent, label, run, className = "") {
  const button = node("button", label, className);
  button.type = "button";
  button.dataset.lock = "";
  button.disabled = busy;
  button.addEventListener("click", run);
  parent.append(button);
  return button;
}

function rupees(value) {
  if (value == null) return "—";
  const [whole, fraction] = String(value).split(".");
  return "₹" + number.format(BigInt(whole)) + "." + (fraction || "00");
}

function formatDay(value) {
  if (!value) return "—";
  return day.format(new Date(value.length === 10 ? value + "T12:00:00+05:30" : value));
}

function formattedTime(value, date = false) {
  const valueDate = new Date(value);
  const text = (date ? day.format(valueDate) + ", " : "") + clock.format(valueDate) + " IST";
  const time = node("time", text);
  time.dateTime = value;
  return time;
}

function label(value) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

class RequestError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.status = status;
  }
}

async function api(path, body, key) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token && !["/health", "/sessions"].includes(path)) headers.Authorization = "Bearer " + token;
  if (key) headers["Idempotency-Key"] = key;
  let response;
  try {
    response = await fetch(path, {
      headers,
      method: body === undefined ? "GET" : "POST",
      body: JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new RequestError("Could not reach Aurum. Check the local server and try again.");
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = result.message || (typeof result.detail === "string" ? result.detail : "");
    throw new RequestError(message || "Request failed. Refresh the dashboard and try again.", response.status);
  }
  return result;
}

function showError(error) {
  $("alert").textContent = error.message;
  $("alert").hidden = false;
}

function announce(message) {
  $("feedback").textContent = message;
  $("feedback").hidden = !message;
}

function updateComposer() {
  $("send").disabled = busy || !state || !$("message").value.trim();
}

function setBusy(value) {
  busy = value;
  all("[data-lock]").forEach(button => { button.disabled = value; });
  $("toggle").disabled = value || !state;
  all("[data-days], [data-q]").forEach(button => { button.disabled = value || !state; });
  updateComposer();
  updateCountdowns();
}

function scrollThread(smooth = true) {
  const thread = $("thread");
  thread.scrollTo({top: thread.scrollHeight, behavior: smooth && !reducedMotion.matches ? "smooth" : "instant"});
}

function showReview() {
  if (!$("pending").hidden) {
    $("pending").focus({preventScroll: true});
    $("pending").scrollIntoView({block: "nearest", behavior: reducedMotion.matches ? "instant" : "smooth"});
  }
}

function bubble(message, {own = false, at, reply, smooth = true} = {}) {
  const row = node("div", "", "message-row" + (own ? " own" : ""));
  const content = node("div", "", "bubble");
  content.append(node("p", message));
  if (reply?.estimate) {
    const total = reply.estimate.total;
    action(content, "Review " + rupees(total) + " purchase", () => ask("Buy gold worth " + total));
  }
  if (reply?.offer && state?.pending.some(offer => offer.id === reply.offer.id)) {
    const link = action(content, "Go to review", showReview);
    link.dataset.review = reply.offer.id;
  }
  const meta = node("div", own ? "You" : "Aurum", "message-meta");
  if (at) meta.append(" · ", formattedTime(at, true));
  row.append(content, meta);
  $("thread").append(row);
  if (smooth) scrollThread();
  return row;
}

function renderHistory(history = []) {
  $("thread").replaceChildren();
  bubble("Ask me about digital gold, estimate a purchase or create a simulated SIP.", {smooth: false});
  for (const turn of history) {
    bubble(turn.message, {own: true, at: turn.at, smooth: false});
    if (turn.response?.message) bubble(turn.response.message, {at: turn.at, reply: turn.response, smooth: false});
  }
  scrollThread(false);
}

function detailsList(fields) {
  const list = node("dl", "", "item-data");
  for (const [term, value, className] of fields) {
    const field = node("div", "", className);
    field.append(node("dt", term), node("dd", value));
    list.append(field);
  }
  return list;
}

function updateStatus(id, text, tone = "neutral") {
  const pill = $(id);
  pill.textContent = text;
  pill.dataset.tone = tone;
}

function renderHealth(health) {
  const provider = health.model_provider === "gemini" ? "Gemini" : "AI";
  const labels = {
    offline: ["AI · Offline rules", "neutral"],
    configured: [provider + " · Configured", "neutral"],
    available: [provider + " · Available", "good"],
    fallback: [provider + " · Using rules", "warn"],
  };
  const fallback = health.model_configured ? labels.configured : labels.offline;
  updateStatus("ai-status", ...(labels[health.model_status] || fallback));
}

function renderPortfolio() {
  $("identity").textContent = state.user_id.slice(-7);
  $("identity").title = state.user_id;
  $("today").textContent = "Simulated date · " + formatDay(state.now) + " IST";
  $("grams").textContent = state.grams;
  $("total").textContent = rupees(state.total);
  $("rate").textContent = state.rate ? rupees(state.rate) + "/g" : "Unavailable";
  $("transactions").textContent = number.format(state.ledger.length);
  $("active-plans").textContent = number.format(state.plans.filter(plan => plan.status === "active").length);
  updateStatus("feed", state.price_available ? "Price feed online" : "Price feed offline",
    state.price_available ? "good" : "warn");
  $("toggle").textContent = state.price_available ? "Disable price feed" : "Restore price feed";
}

function offerPath(id, actionName) {
  return "/offers/" + encodeURIComponent(id) + "/" + actionName;
}

function renderOffers() {
  $("pending").hidden = !state.pending.length;
  $("offers").replaceChildren();
  for (const link of all("[data-review]")) {
    link.hidden = !state.pending.some(offer => offer.id === link.dataset.review);
  }
  for (const offer of state.pending) {
    const isPlan = offer.kind === "plan";
    const row = node("article", "", "row");
    const heading = node("div", "", "item-head");
    const expiry = node("span", "", "countdown");
    expiry.dataset.offerExpiry = offer.expires;
    expiry.title = "Expires " + formatDay(offer.expires) + ", " + clock.format(new Date(offer.expires)) + " IST";
    heading.append(node("h3", isPlan ? "Recurring SIP" : "One-time purchase"), expiry);
    row.append(heading, detailsList(isPlan ? [
      ["Amount per instalment", rupees(offer.total)], ["Frequency", label(offer.every)],
      ["First instalment", formatDay(offer.first)], ["Price applies", "On each processing date"],
    ] : [
      ["Investment amount", rupees(offer.total)], ["Simulated gold rate", rupees(offer.rate) + "/g"],
      ["Gold value", rupees(offer.gold_value)], ["GST", rupees(offer.gst)],
      ["Gold quantity", offer.grams + " g"], ["Total payable", rupees(offer.total), "total-line"],
    ]));
    const controls = node("div", "", "actions");
    const submit = action(controls, isPlan ? "Confirm SIP" : "Confirm purchase",
      () => send(offerPath(offer.id, "confirm"), {}, {next: isPlan ? "plans" : "ledger"}), "primary");
    submit.dataset.confirmExpiry = offer.expires;
    action(controls, "Dismiss", () => send(offerPath(offer.id, "dismiss"), {}));
    row.append(controls);
    $("offers").append(row);
  }
  updateCountdowns();
}

function secondsLeft(expires) {
  const simulatedNow = serverClock.at + (performance.now() - serverClock.measured);
  return Math.max(0, Math.ceil((Date.parse(expires) - simulatedNow) / 1000));
}

function updateCountdowns() {
  if (!serverClock) return;
  for (const display of all("[data-offer-expiry]")) {
    const remaining = secondsLeft(display.dataset.offerExpiry);
    const seconds = String(remaining % 60).padStart(2, "0");
    display.textContent = remaining ? "Expires in " + Math.floor(remaining / 60) + ":" + seconds : "Expired";
  }
  for (const button of all("[data-confirm-expiry]")) {
    button.disabled = busy || secondsLeft(button.dataset.confirmExpiry) === 0;
  }
}

function renderReceipt(receipt) {
  const item = node("article", "", "row");
  const top = node("div", "", "item-head");
  top.append(node("h3", receipt.plan_id ? "SIP instalment" : "One-time purchase"),
    node("strong", rupees(receipt.total)));
  const date = node("p", receipt.grams + " g · ", "subtle");
  date.append(formattedTime(receipt.posted_at, true));
  const details = node("details", "", "receipt");
  details.append(node("summary", "Receipt · " + receipt.id), detailsList([
    ["Gold value", rupees(receipt.gold_value)], ["GST", rupees(receipt.gst)],
    ["Rate per gram", rupees(receipt.rate)], ["Status", label(receipt.status || "Posted")],
    receipt.plan_id ? ["Plan ID", receipt.plan_id] : ["Quotation ID", receipt.quote_id],
    ["Scheduled date", receipt.due ? formatDay(receipt.due) : "—"],
  ]));
  item.append(top, date, details);
  return item;
}

function renderPlan(plan) {
  const item = node("article", "", "row");
  const top = node("div", "", "item-head");
  top.append(node("h3", rupees(plan.amount) + " · " + label(plan.every)),
    node("span", label(plan.status), "badge" + (plan.status === "paused" ? " warn" : "")));
  const complete = plan.completed ?? state.ledger.filter(receipt => receipt.plan_id === plan.id).length;
  const when = plan.next_due ? formatDay(plan.next_due) : "—";
  item.append(top, node("p", "Next instalment " + when + " · " + complete + " completed", "subtle"));
  if (plan.retry_at) item.append(node("p", "Waiting for price feed", "subtle"));
  item.append(node("p", plan.id, "subtle plan-id"));
  if (plan.status === "cancelled") return item;
  const controls = node("div", "", "actions");
  const change = operation => send("/plans/" + encodeURIComponent(plan.id) + "/" + operation, {}, {next: "plans"});
  const active = plan.status === "active";
  action(controls, active ? "Pause" : "Resume", () => change(active ? "pause" : "resume"));
  action(controls, "Cancel SIP", () => { if (window.confirm("Cancel this SIP permanently?")) change("cancel"); });
  item.append(controls);
  return item;
}

function renderEvent(event) {
  const item = node("details", "", "row event-row");
  const summary = node("summary", "#" + event.seq + " · " + event.event);
  if (event.status >= 400 || /failed|rejected|conflict/.test(event.event)) {
    summary.append(node("span", "Failed", "badge fail"));
  } else if (/fallback|unavailable|deferred|expired/.test(event.event)) {
    summary.append(node("span", "Needs attention", "badge warn"));
  } else if (event.status >= 200 || /created|posted|confirmed|restored|replayed|recovered/.test(event.event)) {
    summary.append(node("span", "Success", "badge"));
  }
  const identifiers = [event.user_id, event.request_id, event.receipt?.id || event.transaction_id].filter(Boolean);
  const meta = node("p", "", "subtle");
  meta.append(formattedTime(event.at, true), ...identifiers.map(id => " · " + id));
  item.append(summary, meta, node("pre", JSON.stringify(event, null, 2)));
  return item;
}

function renderActivity(next = view) {
  view = next;
  all("[data-view]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.view === view)));
  $("event-filter").hidden = view !== "events";
  const rows = $("rows");
  if (!state) return;
  rows.replaceChildren();
  if (view === "events") {
    const term = $("event-search").value.trim().toLocaleLowerCase();
    const matching = events.filter(event => !term || JSON.stringify(event).toLocaleLowerCase().includes(term));
    $("event-count").textContent = matching.length + (matching.length === 1 ? " event" : " events");
    for (const event of matching.toReversed()) rows.append(renderEvent(event));
    if (!matching.length) rows.append(node("p", "No events match this search.", "empty"));
    return;
  }
  const render = view === "ledger" ? renderReceipt : renderPlan;
  for (const item of state[view]) rows.append(render(item));
  if (!state[view].length) {
    const empty = view === "ledger" ? "Confirmed purchases and SIP instalments will appear here." : "Ask the assistant to create a simulated SIP.";
    rows.append(node("p", empty, "empty"));
  }
}

function clearAccount() {
  state = undefined;
  retry = undefined;
  events = [];
  $("thread").replaceChildren();
  $("rows").replaceChildren(node("p", "Loading account activity…", "empty"));
  $("pending").hidden = true;
  $("offers").replaceChildren();
  $("message").value = "";
  $("event-search").value = "";
  $("identity").textContent = "Connecting";
  $("identity").removeAttribute("title");
  $("today").textContent = "";
  for (const id of ["grams", "total", "rate", "transactions", "active-plans"]) $(id).textContent = "—";
}

async function refresh(next = view, withHistory = false) {
  const [account, journey, health, history] = await Promise.all([
    api("/state"), api("/events"), api("/health"), withHistory ? api("/history") : null,
  ]);
  state = account;
  events = journey;
  serverClock = {at: Date.parse(state.now), measured: performance.now()};
  renderHealth(health);
  renderPortfolio();
  renderOffers();
  renderActivity(next);
  if (withHistory) renderHistory(history);
  updateComposer();
}

function newKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),
    value => value.toString(16).padStart(2, "0")).join("");
}

function simulatedTimestamp() {
  return new Date(serverClock.at + performance.now() - serverClock.measured).toISOString();
}

async function send(path, body, {next = view, chat = false} = {}) {
  if (busy || !state) return;
  setBusy(true);
  $("alert").hidden = true;
  announce("");
  $("typing").hidden = !chat;
  const fingerprint = JSON.stringify([path, body]);
  const key = retry?.fingerprint === fingerprint ? retry.key : newKey();
  const userMessage = chat ? bubble(body.message, {own: true, at: simulatedTimestamp()}) : null;
  try {
    const result = await api(path, body, key);
    retry = undefined;
    if (result.offer) next = result.offer.kind === "plan" ? "plans" : "ledger";
    if (chat && result.offer && !state.pending.some(offer => offer.id === result.offer.id)) {
      state.pending.unshift(result.offer);
      renderOffers();
    }
    if (chat) bubble(result.message, {at: simulatedTimestamp(), reply: result});
    else announce(result.message);
    try {
      await refresh(next);
    } catch {
      showError(new Error("Aurum accepted the request. Refresh to reload the account activity."));
    }
  } catch (error) {
    if (!error.status || error.status >= 500) retry = {fingerprint, key};
    else retry = undefined;
    showError(error);
    if (chat) {
      if (error.status) bubble(error.message, {at: simulatedTimestamp()});
      else userMessage.remove();
      if ((!error.status || error.status >= 500) && !$("message").value) $("message").value = body.message;
    }
    if (error.status) await refresh().catch(() => {});
  } finally {
    $("typing").hidden = true;
    setBusy(false);
  }
}

function ask(message) {
  const clean = message.trim();
  if (clean) return send("/chat", {message: clean}, {chat: true});
}

async function loadAccount(fresh = false) {
  if (busy) return;
  setBusy(true);
  $("alert").hidden = true;
  announce("");
  try {
    if (!token || fresh) {
      token = (await api("/sessions", {})).token;
      sessionStorage.setItem("gold-token", token);
      clearAccount();
    }
    await refresh("ledger", true);
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
  }
}

$("compose").addEventListener("submit", event => {
  event.preventDefault();
  if (busy || !state) return;
  const text = $("message").value;
  $("message").value = "";
  ask(text);
  updateComposer();
});
$("message").addEventListener("input", updateComposer);
$("message").addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!$("send").disabled) $("compose").requestSubmit();
  }
});
all("[data-q]").forEach(button => button.addEventListener("click", () => ask(button.dataset.q)));
all("[data-view]").forEach(button => button.addEventListener("click", () => renderActivity(button.dataset.view)));
all("[data-days]").forEach(button => button.addEventListener("click",
  () => send("/demo/advance", {days: Number(button.dataset.days)}, {next: "ledger"})));
$("toggle").addEventListener("click", () => send("/demo/feed", {available: !state.price_available}));
$("new").addEventListener("click", () => {
  if (!token || window.confirm("Start a fresh demo user in this tab? This will switch away from the current user.")) loadAccount(true);
});
$("event-search").addEventListener("input", () => renderActivity("events"));
$("refresh").addEventListener("click", async () => {
  if (!state) return loadAccount();
  if (busy) return;
  setBusy(true);
  $("alert").hidden = true;
  try { await refresh(); } catch (error) { showError(error); } finally { setBusy(false); }
});
setInterval(updateCountdowns, 1000);
loadAccount();
