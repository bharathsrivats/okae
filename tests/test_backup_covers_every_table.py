"""The encrypted backup carries every table in the database. The backup list is explicit on
purpose (a new table should be an intentional decision), so this test is the other half: a table
added to the schema but not to the backup fails here, instead of a year later on a restore."""
import importlib.util
from pathlib import Path

from app.models.database import get_db

ROOT = Path(__file__).resolve().parents[1]
# Rebuilt on first use or regenerable, so deliberately not backed up.
NOT_BACKED_UP = {}


def _data_tables():
    spec = importlib.util.spec_from_file_location("okae_data", str(ROOT / "scripts" / "okae_data.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return set(m.DATA_TABLES)


def test_every_table_is_in_the_backup(app_ctx):
    db = get_db()
    tables = {t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    missing = tables - _data_tables() - set(NOT_BACKED_UP)
    assert not missing, f"tables the backup would silently drop: {sorted(missing)}"


def test_backup_list_names_only_real_tables(app_ctx):
    db = get_db()
    tables = {t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not (_data_tables() - tables), sorted(_data_tables() - tables)
