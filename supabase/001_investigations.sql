create table if not exists public.investigations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now(),
  namespace text not null,
  root_cause text,
  confidence integer check (confidence between 0 and 100),
  status text not null check (status in ('success', 'partial')),
  diagnosis jsonb
);
create index if not exists investigations_user_created_idx
  on public.investigations (user_id, created_at desc);
alter table public.investigations enable row level security;
revoke all on public.investigations from anon;
grant select, insert on public.investigations to authenticated;
create policy "Read own investigations" on public.investigations
  for select to authenticated using ((select auth.uid()) = user_id);
create policy "Insert own investigations" on public.investigations
  for insert to authenticated with check ((select auth.uid()) = user_id);
