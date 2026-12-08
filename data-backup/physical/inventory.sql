BEGIN READ ONLY;
SET LOCAL statement_timeout = '8s';
SET LOCAL lock_timeout = '1s';
SELECT json_build_object(
    'system_id', (pg_control_system()).system_identifier::text,
    'server_version_num', current_setting('server_version_num'),
    'databases', (SELECT json_agg(row_to_json(d) ORDER BY d.name)
        FROM (SELECT oid::bigint AS oid, datname AS name, pg_get_userbyid(datdba) AS owner,
                     pg_database_size(oid) AS bytes, datistemplate AS template, datallowconn AS connectable
              FROM pg_database) d),
    'clients', (SELECT coalesce(json_agg(row_to_json(a)), '[]')
        FROM (SELECT datname, usename, application_name, backend_type, count(*)
              FROM pg_stat_activity WHERE pid <> pg_backend_pid() AND datname IS NOT NULL
              GROUP BY 1,2,3,4) a));
COMMIT;
