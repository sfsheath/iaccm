# Hosting the catalogue browser for project members

`iaccm browse --build --drawings` writes the browser as static files to `build/browse/`
(git-ignored): every record, source and ware page, search (in the browser, from `search.json`),
and one cropped drawing per located drawing (WebP; also used as the thumbnail). No whole pages,
no PDFs. Hosting the crops is the owner's exception to the copyright firewall, for project
members behind a login only: see `docs/copyright.md`.

The host is **Cloudflare Pages** (static files, free) behind **Cloudflare Access** (a login per
person, by email code; free up to 50 users).

## One-time setup

1. Create a free Cloudflare account at <https://dash.cloudflare.com/sign-up>. No domain needed:
   the site gets `https://<project>.pages.dev`.
2. Wrangler, Cloudflare's CLI (needs Node.js): run it with `npx wrangler …` (no install), then
   `npx wrangler login` (opens the browser to authorize).
3. Create the project and make a **facts-only** first deploy, so nothing with drawings is ever
   online before the login is in place:

   ```bash
   npx wrangler pages project create iaccm-catalogue --production-branch main
   uv run iaccm browse --build
   npx wrangler pages deploy build/browse --project-name iaccm-catalogue --branch main
   ```

4. Put the login in front (dashboard → **Zero Trust**; first time: pick a team name and the Free
   plan, which may ask for a payment method even at $0):
   - **Access → Applications → Add an application → Self-hosted.**
   - Application domain: `iaccm-catalogue.pages.dev`; add a second one,
     `*.iaccm-catalogue.pages.dev`, so preview deployments are covered too.
   - Policy: action **Allow**, include **Emails** — the project members' addresses (or an
     **Emails ending in** rule for a whole institution, if that is what you want).
   - Login method: **One-time PIN** (an emailed code; no accounts for members to create).
5. Check in a private window that `https://iaccm-catalogue.pages.dev` now asks for an email.
6. Deploy with drawings:

   ```bash
   uv run iaccm browse --build --drawings
   npx wrangler pages deploy build/browse --project-name iaccm-catalogue --branch main
   ```

## Updating

After catalogue changes (`iaccm rebuild-browser`, `apply-rules`, a merged HPC run), repeat step 6.
The build re-renders only drawings that are new or whose box changed (a few seconds otherwise);
Wrangler uploads only changed files.

To add or remove a member: Zero Trust → Access → Applications → the app → its policy.
To take the site down: `npx wrangler pages project delete iaccm-catalogue`.

## Limits

- Cloudflare Pages' free plan allows **20,000 files** per site (paid plans 100,000) and 25 MiB
  per file. The build prints its file count and warns above 18,000. In November 2026 it was about
  12,000 files (6,200 records, 5,600 drawings) and 100 MB.
- Preview locally before deploying: `python3 -m http.server -d build/browse 8000`, then
  <http://localhost:8000/>. Links are root-relative, so opening the files directly does not work.
