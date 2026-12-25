"""Read a CSV file into a pandas DataFrame."""

import re
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from parser.errors import EmptyFileError, InvalidTableNameError
from parser.models import ParsedTable


class CSVParser:
    """
    Reads CSV files with pandas; pandas infers the column types
    (int64, float64, bool, object/text) from the whole column.

    Missing values: only genuinely empty cells are treated as missing.
    pandas' default would also turn text such as "NA", "N/A" or "null"
    into NaN, which destroys real values (e.g. a Rating of "NA").
    Missing cells are stored as NULL unless `fill_na` is given.
    """

    def __init__(self, fill_na: Optional[Any] = None, encoding: str = "utf-8-sig"):
        self.fill_na = fill_na
        self.encoding = encoding

    def parse(self, file_path) -> ParsedTable:
        file_path = Path(file_path)

        try:
            df = pd.read_csv(
                file_path,
                encoding=self.encoding,
                keep_default_na=False,
                na_values=[""],
            )
        except pd.errors.EmptyDataError:
            raise EmptyFileError(f"{file_path.name}: file is empty.") from None

        if df.empty:
            raise EmptyFileError(f"{file_path.name}: file has no data rows.")

        df.columns = [str(column).strip() for column in df.columns]

        if self.fill_na is not None:
            df = df.fillna(value=self.fill_na)

        return ParsedTable(
            table_name=self.table_name_for(file_path),
            source_file=file_path,
            dataframe=df,
        )

    @staticmethod
    def table_name_for(file_path) -> str:
        """
        Derive a SQL-friendly table name from the file name:
        'all-states-history.csv' -> 'all_states_history'.
        """
        name = re.sub(r"[^0-9a-zA-Z]+", "_", Path(file_path).stem).strip("_").lower()

        if not name:
            raise InvalidTableNameError(f"{file_path}: cannot derive a table name.")
        if name[0].isdigit():
            name = f"t_{name}"

        return name
