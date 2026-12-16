*This project has been created as part of the 42 curriculum by xhuang, jiyawang, jpflegha, julcalde, wedu.

# ft_transcendence



## Description

**ft_transcendence** is a community platform that brings social interaction, content sharing and local activities together. Its goal is to give users one place to connect with others, share information, organise events and discover second-hand items.

The planned experience includes:

- User accounts and profiles.
- Posts, articles, comments and Likes.
- Friendships, one-to-one messaging and notifications.
- Communities and community content.
- Events and participation.
- Marketplace listings and seller contact.

The current integration branch includes session authentication, profiles and shared media, friends-only posts and interactions, chat REST and persistent notifications. Account verification/reset and platform administration are described in the [account security handoff](docs/handoff/account-security-admin.md); new accounts must verify email before login. Remaining product capabilities are tracked in [Product V1](docs/product-v1.md).

## Technical choices

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript and Vite |
| Backend | Python and FastAPI |
| Database | PostgreSQL |
| ORM and migrations | SQLAlchemy and Alembic |
| Password hashing | Argon2id |
| Local database environment | Docker Compose |
| Continuous integration | GitHub Actions |

## Instructions

Run the frontend and API locally against PostgreSQL, or use the local HTTPS stack.

### Prerequisites

- Git, Make and Node.js 22.
- Python 3.12, including `venv` and `pip`.
- Docker with Docker Compose.
- Available local ports `5432` (database) and `8000` (API), plus `5173` (Vite) or `8443` (HTTPS), and `1025`/`8025` for local test email.

The commands below assume a macOS or Linux shell and must be run from the repository root.

### Installation

```bash
git clone https://github.com/jiyan-0525/ft_transcendence.git
cd ft_transcendence
make setup PYTHON=python3.12
```

`make setup` creates `.venv` and copies `.env.example` to `.env` if they do not exist, then installs the backend dependencies and pytest. If your default `python3` is Python 3.12, you can simply use `make setup`.

Edit `.env` to configure the database credentials and application settings. The credentials in `DATABASE_URL` must match `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB`. Keep `.env` out of version control.

### Execution

```bash
make up
make migrate
make dev
```

These commands start PostgreSQL, apply the database migrations and run FastAPI with automatic reload.

- Health endpoint: [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health)
- Database readiness: `GET /api/status`
- Interactive API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

Keep port 8000 for the default Vite proxy. Press `Ctrl-C` to stop the API and run `make down` to stop the database. Database data is retained between restarts.

