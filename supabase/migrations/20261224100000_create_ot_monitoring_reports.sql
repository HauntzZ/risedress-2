-- OT Monitoring reports use the existing Supabase Auth session.
-- No service-role/secret key is required by the application.
create table if not exists public.ot_monitoring_reports (
    period text primary key
        check (period ~ '^\\d{4}-(0[1-9]|1[0-2])$'),
    label text not null,
    payload jsonb not null
        check (jsonb_typeof(payload) = 'object'),
    uploaded_by uuid null references auth.users(id) on delete set null,
    uploaded_by_email text null,
    filename text not null,
    updated_at timestamptz not null default now(),
    created_at timestamptz not null default now()
);

create index if not exists ot_monitoring_reports_updated_at_idx
    on public.ot_monitoring_reports (updated_at desc);

alter table public.ot_monitoring_reports enable row level security;

revoke all on table public.ot_monitoring_reports from anon;
grant select, insert, update on table public.ot_monitoring_reports to authenticated;

drop policy if exists "Authenticated users can read OT reports" on public.ot_monitoring_reports;
create policy "Authenticated users can read OT reports"
on public.ot_monitoring_reports
for select
to authenticated
using (true);

drop policy if exists "IE and admins can upload OT reports" on public.ot_monitoring_reports;
create policy "IE and admins can upload OT reports"
on public.ot_monitoring_reports
for insert
to authenticated
with check (
    uploaded_by = (select auth.uid())
    and exists (
        select 1
        from public.profiles p
        where p.id = (select auth.uid())
          and p.role in ('admin'::public.app_role, 'ie_input'::public.app_role)
    )
);

drop policy if exists "IE and admins can update OT reports" on public.ot_monitoring_reports;
create policy "IE and admins can update OT reports"
on public.ot_monitoring_reports
for update
to authenticated
using (
    exists (
        select 1
        from public.profiles p
        where p.id = (select auth.uid())
          and p.role in ('admin'::public.app_role, 'ie_input'::public.app_role)
    )
)
with check (
    uploaded_by = (select auth.uid())
    and exists (
        select 1
        from public.profiles p
        where p.id = (select auth.uid())
          and p.role in ('admin'::public.app_role, 'ie_input'::public.app_role)
    )
);

comment on table public.ot_monitoring_reports is
    'Monthly OT reports accessed with the signed-in Supabase Auth user JWT and protected by RLS.';
