# Order Management Utility for Small Business

[![Tests](https://github.com/veerasuravaram/order-management/actions/workflows/tests.yml/badge.svg)](https://github.com/veerasuravaram/order-management/actions/workflows/tests.yml)

Track stock and vendors: what you have, what is running low, and who supplies it.

![Dashboard showing current stock, with low items highlighted](docs/dashboard.jpg)

- **Dashboard:** current stock, with filters for vendor, type and low stock. Items at or below their reorder level stand out.
- **Items and vendors:** add, edit and delete, with vendor pictures.
- **Users:** two roles, temporary passwords and password resets.
- **Tracing:** every request and database query is traced with OpenTelemetry. Traces and error logs can be sent to Grafana.

- **Errors fixed by AI agents:** in the demo setup, [alert-to-pr-agent](https://github.com/veerasuravaram/alert-to-pr-agent) watches this app and opens pull requests for its errors. See [Automatic fixes](#automatic-fixes).

This version covers inventory and vendors. It doesn't handle customer orders. It is built to run on your own computer; see [Before you deploy](#before-you-deploy).

## Quick start

You need [Bun](https://bun.sh) and [uv](https://docs.astral.sh/uv/). uv fetches Python 3.12 and the libraries the first time.

```sh
cp .env.example .env     # then set ADMIN_USERNAME and ADMIN_PASSWORD (12+ characters)
bun run start
```

Open <http://localhost:8000> and log in.

The admin settings are only used when the database has no admin. Changing them later does nothing.

## Architecture

One Python server handles the pages, the API and the database. All data stays in one folder. Only traces and error logs leave it, and only if you turn them on.

```mermaid
flowchart TD
    browser["<b>Browser</b><br/>TypeScript pages, bundled by Bun"]

    subgraph server["App server: Python with FastAPI"]
        otel["<b>OpenTelemetry</b><br/>One span per request and per query"]
        guards["<b>Request guards</b><br/>Unknown hosts, cross-site writes, oversized bodies"]
        access["<b>Login and role checks</b><br/>Session first, then role"]
        api["<b>APIs</b><br/>Users, vendors, items, dashboard"]
    end

    subgraph data["Data folder"]
        db[("SQLite<br/>app.db")]
        files["Uploaded pictures"]
    end

    grafana["<b>Grafana</b><br/>Local or Cloud, optional"]

    browser -->|"API calls with a login cookie"| otel
    otel --> guards --> access --> api
    api --> db
    api --> files
    otel -.->|"Traces and error logs"| grafana
```

### How a request is handled

1. OpenTelemetry starts a span, so a failure at any later step is recorded.
2. The guards reject unknown hosts, writes from other sites and bodies over 3 MB.
3. The server finds the session from the cookie, then checks the role. This happens for every API except login and logout, whatever the page shows.
4. The API validates the input and runs its queries. Checks that must not race, such as "is this the last admin?", run in the same transaction as the change.
5. If the code crashes, the user gets a short message with a trace ID. The log and the trace carry the same ID.

### Data model

```mermaid
erDiagram
    ROLE ||--o{ USER : has
    USER ||--o{ SESSION : opens
    VENDOR ||--o{ ITEM : supplies
    ROLE {
        guid id PK
        text name "admin or inventory_specialist"
    }
    USER {
        guid id PK
        text username UK
        text first_name
        text last_name
        guid role_id FK
        text password_hash
        bool must_change_password
        text profile_pic
    }
    SESSION {
        text token_hash PK
        guid user_id FK
        int expires_at
    }
    VENDOR {
        guid id PK
        text name
        text address
        text description
        text contact_person
        text image
    }
    ITEM {
        guid id PK
        text name
        text type
        guid vendor_id FK
        real qty
        text unit
        real reorder_at
        text used_for
        text description
    }
```

### Project layout

```text
server/            Python API
  app.py           Builds the app: routes, pages and error replies
  middleware.py    Request guards and security headers
  deps.py          Login and role checks shared by the routes
  security.py      Password hashing and sessions
  tracing.py       OpenTelemetry setup, and what is sent with each error
  db.py            Database tables and queries
  setup.py         First run: folders, tables, roles and the first admin
  images.py        Checks and stores uploaded pictures
  config.py        Settings
  auth.py  users.py  vendors.py  items.py  dashboard.py
web/               TypeScript pages, with no framework
tests/             Server tests (page tests sit beside the code in web/src)
```

### Design choices

| Choice | Reason |
| --- | --- |
| SQLite | One file to back up, and no database server to run |
| No UI framework | A handful of simple pages doesn't need one |
| Sessions in the database | Logging out or resetting a password ends a session at once |
| OpenTelemetry add-ons | Requests and queries are traced without handwritten spans |

## API

Every path starts with `/api`. Replies are JSON, and errors look like `{"error": "..."}`.

| Path | Methods | Who |
| --- | --- | --- |
| `/auth/login`, `/auth/logout` | POST | Anyone |
| `/auth/me` | GET | Logged in |
| `/auth/change-password` | POST | Logged in |
| `/dashboard` | GET | Both roles |
| `/items`, `/items/{id}` | GET, POST, PUT, DELETE | Both roles |
| `/vendors`, `/vendors/{id}` | GET, POST, PUT, DELETE | Both roles |
| `/vendors/{id}/image` | GET, PUT, DELETE | Both roles |
| `/users`, `/users/{id}` | GET, POST, PUT, DELETE | Admin |
| `/users/{id}/image` | GET, PUT, DELETE | Admin |
| `/users/{id}/reset-password` | POST | Admin |
| `/test-error` | POST | Admin, and only if `ENABLE_TEST_ERROR` is `true` |

`/dashboard` takes the filters `vendor_id`, `type` and `low_stock`. In its reply, `stock_ratio` is the quantity divided by the reorder level, or null if that level is 0.

A new or reset account has a temporary password. Until it is changed, only `/auth` works.

## Security

- Passwords are hashed with scrypt, and session tokens are stored only as hashes.
- The session cookie is `HttpOnly` and `SameSite=Strict`, and lasts 12 hours.
- All input is validated on the server, and every query uses parameters.
- Pictures must be PNG or JPG, up to 2 MB. The contents are checked as well as the file name.
- Secrets come from environment variables. `.env` and `data/` are ignored by git.

## Settings

Set these as environment variables or in `.env`. Variables that are already set win over `.env`.

| Variable | Purpose |
| --- | --- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | The first admin |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Where to send traces and error logs. Empty means nowhere |
| `OTEL_EXPORTER_OTLP_HEADERS` | Access token for Grafana Cloud |
| `APP_ENV` | Labels the data sent to Grafana, such as `production`. `local` by default |
| `PORT` | 8000 by default |
| `DATA_DIR` | Database and pictures, `./data` by default. Back up this folder |
| `ENABLE_TEST_ERROR` | `true` lets an admin trigger a test error |

## Tracing with Grafana

**On your own computer:** start the all-in-one Grafana image, set `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318` in `.env`, and restart the app. Grafana opens at <http://localhost:3000>.

```sh
docker run -d --name lgtm -p 3000:3000 -p 4317:4317 -p 4318:4318 grafana/otel-lgtm
```

**In Grafana Cloud:** open the OpenTelemetry connection page in your stack and create a token. Copy the endpoint and headers it shows into `.env`, then restart. The headers look like `Authorization=Basic%20...`.

To list errors, open Explore, choose the traces data source, and run this TraceQL query:

```text
{ resource.service.name = "order-management" && status = error }
```

To send a test error, set `ENABLE_TEST_ERROR=true`, restart, log in as an admin, and run this in the browser console. It returns a `trace_id` you can search for.

```js
await (await fetch("/api/test-error", { method: "POST" })).json()
```

Each server error is also sent as one log line, with its route, exception type, trace ID and the lines of this app's code that it passed through. To list them, choose the logs data source and run:

```text
{ service_name = "order-management" } | error_type != ""
```

Traces hold SQL text but never its values. They also hold page addresses, which can include record IDs.

## Automatic fixes

[alert-to-pr-agent](https://github.com/veerasuravaram/alert-to-pr-agent) is a separate project with two AI agents. When this app fails in production, one finds the cause in Grafana, and the other writes a test and a fix. A person reviews the pull request before anything is merged.

[Pull request #1](https://github.com/veerasuravaram/order-management/pull/1) is a real example. The bug was added on purpose: the dashboard failed when an item's reorder level was 0, and no existing test caught it.

To try it, run a second copy of this app as production:

1. Clone this repo into another folder, so that it has its own `.env` and data.
2. In its `.env`, set the admin, `APP_ENV=production`, `PORT=8100` and `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318`.
3. Run `bun run start` in that folder.
4. Follow the setup in the [agent's README](https://github.com/veerasuravaram/alert-to-pr-agent#readme).

## Tests

```sh
bun run test
```

This runs the server tests with pytest and the page tests with Bun. The suite covers each API, both roles, the business rules and tracing. One test proves that an inventory specialist can't use any user API, and another fails if a new user route is added without being covered.

## Before you deploy

The app only accepts connections from its own computer. Before putting it on the internet:

- Serve it over HTTPS.
- Limit login attempts.
- Add your host name to the allowed hosts in `server/app.py`.
- Leave `ENABLE_TEST_ERROR` empty.

## License

[MIT](LICENSE)
