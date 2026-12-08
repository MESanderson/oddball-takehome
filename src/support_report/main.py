"""Processing pipeline for Oddball support-report Data engineering take home test"""

import duckdb
import datetime
import polars as ps
import pathlib
import os
import tempfile
import logging
import sys
import argparse
from typing import List

from support_report.setup_scripts.setup_schema import setup_database, TABLE_LOAD_ORDER

logger = logging.getLogger(__name__)


def clean_dataframe(df_in: ps.DataFrame) -> ps.DataFrame:
    """Function for common cleaning operations like trimming strings and replacing empty strings with None"""
    # Clean trailing spaces
    out_df = df_in.with_columns(
        ps.col(k).str.strip_chars()
        for k, v in df_in.schema.items()
        if isinstance(v, ps.String)
    )
    # Replace empty strings with None
    out_df = out_df.with_columns(
        ps.col(k).replace("", None)
        for k, v in out_df.schema.items()
        if isinstance(v, ps.String)
    )
    return out_df


def load_initial_state(
    con: duckdb.DuckDBPyConnection, state_dir: pathlib.Path | str
) -> None:
    """Function to load initial state files into duckdb database. Assumes the state files are from January. This is a very brittle assumption."""

    state_files = [pathlib.Path(state_dir) / file for file in os.listdir(state_dir)]
    sorted_files = sorted(state_files, key=lambda x: TABLE_LOAD_ORDER.index(x.stem))

    for file in sorted_files:
        # Clean files using polars and load
        logger.info(f"Loading Initial state from {file}")
        polars_df = ps.read_csv(file)
        polars_df = clean_dataframe(polars_df)
        polars_df = polars_df.with_columns(
            ps.lit(str(file)).alias("file_source"),
            ps.lit(datetime.date(2025, 1, 1)).alias(
                "data_date"
            ),  # Default initial load date to january. this is not a good idea for maintainability
        )

        con.sql(f"""
        INSERT INTO warehouse.{file.stem}_history ({",".join(polars_df.columns)})
        SELECT * FROM polars_df
        """)
        logger.info(f"Loaded {polars_df.shape[1]} rows from {file}")


def load_delta_file(
    con: duckdb.DuckDBPyConnection,
    delta_file_path: pathlib.Path,
    reprocess_loaded_deltas: bools = False,
) -> None:
    """Function to load a delta file into the corresponding history table"""

    table_name, _delta, data_date_str = delta_file_path.stem.rsplit("_", 2)

    previously_loaded_deltas = con.sql(
        f"SELECT DISTINCT file_source from warehouse.{table_name}_history;"
    ).fetchall()
    previously_loaded_deltas = set(
        pathlib.Path(p[0]).name for p in previously_loaded_deltas
    )

    if not reprocess_loaded_deltas and delta_file_path.name in previously_loaded_deltas:
        logger.info(f"{delta_file_path} already loaded, skipping")
        return

    data_date = datetime.datetime.strptime(data_date_str, "%Y%m")
    logger.info(f"Loading delta state from {delta_file_path}")

    polars_df = ps.read_csv(delta_file_path)
    polars_df = clean_dataframe(polars_df)
    history_df = polars_df.with_columns(
        ps.lit(str(delta_file_path)).alias("file_source"),
        ps.lit(data_date).alias("data_date"),
        (ps.when(ps.col("action") == "delete").then(True).otherwise(False)).alias(
            "is_deleted"
        ),
    ).drop("action")

    # Load delta
    con.sql(f"BEGIN TRANSACTION;")
    con.sql(f"""
    INSERT INTO warehouse.{table_name}_history ({",".join(history_df.columns)})
    SELECT * FROM history_df
    """)
    con.sql("COMMIT;")

    logger.info(f"Loaded {history_df.shape[1]} rows from {delta_file_path}")


