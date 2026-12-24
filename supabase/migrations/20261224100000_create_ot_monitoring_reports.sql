-- OT Monitoring report storage for the tesabcd / ie-d2 application.
-- Server-side access only: the Flask app uses SUPABASE_SECRET_KEY.
create table if not exists public.ot_monitoring_reports (
    period text primary key
        check (period ~ '^\d{4}-(0[1-9]|1[0-2])$'),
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

-- OT report access is performed only by the trusted Flask server.
revoke all on table public.ot_monitoring_reports from anon, authenticated;
grant select, insert, update, delete on table public.ot_monitoring_reports to service_role;

comment on table public.ot_monitoring_reports is
    'Monthly OT Calculation reports uploaded through the authenticated Dress 2 Input Harian page.';
