export type Role = "admin" | "inventory_specialist";

export interface Me {
  id: string;
  username: string;
  first_name: string;
  last_name: string;
  role: Role;
  must_change_password: boolean;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

let onSignedOut = () => {};
export function whenSignedOut(run: () => void) {
  onSignedOut = run;
}

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError("Can't reach the server. Check that the app is running.", 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/api/auth/")) onSignedOut();
    let message = data.error ?? `Something went wrong (${response.status}).`;
    if (data.trace_id) message += ` Trace ID: ${data.trace_id}`;
    throw new ApiError(message, response.status);
  }
  return data as T;
}

export interface Vendor {
  id: string;
  name: string;
  address: string;
  description: string;
  contact_person: string;
  image_url: string | null;
  item_count: number;
}

export interface Item {
  id: string;
  name: string;
  type: string;
  vendor_id: string;
  vendor_name: string;
  qty: number;
  unit: string;
  reorder_at: number;
  used_for: string;
  description: string;
  low: boolean;
}

export interface User extends Me {
  image_url: string | null;
}

/** Check a chosen picture before anything is saved. */
export function checkPicture(field: string, data: FormData) {
  const file = data.get(field);
  if (!(file instanceof File) || file.size === 0) return;
  if (file.size > 2 * 1024 * 1024) throw new Error("The image is larger than 2 MB.");
  if (!/\.(png|jpe?g)$/i.test(file.name)) throw new Error("The image must be a PNG or JPG file.");
}

/** Upload or remove the picture chosen in a form, if any. */
export async function savePicture(path: string, field: string, data: FormData) {
  const file = data.get(field);
  if (file instanceof File && file.size > 0) {
    const upload = new FormData();
    upload.append("file", file);
    await api("PUT", path, upload);
  } else if (data.has(`${field}_remove`)) {
    await api("DELETE", path);
  }
}
