# Hosting the catalogue browser for project members

`iaccm browse --deploy` builds the browser as static files in `build/browse/` (git-ignored) and
uploads them to Cloudflare Pages. The build holds every record, source and ware page, search (in
the browser, from `search.json`), and one cropped drawing per located drawing (WebP, also the
thumbnail). No whole pages, no PDFs. Hosting the crops is the owner's exception to the copyright
firewall, for project members behind a login only: see `docs/copyright.md`.
(`--no-drawings` gives a facts-only build; `--build` builds without uploading.)

The host is **Cloudflare Pages** (static files, free) behind **Cloudflare Access** (a login per
person, by emailed code; free up to 50 users).

## One-time setup

Terminal (the project command can run from any folder):

```bash
npx wrangler login
npx wrangler pages project create iaccm-catalogue --production-branch main
```

Creating the project uploads nothing. Before the first deploy, put the login in front (dashboard
sidebar → **Zero Trust**; the first time it asks for a team name and a plan: **Free**, which may
ask for a payment method at $0):

- **Access → Applications → Add an application → Self-hosted.**
- Application domains: `iaccm-catalogue.pages.dev` and `*.iaccm-catalogue.pages.dev` (previews).
- Policy: **Allow**, include **Emails**: the project members' addresses, yours included.
- Login method: **One-time PIN**.

## Deploy (first time and every update)

From the repository root:

```bash
uv run iaccm browse --deploy
```

The build re-renders only drawings that are new or whose box changed; Wrangler uploads only
changed files. Then check `https://iaccm-catalogue.pages.dev` in a private window: it should ask
for an email first.

To add or remove a member: Zero Trust → Access → Applications → the app → its policy.
To take the site down: `npx wrangler pages project delete iaccm-catalogue`.

## Limits

- Cloudflare Pages' free plan allows **20,000 files** per site (paid plans 100,000) and 25 MiB
  per file. The build prints its file count and warns above 18,000. In November 2026 it was about
  12,000 files (6,200 records, 5,600 drawings) and 100 MB.
- Preview locally before deploying: `python3 -m http.server -d build/browse 8000`, then
  <http://localhost:8000/>. Links are root-relative, so opening the files directly does not work.
