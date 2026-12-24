-- Public OT summary is read-only; uploads remain authenticated and role-gated.
grant select on table public.ot_monitoring_reports to anon;
drop policy if exists "Public can read OT reports" on public.ot_monitoring_reports;
create policy "Public can read OT reports"
on public.ot_monitoring_reports
for select
to anon
using (true);