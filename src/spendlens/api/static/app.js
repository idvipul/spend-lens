// The SpendLens page: sign in, one upload button, the monthly totals and the receipts.
// Signing in, with Google, an email code or an access key, leaves one token on the device,
// which every call sends.
// A receipt can be opened to change its kind of spend or to delete it.
// Every value from the API is shown with textContent, never as HTML, so a receipt can't
// inject anything into the page.

const KEY = "spendlens-key";
const SIGNED_OUT = "Please sign in again.";
const $ = (id) => document.getElementById(id);
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const KINDS = {
  grocery_app: "Grocery apps",
  food_delivery: "Food delivery",
  online_shopping: "Online shopping",
  store: "Shops",
  bill: "Bills",
  subscription: "Subscriptions",
  restaurant: "Eating out",
  other: "Other",
};

function money(text) {
  return rupees.format(Number(text));
}

function show(id, visible) {
  $(id).hidden = !visible;
}

function message(id, text) {
  $(id).textContent = text || "";
  show(id, Boolean(text));
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function row(cells) {
  const tr = document.createElement("tr");
  for (const [text, className] of cells) tr.append(element("td", text, className));
  return tr;
}

async function api(path, options = {}) {
  const headers = { ...options.headers, Authorization: `Bearer ${localStorage.getItem(KEY)}` };
  const response = await fetch(path, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  if (response.status === 401) {
    signOut(SIGNED_OUT);
    throw new Error("signed out");
  }
  if (!response.ok) throw new Error(body.detail || `Something went wrong (${response.status}).`);
  return body;
}

function renderReceipt(receipt, heading) {
  const box = $("result");
  const kind = KINDS[receipt.channel] || receipt.channel;
  box.replaceChildren(
    element("h2", heading),
    element("p", `${receipt.merchant} · ${receipt.date} · ${kind}`, "muted"),
  );
  const table = document.createElement("table");
  for (const line of receipt.lines) {
    table.append(row([[`${line.quantity} × ${line.name}`], [money(line.line_total), "amount"]]));
  }
  for (const [label, value] of [["Fees", receipt.fees], ["Taxes", receipt.taxes]]) {
    if (Number(value) > 0) table.append(row([[label], [money(value), "amount"]]));
  }
  if (Number(receipt.discount) > 0) {
    table.append(row([["Discount"], [`− ${money(receipt.discount)}`, "amount"]]));
  }
  table.append(row([["Total", "total"], [money(receipt.total), "amount total"]]));
  box.append(table, receiptControls(receipt));
  show("result", true);
}

// A kind picker and a delete button under an opened receipt.
function receiptControls(receipt) {
  const controls = element("div", undefined, "controls");
  const label = element("label", "Kind of spend ");
  const select = document.createElement("select");
  for (const [value, name] of Object.entries(KINDS)) {
    const option = element("option", name);
    option.value = value;
    option.selected = value === receipt.channel;
    select.append(option);
  }
  select.addEventListener("change", () => changeKind(receipt.receipt_id, select.value));
  label.append(select);
  const remove = element("button", "Delete receipt", "danger");
  remove.type = "button";
  remove.addEventListener("click", () => deleteReceipt(receipt));
  controls.append(label, remove);
  return controls;
}

async function changeKind(receiptId, kind) {
  message("receipt-error");
  try {
    const body = await api(`/receipts/${encodeURIComponent(receiptId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind }),
    });
    renderReceipt(body.receipt, "Receipt");
    await refresh();
  } catch (error) {
    if (error.message !== "signed out") message("receipt-error", error.message);
  }
}

async function deleteReceipt(receipt) {
  if (!confirm(`Delete the ${receipt.merchant} receipt of ${money(receipt.total)}?`)) return;
  message("receipt-error");
  try {
    await api(`/receipts/${encodeURIComponent(receipt.receipt_id)}`, { method: "DELETE" });
    show("result", false);
    await refresh();
  } catch (error) {
    if (error.message !== "signed out") message("receipt-error", error.message);
  }
}

function monthName(month) {
  return new Date(`${month}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long" });
}

// "December so far: ₹2,689.00 less than November", when the two newest months are back to back.
function renderCompare(months) {
  message("compare");
  if (months.length < 2) return;
  const [latest, before] = months;
  const [year, month] = latest.month.split("-").map(Number);
  const previous = new Date(year, month - 2, 1);
  const expected = `${previous.getFullYear()}-${String(previous.getMonth() + 1).padStart(2, "0")}`;
  if (before.month !== expected) return;
  const now = new Date();
  const current = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const difference = Number(latest.total) - Number(before.total);
  const word = difference >= 0 ? "more" : "less";
  const label = `${monthName(latest.month)}${latest.month === current ? " so far" : ""}`;
  message("compare", `${label}: ${money(Math.abs(difference))} ${word} than ${monthName(before.month)}`);
}

// The CSV needs the access key, so it is fetched like any other call and then saved.
async function downloadCsv() {
  message("receipt-error");
  try {
    const response = await fetch("/receipts.csv", {
      headers: { Authorization: `Bearer ${localStorage.getItem(KEY)}` },
    });
    if (response.status === 401) {
      signOut(SIGNED_OUT);
      return;
    }
    if (!response.ok) throw new Error(`Something went wrong (${response.status}).`);
    const url = URL.createObjectURL(await response.blob());
    const link = element("a");
    link.href = url;
    link.download = "spendlens-receipts.csv";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    message("receipt-error", error.message);
  }
}

// "January: ₹3,022.17 of ₹5,000.00 spent · ₹1,977.83 left", with a bar that turns orange
// from 80% and red past the limit.
function renderBudget(budget) {
  const month = monthName(budget.month);
  const line = $("budget-line");
  show("budget-form", false);
  message("budget-error");
  if (!budget.monthly) {
    line.textContent = `${month}: ${money(budget.spent)} spent. No monthly budget yet.`;
    line.className = "muted";
    show("budget-track", false);
    $("budget-edit").textContent = "Set a monthly budget";
    show("budget-remove", false);
    return;
  }
  const spent = `${money(budget.spent)} of ${money(budget.monthly)} spent`;
  line.textContent =
    budget.state === "over"
      ? `${month}: ${spent} · over by ${money(budget.over_by)}`
      : `${month}: ${spent} · ${money(budget.left)} left`;
  line.className = budget.state === "over" ? "over" : "";
  $("budget-fill").style.width = `${Math.min(100, budget.percent)}%`;
  $("budget-fill").className = budget.state;
  show("budget-track", true);
  $("budget-edit").textContent = "Change budget";
  show("budget-remove", true);
}

async function saveBudget(event) {
  event.preventDefault();
  try {
    const budget = await api("/budget", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ monthly: $("budget-amount").value }),
    });
    $("budget-amount").value = "";
    renderBudget(budget);
  } catch (error) {
    if (error.message !== "signed out") message("budget-error", "Enter a whole amount in rupees, like 5000.");
  }
}

async function removeBudget() {
  if (!confirm("Remove your monthly budget?")) return;
  try {
    renderBudget(await api("/budget", { method: "DELETE" }));
  } catch (error) {
    if (error.message !== "signed out") message("budget-error", error.message);
  }
}

// The email, or the name, of whoever is signed in, beside Sign out.
function renderWho(me) {
  message("who", me.email || me.user);
}

function renderUsage(usage) {
  message("usage", `${usage.left} of ${usage.limit} uploads left today`);
}

// The three figures at the top: this month's spend, its receipts, and what the budget leaves.
function renderSummary(months, budget) {
  const month = months.find((item) => item.month === budget.month);
  $("stat-spent").textContent = money(budget.spent);
  $("stat-count").textContent = String(month ? month.orders : 0);
  if (!budget.monthly) {
    $("stat-left-label").textContent = "Monthly budget";
    $("stat-left").textContent = "Not set";
  } else if (budget.state === "over") {
    $("stat-left-label").textContent = "Over budget by";
    $("stat-left").textContent = money(budget.over_by);
  } else {
    $("stat-left-label").textContent = "Left in budget";
    $("stat-left").textContent = money(budget.left);
  }
  $("stat-left").className = budget.state || "";
  show("stat-set", !budget.monthly);
  show("summary", true);
}

// With no receipts the budget line above already says this month is at ₹0, so nothing shows here.
function renderMonths(months, kinds) {
  const box = $("months");
  if (!months.length) {
    box.replaceChildren();
    return;
  }
  const most = Math.max(...months.map((month) => Number(month.total)));
  box.replaceChildren(
    ...months.map((month) => {
      const item = element("div", undefined, "month");
      const label = new Date(`${month.month}-01T00:00:00`).toLocaleDateString("en-IN", {
        month: "long",
        year: "numeric",
      });
      const line = element("div", undefined, "month-line");
      const receipts = `${month.orders} receipt${month.orders === 1 ? "" : "s"}`;
      line.append(element("span", `${label} · ${receipts}`), element("span", money(month.total), "total"));
      const bar = element("div", undefined, "bar");
      bar.style.width = `${Math.max(4, (Number(month.total) / most) * 100)}%`;
      item.append(line, bar);
      const parts = kinds
        .filter((kind) => kind.month === month.month)
        .map((kind) => `${KINDS[kind.kind] || kind.kind} ${money(kind.total)}`);
      if (parts.length) item.append(element("p", parts.join(" · "), "muted"));
      if (Number(month.fees) > 0) item.append(element("p", `Fees: ${money(month.fees)}`, "muted"));
      return item;
    }),
  );
}

// Download CSV shows only once there is something to download.
function renderReceipts(receipts) {
  const box = $("receipts");
  show("download", receipts.length > 0);
  if (!receipts.length) {
    box.replaceChildren(element("p", "No receipts yet. Add your first one with Take or choose a photo.", "muted"));
    return;
  }
  const table = document.createElement("table");
  for (const receipt of receipts) {
    const tr = row([[receipt.date], [receipt.merchant], [money(receipt.total), "amount"]]);
    tr.className = "clickable";
    tr.addEventListener("click", () => renderReceipt(receipt, "Receipt"));
    table.append(tr);
  }
  box.replaceChildren(table);
}

async function refresh() {
  const [months, kinds, receipts, usage, budget, me] = await Promise.all([
    api("/spend/monthly"),
    api("/spend/by-kind"),
    api("/receipts"),
    api("/usage"),
    api("/budget"),
    api("/me"),
  ]);
  renderWho(me);
  renderBudget(budget);
  renderSummary(months.months, budget);
  renderMonths(months.months, kinds.kinds);
  renderCompare(months.months);
  renderReceipts(receipts.receipts);
  renderUsage(usage);
}

async function upload(file) {
  message("upload-error");
  show("result", false);
  message("status", "Reading the receipt. This takes up to a minute…");
  const form = new FormData();
  form.append("file", file);
  try {
    const body = await api("/receipts", { method: "POST", body: form });
    renderReceipt(body.receipt, body.status === "skipped" ? "Already saved" : "Saved");
    await refresh();
  } catch (error) {
    if (error.message !== "signed out") message("upload-error", error.message);
  } finally {
    message("status");
    $("file").value = "";
  }
}

// Deleting the account removes every receipt, photo and the budget, then signs out.
async function deleteAccount() {
  const sure = confirm(
    "Delete your SpendLens account? All your receipts, their photos and your budget are deleted, and this can't be undone.",
  );
  if (!sure) return;
  message("account-error");
  try {
    await api("/me", { method: "DELETE" });
    signOut("Your account and all its receipts were deleted.");
  } catch (error) {
    if (error.message !== "signed out") message("account-error", error.message);
  }
}

function signOut(reason) {
  localStorage.removeItem(KEY);
  document.body.classList.add("signed-out");
  show("app", false);
  show("sign-out", false);
  message("who");
  show("sign-in", true);
  message("key-error", reason);
}

async function signIn() {
  document.body.classList.remove("signed-out");
  show("sign-in", false);
  show("app", true);
  show("sign-out", true);
  try {
    await refresh();
  } catch (error) {
    if (error.message !== "signed out") message("upload-error", error.message);
  }
}

// A call before signing in: no token, and the answer's own message on failure.
async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(answer.detail || `Something went wrong (${response.status}).`);
  return answer;
}

