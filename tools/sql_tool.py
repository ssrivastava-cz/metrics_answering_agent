from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_community.utilities import SQLDatabase
from sqlalchemy.engine import Engine


def build_sql_tools(llm, engine: Engine, ignore_tables=None):
    """
    Build LangChain SQL tools on the already-initialized database.

    Reuses the same SQLAlchemy engine that loaded the CSVs.
    ignore_tables hides internal tables (e.g. cost tracking) from the
    agent's table listing and schema tools.
    """

    db = SQLDatabase(engine, ignore_tables=ignore_tables)

    toolkit = SQLDatabaseToolkit(
        db=db,
        llm=llm
    )

    return toolkit.get_tools()
