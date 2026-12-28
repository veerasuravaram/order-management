import { api, checkPicture, savePicture, type Vendor } from "../api";
import { confirmDelete, el, form, nameCell, openDialog, pageHead, rowActions, table } from "../dom";

export async function vendorsPage(refresh: (message: string) => void): Promise<Node> {
  const vendors = await api<Vendor[]>("GET", "/api/vendors");

  const edit = (vendor?: Vendor) =>
    openDialog(vendor ? `Edit ${vendor.name}` : "Add vendor", (close) => {
      // Remembered so a retry after a failed picture doesn't add the vendor twice.
      let id = vendor?.id;
      return form(
        [
          { name: "name", label: "Name", value: vendor?.name, required: true, maxlength: 120 },
          { name: "contact_person", label: "Contact person", value: vendor?.contact_person, maxlength: 120 },
          { name: "address", label: "Address", type: "textarea", value: vendor?.address, maxlength: 300 },
          { name: "description", label: "Description", type: "textarea", value: vendor?.description, maxlength: 2000 },
          {
            name: "image", label: "Picture", type: "image", current: vendor?.image_url ?? undefined,
            hint: "PNG or JPG, up to 2 MB.",
          },
        ],
        vendor ? "Save vendor" : "Add vendor",
        async ({ name, contact_person, address, description }, data) => {
          checkPicture("image", data);
          const body = { name, contact_person, address, description };
          const saved = await api<Vendor>(id ? "PUT" : "POST", id ? `/api/vendors/${id}` : "/api/vendors", body);
          id = saved.id;
          await savePicture(`/api/vendors/${id}/image`, "image", data);
          close();
          refresh(vendor ? "Vendor saved." : "Vendor added.");
        },
        close,
      );
    });

  const remove = (vendor: Vendor) =>
    confirmDelete(vendor.name, "This removes the vendor's details for good.", async () => {
      await api("DELETE", `/api/vendors/${vendor.id}`);
      refresh("Vendor deleted.");
    });

  return el(
    "div",
    {},
    pageHead("Vendors", el("button", { class: "primary", onClick: () => edit() }, "Add vendor")),
    vendors.length === 0
      ? el("p", { class: "empty" }, "No vendors yet. Add the first business you buy from.")
      : table(
          "Vendors",
          [
            { label: "Vendor", cell: (v) => nameCell(v.name, v.description, v.image_url) },
            { label: "Contact person", cell: (v) => v.contact_person },
            { label: "Address", cell: (v) => el("span", { class: "lines" }, v.address) },
            { label: "Items", number: true, cell: (v) => v.item_count },
            {
              label: "",
              cell: (v) =>
                rowActions(
                  v.name,
                  () => edit(v),
                  el("button", { onClick: () => remove(v), "aria-label": `Delete ${v.name}` }, "Delete"),
                ),
            },
          ],
          vendors,
        ),
  );
}
