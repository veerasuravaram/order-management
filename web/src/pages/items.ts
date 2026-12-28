import { api, type Item, type Vendor } from "../api";
import {
  confirmDelete, el, form, formatQty, nameCell, openDialog, pageHead, rowActions, table,
} from "../dom";

export async function itemsPage(refresh: (message: string) => void): Promise<Node> {
  const [items, vendors] = await Promise.all([
    api<Item[]>("GET", "/api/items"),
    api<Vendor[]>("GET", "/api/vendors"),
  ]);
  const types = [...new Set(items.map((item) => item.type))].sort();
  const units = [...new Set(["box", "kg", ...items.map((item) => item.unit)])].sort();

  const edit = (item?: Item) =>
    openDialog(item ? `Edit ${item.name}` : "Add item", (close) =>
      form(
        [
          { name: "name", label: "Name", value: item?.name, required: true, maxlength: 120 },
          {
            name: "type", label: "Type", value: item?.type, required: true, maxlength: 60,
            suggestions: types, hint: "A group for filtering, such as Packaging.",
          },
          {
            name: "vendor_id", label: "Vendor", type: "select", value: item?.vendor_id, required: true,
            options: vendors.map((v) => ({ value: v.id, label: v.name })),
          },
          { name: "qty", label: "Quantity in stock", type: "number", value: item?.qty, required: true },
          {
            name: "unit", label: "Unit", value: item?.unit, required: true, maxlength: 20,
            suggestions: units, hint: "Such as box or kg.",
          },
          {
            name: "reorder_at", label: "Reorder at", type: "number", value: item?.reorder_at, required: true,
            hint: "Order more when stock is at or below this.",
          },
          { name: "used_for", label: "Used for", value: item?.used_for, maxlength: 300 },
          { name: "description", label: "Description", type: "textarea", value: item?.description, maxlength: 2000 },
        ],
        item ? "Save item" : "Add item",
        async (values) => {
          const body = { ...values, qty: Number(values.qty), reorder_at: Number(values.reorder_at) };
          await api(item ? "PUT" : "POST", item ? `/api/items/${item.id}` : "/api/items", body);
          close();
          refresh(item ? "Item saved." : "Item added.");
        },
        close,
      ),
    );

  const remove = (item: Item) =>
    confirmDelete(item.name, "This removes the item and its stock count for good.", async () => {
      await api("DELETE", `/api/items/${item.id}`);
      refresh("Item deleted.");
    });

  return el(
    "div",
    {},
    pageHead(
      "Items",
      vendors.length > 0 && el("button", { class: "primary", onClick: () => edit() }, "Add item"),
    ),
    vendors.length === 0
      ? el(
          "p",
          { class: "empty" },
          "Every item needs a vendor. ",
          el("a", { href: "/vendors" }, "Add your first vendor"),
          ", then come back here.",
        )
      : items.length === 0
        ? el("p", { class: "empty" }, "No items yet. Add the first thing you keep in stock.")
        : table(
            "Items",
            [
              { label: "Item", cell: (i) => nameCell(i.name, i.used_for) },
              { label: "Type", cell: (i) => i.type },
              { label: "Vendor", cell: (i) => i.vendor_name },
              { label: "In stock", number: true, cell: (i) => `${formatQty(i.qty)} ${i.unit}` },
              { label: "Reorder at", number: true, cell: (i) => `${formatQty(i.reorder_at)} ${i.unit}` },
              {
                label: "",
                cell: (i) =>
                  rowActions(
                    i.name,
                    () => edit(i),
                    el("button", { onClick: () => remove(i), "aria-label": `Delete ${i.name}` }, "Delete"),
                  ),
              },
            ],
            items,
          ),
  );
}
