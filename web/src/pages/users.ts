import { api, checkPicture, savePicture, type Me, type User } from "../api";
import {
  confirmDelete, el, form, nameCell, openDialog, pageHead, rowActions, table, type Field,
} from "../dom";

const roles = [
  { value: "inventory_specialist", label: "Inventory specialist" },
  { value: "admin", label: "Admin" },
];

const temporaryPassword: Field = {
  name: "temporary_password", label: "Temporary password", required: true,
  minlength: 12, maxlength: 200,
  hint: "At least 12 characters. They must change it when they next log in.",
};

export async function usersPage(me: Me, refresh: (message: string) => void): Promise<Node> {
  const users = await api<User[]>("GET", "/api/users");

  const edit = (user?: User) =>
    openDialog(user ? `Edit ${user.username}` : "Add user", (close) => {
      let id = user?.id;
      return form(
        [
          {
            name: "username", label: "Username", value: user?.username, required: true,
            minlength: 3, maxlength: 50, hint: "Letters, numbers, dots, dashes and underscores.",
          },
          { name: "first_name", label: "First name", value: user?.first_name, required: true, maxlength: 60 },
          { name: "last_name", label: "Last name", value: user?.last_name, required: true, maxlength: 60 },
          {
            name: "role", label: "Role", type: "select", required: true, options: roles,
            value: user?.role ?? "inventory_specialist",
          },
          ...(user ? [] : [temporaryPassword]),
          {
            name: "image", label: "Profile picture", type: "image", current: user?.image_url ?? undefined,
            hint: "PNG or JPG, up to 2 MB.",
          },
        ],
        user ? "Save user" : "Add user",
        async ({ username, first_name, last_name, role, temporary_password }, data) => {
          checkPicture("image", data);
          const body = { username, first_name, last_name, role };
          const saved = id
            ? await api<User>("PUT", `/api/users/${id}`, body)
            : await api<User>("POST", "/api/users", { ...body, temporary_password });
          id = saved.id;
          await savePicture(`/api/users/${id}/image`, "image", data);
          close();
          refresh(user ? "User saved." : "User added.");
        },
        close,
      );
    });

  const reset = (user: User) =>
    openDialog(`Reset password for ${user.username}`, (close) => {
      const node = form(
        [temporaryPassword],
        "Reset password",
        async ({ temporary_password }) => {
          await api("POST", `/api/users/${user.id}/reset-password`, { temporary_password });
          close();
          refresh("Password reset. Share the temporary password with them.");
        },
        close,
      );
      node.prepend(
        el("p", {}, user.id === me.id
          ? "This logs you out everywhere. To simply change your password, use Change password."
          : "This logs them out everywhere."),
      );
      return node;
    });

  const remove = (user: User) =>
    confirmDelete(user.username, "They lose access right away. This can't be undone.", async () => {
      await api("DELETE", `/api/users/${user.id}`);
      refresh("User deleted.");
    });

  return el(
    "div",
    {},
    pageHead("Users", el("button", { class: "primary", onClick: () => edit() }, "Add user")),
    table(
      "Users",
      [
        {
          label: "User",
          cell: (u) => nameCell(`${u.first_name} ${u.last_name}`, u.username, u.image_url),
        },
        { label: "Role", cell: (u) => roles.find((r) => r.value === u.role)!.label },
        {
          label: "Password",
          cell: (u) => (u.must_change_password ? "Temporary, not changed yet" : "Set by user"),
        },
        {
          label: "",
          cell: (u) =>
            rowActions(
              u.username,
              () => edit(u),
              el("button", { onClick: () => reset(u), "aria-label": `Reset password for ${u.username}` }, "Reset password"),
              el("button", { onClick: () => remove(u), "aria-label": `Delete ${u.username}` }, "Delete"),
            ),
        },
      ],
      users,
    ),
  );
}
