import tempfile
import unittest
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from database import TableWriter, create_database_engine
from parser.csv_parser import CSVParser
from parser.file_discovery import FileDiscovery
from services.database_initializer import DatabaseInitializer, TableStatus


class DatabaseInitializerTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.data_dir = root / "data"
        self.data_dir.mkdir()
        self.engine = create_database_engine(f"sqlite:///{(root / 'db' / 'app.db').as_posix()}")

    def tearDown(self):
        self.engine.dispose()  # release the file lock on Windows
        self._tmp.cleanup()

    def write_csv(self, name, content):
        (self.data_dir / name).write_text(content, encoding="utf-8", newline="")

    def initialize(self, mode="replace", writer=None):
        return DatabaseInitializer(
            FileDiscovery(self.data_dir),
            CSVParser(),
            writer or TableWriter(self.engine),
            on_existing_table=mode,
        ).initialize()

    def query(self, sql):
        with self.engine.connect() as conn:
            return conn.execute(text(sql)).fetchall()

    def tables(self):
        return {r[0] for r in self.query("SELECT name FROM sqlite_master WHERE type='table'")}

    def test_loads_csv_with_types_and_nulls(self):
        self.write_csv("all-states-history.csv",
                       "id,name,active,score,rating\n1,John,true,1.5,NA\n2,,false,,<25th\n")

        report = self.initialize()

        self.assertEqual(report.loaded[0].table_name, "all_states_history")
        self.assertEqual(report.loaded[0].rows, 2)
        self.assertEqual(
            [(c[1], c[2]) for c in self.query("PRAGMA table_info(all_states_history)")],
            [("id", "BIGINT"), ("name", "TEXT"), ("active", "BOOLEAN"),
             ("score", "FLOAT"), ("rating", "TEXT")],
        )
        self.assertEqual(
            self.query("SELECT * FROM all_states_history ORDER BY id"),
            [(1, "John", 1, 1.5, "NA"), (2, None, 0, None, "<25th")],
        )

    def test_replace_mode_reloads_without_duplicates(self):
        self.write_csv("patients.csv", "id\n1\n2\n")
        self.initialize()
        self.write_csv("patients.csv", "id\n1\n2\n3\n")

        report = self.initialize("replace")

        self.assertEqual(report.loaded[0].rows, 3)
        self.assertEqual(self.query("SELECT COUNT(*) FROM patients"), [(3,)])

    def test_skip_mode_leaves_existing_tables(self):
        self.write_csv("patients.csv", "id\n1\n2\n")
        self.initialize("skip")
        self.write_csv("patients.csv", "id\n1\n2\n3\n")

        report = self.initialize("skip")

        self.assertEqual([r.status for r in report.results], [TableStatus.SKIPPED])
        self.assertEqual(self.query("SELECT COUNT(*) FROM patients"), [(2,)])

    def test_bad_files_fail_without_blocking_others(self):
        self.write_csv("good.csv", "id\n1\n")
        self.write_csv("empty.csv", "")
        self.write_csv("header_only.csv", "id,name\n")
        self.write_csv("ragged.csv", "a,b\n1,2\n3,4,5\n")
        (self.data_dir / "notes.txt").write_text("ignored")

        report = self.initialize()
        statuses = {r.source_file.name: r.status for r in report.results}

        self.assertEqual(statuses.pop("good.csv"), TableStatus.LOADED)
        self.assertEqual(set(statuses.values()), {TableStatus.FAILED}, statuses)
        self.assertEqual(self.tables(), {"good"})

    def test_failed_reload_keeps_previous_table(self):
        self.write_csv("patients.csv", "id\n1\n2\n")
        self.initialize()

        class FailingWriter(TableWriter):
            def write(self, table_name, dataframe, if_exists="replace"):
                bad = pd.concat([dataframe, pd.DataFrame({"id": [object()]})])
                return super().write(table_name, bad, if_exists)  # fails mid-insert

        self.write_csv("patients.csv", "id\n7\n8\n9\n")
        report = self.initialize(writer=FailingWriter(self.engine))

        self.assertEqual(report.failed[0].table_name, "patients")
        # DROP + CREATE were rolled back with the inserts.
        self.assertEqual(self.query("SELECT id FROM patients ORDER BY id"), [(1,), (2,)])

    def test_empty_data_directory_returns_empty_report(self):
        self.assertEqual(self.initialize().results, [])

    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            DatabaseInitializer(None, None, None, on_existing_table="append")


if __name__ == "__main__":
    unittest.main()
