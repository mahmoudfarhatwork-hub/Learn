create table if not exists public.progress (
  user_id uuid primary key references auth.users(id) on delete cascade,
  done jsonb not null default '{}'::jsonb
);

alter table public.progress enable row level security;

drop policy if exists "own progress" on public.progress;
drop policy if exists "own_progress_select" on public.progress;
drop policy if exists "own_progress_insert" on public.progress;
drop policy if exists "own_progress_update" on public.progress;

revoke all on table public.progress from anon, authenticated;
grant select, insert, update on public.progress to authenticated;

create policy "own_progress_select"
  on public.progress for select to authenticated
  using (auth.uid() = user_id);

create policy "own_progress_insert"
  on public.progress for insert to authenticated
  with check (auth.uid() = user_id);

create policy "own_progress_update"
  on public.progress for update to authenticated
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);
