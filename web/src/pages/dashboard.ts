import { api, type Item } from "../api";
import { el, formatQty, nameCell, pageHead, table } from "../dom";
import { stockLevel } from "../level";

interface Dashboard {
  items: Item[];
  total_items: number;
  low_items: number;
  vendors: { id: string; name: string }[];
  types: string[];
}

function levelBar(item: Item): Node {
  const { fill, mark } = stockLevel(item.qty, item.reorder_at);
  const bar = el("span", { class: "fill" });
  bar.style.width = `${fill}%`;
  const line = el("span", { class: "mark" });
  line.style.left = `${mark}%`;
  // Hidden from screen readers: the numbers beside it say the same thing.
  return el("div", { class: "level", "aria-hidden": "true" }, bar, line);
}

function stockTable(items: Item[]): Node {
  return table(
    "Current stock",
    [
      { label: "Item", cell: (i) => nameCell(i.name, i.used_for) },
      { label: "Type", cell: (i) => i.type },
      { label: "Vendor", cell: (i) => i.vendor_name },
      { label: "Level", cell: levelBar },
      { label: "In stock", number: true, cell: (i) => `${formatQty(i.qty)} ${i.unit}` },
      { label: "Reorder at", number: true, cell: (i) => `${formatQty(i.reorder_at)} ${i.unit}` },
      { label: "Status", cell: (i) => (i.low ? el("span", { class: "tag" }, "Order more") : "OK") },
    ],
    items,
    (i) => (i.low ? "low" : ""),
  );
}

export async function dashboardPage(): Promise<Node> {
  const first = await api<Dashboard>("GET", "/api/dashboard");
  if (first.total_items === 0) {
    return el(
      "div",
      {},
      pageHead("Current stock"),
      el(
        "p",
        { class: "empty" },
        "Nothing in stock yet. ",
        el("a", { href: "/vendors" }, "Add a vendor"),
        ", then ",
        el("a", { href: "/items" }, "add the items"),
        " you buy from them.",
      ),
    );
  }

  const choice = (name: string, label: string, all: string, options: { value: string; label: string }[]) =>
    el(
      "label",
      {},
      label,
      el(
        "select",
        { name },
        el("option", { value: "" }, all),
        ...options.map((o) => el("option", { value: o.value }, o.label)),
      ),
    );
  const results = el("div", { "aria-live": "polite" }, stockTable(first.items));
  const filters = el(
    "form",
    { class: "filters", "aria-label": "Filter stock" },
    choice("vendor_id", "Vendor", "All vendors", first.vendors.map((v) => ({ value: v.id, label: v.name }))),
    choice("type", "Type", "All types", first.types.map((t) => ({ value: t, label: t }))),
    el("label", { class: "check" }, el("input", { type: "checkbox", name: "low_stock", value: "true" }), "Low stock only"),
  );

  let turn = 0;
  const apply = async () => {
    const mine = ++turn;
    const query = new URLSearchParams();
    new FormData(filters).forEach((value, key) => {
      if (value) query.set(key, String(value));
    });
    let shown: Node;
    try {
      const { items } = await api<Dashboard>("GET", `/api/dashboard?${query}`);
      shown = items.length
        ? stockTable(items)
        : el("p", { class: "empty" }, "No items match these filters.");
    } catch (problem) {
      shown = el("p", { class: "form-error", role: "alert" }, (problem as Error).message);
    }
    if (mine === turn) results.replaceChildren(shown);
  };
  filters.addEventListener("change", apply);
  filters.addEventListener("submit", (event) => event.preventDefault());

  const { low_items: low, total_items: total } = first;
  const summary =
    low === 0
      ? `All ${total} items are above their reorder level.`
      : `${low} of ${total} items ${low === 1 ? "needs" : "need"} reordering.`;
  return el("div", {}, pageHead("Current stock"), el("p", { class: "summary" }, summary), filters, results);
}
