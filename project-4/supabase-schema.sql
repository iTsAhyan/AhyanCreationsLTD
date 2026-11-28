-- FastChatBD isolated tables: additive migration, no existing tables are modified.
create table if not exists public.fastchatbd_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text not null unique check (username ~ '^[a-z0-9_]{3,24}$'),
  display_name text not null default 'FastChatBD User' check (char_length(display_name) between 1 and 60),
  avatar_url text,
  about text not null default '' check (char_length(about) <= 160),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists public.fastchatbd_conversations (
  id uuid primary key default gen_random_uuid(),
  kind text not null check (kind in ('direct','group')),
  title text,
  direct_key text unique,
  created_by uuid not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  last_message_at timestamptz not null default now(),
  last_message_preview text not null default ''
);
create table if not exists public.fastchatbd_members (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.fastchatbd_conversations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'member' check (role in ('owner','admin','member')),
  joined_at timestamptz not null default now(),
  last_read_at timestamptz not null default now(),
  unique (conversation_id,user_id)
);
create table if not exists public.fastchatbd_messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.fastchatbd_conversations(id) on delete cascade,
  sender_id uuid not null references auth.users(id) on delete cascade,
  body text not null default '' check (char_length(body) <= 5000),
  message_type text not null default 'text' check (message_type in ('text','image','voice','file','location','system')),
  media_url text,
  reply_to uuid references public.fastchatbd_messages(id) on delete set null,
  edited_at timestamptz,
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  check (char_length(body) > 0 or media_url is not null or message_type='system')
);
create table if not exists public.fastchatbd_reactions (
  id uuid primary key default gen_random_uuid(),
  message_id uuid not null references public.fastchatbd_messages(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  emoji text not null check (char_length(emoji) between 1 and 12),
  created_at timestamptz not null default now(),
  unique(message_id,user_id,emoji)
);
create table if not exists public.fastchatbd_calls (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.fastchatbd_conversations(id) on delete cascade,
  caller_id uuid not null references auth.users(id) on delete cascade,
  callee_id uuid not null references auth.users(id) on delete cascade,
  call_type text not null check (call_type in ('audio','video')),
  status text not null default 'ringing' check (status in ('ringing','accepted','declined','missed','ended')),
  created_at timestamptz not null default now(),
  answered_at timestamptz,
  ended_at timestamptz,
  check (caller_id <> callee_id)
);

create index if not exists fastchatbd_members_user_idx on public.fastchatbd_members(user_id,conversation_id);
create index if not exists fastchatbd_messages_conversation_idx on public.fastchatbd_messages(conversation_id,created_at desc);
create index if not exists fastchatbd_messages_sender_idx on public.fastchatbd_messages(sender_id,created_at desc);
create index if not exists fastchatbd_calls_participants_idx on public.fastchatbd_calls(caller_id,callee_id,created_at desc);

create or replace function public.fastchatbd_is_member(p_conversation_id uuid)
returns boolean language sql stable security definer
set search_path = public, pg_temp
as $$
  select auth.uid() is not null and exists (
    select 1 from public.fastchatbd_members m
    where m.conversation_id=p_conversation_id and m.user_id=auth.uid()
  );
$$;
revoke all on function public.fastchatbd_is_member(uuid) from public, anon;
grant execute on function public.fastchatbd_is_member(uuid) to authenticated;

create or replace function public.fastchatbd_new_profile()
returns trigger language plpgsql security definer
set search_path = public, pg_temp
as $$
declare
  wanted text;
  display text;
begin
  wanted := lower(regexp_replace(coalesce(new.raw_user_meta_data->>'username', split_part(coalesce(new.email,''),'@',1), 'user'), '[^a-zA-Z0-9_]', '', 'g'));
  if length(wanted) < 3 then wanted := 'user_' || substr(new.id::text,1,8); end if;
  wanted := substr(wanted,1,24);
  display := left(coalesce(nullif(trim(new.raw_user_meta_data->>'display_name'),''), nullif(split_part(coalesce(new.email,''),'@',1),''), 'FastChatBD User'),60);
  insert into public.fastchatbd_profiles(id,username,display_name)
  values(new.id,wanted,display)
  on conflict(id) do nothing;
  return new;
end;
$$;
revoke all on function public.fastchatbd_new_profile() from public, anon, authenticated;
drop trigger if exists fastchatbd_auth_user_created on auth.users;
create trigger fastchatbd_auth_user_created
after insert on auth.users
for each row execute function public.fastchatbd_new_profile();

alter table public.fastchatbd_profiles enable row level security;
alter table public.fastchatbd_conversations enable row level security;
alter table public.fastchatbd_members enable row level security;
alter table public.fastchatbd_messages enable row level security;
alter table public.fastchatbd_reactions enable row level security;
alter table public.fastchatbd_calls enable row level security;

grant select,insert,update on public.fastchatbd_profiles to authenticated;
grant select,insert,update on public.fastchatbd_conversations to authenticated;
grant select,insert,update on public.fastchatbd_members to authenticated;
grant select,insert,update,delete on public.fastchatbd_messages to authenticated;
grant select,insert,delete on public.fastchatbd_reactions to authenticated;
grant select,insert,update on public.fastchatbd_calls to authenticated;

drop policy if exists fastchatbd_profiles_read on public.fastchatbd_profiles;
create policy fastchatbd_profiles_read on public.fastchatbd_profiles for select to authenticated using (true);
drop policy if exists fastchatbd_profiles_insert_self on public.fastchatbd_profiles;
create policy fastchatbd_profiles_insert_self on public.fastchatbd_profiles for insert to authenticated with check (id=auth.uid());
drop policy if exists fastchatbd_profiles_update_self on public.fastchatbd_profiles;
create policy fastchatbd_profiles_update_self on public.fastchatbd_profiles for update to authenticated using (id=auth.uid()) with check (id=auth.uid());

drop policy if exists fastchatbd_conversations_read_member on public.fastchatbd_conversations;
create policy fastchatbd_conversations_read_member on public.fastchatbd_conversations for select to authenticated using (public.fastchatbd_is_member(id));
drop policy if exists fastchatbd_conversations_create_self on public.fastchatbd_conversations;
create policy fastchatbd_conversations_create_self on public.fastchatbd_conversations for insert to authenticated with check (created_by=auth.uid());
drop policy if exists fastchatbd_conversations_update_member on public.fastchatbd_conversations;
create policy fastchatbd_conversations_update_member on public.fastchatbd_conversations for update to authenticated using (public.fastchatbd_is_member(id)) with check (public.fastchatbd_is_member(id));

drop policy if exists fastchatbd_members_read_conversation on public.fastchatbd_members;
create policy fastchatbd_members_read_conversation on public.fastchatbd_members for select to authenticated using (public.fastchatbd_is_member(conversation_id));
drop policy if exists fastchatbd_members_add_self_or_created on public.fastchatbd_members;
create policy fastchatbd_members_add_self_or_created on public.fastchatbd_members for insert to authenticated with check (
  user_id=auth.uid() or exists(select 1 from public.fastchatbd_conversations c where c.id=conversation_id and c.created_by=auth.uid())
);
drop policy if exists fastchatbd_members_update_self on public.fastchatbd_members;
create policy fastchatbd_members_update_self on public.fastchatbd_members for update to authenticated using (user_id=auth.uid()) with check (user_id=auth.uid());

drop policy if exists fastchatbd_messages_read_member on public.fastchatbd_messages;
create policy fastchatbd_messages_read_member on public.fastchatbd_messages for select to authenticated using (public.fastchatbd_is_member(conversation_id));
drop policy if exists fastchatbd_messages_send_member on public.fastchatbd_messages;
create policy fastchatbd_messages_send_member on public.fastchatbd_messages for insert to authenticated with check (sender_id=auth.uid() and public.fastchatbd_is_member(conversation_id));
drop policy if exists fastchatbd_messages_edit_own on public.fastchatbd_messages;
create policy fastchatbd_messages_edit_own on public.fastchatbd_messages for update to authenticated using (sender_id=auth.uid()) with check (sender_id=auth.uid() and public.fastchatbd_is_member(conversation_id));
drop policy if exists fastchatbd_messages_delete_own on public.fastchatbd_messages;
create policy fastchatbd_messages_delete_own on public.fastchatbd_messages for delete to authenticated using (sender_id=auth.uid());

drop policy if exists fastchatbd_reactions_read_member on public.fastchatbd_reactions;
create policy fastchatbd_reactions_read_member on public.fastchatbd_reactions for select to authenticated using (
  exists(select 1 from public.fastchatbd_messages m where m.id=message_id and public.fastchatbd_is_member(m.conversation_id))
);
drop policy if exists fastchatbd_reactions_add_self on public.fastchatbd_reactions;
create policy fastchatbd_reactions_add_self on public.fastchatbd_reactions for insert to authenticated with check (
  user_id=auth.uid() and exists(select 1 from public.fastchatbd_messages m where m.id=message_id and public.fastchatbd_is_member(m.conversation_id))
);
drop policy if exists fastchatbd_reactions_delete_self on public.fastchatbd_reactions;
create policy fastchatbd_reactions_delete_self on public.fastchatbd_reactions for delete to authenticated using (user_id=auth.uid());

drop policy if exists fastchatbd_calls_read_participant on public.fastchatbd_calls;
create policy fastchatbd_calls_read_participant on public.fastchatbd_calls for select to authenticated using (auth.uid() in (caller_id,callee_id));
drop policy if exists fastchatbd_calls_create_caller on public.fastchatbd_calls;
create policy fastchatbd_calls_create_caller on public.fastchatbd_calls for insert to authenticated with check (
  caller_id=auth.uid() and public.fastchatbd_is_member(conversation_id) and
  exists(select 1 from public.fastchatbd_members m where m.conversation_id=conversation_id and m.user_id=callee_id)
);
drop policy if exists fastchatbd_calls_update_participant on public.fastchatbd_calls;
create policy fastchatbd_calls_update_participant on public.fastchatbd_calls for update to authenticated using (auth.uid() in (caller_id,callee_id)) with check (auth.uid() in (caller_id,callee_id));

-- Private Realtime topics: conversation broadcasts, user call invitations, and call signaling.
drop policy if exists fastchatbd_realtime_conversation_read on realtime.messages;
create policy fastchatbd_realtime_conversation_read on realtime.messages for select to authenticated using (
  extension='broadcast' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and
  exists(select 1 from public.fastchatbd_members m where m.user_id=auth.uid() and m.conversation_id=split_part(realtime.topic(),':',3)::uuid)
);
drop policy if exists fastchatbd_realtime_conversation_send on realtime.messages;
create policy fastchatbd_realtime_conversation_send on realtime.messages for insert to authenticated with check (
  extension='broadcast' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and
  exists(select 1 from public.fastchatbd_members m where m.user_id=auth.uid() and m.conversation_id=split_part(realtime.topic(),':',3)::uuid)
);
drop policy if exists fastchatbd_realtime_user_invites on realtime.messages;
create policy fastchatbd_realtime_user_invites on realtime.messages for select to authenticated using (
  extension='broadcast' and realtime.topic()='fastchatbd:user:'||auth.uid()::text
);
drop policy if exists fastchatbd_realtime_user_invites_send on realtime.messages;
create policy fastchatbd_realtime_user_invites_send on realtime.messages for insert to authenticated with check (
  extension='broadcast' and realtime.topic()='fastchatbd:user:'||auth.uid()::text
);
drop policy if exists fastchatbd_realtime_call_read on realtime.messages;
create policy fastchatbd_realtime_call_read on realtime.messages for select to authenticated using (
  extension='broadcast' and realtime.topic() ~ '^fastchatbd:call:[0-9a-f-]{36}$' and
  exists(select 1 from public.fastchatbd_calls c where c.id=split_part(realtime.topic(),':',3)::uuid and auth.uid() in (c.caller_id,c.callee_id))
);
drop policy if exists fastchatbd_realtime_call_send on realtime.messages;
create policy fastchatbd_realtime_call_send on realtime.messages for insert to authenticated with check (
  extension='broadcast' and realtime.topic() ~ '^fastchatbd:call:[0-9a-f-]{36}$' and
  exists(select 1 from public.fastchatbd_calls c where c.id=split_part(realtime.topic(),':',3)::uuid and auth.uid() in (c.caller_id,c.callee_id))
);


-- Invite delivery is restricted to the callee of a ringing call.
drop policy if exists fastchatbd_realtime_user_invites_send on realtime.messages;
create policy fastchatbd_realtime_user_invites_send on realtime.messages
for insert to authenticated
with check (
  extension='broadcast'
  and realtime.topic() ~ '^fastchatbd:user:[0-9a-f-]{36}$'
  and exists (
    select 1 from public.fastchatbd_calls c
    where c.callee_id=split_part(realtime.topic(),':',3)::uuid
      and c.caller_id=auth.uid()
      and c.status='ringing'
  )
);
create or replace function public.fastchatbd_new_profile()
returns trigger language plpgsql security definer
set search_path = public, pg_temp
as $$
declare wanted text; display text;
begin
  wanted := lower(regexp_replace(coalesce(new.raw_user_meta_data->>'username', split_part(coalesce(new.email,''),'@',1), 'user'), '[^a-zA-Z0-9_]', '', 'g'));
  if length(wanted)<3 then wanted := 'user_'||substr(new.id::text,1,8); end if;
  wanted := substr(wanted,1,24);
  if exists(select 1 from public.fastchatbd_profiles p where p.username=wanted) then
    wanted := substr(wanted,1,15)||'_'||substr(new.id::text,1,8);
  end if;
  display := left(coalesce(nullif(trim(new.raw_user_meta_data->>'display_name'),''),nullif(split_part(coalesce(new.email,''),'@',1),''),'FastChatBD User'),60);
  insert into public.fastchatbd_profiles(id,username,display_name) values(new.id,wanted,display) on conflict do nothing;
  return new;
end;
$$;
revoke all on function public.fastchatbd_new_profile() from public, anon, authenticated;


-- Private internal helper; not exposed through the public Data API.
create schema if not exists fastchatbd_internal;
revoke all on schema fastchatbd_internal from public, anon;
grant usage on schema fastchatbd_internal to authenticated;
create or replace function fastchatbd_internal.is_member(p_conversation_id uuid)
returns boolean language sql stable security definer set search_path = public, pg_temp
as $$ select auth.uid() is not null and exists(select 1 from public.fastchatbd_members m where m.conversation_id=p_conversation_id and m.user_id=auth.uid()); $$;
revoke all on function fastchatbd_internal.is_member(uuid) from public, anon;
grant execute on function fastchatbd_internal.is_member(uuid) to authenticated;
drop policy if exists fastchatbd_realtime_presence_read on realtime.messages;
create policy fastchatbd_realtime_presence_read on realtime.messages for select to authenticated using (extension='presence' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_members m where m.user_id=auth.uid() and m.conversation_id=split_part(realtime.topic(),':',3)::uuid));
drop policy if exists fastchatbd_realtime_presence_send on realtime.messages;
create policy fastchatbd_realtime_presence_send on realtime.messages for insert to authenticated with check (extension='presence' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_members m where m.user_id=auth.uid() and m.conversation_id=split_part(realtime.topic(),':',3)::uuid));


