"""Locate the files that the initializer should process."""

from pathlib import Path


class FileDiscovery:
    """
    Discovers CSV files in a configured directory.

    It does not open files or read their contents.
    """

    SUPPORTED_EXTENSIONS = {".csv"}

    def __init__(self, data_directory):
        self.data_directory = Path(data_directory)

    def discover_csv_files(self) -> list[Path]:
        """
        Return the CSV files in the data directory, sorted by name.

        Subdirectories and unsupported extensions are ignored.
        Raises FileNotFoundError if the directory does not exist.
        """

        if not self.data_directory.exists():
            raise FileNotFoundError(
                f"Data directory not found: {self.data_directory}"
            )

        if not self.data_directory.is_dir():
            raise NotADirectoryError(
                f"Data path is not a directory: {self.data_directory}"
            )

        return sorted(
            (
                path
                for path in self.data_directory.iterdir()
                if path.is_file()
                and path.suffix.lower() in self.SUPPORTED_EXTENSIONS
            ),
            key=lambda path: path.name.lower(),
        )

    def get_file_path(self, file_name: str) -> Path:
        """Resolve a file name inside the data directory."""

        file_path = self.data_directory / file_name

        if not file_path.is_file():
            raise FileNotFoundError(f"File not found: {file_path}")

        return file_path
