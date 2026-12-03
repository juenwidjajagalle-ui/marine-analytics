"""EXTRACT — membaca data mentah dari tabel sumber SQL Server."""
from __future__ import annotations

import datetime as dt

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from config.settings import DatabaseSettings

# Ekspresi SQL: timestamp perubahan baris = yang lebih besar antara CREATED_DATE & MODIFIED_DATE
# Dipakai sebagai watermark incremental ETL
CHANGE_TS_EXPR = (
    "CASE WHEN ISNULL(MODIFIED_DATE, '19000101') > ISNULL(CREATED_DATE, '19000101') "
    "THEN MODIFIED_DATE ELSE CREATED_DATE END"
)


def _src(cfg: DatabaseSettings, table: str) -> str:
    """Format nama tabel sumber: [schema].[table] WITH (NOLOCK) bila diaktifkan."""
    hint = " WITH (NOLOCK)" if cfg.use_nolock else ""  # NOLOCK: baca tanpa tunggu lock (lebih cepat)
    return f"[{cfg.source_schema}].[{table}]{hint}"


def extract_vessels(engine: Engine, cfg: DatabaseSettings) -> pd.DataFrame:
    """Baca master kapal (CODE_VESSEL, NAME, kecepatan & konsumsi referensi)."""
    sql = (f"SELECT CODE_VESSEL, NAME, SPEED, MFO_AT_PORT, MFO_AT_SEA, MDO_AT_PORT, "
           f"MDO_AT_SEA, FW FROM {_src(cfg, cfg.source_vessel_table)}")
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def extract_voyages(engine: Engine, cfg: DatabaseSettings) -> pd.DataFrame:
    """Baca master voyage: ID_VOYAGE (GUID) dan FCODE_VESSEL (kode kapal pemilik voyage)."""
    sql = f"SELECT ID_VOYAGE, FCODE_VESSEL FROM {_src(cfg, cfg.source_voyage_table)}"
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def count_changes_since(engine: Engine, cfg: DatabaseSettings,
                        since: dt.datetime) -> tuple[int, dt.datetime | None]:
    """Cek ringan (hanya COUNT, tanpa tarik data): berapa baris noon report yang dibuat/diubah
    setelah `since`. Dipakai oleh Auto ETL untuk memutuskan apakah perlu jalankan ETL."""
    sql = (f"SELECT COUNT_BIG(*) AS n, MAX({CHANGE_TS_EXPR}) AS latest "
           f"FROM {_src(cfg, cfg.source_noon_table)} WHERE {CHANGE_TS_EXPR} > :since")
    with engine.connect() as conn:
        n, latest = conn.execute(text(sql), {"since": since}).one()
    return int(n or 0), latest          # (jumlah_baru, timestamp_perubahan_terbaru)


def extract_noon_reports(engine: Engine, cfg: DatabaseSettings,
                         since: dt.datetime | None = None,
                         chunksize: int = 50_000) -> pd.DataFrame:
    """Ambil semua kolom noon report dari tabel sumber.
    since=None → full load (semua baris);
    since=<timestamp> → incremental (hanya baris yang berubah setelah watermark)."""
    sql = f"SELECT *, {CHANGE_TS_EXPR} AS _CHANGE_TS FROM {_src(cfg, cfg.source_noon_table)}"
    params = {}
    if since is not None:
        sql += f" WHERE {CHANGE_TS_EXPR} > :since"     # filter incremental
        params["since"] = since
    chunks = []
    with engine.connect() as conn:
        for chunk in pd.read_sql(text(sql), conn, params=params, chunksize=chunksize):
            chunks.append(chunk)                        # baca per 50.000 baris agar hemat memori
    if not chunks:
        return pd.DataFrame()
    return pd.concat(chunks, ignore_index=True)
