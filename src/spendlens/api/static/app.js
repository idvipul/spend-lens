// The SpendLens page: one access key, one upload button, the monthly totals and the receipts.
// A receipt can be opened to change its kind of spend or to delete it.
// Every value from the API is shown with textContent, never as HTML, so a receipt can't
// inject anything into the page.

const KEY = "spendlens-key";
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
    signOut("That access key didn't work. Check it and try again.");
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
      signOut("That access key didn't work. Check it and try again.");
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

function renderUsage(usage) {
  message("usage", `${usage.left} of ${usage.limit} uploads left today`);
}

function renderMonths(months, kinds) {
  const box = $("months");
  if (!months.length) {
    box.replaceChildren(element("p", "No receipts yet.", "muted"));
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

function renderReceipts(receipts) {
  const box = $("receipts");
  if (!receipts.length) {
    box.replaceChildren(element("p", "No receipts yet.", "muted"));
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
  const [months, kinds, receipts, usage] = await Promise.all([
    api("/spend/monthly"),
    api("/spend/by-kind"),
    api("/receipts"),
    api("/usage"),
  ]);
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

function signOut(reason) {
  localStorage.removeItem(KEY);
  show("app", false);
  show("sign-out", false);
  show("sign-in", true);
  message("key-error", reason);
}

async function signIn() {
  show("sign-in", false);
  show("app", true);
  show("sign-out", true);
  try {
    await refresh();
  } catch (error) {
    if (error.message !== "signed out") message("upload-error", error.message);
  }
}

$("key-form").addEventListener("submit", (event) => {
  event.preventDefault();
  localStorage.setItem(KEY, $("key").value.trim());
  $("key").value = "";
  signIn();
});
$("sign-out").addEventListener("click", () => signOut());
$("download").addEventListener("click", downloadCsv);
$("file").addEventListener("change", () => {
  if ($("file").files.length) upload($("file").files[0]);
});

if (localStorage.getItem(KEY)) signIn();
else signOut();
