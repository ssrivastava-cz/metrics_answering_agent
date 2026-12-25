from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass
class ParsedTable:
    """One CSV file interpreted as a table."""

    table_name: str
    source_file: Path
    dataframe: pd.DataFrame

    @property
    def row_count(self) -> int:
        return len(self.dataframe)
