type Child = Node | string | number | null | undefined | false;
type Props = Record<string, unknown>;

/** Build an element. Text is always set as text, so data can't inject HTML. */
export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Props = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value as EventListener);
    } else if (key === "class") {
      node.className = String(value);
    } else {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

let toastTimer: ReturnType<typeof setTimeout>;
export function toast(message: string) {
  const box = document.getElementById("toast")!;
  box.textContent = message;
  box.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("show"), 4000);
}

export interface Field {
  name: string;
  label: string;
  type?: "text" | "password" | "number" | "textarea" | "select" | "image";
  value?: string | number;
  required?: boolean;
  hint?: string;
  maxlength?: number;
  minlength?: number;
  autocomplete?: string;
  suggestions?: string[];
  options?: { value: string; label: string }[];
  /** For images: the picture already saved, if any. */
  current?: string;
}

function control(field: Field): HTMLElement {
  const id = `f-${field.name}`;
  const common = {
    id,
    name: field.name,
    required: field.required,
    maxlength: field.maxlength,
    minlength: field.minlength,
    autocomplete: field.autocomplete ?? "off",
    "aria-describedby": field.hint ? `${id}-hint` : undefined,
  };
  switch (field.type) {
    case "textarea":
      return el("textarea", { ...common, rows: 3 }, field.value);
    case "select":
      return el(
        "select",
        common,
        ...(field.options ?? []).map((o) =>
          el("option", { value: o.value, selected: o.value === field.value }, o.label),
        ),
      );
    case "image":
      return el(
        "div",
        { class: "image-field" },
        field.current && el("img", { src: field.current, alt: "Current picture" }),
        el(
          "div",
          {},
          el("input", { ...common, type: "file", accept: "image/png,image/jpeg" }),
          field.current &&
            el(
              "label",
              { class: "check" },
              el("input", { type: "checkbox", name: `${field.name}_remove` }),
              "Remove the current picture",
            ),
        ),
      );
    default: {
      const input = el("input", {
        ...common,
        type: field.type ?? "text",
        value: field.value,
        min: field.type === "number" ? 0 : undefined,
        step: field.type === "number" ? "any" : undefined,
        list: field.suggestions ? `${id}-list` : undefined,
      });
      if (!field.suggestions) return input;
      const list = el(
        "datalist",
        { id: `${id}-list` },
        ...field.suggestions.map((value) => el("option", { value })),
      );
      return el("div", {}, input, list);
    }
  }
}

/** A labelled form that shows the server's message when saving fails. */
export function form(
  fields: Field[],
  submitLabel: string,
  save: (values: Record<string, string>, data: FormData) => Promise<void>,
  onCancel?: () => void,
): HTMLFormElement {
  const error = el("p", { class: "form-error", role: "alert", hidden: true });
  const submit = el("button", { class: "primary", type: "submit" }, submitLabel);
  const node = el(
    "form",
    {},
    ...fields.map((field) =>
      el(
        "div",
        { class: "field" },
        el(
          "label",
          { for: `f-${field.name}` },
          field.label,
          !field.required && el("span", { class: "optional" }, " (optional)"),
        ),
        control(field),
        field.hint && el("p", { class: "hint", id: `f-${field.name}-hint` }, field.hint),
      ),
    ),
    error,
    el(
      "div",
      { class: "actions" },
      onCancel && el("button", { type: "button", onClick: onCancel }, "Cancel"),
      submit,
    ),
  );
  node.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(node);
    const values: Record<string, string> = {};
    data.forEach((value, key) => {
      if (typeof value === "string") values[key] = value;
    });
    error.hidden = true;
    submit.disabled = true;
    try {
      await save(values, data);
    } catch (problem) {
      error.textContent = problem instanceof Error ? problem.message : String(problem);
      error.hidden = false;
    } finally {
      submit.disabled = false;
    }
  });
  return node;
}

export function openDialog(title: string, build: (close: () => void) => Node) {
  const dialog = el("dialog", { "aria-label": title });
  const close = () => dialog.close();
  dialog.append(el("h2", {}, title), build(close));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

/** Ask before deleting. A refusal from the server is shown in the dialog. */
export function confirmDelete(name: string, warning: string, remove: () => Promise<void>) {
  openDialog(`Delete ${name}?`, (close) => {
    const node = form(
      [],
      "Delete",
      async () => {
        await remove();
        close();
      },
      close,
    );
    node.querySelector(".primary")!.className = "danger";
    node.prepend(el("p", {}, warning));
    return node;
  });
}

export interface Column<T> {
  label: string;
  number?: boolean;
  cell: (row: T) => Child;
}

export function table<T>(
  caption: string,
  columns: Column<T>[],
  rows: T[],
  rowClass: (row: T) => string = () => "",
): Node {
  return el(
    "div",
    { class: "table-wrap", tabindex: 0, role: "region", "aria-label": caption },
    el(
      "table",
      {},
      el(
        "thead",
        {},
        el("tr", {}, ...columns.map((c) => el("th", { scope: "col", class: c.number && "num" }, c.label))),
      ),
      el(
        "tbody",
        {},
        ...rows.map((row) =>
          el(
            "tr",
            { class: rowClass(row) },
            ...columns.map((c) => el("td", { class: c.number && "num" }, c.cell(row))),
          ),
        ),
      ),
    ),
  );
}

/** A name with a quieter second line, and a picture when there is one. */
export function nameCell(name: string, detail = "", image?: string | null): Node {
  return el(
    "div",
    { class: "name-cell" },
    image && el("img", { src: image, alt: "" }),
    el("div", {}, el("strong", {}, name), detail && el("div", { class: "muted small" }, detail)),
  );
}

export function rowActions(name: string, onEdit: () => void, ...more: Node[]): Node {
  return el(
    "div",
    { class: "row-actions" },
    el("button", { onClick: onEdit, "aria-label": `Edit ${name}` }, "Edit"),
    ...more,
  );
}

export function pageHead(title: string, ...actions: Child[]): Node {
  return el("div", { class: "page-head" }, el("h1", {}, title), ...actions);
}

export function formatQty(value: number): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: 3 });
}
