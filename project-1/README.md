# Project 1 — Ahyan Creations LTD

Standalone Cloudflare Pages site.

## Cloudflare Pages setup
Create a Pages project connected to this repository:
- Branch: main
- Framework preset: None
- Build command: `exit 0`
- Build output directory: `project-1`

After deployment, go to **Custom domains** and add the chosen subdomain, e.g. `project1.ahyancreations.top`. Cloudflare will provide the DNS record.

## Supabase
Uses the project's publishable key in config.js only. No service-role key or password is stored in this folder. Add the deployed hostname to Supabase Auth's allowed redirect/site URL settings if needed.
