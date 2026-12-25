import tempfile
import unittest
from pathlib import Path

from parser.file_discovery import FileDiscovery


class FileDiscoveryTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_returns_only_csv_files_sorted(self):
        for name in ["patients.csv", "Appointments.CSV", "notes.txt", "data.json"]:
            (self.data_dir / name).write_text("a\n1\n")
        (self.data_dir / "nested.csv").mkdir()

        files = FileDiscovery(self.data_dir).discover_csv_files()

        self.assertEqual(
            [path.name for path in files],
            ["Appointments.CSV", "patients.csv"],
        )

    def test_empty_directory_returns_empty_list(self):
        self.assertEqual(FileDiscovery(self.data_dir).discover_csv_files(), [])

    def test_missing_directory_raises(self):
        with self.assertRaises(FileNotFoundError):
            FileDiscovery(self.data_dir / "missing").discover_csv_files()

    def test_get_file_path(self):
        (self.data_dir / "patients.csv").write_text("a\n1\n")
        discovery = FileDiscovery(self.data_dir)

        self.assertEqual(
            discovery.get_file_path("patients.csv"),
            self.data_dir / "patients.csv",
        )
        with self.assertRaises(FileNotFoundError):
            discovery.get_file_path("missing.csv")


if __name__ == "__main__":
    unittest.main()
