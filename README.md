# Customer Support Interaction Data Engineering Challenge Solution

## Environment Setup
This project leverages uv for installing and running the challenge solution.
Instructions for installing uv can be found [here](https://docs.astral.sh/uv/getting-started/installation/).

Once uv is installed, execute the following command to create a virtual environment and install required dependencies

```bash
uv sync
```

The project also leverages the duckdb cli to answer the challenge questions. To install the duckdb cli, please follow the [installation instructions](https://duckdb.org/docs/2.0/installation?environment=cli)

## Project Setup
The solution mainly leverages [duckdb](https://duckdb.org/) and [polars](https://pola.rs/) for data manipulation. To create the schema and to upload the initial state data, run the following command:

```bash
uv run support-report setup
```

If the initial state files are not in the local ./data/initial directory, you can specify a different path using the `--initial-state-directory` flag.

```bash
uv run support-report setup --initial-state-directory <path to your state files>
```

## Pipeline execution
Once the schema is created and the initial data is loaded, process the delta files using the `ingest_deltas` command.

```bash
uv run support-report ingest_deltas
```

Once the delta files are ingested, the final report can be generated and the business questions can be answered.

The pipeline will not re-ingest deltas that have already been ingested unless the `--reprocess-loaded-deltas` flag is used. Please note that the history tables will contain both the existing state and the newly ingested delta state even if the data is the same.
You can choose months to process deltas for using one or more `-m <YYYYMM>` arguments. The initial january load *cannot* be re-processed this way. 

## Support Report Generation
The report is defined as a view in the duckdb database. To export the report to csv, use the following command to generate a `support-report.csv` file in the existing directory.

```bash
uv run support-report report
```

You can also export the report in `parquet`, `json`, or `ndjson` file formats by using the `--output-format` flag and can specify a different output location using the `--output-directory` flag. Example below:

```bash
uv run support-report report --output-format ndjson --output-directory ./data
```

## Business Questions
### 1. What were the total number of interactions handled by each contact center in Q1 2025?

To answer this question, execute the sql in answer_scripts/Answer1.sql with the following command

```bash
duckdb support_report.db -init answer_scripts/Answer1.sql --no-stdin
```

which will give an output of
```bash
┌─────────────────────┬────────────────────┐
│ contact_center_name │ total_interactions │
│       varchar       │       int128       │
├─────────────────────┼────────────────────┤
│ Boston MA NE        │                 13 │
│ Richmond VA E       │                  7 │
│ Atlanta GA SE       │                  8 │
└─────────────────────┴────────────────────┘
```
showing the total number of interactions by contact center. The sql file is a simple count of interaction rows by contact_center_name from the support-report.

### 2. Which month (Jan, Feb, or Mar) had the highest total interaction volume?
To answer this question, execute the following sql using the duckdb cli

```bash
duckdb support_report.db -init answer_scripts/Answer2.sql --no-stdin
```

which will give an output showing March was the month with the highest total interaction volume

```bash
┌───────────────────┬─────────────┐
│ interaction_month │ total_count │
│      varchar      │   int128    │
├───────────────────┼─────────────┤
│ Mar               │          10 │
└───────────────────┴─────────────┘
```

The `Answer2.sql` file sums the `total_interactions` column grouped by the `interaction_month` and only shows the month with the highest count, which is March

### 3. Which contact center had the longest average phone call duration (total_call_duration)?

To answer this question, execute the following sql using the duckdb cli

```bash
duckdb support_report.db -init answer_scripts/Answer3.sql --no-stdin
```

which will output the following

```bash
┌─────────────────────┬───────────────────────────┐
│ contact_center_name │ avg_call_duration_minutes │
│       varchar       │          double           │
├─────────────────────┼───────────────────────────┤
│ Atlanta GA SE       │                       9.0 │
│ Richmond VA E       │        10.333333333333334 │
│ Boston MA NE        │         10.76923076923077 │
└─────────────────────┴───────────────────────────┘
```
Shwoing that `Boston MA NE` has the longest average call duration. The result is calculated using a `mean` of the `total_call_duration` grouped by `contact_center_name`.

#### Why might this be the case based on the interactions data?
The report asks specifically to use the `total_call_duration` column which is only populated for phone_calls and is 0 for non phone calls. However, there are other categories of interactions such as `web` and `email` that require work but log no phone call minutes and are still included in the `total_call_duration` column due to the instructions indicating that total sum of `call_duration` should be used. This has the effect of weighting the averages lower than the should be.

If the intention was to not include `call_duration` in the calculation when the channel was not a phone, the values would be:

```bash
┌─────────────────────┬───────────────────────────┐
│ contact_center_name │ avg_call_duration_minutes │
│       varchar       │          double           │
├─────────────────────┼───────────────────────────┤
│ Atlanta GA SE       │                      13.5 │
│ Richmond VA E       │                      15.5 │
│ Boston MA NE        │        12.727272727272727 │
└─────────────────────┴───────────────────────────┘
```

which you can get with the following command that re-writes the `support-report` logic to only sum call duration when the channel is a `phone`

```bash
duckdb support_report.db -init answer_scripts/Answer3_phone_duration_only.sql --no-stdin
```

#### What approach would you recommend to measure agent work time more accurately?
Using the interaction_start/end times would give a more accurate measure of the amount of work an agent did and would not overly weight the metric to phone call interactions. Modifying the support-report query to analyze interaction duration rather than call duration gives the following results and shows `Atlanta GA SE` had the longest average interaction time.

SQL command
```bash
duckdb support_report.db -init answer_scripts/Answer3_better.sql --no-stdin
```
output
```bash
┌─────────────────────┬────────────────────────────────────────┐
│ contact_center_name │ avg_total_interaction_duration_minutes │
│       varchar       │                 double                 │
├─────────────────────┼────────────────────────────────────────┤
│ Boston MA NE        │                     13.083333333333334 │
│ Richmond VA E       │                     14.333333333333334 │
│ Atlanta GA SE       │                                   16.0 │
└─────────────────────┴────────────────────────────────────────┘
```