-- Rebind all member checks to the non-exposed helper and remove the public RPC.
drop policy if exists fastchatbd_conversations_read_member on public.fastchatbd_conversations;
create policy fastchatbd_conversations_read_member on public.fastchatbd_conversations for select to authenticated using (fastchatbd_internal.is_member(id));
drop policy if exists fastchatbd_conversations_update_member on public.fastchatbd_conversations;
create policy fastchatbd_conversations_update_member on public.fastchatbd_conversations for update to authenticated using (fastchatbd_internal.is_member(id)) with check (fastchatbd_internal.is_member(id));
drop policy if exists fastchatbd_members_read_conversation on public.fastchatbd_members;
create policy fastchatbd_members_read_conversation on public.fastchatbd_members for select to authenticated using (fastchatbd_internal.is_member(conversation_id));
drop policy if exists fastchatbd_messages_read_member on public.fastchatbd_messages;
create policy fastchatbd_messages_read_member on public.fastchatbd_messages for select to authenticated using (fastchatbd_internal.is_member(conversation_id));
drop policy if exists fastchatbd_messages_send_member on public.fastchatbd_messages;
create policy fastchatbd_messages_send_member on public.fastchatbd_messages for insert to authenticated with check (sender_id=auth.uid() and fastchatbd_internal.is_member(conversation_id));
drop policy if exists fastchatbd_messages_edit_own on public.fastchatbd_messages;
create policy fastchatbd_messages_edit_own on public.fastchatbd_messages for update to authenticated using (sender_id=auth.uid()) with check (sender_id=auth.uid() and fastchatbd_internal.is_member(conversation_id));
drop policy if exists fastchatbd_reactions_read_member on public.fastchatbd_reactions;
create policy fastchatbd_reactions_read_member on public.fastchatbd_reactions for select to authenticated using (exists(select 1 from public.fastchatbd_messages m where m.id=message_id and fastchatbd_internal.is_member(m.conversation_id)));
drop policy if exists fastchatbd_reactions_add_self on public.fastchatbd_reactions;
create policy fastchatbd_reactions_add_self on public.fastchatbd_reactions for insert to authenticated with check (user_id=auth.uid() and exists(select 1 from public.fastchatbd_messages m where m.id=message_id and fastchatbd_internal.is_member(m.conversation_id)));
drop policy if exists fastchatbd_calls_create_caller on public.fastchatbd_calls;
create policy fastchatbd_calls_create_caller on public.fastchatbd_calls for insert to authenticated with check (caller_id=auth.uid() and fastchatbd_internal.is_member(conversation_id) and exists(select 1 from public.fastchatbd_members m where m.conversation_id=conversation_id and m.user_id=callee_id));
drop function if exists public.fastchatbd_is_member(uuid);


