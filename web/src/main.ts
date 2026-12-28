import { api, ApiError, whenSignedOut, type Me } from "./api";
import { el, toast } from "./dom";
import { dashboardPage } from "./pages/dashboard";
import { itemsPage } from "./pages/items";
import { usersPage } from "./pages/users";
import { vendorsPage } from "./pages/vendors";
import { changePasswordPage, welcomePage } from "./pages/welcome";

interface Page {
  path: string;
  label: string;
  adminOnly?: boolean;
  render: (me: Me) => Promise<Node> | Node;
}

const pages: Page[] = [
  { path: "/dashboard", label: "Dashboard", render: dashboardPage },
  { path: "/items", label: "Items", render: () => itemsPage(refresh) },
  { path: "/vendors", label: "Vendors", render: () => vendorsPage(refresh) },
  { path: "/users", label: "Users", adminOnly: true, render: (user) => usersPage(user, refreshMe) },
];

const root = document.getElementById("app")!;
let me: Me | null = null;

export function go(path: string) {
  if (path !== location.pathname) history.pushState(null, "", path);
  void show();
}

/** Reload the current page after a change. */
function refresh(message: string) {
  toast(message);
  void show();
}

/** Like refresh, for changes that may affect the signed-in user. */
async function refreshMe(message: string) {
  try {
    me = await api<Me>("GET", "/api/auth/me");
  } catch {
    me = null;
  }
  refresh(message);
}

async function logOut() {
  try {
    await api("POST", "/api/auth/logout");
  } catch (problem) {
    toast((problem as Error).message);
    return;
  }
  me = null;
  go("/");
}

function header(user: Me): Node {
  const link = (path: string, label: string) =>
    el(
      "a",
      { href: path, "aria-current": location.pathname === path ? "page" : undefined },
      label,
    );
  const visible = pages.filter((p) => !p.adminOnly || user.role === "admin");
  return el(
    "header",
    {},
    el("span", { class: "brand" }, el("img", { src: "/static/icon.svg", alt: "" }), "Order Management"),
    !user.must_change_password &&
      el("nav", { "aria-label": "Main" }, ...visible.map((p) => link(p.path, p.label))),
    el(
      "div",
      { class: "account" },
      el("span", {}, `${user.first_name} ${user.last_name}`),
      !user.must_change_password && link("/change-password", "Change password"),
      el("button", { onClick: logOut }, "Log out"),
    ),
  );
}

let turn = 0;
async function show() {
  const mine = ++turn;
  document.querySelectorAll("dialog").forEach((dialog) => dialog.remove());
  if (!me) {
    if (location.pathname !== "/") history.replaceState(null, "", "/");
    document.title = "Order Management Utility";
    root.replaceChildren(
      welcomePage((user) => {
        me = user;
        go("/dashboard");
      }),
    );
    return;
  }
  const user = me;
  if (user.must_change_password && location.pathname !== "/change-password") {
    history.replaceState(null, "", "/change-password");
  }
  let content: Node;
  if (location.pathname === "/change-password") {
    document.title = "Change password";
    content = changePasswordPage(user, (updated) => {
      me = updated;
      toast("Password saved.");
      go("/dashboard");
    });
  } else {
    const page = pages.find((p) => p.path === location.pathname);
    if (!page || (page.adminOnly && user.role !== "admin")) {
      history.replaceState(null, "", "/dashboard");
      return show();
    }
    document.title = `${page.label} | Order Management`;
    try {
      content = await page.render(user);
    } catch (problem) {
      if (!me) return;
      content = el("p", { class: "form-error", role: "alert" }, (problem as Error).message);
    }
  }
  // A slow page must not replace one opened after it.
  if (mine !== turn) return;
  root.replaceChildren(header(user), el("main", {}, content));
}

document.addEventListener("click", (event) => {
  const link = (event.target as Element).closest?.("a");
  if (!link || link.origin !== location.origin || event.metaKey || event.ctrlKey) return;
  event.preventDefault();
  go(link.pathname);
});
addEventListener("popstate", () => void show());
whenSignedOut(() => {
  if (!me) return;
  me = null;
  toast("Your session ended. Please log in again.");
  go("/");
});

try {
  me = await api<Me>("GET", "/api/auth/me");
} catch (problem) {
  if (!(problem instanceof ApiError && problem.status === 401)) toast((problem as Error).message);
}
void show();
