import duckdb
import datetime
import polars as ps
import pathlib
import os
import tempfile
import logging
import sys
import argparse

from support_report.setup_scripts.setup_schema import setup_database, TABLE_LOAD_ORDER

logger = logging.getLogger(__name__)



def clean_dataframe(df_in):
    # Clean trailing spaces
    out_df = df_in.with_columns(ps.col(k).str.strip_chars() for k, v in df_in.schema.items() if isinstance(v, ps.String))
    # Replace empty strings with None
    out_df = out_df.with_columns(ps.col(k).replace("", None) for k, v in out_df.schema.items() if isinstance(v, ps.String))
    return out_df

def load_initial_state(con, state_dir):
    state_files =  [pathlib.Path(state_dir) / file for file in os.listdir(state_dir)]
    sorted_files = sorted(state_files, key=lambda x: TABLE_LOAD_ORDER.index(x.stem))

    for file in sorted_files:
        # Clean files using polars and load
        logger.info(f"Loading Initial state from {file}")
        polars_df = ps.read_csv(file)
        polars_df = clean_dataframe(polars_df)
        polars_df = polars_df.with_columns(
            ps.lit(str(file)).alias("file_source"), 
            ps.lit(datetime.date(2025,1,1)).alias('data_date')  # Default initial load date to january. this is not a good idea for maintainability
        )

        con.sql(f"""
        INSERT INTO warehouse.{file.stem}_history ({','.join(polars_df.columns)})
        SELECT * FROM polars_df
        """)
        logger.info(f"Loaded {polars_df.shape[1]} rows from {file}")

def add_delta(con, delta_file_path):
    table_name = delta_file_path.stem.rsplit('_', 2)[0]
    con.sql('BEGIN TRANSACTION;')
    con.sql(f"""
    INSERT INTO warehouse.{table_name}
    SELECT * EXCLUDE (file, load_time, action)
    FROM delta_load.{table_name} 
    WHERE file = '{str(delta_file_path)}' and action = 'add';
    """)
    con.sql('COMMIT;')

def load_delta_file(con, delta_file_path, reprocess_loaded_deltas=False):

    table_name, _delta, data_date_str = delta_file_path.stem.rsplit('_', 2)

    previously_loaded_deltas = con.sql(f"SELECT DISTINCT file_source from warehouse.{table_name}_history;").fetchall()
    previously_loaded_deltas = set(pathlib.Path(p[0]).name for p in previously_loaded_deltas)

    if not reprocess_loaded_deltas and delta_file_path.name in previously_loaded_deltas:
        logger.info(f"{delta_file_path} already loaded, skipping")
        return

    data_date = datetime.datetime.strptime(data_date_str, '%Y%m')
    logger.info(f"Loading delta state from {delta_file_path}")

    polars_df = ps.read_csv(delta_file_path)
    polars_df = clean_dataframe(polars_df)
    history_df = polars_df.with_columns(
        ps.lit(str(delta_file_path)).alias('file_source'), 
        ps.lit(data_date).alias('data_date'),
        (ps.when(ps.col('action') == 'delete')
            .then(True)
            .otherwise(False)
        ).alias("is_deleted")
    ).drop('action')
    


    # Load delta
    con.sql(f"BEGIN TRANSACTION;")
    con.sql(f"""
    INSERT INTO warehouse.{table_name}_history ({','.join(history_df.columns)})
    SELECT * FROM history_df
    """)
    con.sql("COMMIT;")

    logger.info(f"Loaded {history_df.shape[1]} rows from {delta_file_path}")


def generate_report(con, output_dir, format='csv'):
    query = "select * from support_report"
    results_df = con.sql(query).pl()
    
    file_stem = "support_report"
    if format == 'csv':
        output_path = pathlib.Path(output_dir) / f"{file_stem}.csv"
        results_df.write_csv(output_path)
    elif format == 'json':
        output_path = pathlib.Path(output_dir) / f"{file_stem}.json"
        results_df.write_json(output_path)
    elif format == 'ndjson':
        output_path = pathlib.Path(output_dir) / f"{file_stem}.ndjson"
        results_df.write_ndjson(output_path)
    elif format == 'parquet':
        output_path = pathlib.Path(output_dir) / f"{file_stem}.parquet"
        results_df.write_parquet(output_path)