-- Query-path indexes and cached auth.uid() calls for row-level policy performance.
create index if not exists fastchatbd_calls_callee_idx on public.fastchatbd_calls(callee_id,created_at desc);
create index if not exists fastchatbd_calls_conversation_idx on public.fastchatbd_calls(conversation_id);
create index if not exists fastchatbd_conversations_created_by_idx on public.fastchatbd_conversations(created_by);
create index if not exists fastchatbd_messages_reply_to_idx on public.fastchatbd_messages(reply_to);
create index if not exists fastchatbd_reactions_user_idx on public.fastchatbd_reactions(user_id);
drop policy if exists fastchatbd_profiles_insert_self on public.fastchatbd_profiles;
create policy fastchatbd_profiles_insert_self on public.fastchatbd_profiles for insert to authenticated with check (id=(select auth.uid()));
drop policy if exists fastchatbd_profiles_update_self on public.fastchatbd_profiles;
create policy fastchatbd_profiles_update_self on public.fastchatbd_profiles for update to authenticated using (id=(select auth.uid())) with check (id=(select auth.uid()));
drop policy if exists fastchatbd_conversations_create_self on public.fastchatbd_conversations;
create policy fastchatbd_conversations_create_self on public.fastchatbd_conversations for insert to authenticated with check (created_by=(select auth.uid()));
drop policy if exists fastchatbd_members_add_self_or_created on public.fastchatbd_members;
create policy fastchatbd_members_add_self_or_created on public.fastchatbd_members for insert to authenticated with check (user_id=(select auth.uid()) or exists(select 1 from public.fastchatbd_conversations c where c.id=conversation_id and c.created_by=(select auth.uid())));
drop policy if exists fastchatbd_members_update_self on public.fastchatbd_members;
create policy fastchatbd_members_update_self on public.fastchatbd_members for update to authenticated using (user_id=(select auth.uid())) with check (user_id=(select auth.uid()));
drop policy if exists fastchatbd_messages_delete_own on public.fastchatbd_messages;
create policy fastchatbd_messages_delete_own on public.fastchatbd_messages for delete to authenticated using (sender_id=(select auth.uid()));
drop policy if exists fastchatbd_reactions_delete_self on public.fastchatbd_reactions;
create policy fastchatbd_reactions_delete_self on public.fastchatbd_reactions for delete to authenticated using (user_id=(select auth.uid()));
drop policy if exists fastchatbd_calls_read_participant on public.fastchatbd_calls;
create policy fastchatbd_calls_read_participant on public.fastchatbd_calls for select to authenticated using ((select auth.uid()) in (caller_id,callee_id));
drop policy if exists fastchatbd_calls_create_caller on public.fastchatbd_calls;
create policy fastchatbd_calls_create_caller on public.fastchatbd_calls for insert to authenticated with check (caller_id=(select auth.uid()) and fastchatbd_internal.is_member(conversation_id) and exists(select 1 from public.fastchatbd_members m where m.conversation_id=conversation_id and m.user_id=callee_id));
drop policy if exists fastchatbd_calls_update_participant on public.fastchatbd_calls;
create policy fastchatbd_calls_update_participant on public.fastchatbd_calls for update to authenticated using ((select auth.uid()) in (caller_id,callee_id)) with check ((select auth.uid()) in (caller_id,callee_id));
drop policy if exists fastchatbd_realtime_conversation_read on realtime.messages;
create policy fastchatbd_realtime_conversation_read on realtime.messages for select to authenticated using (extension='broadcast' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_members m where m.user_id=(select auth.uid()) and m.conversation_id=split_part(realtime.topic(),':',3)::uuid));
drop policy if exists fastchatbd_realtime_conversation_send on realtime.messages;
create policy fastchatbd_realtime_conversation_send on realtime.messages for insert to authenticated with check (extension='broadcast' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_members m where m.user_id=(select auth.uid()) and m.conversation_id=split_part(realtime.topic(),':',3)::uuid));
drop policy if exists fastchatbd_realtime_user_invites on realtime.messages;
create policy fastchatbd_realtime_user_invites on realtime.messages for select to authenticated using (extension='broadcast' and realtime.topic()='fastchatbd:user:'||(select auth.uid())::text);
drop policy if exists fastchatbd_realtime_user_invites_send on realtime.messages;
create policy fastchatbd_realtime_user_invites_send on realtime.messages for insert to authenticated with check (extension='broadcast' and realtime.topic() ~ '^fastchatbd:user:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_calls c where c.callee_id=split_part(realtime.topic(),':',3)::uuid and c.caller_id=(select auth.uid()) and c.status='ringing'));
drop policy if exists fastchatbd_realtime_call_read on realtime.messages;
create policy fastchatbd_realtime_call_read on realtime.messages for select to authenticated using (extension='broadcast' and realtime.topic() ~ '^fastchatbd:call:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_calls c where c.id=split_part(realtime.topic(),':',3)::uuid and (select auth.uid()) in (c.caller_id,c.callee_id)));
drop policy if exists fastchatbd_realtime_call_send on realtime.messages;
create policy fastchatbd_realtime_call_send on realtime.messages for insert to authenticated with check (extension='broadcast' and realtime.topic() ~ '^fastchatbd:call:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_calls c where c.id=split_part(realtime.topic(),':',3)::uuid and (select auth.uid()) in (c.caller_id,c.callee_id)));
drop policy if exists fastchatbd_realtime_presence_read on realtime.messages;
create policy fastchatbd_realtime_presence_read on realtime.messages for select to authenticated using (extension='presence' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_members m where m.user_id=(select auth.uid()) and m.conversation_id=split_part(realtime.topic(),':',3)::uuid));
drop policy if exists fastchatbd_realtime_presence_send on realtime.messages;
create policy fastchatbd_realtime_presence_send on realtime.messages for insert to authenticated with check (extension='presence' and realtime.topic() ~ '^fastchatbd:conversation:[0-9a-f-]{36}$' and exists(select 1 from public.fastchatbd_members m where m.user_id=(select auth.uid()) and m.conversation_id=split_part(realtime.topic(),':',3)::uuid));


drop policy if exists fastchatbd_messages_send_member on public.fastchatbd_messages;
create policy fastchatbd_messages_send_member on public.fastchatbd_messages for insert to authenticated with check (sender_id=(select auth.uid()) and fastchatbd_internal.is_member(conversation_id));
drop policy if exists fastchatbd_messages_edit_own on public.fastchatbd_messages;
create policy fastchatbd_messages_edit_own on public.fastchatbd_messages for update to authenticated using (sender_id=(select auth.uid())) with check (sender_id=(select auth.uid()) and fastchatbd_internal.is_member(conversation_id));
drop policy if exists fastchatbd_reactions_add_self on public.fastchatbd_reactions;
create policy fastchatbd_reactions_add_self on public.fastchatbd_reactions for insert to authenticated with check ((user_id=(select auth.uid())) and exists(select 1 from public.fastchatbd_messages m where m.id=message_id and fastchatbd_internal.is_member(m.conversation_id)));


-- Only create a FastChatBD profile for accounts registered through this app.
create or replace function public.fastchatbd_new_profile()
returns trigger language plpgsql security definer
set search_path = public, pg_temp
as $$
declare wanted text; display text;
begin
  if coalesce(new.raw_user_meta_data->>'app','') <> 'fastchatbd' then return new; end if;
  wanted := lower(regexp_replace(coalesce(new.raw_user_meta_data->>'username', split_part(coalesce(new.email,''),'@',1), 'user'), '[^a-zA-Z0-9_]', '', 'g'));
  if length(wanted)<3 then wanted := 'user_'||substr(new.id::text,1,8); end if;
  wanted := substr(wanted,1,24);
  if exists(select 1 from public.fastchatbd_profiles p where p.username=wanted) then wanted := substr(wanted,1,15)||'_'||substr(new.id::text,1,8); end if;
  display := left(coalesce(nullif(trim(new.raw_user_meta_data->>'display_name'),''),nullif(split_part(coalesce(new.email,''),'@',1),''),'FastChatBD User'),60);
  insert into public.fastchatbd_profiles(id,username,display_name) values(new.id,wanted,display) on conflict do nothing;
  return new;
end;
$$;
revoke all on function public.fastchatbd_new_profile() from public, anon, authenticated;
