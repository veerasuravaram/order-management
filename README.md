# Order Management Utility for Small Business

Track stock and vendors: what you have, what is running low, and who supplies it.
This version covers inventory and vendors. It doesn't handle customer orders.

## Start it

You need [Bun](https://bun.sh) and [uv](https://docs.astral.sh/uv/). uv fetches Python 3.12
and the libraries the first time.

1. Copy `.env.example` to `.env`. Set `ADMIN_USERNAME` and `ADMIN_PASSWORD` (12 characters or more).
2. Run:

   ```sh
   bun run start
   ```

3. Open <http://localhost:8000> and log in.

The admin settings are only used when the database has no admin. Changing them later does nothing.

## Who can do what

- **Inventory specialist:** the dashboard, items and vendors.
- **Admin:** all of that, plus users and password resets.

A new or reset account has a temporary password, which must be changed at the next login.

## Test it

```sh
bun run test
```

## Settings

All settings come from environment variables or `.env`. Variables that are already set win over `.env`.

- `ADMIN_USERNAME`, `ADMIN_PASSWORD`: the first admin.
- `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`: tracing to Grafana. Optional.
- `PORT`: 8000 by default.
- `DATA_DIR`: the database and pictures. `./data` by default. Back up this folder.
- `ENABLE_TEST_ERROR`: set to `true` to add the test error below.

## Tracing in Grafana

**On your own computer:** run the all-in-one Grafana image, set `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318`
in `.env`, leave the headers empty, and restart the app. Grafana is at <http://localhost:3000>.

```sh
docker run -d --name lgtm -p 3000:3000 -p 4317:4317 -p 4318:4318 grafana/otel-lgtm
```

**In Grafana Cloud:** in your Grafana Cloud stack, open the OpenTelemetry connection page and create a token. Copy the endpoint
and headers it shows into `.env`, then restart. The headers look like `Authorization=Basic%20...`.

OpenTelemetry's FastAPI and SQLite add-ons create the spans: one per request, named after its route, with a child
span for each database query. Traces hold the SQL text but never its values. They also hold page addresses, which can include record IDs. Unhandled errors and 5xx responses are marked as errors, with `http.route` and
`trace_id`.

To send a test error, set `ENABLE_TEST_ERROR=true`, restart, log in as an admin, and run this in the browser console:

```js
await (await fetch("/api/test-error", { method: "POST" })).json()
```

It returns a `trace_id`. Paste that into Explore in Grafana with your traces data source selected, or search for
`{ resource.service.name = "order-management" && status = error }`.

## How it's built

- `server/`: Python with FastAPI, and SQLite through Python's `sqlite3`.
- `web/`: TypeScript pages with no framework, bundled by Bun.
- `tests/`: server tests. Page tests sit next to the code in `web/src`.

## Before putting it on the internet

It listens only on this computer. Before exposing it, put it behind HTTPS, limit login attempts, and add your
host name to the allowed hosts in `server/app.py`.
