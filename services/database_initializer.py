"""
Load every CSV in the data folder into the database.

This service only *coordinates*: the parser turns files into
DataFrames, the TableWriter puts DataFrames into tables.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class TableStatus(str, Enum):
    LOADED = "loaded"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass
class TableResult:
    source_file: Path
    status: TableStatus
    table_name: Optional[str] = None
    rows: int = 0
    message: str = ""


@dataclass
class InitializationReport:
    results: list[TableResult] = field(default_factory=list)

    def by_status(self, status: TableStatus) -> list[TableResult]:
        return [r for r in self.results if r.status is status]

    @property
    def loaded(self):
        return self.by_status(TableStatus.LOADED)

    @property
    def skipped(self):
        return self.by_status(TableStatus.SKIPPED)

    @property
    def failed(self):
        return self.by_status(TableStatus.FAILED)

    def summary(self) -> str:
        lines = [
            f"Database initialization: {len(self.loaded)} loaded, "
            f"{len(self.skipped)} skipped, {len(self.failed)} failed."
        ]
        for r in self.results:
            name = r.table_name or r.source_file.name
            detail = f"{r.rows} rows" if r.status is TableStatus.LOADED else r.message
            lines.append(f"  [{r.status.value:>7}] {name}: {detail}")
        return "\n".join(lines)


class DatabaseInitializer:
    """
    on_existing_table:
      "replace" - drop and reload from the CSV on every run (CSV is the
                  source of truth; never duplicates rows)
      "skip"    - load a table only the first time; leave it alone after
    """

    MODES = {"replace", "skip"}

    def __init__(self, file_discovery, csv_parser, table_writer, on_existing_table="replace"):
        if on_existing_table not in self.MODES:
            raise ValueError(f"on_existing_table must be one of {sorted(self.MODES)}")

        self.file_discovery = file_discovery
        self.csv_parser = csv_parser
        self.table_writer = table_writer
        self.on_existing_table = on_existing_table

    def initialize(self) -> InitializationReport:
        report = InitializationReport()

        for file_path in self.file_discovery.discover_csv_files():
            result = self.initialize_table(file_path)
            report.results.append(result)
            self._log(result)

        if not report.results:
            logger.warning("No CSV files found in %s", self.file_discovery.data_directory)

        return report

    def initialize_table(self, file_path: Path) -> TableResult:
        table_name = None
        try:
            table_name = self.csv_parser.table_name_for(file_path)

            # Check before reading the file so restarts stay fast.
            if self.on_existing_table == "skip" and self.table_writer.table_exists(table_name):
                return TableResult(file_path, TableStatus.SKIPPED, table_name,
                                   message="table already exists")

            table = self.csv_parser.parse(file_path)
            rows = self.table_writer.write(table.table_name, table.dataframe, if_exists="replace")
            return TableResult(file_path, TableStatus.LOADED, table.table_name, rows=rows)

        except Exception as error:  # report and continue with the next file
            logger.debug("Failed to load %s", file_path, exc_info=True)
            return TableResult(file_path, TableStatus.FAILED, table_name, message=str(error))

    @staticmethod
    def _log(result: TableResult) -> None:
        name = result.table_name or result.source_file.name
        if result.status is TableStatus.LOADED:
            logger.info("Loaded table %s (%d rows)", name, result.rows)
        elif result.status is TableStatus.SKIPPED:
            logger.info("Skipped %s: %s", name, result.message)
        else:
            logger.error("Failed %s: %s", name, result.message)
