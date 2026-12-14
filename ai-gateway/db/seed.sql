-- Demo users and feature switches. Safe to run more than once: existing rows are left as they are,
-- so a switch an admin has changed is not reset.

insert into users (id, name, role) values
    ('demo-officer', 'Demo Officer', 'officer'),
    ('demo-manager', 'Demo Manager', 'manager'),
    ('demo-admin',   'Demo Admin',   'admin')
on conflict (id) do nothing;

insert into features (key, enabled) values
    ('schedule_review', true),
    ('assistant',       false),
    ('report_draft',    false),
    ('claim_check',     false),
    ('digest',          false)
on conflict (key) do nothing;