function useToken(token) {
  localStorage.setItem(KEY, token);
  message("key-error");
  signIn();
}

async function onGoogle(response) {
  try {
    const answer = await post("/auth/google", { credential: response.credential });
    useToken(answer.token);
  } catch (error) {
    message("key-error", error.message);
  }
}

// Google's button comes from Google's own script, loaded only when this server uses it.
function showGoogle(clientId) {
  const script = document.createElement("script");
  script.src = "https://accounts.google.com/gsi/client";
  script.async = true;
  script.onload = () => {
    google.accounts.id.initialize({ client_id: clientId, callback: onGoogle });
    google.accounts.id.renderButton($("google-button"), {
      theme: "outline",
      size: "large",
      shape: "pill",
      text: "continue_with",
      width: 280,
    });
    show("google-button", true);
    show("or", !$("email-step").hidden);
  };
  document.head.append(script);
}

async function showSignInOptions() {
  try {
    const options = await (await fetch("/auth/options")).json();
    if (options.google_client_id) showGoogle(options.google_client_id);
    show("join-line", options.join);
    show("email-step", options.email);
    // With no other way in, the access key form is open from the start.
    $("key-box").open = !options.google_client_id && !options.email;
  } catch {
    $("key-box").open = true;
  }
}

// Step 1: send a code. The answer is the same for every email, so the page can't say
// whether this one is on the list.
$("email-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  message("key-error");
  const email = $("email").value.trim();
  try {
    await post("/auth/email/start", { email });
    $("code-sent").textContent =
      `If ${email} is on the list, a 6-digit code is on its way. Enter it here; it works for 10 minutes.`;
    show("email-step", false);
    show("or", false);
    show("code-step", true);
    $("code").focus();
  } catch (error) {
    message("key-error", error.message);
  }
});

