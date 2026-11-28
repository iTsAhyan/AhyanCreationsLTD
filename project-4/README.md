# FastChatBD — Project 4

FastChatBD is a lightweight, responsive messaging and peer-to-peer calling web app created for Ahyan Creations LTD.

## Current MVP
- Supabase email/password authentication and profile / username
- Direct conversations and group chat creation
- Persisted text messages, live Broadcast updates, typing indicators
- Online presence on the active conversation
- Voice and video call signaling using private Supabase Realtime channels
- WebRTC peer-to-peer audio/video, microphone mute, camera toggle, call timer and hang up
- Local demo mode, responsive mobile layout, PWA manifest and offline shell
- RLS on FastChatBD tables; private Realtime policies restrict conversation, invite and call channels

## Backend
FastChatBD tables and RLS policies were added to the existing Supabase project used by the main site. They use the fastchatbd_ prefix and do not modify Education / Project-1 tables. The migration is included in supabase-schema.sql.

The frontend uses the existing publishable key in config.js. This key is intended for browser use. Never add a Supabase secret or service-role key to this folder.

## Deploy
Serve this folder over HTTPS. For a separate Cloudflare Pages project, set root/output directory to project-4 (no build command). If deployed under the main domain, use /project-4/.

## Free-tier limitations
This is a free-tier MVP, not unlimited production infrastructure. Supabase quotas are finite and free projects can pause after inactivity. Calls use direct WebRTC and public STUN servers only. Restrictive NATs, carrier networks and firewalls may require a TURN relay, which is not included and may incur cost. No 1000x speed or global WhatsApp parity is guaranteed.

## Not yet included
- Audited end-to-end encryption / WhatsApp-style E2EE (messages use TLS and database RLS, not E2EE)
- Reliable TURN fallback, push notifications, media/file/voice-note upload, stories/status, forwarding, multi-device sync, backups, contact sync, blocking/reporting, moderation, anti-spam, group admin controls and full delivered/read receipts
- Native iOS / Android applications

Before public launch, configure Supabase Auth email confirmation, disable public Realtime access so private-channel policies are enforced, set allowed redirect URLs, review RLS, add abuse controls, and test calls on multiple networks.
