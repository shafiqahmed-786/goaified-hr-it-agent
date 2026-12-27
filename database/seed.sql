-- Synthetic demonstration records. No real people.
INSERT INTO employees (employee_id, department, leave_balance_days, annual_leave_entitlement) VALUES
    ('E101', 'Engineering', 19.0, 24.0),
    ('E102', 'Sales',       11.0, 24.0),
    ('E103', 'Finance',     17.5, 24.0),
    ('E104', 'Operations',   4.0, 24.0),
    ('E105', 'Marketing',    9.0, 18.0)
ON CONFLICT (employee_id) DO NOTHING;
