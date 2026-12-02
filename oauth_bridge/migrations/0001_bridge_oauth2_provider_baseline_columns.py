"""
Bridge oauth2_provider 0.11 → 3.2 baseline columns.

DOT 3.2's 0001_initial is a consolidated baseline. On a database that already
recorded 0.11's 0001_initial, Django never re-runs it, so these 10 columns are
never created by any later migration. This RunPython migration adds them
idempotently after 0013.

Rule M5: a bridge, not --fake.
"""
from django.db import migrations


# Exactly the columns that exist only in DOT 3.2's 0001 baseline (§3.2).
MISSING_COLUMNS = {
    'oauth2_provider_application': (
        ('created', 'datetime'),
        ('updated', 'datetime'),
    ),
    'oauth2_provider_accesstoken': (
        ('created', 'datetime'),
        ('updated', 'datetime'),
        ('source_refresh_token_id', 'bigint'),
    ),
    'oauth2_provider_grant': (
        ('created', 'datetime'),
        ('updated', 'datetime'),
    ),
    'oauth2_provider_refreshtoken': (
        ('created', 'datetime'),
        ('updated', 'datetime'),
        ('revoked', 'datetime'),
    ),
}


def _column_exists(schema_editor, table, column):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if connection.vendor == 'mysql':
            cursor.execute(
                """
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = DATABASE()
                  AND table_name = %s
                  AND column_name = %s
                """,
                [table, column],
            )
            return cursor.fetchone() is not None
        if connection.vendor == 'sqlite':
            # Table names are constants from MISSING_COLUMNS, not user input.
            cursor.execute('PRAGMA table_info(%s)' % table)
            return any(row[1] == column for row in cursor.fetchall())
        # Generic fallback via introspection.
        description = connection.introspection.get_table_description(cursor, table)
        return any(col.name == column for col in description)


def _sql_type(connection, kind):
    if kind == 'datetime':
        if connection.vendor == 'mysql':
            return 'DATETIME(6) NULL'
        return 'datetime NULL'
    if kind == 'bigint':
        if connection.vendor == 'mysql':
            return 'BIGINT NULL'
        return 'bigint NULL'
    raise ValueError('unknown column kind: %s' % kind)


def add_missing_columns(apps, schema_editor):
    connection = schema_editor.connection
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        for table, columns in MISSING_COLUMNS.items():
            for column, kind in columns:
                if _column_exists(schema_editor, table, column):
                    continue
                sql = 'ALTER TABLE {table} ADD COLUMN {column} {typedef}'.format(
                    table=quote(table),
                    column=quote(column),
                    typedef=_sql_type(connection, kind),
                )
                cursor.execute(sql)


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('oauth2_provider', '0013_alter_application_authorization_grant_type_device'),
    ]

    operations = [
        migrations.RunPython(add_missing_columns, migrations.RunPython.noop),
    ]
