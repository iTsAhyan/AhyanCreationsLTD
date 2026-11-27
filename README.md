# Ahyan Creations LTD

A mobile-first, Bengali-first brand website for Ahyan Creations LTD. Built as a lightweight static PWA for Cloudflare Pages.

## Pages
- `index.html` — home, CEO message, Education platform, founder section, contact form
- `install.html` — PWA installation instructions and install prompt
- `login.html` — Supabase Auth login
- `register.html` — registration-closed notice
- `admin.html` — protected contact inbox
- `about.html`, `privacy.html` — company and privacy information

## Cloudflare Pages
Connect this GitHub repository to Cloudflare Pages:
- Production branch: `main`
- Framework preset: `None`
- Build command: leave empty (or `exit 0` if required)
- Build output directory: `.` (repository root)
- Root directory: `/`

Add custom domains `ahyancreations.top` and `www.ahyancreations.top` from the Pages project. Set DNS/nameservers as Cloudflare directs. GitHub Pages workflow and CNAME have been removed so Cloudflare Pages is the intended host.

## Supabase
- Project URL and publishable key are in `config.js`. The publishable key is intended for browser use; never add a service-role/secret key to this repository.
- `contact_messages` table has RLS enabled. Anonymous visitors can only INSERT valid contact form entries. Only the authenticated user listed in `public.admin_users` with role `admin` can SELECT messages. Public UPDATE/DELETE is not granted.
- The requested admin email already exists in Supabase Auth and is present in `public.admin_users` as an admin. Sign in via `login.html`; successful admin verification redirects to `admin.html`.
- Registration is intentionally disabled in the UI.
- The administrator password is not stored in source code. Because a password was shared in chat, reset it in Supabase Auth before launch.

## Founder portrait
The founder section currently uses a designed monogram placeholder. Replace it with Ahyan's real portrait when the owner supplies an image; do not treat the placeholder as a real photograph.

## PWA
`manifest.webmanifest` and `sw.js` enable install metadata and offline caching. The direct install prompt appears only in supported browsers; iOS Safari users should use Share → Add to Home Screen.

## Contact form
The form writes to `public.contact_messages` via the Supabase Data API using the publishable key and database RLS. Admin messages are read from the private admin page.


## Multi-project Cloudflare Pages layout

This repository is being organized as a monorepo. Each standalone Pages project has its own root directory:

- `project-1/` — Ahyan Creations website (deploy this first)
- `project-2/` — reserved for a future project
- `project-3/` — reserved for a future project

For project 1, create a Cloudflare Pages project connected to this repository with branch `main`, framework `None`, build command `exit 0`, and output directory `project-1`. Then add your chosen subdomain (for example `project1.ahyancreations.top`) under **Custom domains**. Create a separate Pages project for each future folder, changing only the output directory and custom domain.
