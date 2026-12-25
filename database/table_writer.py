"""Write DataFrames to database tables."""

import pandas as pd
from sqlalchemy import inspect
from sqlalchemy.engine import Engine


class TableWriter:
    """
    Database-side operations needed to load tabular data.

    Knows nothing about CSV files; it receives a table name and a
    DataFrame.
    """

    def __init__(self, engine: Engine, chunksize: int = 5000):
        self.engine = engine
        self.chunksize = chunksize

    def table_exists(self, table_name: str) -> bool:
        return inspect(self.engine).has_table(table_name)

    def write(self, table_name: str, dataframe: pd.DataFrame, if_exists: str = "replace") -> int:
        """
        Create the table and insert all rows in one transaction.

        if_exists: "replace" (drop and reload), "append" or "fail".
        Returns the number of rows written.
        """

        with self.engine.begin() as connection:
            dataframe.to_sql(
                table_name,
                con=connection,
                if_exists=if_exists,
                index=False,
                chunksize=self.chunksize,
            )

        return len(dataframe)
