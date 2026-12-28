import { api, type Me } from "../api";
import { el, form } from "../dom";

export function welcomePage(onLogin: (me: Me) => void): Node {
  const login = form(
    [
      { name: "username", label: "Username", required: true, maxlength: 50, autocomplete: "username" },
      {
        name: "password",
        label: "Password",
        type: "password",
        required: true,
        maxlength: 200,
        autocomplete: "current-password",
      },
    ],
    "Log in",
    async (values) => onLogin(await api<Me>("POST", "/api/auth/login", values)),
  );
  return el(
    "main",
    { class: "welcome" },
    el(
      "section",
      { class: "pitch" },
      el("p", { class: "product" }, "Order Management Utility for Small Business"),
      el("h1", {}, "Know what's on the shelf, and who to call when it runs low."),
      el(
        "ul",
        {},
        el("li", {}, el("strong", {}, "Stock: "), "see how much of every item you have."),
        el("li", {}, el("strong", {}, "Reorder levels: "), "low items stand out before they run out."),
        el("li", {}, el("strong", {}, "Vendors: "), "keep contacts and addresses with the items they supply."),
      ),
    ),
    el(
      "section",
      { class: "card login" },
      el("h2", {}, "Log in"),
      login,
      el("p", { class: "hint" }, "No account, or forgot your password? Ask your admin."),
    ),
  );
}

export function changePasswordPage(me: Me, onDone: (me: Me) => void): Node {
  return el(
    "section",
    { class: "card narrow" },
    el("h1", {}, me.must_change_password ? "Choose your own password" : "Change password"),
    me.must_change_password &&
      el("p", {}, "You logged in with a temporary password. Set a new one to continue."),
    form(
      [
        {
          name: "current_password",
          label: me.must_change_password ? "Temporary password" : "Current password",
          type: "password",
          required: true,
          maxlength: 200,
          autocomplete: "current-password",
        },
        {
          name: "new_password",
          label: "New password",
          type: "password",
          required: true,
          minlength: 12,
          maxlength: 200,
          autocomplete: "new-password",
          hint: "At least 12 characters.",
        },
        {
          name: "repeat",
          label: "New password again",
          type: "password",
          required: true,
          maxlength: 200,
          autocomplete: "new-password",
        },
      ],
      "Save password",
      async ({ current_password, new_password, repeat }) => {
        if (new_password !== repeat) throw new Error("The two new passwords don't match.");
        onDone(await api<Me>("POST", "/api/auth/change-password", { current_password, new_password }));
      },
    ),
  );
}
