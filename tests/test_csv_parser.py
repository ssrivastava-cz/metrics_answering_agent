import tempfile
import unittest
from pathlib import Path

import pandas as pd

from parser.csv_parser import CSVParser
from parser.errors import EmptyFileError, InvalidTableNameError


class CSVParserTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, content: str, name="patients.csv", encoding="utf-8") -> Path:
        path = self.data_dir / name
        path.write_text(content, encoding=encoding, newline="")
        return path

    def test_parses_and_infers_types(self):
        path = self.write(
            "patient_id,patient_name,age,active,score\n"
            "101,John,32,true,1.5\n"
            "102,Alice,28,false,2\n"
        )

        table = CSVParser().parse(path)
        dtypes = {c: str(t) for c, t in table.dataframe.dtypes.items()}

        self.assertEqual(table.table_name, "patients")
        self.assertEqual(table.row_count, 2)
        self.assertEqual(
            dtypes,
            {"patient_id": "int64", "patient_name": "object", "age": "int64",
             "active": "bool", "score": "float64"},
        )

    def test_literal_na_text_is_kept_and_empty_cells_are_missing(self):
        path = self.write("rating,score\nNA,\n<25th,1.5\n")

        df = CSVParser().parse(path).dataframe

        self.assertEqual(df["rating"].tolist(), ["NA", "<25th"])
        self.assertTrue(pd.isna(df["score"][0]))

    def test_fill_na_is_optional(self):
        path = self.write("a,b\n1,\n,x\n")

        df = CSVParser(fill_na=0).parse(path).dataframe

        self.assertEqual(df.to_dict("records"), [{"a": 1.0, "b": 0}, {"a": 0.0, "b": "x"}])

    def test_strips_bom_and_header_whitespace(self):
        path = self.write(" id , name\n1,x\n", encoding="utf-8-sig")
        self.assertEqual(list(CSVParser().parse(path).dataframe.columns), ["id", "name"])

    def test_empty_file_and_header_only_raise(self):
        with self.assertRaises(EmptyFileError):
            CSVParser().parse(self.write("", name="empty.csv"))
        with self.assertRaises(EmptyFileError):
            CSVParser().parse(self.write("a,b\n", name="header.csv"))

    def test_table_name_normalization(self):
        cases = {
            "all-states-history.csv": "all_states_history",
            "COZEVA_CUSTOMER_METRIC_LIST.csv": "cozeva_customer_metric_list",
            "My Report (2026).csv": "my_report_2026",
            "2026 sales.csv": "t_2026_sales",
        }
        for file_name, expected in cases.items():
            self.assertEqual(CSVParser.table_name_for(file_name), expected)

        with self.assertRaises(InvalidTableNameError):
            CSVParser.table_name_for("---.csv")


if __name__ == "__main__":
    unittest.main()