def generate_report(
    con: duckdb.DuckDBPyConnection, output_dir: pathlib.Path | str, format: str = "csv"
) -> None:
    """Function to export support-report data in desired format. All report logic is defined in a view found in the setup_schema.py file"""
    query = "select * from support_report"
    results_df = con.sql(query).pl()

    file_stem = "support_report"
    if format == "csv":
        output_path = pathlib.Path(output_dir) / f"{file_stem}.csv"
        results_df.write_csv(output_path)
    elif format == "json":
        output_path = pathlib.Path(output_dir) / f"{file_stem}.json"
        results_df.write_json(output_path)
    elif format == "ndjson":
        output_path = pathlib.Path(output_dir) / f"{file_stem}.ndjson"
        results_df.write_ndjson(output_path)
    elif format == "parquet":
        output_path = pathlib.Path(output_dir) / f"{file_stem}.parquet"
        results_df.write_parquet(output_path)


def setup(con: duckdb.DuckDBPyConnection, initial_state_dir: pathlib.Path) -> None:
    """Entry point for database setup and initial state load logic"""
    setup_database(con)
    load_initial_state(con, initial_state_dir)


def setup_cli_entry(args: List[str]):
    """Cli execution function for setup command"""
    with duckdb.connect(
        args.duck_db_file, config={"storage_compatibility_version": "v1.5.0"}
    ) as con:
        setup(con, args.initial_state_directory)


def ingest_deltas(
    con: duckdb.DuckDBPyConnection,
    delta_file_directory: pathlib.Path | str,
    months: List[str] | None = None,
    reprocess_loaded_deltas: bool = False,
) -> None:
    """Entry point for ingesting delta files"""
    state_files = [
        pathlib.Path(delta_file_directory) / file
        for file in os.listdir(delta_file_directory)
    ]
    state_file_and_parts = [(x, x.stem.rsplit("_", 2)) for x in state_files]
    sorted_files = sorted(
        state_file_and_parts, key=lambda x: (x[1][2], TABLE_LOAD_ORDER.index(x[1][0]))
    )

    for file, (table, _delta, month) in sorted_files:
        if months and datetime.datetime.strptime(month, "%Y%m") not in months:
            logger.info(f"Skipping {month} because it was not selected")
            continue

        load_delta_file(con, file, reprocess_loaded_deltas)


def ingest_cli_entry(args: List[str]) -> None:
    """Cli execution function for ingest_deltas command"""
    with duckdb.connect(
        args.duck_db_file, config={"storage_compatibility_version": "v1.5.0"}
    ) as con:
        ingest_deltas(
            con, args.process_deltas_from, args.months, args.reprocess_loaded_deltas
        )


def report_cli_entry(args: List[str]) -> None:
    """CLI execution function for report command"""
    with duckdb.connect(
        args.duck_db_file, config={"storage_compatibility_version": "v1.5.0"}
    ) as con:
        generate_report(con, args.output_directory, args.output_format)


def cli_entry(arg_list: List[str]) -> None:
    """Core CLI entry point. Sets up logic for subcommands and parses arguments"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--duck-db-file", type=pathlib.Path, default=pathlib.Path("./support_report.db")
    )

    subparsers = parser.add_subparsers()

    setup_parser = subparsers.add_parser("setup")
    setup_parser.add_argument(
        "--initial-state-directory",
        type=pathlib.Path,
        default=pathlib.Path("./data/initial"),
    )
    setup_parser.set_defaults(func=setup_cli_entry)

    ingestion_parser = subparsers.add_parser("ingest_deltas")
    ingestion_parser.add_argument(
        "--process-deltas-from", type=pathlib.Path, default=pathlib.Path("./data/delta")
    )
    ingestion_parser.add_argument("--reprocess-loaded-deltas", action="store_true")
    ingestion_parser.add_argument(
        "-m",
        "--months",
        nargs="+",
        type=lambda x: datetime.datetime.strptime(x, "%Y%m"),
    )
    ingestion_parser.set_defaults(func=ingest_cli_entry)

    report_parser = subparsers.add_parser("report")
    report_parser.add_argument(
        "--output-directory", type=pathlib.Path, default=pathlib.Path("./")
    )
    report_parser.add_argument(
        "--output-format", choices=["csv", "parquet", "json", "ndjson"], default="csv"
    )
    report_parser.set_defaults(func=report_cli_entry)

    args = parser.parse_args(arg_list)

    return args


def cli_script_entry() -> None:
    """Main Cli script entry point that pyproject.toml points to"""
    logging.basicConfig(level=logging.INFO)
    args = cli_entry(sys.argv[1:])
    args.func(args)


if __name__ == "__main__":
    cli_script_entry()