To run the API and the frontend together in one terminal, use `make dev-all` instead of `make dev` (see [Frontend and local HTTPS](#frontend-and-local-https)). `Ctrl-C` stops both servers.

### Tests and useful commands

With the database running and migrations applied, run:

```bash
make test
```

This checks database connectivity and model/migration consistency, then runs the backend tests. It uses the database configured in your environment.

| Command | Purpose |
|---|---|
| `make help` | List available commands |
| `make setup` | Prepare the local environment and dependencies |
| `make up` | Start PostgreSQL and the local Mailpit inbox |
| `make down` | Stop PostgreSQL while retaining data |
| `make db` | Open the PostgreSQL shell |
| `make migrate` | Apply pending database migrations |
| `make dev` | Start the backend development server |
| `make dev-all` | Start the backend and frontend together |
| `make dev-stop` | Stop leftover backend and frontend dev servers |
| `make test` | Run backend checks and tests |
| `make logs` | Follow database logs |

### Frontend and local HTTPS

Run `make web-install` once. Then either run `make dev-all` (backend and frontend from one terminal) or, in a separate terminal from `make dev`, run `make web-dev`, and open [http://localhost:5173](http://localhost:5173). The development target uses the real API. Run `make web-test` for frontend tests using mock authentication. If a port is still held by a server left over from an earlier session, `make dev-stop` releases ports 8000 and 5173.

To run the UI without a backend, use `cd packages/web && npm run dev` and sign in with the seeded mock account `alice@example.com` / `Password123456789!`. The mock transport, its switch and its limits are described in [ADR 0006](docs/decisions/0006-mock-transport.md).

For the local HTTPS stack, configure `CONTAINER_DATABASE_URL` in root `.env` and run `make stack-up`. Open [https://localhost:8443](https://localhost:8443). See the [backend handoff](docs/handoff/week-1-backend.md) for the container database URL and local certificate setup. Run `make stack-down` to stop the stack while preserving database data.

## Project documentation

The design documents describe the intended product and distinguish implemented functionality, agreed decisions and questions still under discussion.

| Document | Contents |
|---|---|
| [Product V1](docs/product-v1.md) | Product scope, feature overview and decision list |
| [User flows](docs/user-flows.md) | User journeys and interaction rules |
| [Data model](docs/data-model.md) | Existing schema, proposed models and entity relationships |

Backend code, tests and migrations are in `packages/server/`. The frontend directory is `packages/web/`. CI configuration is in `.github/workflows/`.

See also [Architecture](docs/architecture.md), [API protocol](docs/protocol.md) and the [Week 1 handoff](docs/handoff/week-1-backend.md).

## Resources

- [React documentation](https://react.dev/learn) — components and user interface development.
- [TypeScript handbook](https://www.typescriptlang.org/docs/handbook/intro.html) — types and language fundamentals.
- [FastAPI documentation](https://fastapi.tiangolo.com/) — API development, validation and dependencies.
- [PostgreSQL documentation](https://www.postgresql.org/docs/) — relational databases, queries and constraints.
- [SQLAlchemy documentation](https://docs.sqlalchemy.org/) and [Alembic documentation](https://alembic.sqlalchemy.org/) — database mapping and schema migrations.
- [argon2-cffi documentation](https://argon2-cffi.readthedocs.io/) — password hashing and verification.
- [Docker Compose documentation](https://docs.docker.com/compose/) — local service configuration and execution.
- [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/) — authentication, session management and application security guidance.

### Use of AI

AI assistance has been used during development for:

- **Product and design documentation:** drafting and revising the Product V1, user flows and data model documents, and identifying decisions requiring team discussion.
- **Backend development guidance:** explaining and reviewing configuration, SQLAlchemy models, Alembic migrations, password hashing and testing approaches.
- **Development tooling:** assisting with GitHub Actions troubleshooting, drafting the Makefile and updating this README.

These uses describe the work covered by the current development discussions. The team must review suggestions, validate code and commands, and keep this record aligned with its actual use of AI as the project evolves. Proposed designs and generated drafts do not establish that a feature has been implemented or tested.

### Shared image uploads

The authenticated image storage API and integration example are documented in
[the media handoff](docs/handoff/media-frontend.md). This delivery provides private
uploads and owner previews; shared avatar/post access requires a domain binding.

### Profile avatars and WebSocket foundation

See [the Profile and WebSocket guide](docs/handoff/websocket-foundation.md) for
browser checks, avatar binding, session cleanup and the Jinks transport API.


### Account email and administration

`make up` starts Mailpit on [http://localhost:8025](http://localhost:8025).
For a new account, open its verification email there and confirm before login.
Settings supports email/password changes; the login page offers Remember me and
password reset. Local test messages are not delivered to real mailboxes.

See [administration completion](docs/handoff/admin-completion.md) for the staff
content panel, verified profile/email edits and retained-data account deletion.

See [account security and administration](docs/handoff/account-security-admin.md)
for SMTP settings, migration compatibility, first-admin bootstrap and test steps.
The existing WebSocket foundation remains responsible for Session/Origin checks
and cleanup; message/presence delivery is Jinks' separate integration.

### GitHub sign-in (optional)

The login and register pages offer **Continue with GitHub**, and Settings can
link/unlink GitHub. Identity comes from the GitHub subject, never from a
silent email match: if the verified GitHub email belongs to an existing
password account, sign in with the password first and link from Settings
(see [ADR 0007](docs/decisions/0007-oauth-github.md) and
[`docs/protocol.md`](docs/protocol.md) §4).

Local setup (real API mode, e.g. `make dev-all`; the button explains that
mock mode has no GitHub flow):

1. On your own GitHub account, create an OAuth App (Settings → Developer
   settings → OAuth Apps): homepage `http://localhost:5173`, authorization
   callback URL `http://localhost:8000/api/auth/oauth/github/callback`
   (use `localhost`, not `127.0.0.1`, so the session cookie matches the
   frontend host).
2. Copy the Client ID and generate a Client Secret into your local `.env`
   (never commit it):

   ```ini
   GITHUB_CLIENT_ID=...
   GITHUB_CLIENT_SECRET=...
   GITHUB_REDIRECT_URI=http://localhost:8000/api/auth/oauth/github/callback
   ```

3. Restart the backend so the new settings load.

Production uses a **separate** OAuth App whose callback is the deployed
public URL plus `/api/auth/oauth/github/callback`; its client id/secret go
only into the Render dashboard environment variables (placeholders are
declared in `render.yaml`). If the client id/secret are unset, the button
returns to the login page with an `oauth_error=not_configured` message and
email/password sign-in is unaffected.

### Isolated backend tests

`make test` checks the configured database connection/schema, then pytest creates
a fresh `test_transcendence_<random>` PostgreSQL schema, runs its migrations, and
uses that schema for API, WebSocket and concurrent-session tests. The database
role needs permission to create schemas. Existing accounts, roles, posts and media
are not test inputs. A temporary media directory also isolates file cleanup.
On normal exit, including failed tests, only the schema/directory created by that
test process are removed; the application data and migration version are retained.
Do not truncate the development database to make tests pass. Interrupted processes
may leave a temporary test schema; they never make it the application's schema.
