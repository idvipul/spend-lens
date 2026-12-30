// The SpendLens page: one access key, one upload button, the monthly totals and the receipts.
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
  const headers = { Authorization: `Bearer ${localStorage.getItem(KEY)}` };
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
  box.replaceChildren(
    element("h2", heading),
    element("p", `${receipt.merchant} · ${receipt.date}`, "muted"),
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
  box.append(table);
  show("result", true);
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
  const [months, kinds, receipts] = await Promise.all([
    api("/spend/monthly"),
    api("/spend/by-kind"),
    api("/receipts"),
  ]);
  renderMonths(months.months, kinds.kinds);
  renderReceipts(receipts.receipts);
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
$("file").addEventListener("change", () => {
  if ($("file").files.length) upload($("file").files[0]);
});

if (localStorage.getItem(KEY)) signIn();
else signOut();
