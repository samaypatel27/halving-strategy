"""The local data pipeline: daily prices kept up to date as Parquet files.

    python -m halving.pipeline update

Layout: <data dir>/<source>/<symbol>_daily.parquet (paths in config.yaml under `data`), one row per day,
dates stored as UTC midnight.
"""
