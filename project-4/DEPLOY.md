# FastChatBD deployment checklist

## Cloudflare Pages
1. Create a Pages project from `iTsAhyan/AhyanCreationsLTD` (or add a new project to the existing Pages setup).
2. Set the root directory to `project-4`.
3. Leave the build command empty; this is a static HTML/CSS/JS app.
4. Set the output directory to `.` if the dashboard requires one.
5. Attach your chosen hostname (for example, `fastchatbd.ahyancreations.top`) and wait for HTTPS to become active.

## Supabase Auth
1. In the existing Supabase project, open Authentication → URL Configuration.
2. Add the deployed app URL to the allowed redirect URLs, including the path if deployed under `/project-4/`.
3. Set the Site URL to the deployed app URL only if that matches your other apps' auth needs; this Supabase project is shared with Project-1, so do not overwrite shared settings without checking.
4. Confirm email verification is enabled for public sign-up.

## Supabase Realtime security
1. Open Project Settings → Realtime.
2. Turn off **Allow public access** so private channel RLS policies are enforced.
3. Test private chat, incoming-call invitation and call signaling using two separate test accounts.

## Important
- Project-4 tables are prefixed `fastchatbd_`; existing Project-1 tables were not changed.
- The app is HTTPS-only for microphone/camera access.
- WebRTC can fail on restrictive networks without a TURN relay; no paid relay was configured.