def answer_questions(con):
   
    #Which contact center had the longest average phone call duration (total_call_duration)?
    # Boston MA: 11.67 minutes
    question3 = """
    select contact_center_name, mean(total_call_duration) as avg_call_duration_minutes from support_report group by contact_center_name;
    """
    #Why might this be the case based on the interactions data?
    #   web interactions ahve no call duration but they avg ~8 minutes. Also, have you ever tried to do tech support over the phone? It's 
    #   an excruciated and harrowing journey. It's no surprise those are some of the longest calls.
    #How do you do better? Use the interaction_start/_end instead of the call_duration_minutes (like i accidentally did in the beginning)

def setup(con, initial_state_dir):
    setup_database(con)
    load_initial_state(con, initial_state_dir)

def setup_cli_entry(args):
    with duckdb.connect(args.duck_db_file, config={"storage_compatibility_version": "v1.5.0"}) as con:
        setup(con, args.initial_state_directory)

def ingest_deltas(con, delta_file_directory, months=None, reprocess_loaded_deltas=False):
    state_files =  [pathlib.Path(delta_file_directory) / file for file in os.listdir(delta_file_directory)]
    state_file_and_parts = [(x, x.stem.rsplit('_', 2)) for x in state_files]
    sorted_files = sorted(state_file_and_parts, key=lambda x: (x[1][2], TABLE_LOAD_ORDER.index(x[1][0])))

    for file, (table, _delta, month) in sorted_files:
        if months and datetime.datetime.strptime(month, '%Y%m') not in months:
            logger.info(f"Skipping {month} because it was not selected")
            continue

        load_delta_file(con, file, reprocess_loaded_deltas)

def ingest_cli_entry(args):
    with duckdb.connect(args.duck_db_file, config={"storage_compatibility_version": "v1.5.0"}) as con:
        ingest_deltas(con, args.process_deltas_from, args.months, args.reprocess_loaded_deltas)

def report_cli_entry(args):
    with duckdb.connect(args.duck_db_file, config={"storage_compatibility_version": "v1.5.0"}) as con:
        generate_report(con, args.output_directory, args.output_format)

def cli_entry(arg_list):
    parser = argparse.ArgumentParser()
    parser.add_argument("--duck-db-file", type=pathlib.Path, default=pathlib.Path("./support_report.db"))

    subparsers = parser.add_subparsers()

    setup_parser = subparsers.add_parser("setup")
    setup_parser.add_argument("--initial-state-directory", type=pathlib.Path, default=pathlib.Path("./data/initial"))
    setup_parser.set_defaults(func=setup_cli_entry)

    ingestion_parser = subparsers.add_parser("ingest_deltas")
    ingestion_parser.add_argument("--process-deltas-from", type=pathlib.Path, default=pathlib.Path("./data/delta"))
    ingestion_parser.add_argument("--reprocess-loaded-deltas", action='store_true')
    ingestion_parser.add_argument("-m", "--months", nargs="+", type=lambda x: datetime.datetime.strptime(x, "%Y%m"))
    ingestion_parser.set_defaults(func=ingest_cli_entry)

    report_parser = subparsers.add_parser("report") 
    report_parser.add_argument("--output-directory", type=pathlib.Path, default=pathlib.Path("./"))
    report_parser.add_argument("--output-format", choices=['csv', 'parquet', 'json', 'ndjson'], default='csv')
    report_parser.set_defaults(func=report_cli_entry)

    args = parser.parse_args(arg_list)

    return args

def cli_script_entry():
    logging.basicConfig(level=logging.INFO)
    args = cli_entry(sys.argv[1:])
    args.func(args)

if __name__ == "__main__":

    logging.basicConfig(level=logging.INFO)
    args = cli_entry("setup".split())
    # args = cli_entry("ingest_deltas -m 202502 -m 202503".split())
    args = cli_entry("ingest_deltas --reprocess-loaded-deltas".split())
    args = cli_entry("report --output-format json".split())
    # args = cli_entry(sys.argv[1:])
    args.func(args)