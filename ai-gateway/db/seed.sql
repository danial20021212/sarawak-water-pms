-- Demo users and feature switches. Safe to run more than once: existing rows are left as they are,
-- so a switch an admin has changed is not reset.

insert into users (id, name, role) values
    ('demo-officer',    'Project Manager', 'officer'),
    ('demo-manager',    'Management',      'manager'),
    ('demo-admin',      'Demo Admin',      'admin'),
    ('demo-contractor', 'Contractor',      'contractor')
on conflict (id) do nothing;

insert into features (key, enabled) values
    ('schedule_review', true),
    ('assistant',       true),
    ('report_draft',    false),
    ('claim_check',     false),
    ('digest',          false)
on conflict (key) do nothing;

-- One-time changes for databases created before step 4. Each runs once (recorded in applied_changes),
-- so a later change by an admin is not undone by the next init-db.
with first_time as (
    insert into applied_changes (key) values ('step4-display-names') on conflict do nothing returning key
)
update users set name = case id when 'demo-officer' then 'Project Manager' else 'Management' end
 where id in ('demo-officer', 'demo-manager') and exists (select 1 from first_time);

with first_time as (
    insert into applied_changes (key) values ('step4-assistant-on') on conflict do nothing returning key
)
update features set enabled = true where key = 'assistant' and exists (select 1 from first_time);
