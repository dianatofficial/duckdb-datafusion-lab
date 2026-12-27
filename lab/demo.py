"""Run the live SQL demonstration locally without generating files."""

from .engines import ENGINES, SQL_DIR
from .worker import probes


def main():
    for name, adapter in ENGINES.items():
        print(f"\n{name.upper()}")
        client = adapter(2).client()
        for row in probes(client, SQL_DIR / "contracts.json"):
            actual = row["actual"] if row["actual"] is not None else row["error"]
            print(f"{row['id']:16} {row['status']:10} {actual}  (expected {row['expected']})")


if __name__ == "__main__":
    main()
