class ParserError(Exception):
    """Base class for errors raised by the parser package."""


class EmptyFileError(ParserError):
    """The file has no header row, or no data rows."""


class InvalidTableNameError(ParserError):
    """The file name cannot be turned into a table name."""
