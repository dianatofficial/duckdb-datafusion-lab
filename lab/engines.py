"""Each worker imports just its engine, with a shared Arrow result boundary."""

from pathlib import Path

from .dataset import NAMES


class Duck:
    def __init__(self, threads, directory=None):
        import duckdb

        self.db = duckdb.connect(config={"threads": str(threads)})
        self.db.execute("SET TimeZone='UTC'")
        if directory is not None:
            for name in NAMES:
                self.db.read_parquet(str(directory / f"{name}.parquet")).create_view(name)

    def client(self):
        cursor = self.db.cursor()
        return lambda sql: cursor.sql(sql).to_arrow_table()


class Fusion:
    def __init__(self, threads, directory=None):
        from datafusion import SessionConfig, SessionContext

        config = SessionConfig().with_target_partitions(threads)
        self.ctx = SessionContext(config)
        if directory is not None:
            for name in NAMES:
                self.ctx.register_parquet(name, (directory / f"{name}.parquet").resolve().as_uri())

    def client(self):
        return lambda sql: self.ctx.sql(sql).to_arrow_table()


ENGINES = {"duckdb": Duck, "datafusion": Fusion}
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"
QUERIES = {f.stem: f.read_text(encoding="utf8").strip() for f in sorted(SQL_DIR.glob("*.sql"))}
