-- Switch OT Monitoring from service-role access to the existing signed-in user JWT.
revoke all on table public.ot_monitoring_reports from anon;
grant select, insert, update on table public.ot_monitoring_reports to authenticated;

drop policy if exists "Authenticated users can read OT reports" on public.ot_monitoring_reports;
create policy "Authenticated users can read OT reports"
on public.ot_monitoring_reports for select to authenticated
using (true);

drop policy if exists "IE and admins can upload OT reports" on public.ot_monitoring_reports;
create policy "IE and admins can upload OT reports"
on public.ot_monitoring_reports for insert to authenticated
with check (
    uploaded_by = (select auth.uid())
    and exists (
        select 1 from public.profiles p
        where p.id = (select auth.uid())
          and p.role in ('admin'::public.app_role, 'ie_input'::public.app_role)
    )
);

drop policy if exists "IE and admins can update OT reports" on public.ot_monitoring_reports;
create policy "IE and admins can update OT reports"
on public.ot_monitoring_reports for update to authenticated
using (
    exists (
        select 1 from public.profiles p
        where p.id = (select auth.uid())
          and p.role in ('admin'::public.app_role, 'ie_input'::public.app_role)
    )
)
with check (
    uploaded_by = (select auth.uid())
    and exists (
        select 1 from public.profiles p
        where p.id = (select auth.uid())
          and p.role in ('admin'::public.app_role, 'ie_input'::public.app_role)
    )
);