function backToEmail() {
  $("code").value = "";
  show("code-step", false);
  show("email-step", true);
  show("or", !$("google-button").hidden);
}

// Step 2: the code from the email.
$("code-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const answer = await post("/auth/email/verify", {
      email: $("email").value.trim(),
      code: $("code").value,
    });
    backToEmail();
    useToken(answer.token);
  } catch (error) {
    message("key-error", error.message);
  }
});
$("other-email").addEventListener("click", () => {
  message("key-error");
  backToEmail();
  $("email").focus();
});
// Asking to join swaps the sign-in steps for a short form, and back.
function joining(on) {
  $("sign-in").classList.toggle("joining", on);
  show("join-step", on);
  show("join-form", true);
  message("join-sent");
  message("key-error");
  if (on) $("join-email").focus();
}
$("join-open").addEventListener("click", () => joining(true));
$("join-back").addEventListener("click", () => joining(false));
$("join-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  message("key-error");
  try {
    await post("/auth/join", { email: $("join-email").value.trim(), name: $("join-name").value });
    show("join-form", false);
    message(
      "join-sent",
      "Thanks. Your request is on its way to the owner, who will add your email and let you know. Then sign in here.",
    );
  } catch (error) {
    message("key-error", error.message);
  }
});
$("key-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const key = $("key").value.trim();
  $("key").value = "";
  useToken(key);
});
$("sign-out").addEventListener("click", () => signOut());
$("download").addEventListener("click", downloadCsv);
$("delete-account").addEventListener("click", deleteAccount);
// The budget form opens from its own link or from Set budget in the figures at the top.
function openBudgetForm() {
  show("budget-form", true);
  $("budget-form").scrollIntoView?.({ behavior: "smooth", block: "center" });
  $("budget-amount").focus();
}
$("budget-edit").addEventListener("click", openBudgetForm);
$("stat-set").addEventListener("click", openBudgetForm);
$("budget-form").addEventListener("submit", saveBudget);
$("budget-remove").addEventListener("click", removeBudget);
$("file").addEventListener("change", () => {
  if ($("file").files.length) upload($("file").files[0]);
});

showSignInOptions();
if (localStorage.getItem(KEY)) signIn();
else signOut();
