"""Halaman: Noon Report Dashboard.

Menampilkan performa operasional historis kapal dari tabel fakta dw.FACT_NOON_REPORT.
Urutan isi halaman (atas -> bawah):
  1. Header + filter bar (Vessel / Voyage / Start-End Date)
  2. Summary strip (Voyage, tanggal, next port, vessel) + KPI Total Noon Reports
  3. Tiga grafik operasional: speed, RPM, konsumsi BBM mesin induk
  4. Environmental trend: wind rose, suhu udara vs laut, force vs anomali, force vs konsumsi
  5. Peta posisi & lintasan kapal
  6. Tabel detail noon report (+ tombol Download CSV) dan tabel suhu gas buang per silinder
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analytics import environment as env                  # fungsi agregasi data lingkungan (angin, suhu)
from analytics.thermal import ANOMALY                     # konstanta label status "ANOMALY"
from config.settings import get_analytics_settings, get_app_settings  # pengaturan app & batas BBM wajar
from core.schema import EGT_COLS                          # daftar kolom suhu gas buang EXH_TEMP_CYL1..8
from services import data                                 # query data dari data warehouse
from ui import charts, theme                              # pembuat grafik Plotly + warna/font tema
from ui import components as ui                           # komponen UI: kartu, KPI, judul, catatan kaki, dll
from ui.filters import render_filter_bar                  # filter bar di atas halaman
from ui.layout import dataset_chip, require_warehouse     # chip info dataset + pengecekan DW

# ------------------------------------------------------------------ header --
PAGE = "Noon Report"                                                         # nama halaman (dipakai topbar & footer)
ui.topbar(PAGE)                                                              # bar navigasi atas
require_warehouse(PAGE)                                                      # cek DW sudah ada, kalau belum redirect
ui.page_header("Noon Report Dashboard", "Historical operational performance overview", dataset_chip())

# ------------------------------------------------------------------ filter --
flt = render_filter_bar("Apply Filters")                                     # filter bar: Vessel / Voyage / Start-End Date
df = data.noon_reports(flt)                                                  # ambil data dari dw.FACT_NOON_REPORT sesuai filter
period = ui.fmt_date_range(flt.start, flt.end)                               # teks rentang tanggal filter, mis. "28 Jun – 30 Jul 2025"
ui.note(f"Data window · {period} · source: dw.FACT_NOON_REPORT (star schema, loaded by ETL)")

# Kalau filter tidak menghasilkan data: tampilkan pesan kosong lalu hentikan render halaman
if df.empty:
    ui.empty_state("No noon reports match the selected filters.")
    ui.page_footer(PAGE)
    st.stop()                                                                # kode di bawah tidak dijalankan

n_vessels = df["Vessel_Key"].nunique()                                       # jumlah kapal unik di data terfilter
n_voyages = df["Voyage_Key"].nunique()                                       # jumlah voyage unik di data terfilter
multi = n_vessels > 1                                                        # flag: apakah lebih dari 1 kapal dipilih

# ------------------------------------------------------------ summary strip --
# Strip ringkasan di atas halaman + kartu KPI "Total Noon Reports" di kanannya.
voy_labels = df["Voyage_Label"].dropna().unique().tolist()                  # daftar nama voyage
voy_txt = ", ".join(voy_labels[:2]) + (f" +{len(voy_labels) - 2} more" if len(voy_labels) > 2 else "")
# ^ tampilkan maksimal 2 nama voyage, sisanya diringkas jadi "+N more"
ports = df.dropna(subset=["NEXT_PORT"]).sort_values("REPORT_DATE")         # laporan yang punya NEXT_PORT, urut waktu
next_port = ports["NEXT_PORT"].iloc[-1] if len(ports) else "Unavailable"    # ambil next port dari laporan terbaru
vessel_names = df["VESSEL_NAME"].fillna(df["Vessel_Key"]).unique().tolist() # nama kapal (fallback ke key kalau nama kosong)
vessel_txt = vessel_names[0] if len(vessel_names) == 1 else f"{len(vessel_names)} vessels"
# ^ 1 kapal -> tampilkan namanya; >1 kapal -> tampilkan "N vessels"
date_txt = ui.fmt_date_range(df["REPORT_DATE"].min(), df["REPORT_DATE"].max())  # rentang tanggal laporan yang benar-benar ada

c_strip, c_kpi = st.columns([3.3, 1], vertical_alignment="center")          # 2 kolom: strip info (lebar) + KPI (sempit)
with c_strip:
    ui.info_strip([("Voyage", voy_txt or "—"), ("REPORT_DATE", date_txt),  # strip info ringkasan di atas halaman
                   ("NEXT_PORT (latest)", str(next_port)), ("Vessel", vessel_txt)])
with c_kpi:
    # KPI total noon report: angka besar = jumlah baris laporan; teks kecil = rentang tanggal · jumlah voyage
    ui.kpi("Total Noon Reports", f"{len(df):,} reports", f"{date_txt} · {n_voyages} voyages")
st.write("")                                                                 # spasi kosong antar bagian

# ------------------------------------------------------------------ charts --
# Tiga grafik operasional (sumbu X = REPORT_DATE):
#   1. Operational speed        -> kecepatan kapal (knots)
#   2. Main engine RPM          -> putaran mesin induk per menit
#   3. Main engine consumption  -> konsumsi BBM mesin induk (MT): MFO & MDO
# Kalau >1 kapal dipilih, data dirata-rata per hari agar jadi 1 garis ("Daily mean across N vessels").
# Kalau 1 kapal, tiap titik = 1 noon report ("Daily observations").
if multi:
    series_df = (df.assign(_d=df["REPORT_DATE"].dt.normalize())             # kalau multi-kapal: rata-rata harian semua kapal
                 .groupby("_d", as_index=False)[["OPERATIONAL_SPEED", "RPM", "ME_MFO_CONS", "ME_MDO_CONS", "ME_TOTAL_CONS"]].mean()
                 .rename(columns={"_d": "REPORT_DATE"}))
    sub = f"Daily mean across {n_vessels} vessels"                           # subjudul kartu untuk mode multi-kapal
else:
    series_df = df.sort_values("REPORT_DATE")                               # kalau 1 kapal: pakai data asli per laporan
    sub = "Daily observations"

c1, c2, c3 = st.columns(3)                                                  # 3 kolom berdampingan, 1 grafik per kolom
with c1, st.container(border=True):
    ui.card_title("Operational speed", sub)
    charts.show(charts.line_chart(series_df, "REPORT_DATE", [("OPERATIONAL_SPEED", data.speed_col(), theme.PRIMARY)],
                                  "knots"), key="nr_speed")                 # chart kecepatan operasional (knots)
with c2, st.container(border=True):
    ui.card_title("Main engine RPM", sub)
    charts.show(charts.line_chart(series_df, "REPORT_DATE", [("RPM", "RPM", theme.PRIMARY)], "RPM"),
                key="nr_rpm")                                               # chart RPM mesin induk
with c3, st.container(border=True):
    ui.card_title("Main engine consumption", sub)
    charts.show(charts.line_chart(series_df, "REPORT_DATE",
                                  [("ME_MFO_CONS", "ME_MFO_CONS", theme.PRIMARY),
                                   ("ME_MDO_CONS", "ME_MDO_CONS", theme.PRIMARY_LIGHT)], "MT"),
                key="nr_cons")                                              # chart konsumsi BBM: MFO (biru tua) + MDO (biru muda)

# Catatan kaki di bawah 3 grafik: total konsumsi ME = jumlah MFO + jumlah MDO dari semua laporan terfilter.
# Dihitung dari df asli (bukan rata-rata harian). min_count=1 -> hasil NaN kalau kolomnya kosong semua,
# dan nilai kosong tidak diisi/diimputasi.
tot_mfo, tot_mdo = df["ME_MFO_CONS"].sum(min_count=1), df["ME_MDO_CONS"].sum(min_count=1)
ui.foot(f"Total ME consumption = ΣME_MFO_CONS + ΣME_MDO_CONS over {len(df):,} selected records = "
        f"{ui.fmt_num(tot_mfo)} + {ui.fmt_num(tot_mdo)} MT. Missing values are not imputed.")
st.write("")


# ------------------------------------------------------- environmental trend --
# Empat kartu kondisi lingkungan (2 baris x 2 kolom):
#   e1 Wind rose                     e2 Air vs sea temperature
#   e3 Wind force & thermal anomaly  e4 Avg ME consumption per wind force class
ui.section("Environmental trend")
env_daily = env.daily_environment(df, ANOMALY, multi)                       # agregasi data lingkungan per hari
env_sub = f"Daily mean across {n_vessels} vessels" if multi else "Per noon report"  # subjudul kartu lingkungan

e1, e2 = st.columns(2)                                                      # baris 1: wind rose + suhu
with e1, st.container(border=True):
    # --- Wind rose: dari arah mana angin paling sering bertiup, dan seberapa kuat ---
    rose, rose_excl = env.wind_rose_table(df)                               # hitung frekuensi arah angin per sektor
    # rose      = tabel jumlah laporan per (arah, kelas Beaufort)
    # rose_excl = info berapa laporan dipakai / dibuang (arah kosong, arah tak dikenal, FORCE kosong)
    ui.card_title("Wind rose", f"{rose_excl['used']:,} reports · 16 compass sectors · stacked by Beaufort class",
                  badge="WIND_DIRECTION × FORCE")
    if rose_excl["used"] == 0:                                              # tidak ada laporan yg punya arah + force
        ui.empty_state("No reports with both a recognised WIND_DIRECTION and FORCE for these filters.")
    else:
        charts.show(charts.wind_rose(rose, [c[0] for c in env.ROSE_CLASSES], env.COMPASS_16), key="nr_rose")
        # batang panjang = angin sering dari arah itu; warna = kekuatan Beaufort
    # Susun daftar laporan yang tidak ikut dihitung (hanya yang jumlahnya > 0) untuk catatan kaki
    skipped = [f"{v:,} {k}" for k, v in (("without direction", rose_excl["missing_direction"]),
                                          ("with unrecognised direction", rose_excl["unknown_direction"]),
                                          ("without FORCE", rose_excl["missing_force"])) if v]
    ui.foot("Longer bar = more reports with wind from that sector; colours show how strong it was."
            + (f" Excluded: {', '.join(skipped)}." if skipped else ""))
with e2, st.container(border=True):
    # --- Suhu udara vs suhu laut per hari / per laporan ---
    ui.card_title("Air vs sea temperature", env_sub, badge="°C")
    if env_daily[["AIR_TEMPERATURE", "SEA_TEMPERATURE"]].notna().sum().sum() == 0:  # dua kolom suhu kosong semua
        ui.empty_state("No air or sea temperature recorded for these filters.")
    else:
        charts.show(charts.line_chart(env_daily, "REPORT_DATE",
                                      [("AIR_TEMPERATURE", "Air temperature", theme.PRIMARY),
                                       ("SEA_TEMPERATURE", "Sea temperature", theme.PRIMARY_LIGHT)],
                                      "Temperature (°C)", height=340), key="nr_temp")
        # dua garis: suhu udara vs suhu laut; gap antar garis = selisih suhu
    ui.foot("Gap between the lines = air − sea difference; gaps in a line are reports without a value.")

e3, e4 = st.columns(2)                                                      # baris 2: force vs anomali + force vs konsumsi
with e3, st.container(border=True):
    # --- Kekuatan angin per tanggal + penanda tanggal yang ada anomali termal ---
    force_df = env_daily[env_daily["FORCE"].notna() | env_daily["is_anomaly"]]  # tanggal yg punya FORCE atau ada anomali
    ui.card_title("Wind force & thermal anomalies", env_sub, badge="BEAUFORT")
    if env_daily["FORCE"].notna().sum() == 0:                               # tidak ada nilai FORCE sama sekali
        ui.empty_state("No FORCE values recorded for these filters.")
    else:
        charts.show(charts.force_anomaly_bar(force_df), key="nr_force")
        # batang = kekuatan angin Beaufort; segitiga merah = tanggal ada anomali EGT
    ui.foot("Bar = wind force (Beaufort 0–12); red triangle = date with a thermal (EGT) anomaly report. "
            "Use it to see whether anomalies coincide with rough weather.")
with e4, st.container(border=True):
    # --- Hubungan kekuatan angin dengan konsumsi BBM: rata-rata konsumsi per kelas Beaufort ---
    fuel_max = float(get_analytics_settings().fuel_valid_max)              # batas konsumsi wajar (sama dgn forecasting)
    cbf = env.consumption_by_force(df, fuel_max)                            # tabel: kelas Beaufort -> rata-rata konsumsi
    n_cbf = int(cbf["reports"].sum())
    ui.card_title("Wind force vs ME consumption", f"Average per wind class · {n_cbf:,} sailing reports",
                  badge="ME_MFO_CONS + ME_MDO_CONS")
    if n_cbf == 0:
        ui.empty_state("No sailing reports with both FORCE and ME consumption for these filters.")
    else:
        charts.show(charts.consumption_by_force_bar(cbf), key="nr_force_cons")
        # bar: X = kelas angin (sama dengan wind rose), Y = rata-rata konsumsi BBM per laporan
    ui.foot("Bar height = average ME fuel per noon report in that wind class. Bars rising to the right mean "
            f"the ship burns more fuel in stronger wind. Only sailing reports (RPM > 0, 0 < consumption ≤ "
            f"{fuel_max:g} MT) are used.")
st.write("")

# --------------------------------------------------------------- vessel map --
# Kartu peta "Vessel positions & track":
# - Tiap noon report punya koordinat LATITUDE / LONGITUDE (posisi kapal saat jam 12 siang).
# - Titik-titik tiap kapal disambung jadi garis lintasan (urut REPORT_DATE), 1 warna per kapal.
# - Lingkaran merah = laporan dengan status ANOMALY (anomali suhu gas buang / EGT).
# - Label nama kapal = posisi terakhir kapal di rentang tanggal yang difilter.
# - Koordinat kosong, 0/0, atau di luar rentang (lat ±90, lon ±180) tidak digambar.
with st.container(border=True):
    n_pos = len(charts.valid_positions(df))                                  # jumlah laporan dengan koordinat valid
    ui.card_title("Vessel positions & track",
                  f"{'Track per vessel' if multi else 'Vessel track'} from noon report LATITUDE / LONGITUDE · "
                  "red = thermal anomaly",
                  badge=f"{n_pos:,} POSITIONS")
    fig_map = charts.vessel_map(df, speed_col=data.speed_col())             # peta jalur kapal dari LAT/LON tiap laporan
    if fig_map is None:                                                      # tidak ada koordinat valid -> tampilkan pesan saja
        st.caption("No valid positions (LATITUDE / LONGITUDE) in the selected reports.")
    else:
        charts.show_map(fig_map, key="nr_map")                               # render peta (scroll = zoom, hover = detail)
        # catatan kaki: berapa laporan yang tergambar di peta
        ui.foot(f"{n_pos:,} of {len(df):,} reports have a valid position (empty, 0/0 or out-of-range "
                "coordinates are not drawn) · scroll to zoom · hover a point for details · "
                "label = latest position in the window")
st.write("")

# ------------------------------------------------------------ detail tables --
# Dua tabel detail: (1) data operasional + tombol Download CSV, (2) suhu gas buang per silinder.
# Tabel di layar dibatasi max_rows agar halaman tidak berat; CSV tetap berisi semua baris.
max_rows = get_app_settings().max_table_rows                                 # batas jumlah baris tabel (dari pengaturan)
view = df.sort_values("REPORT_DATE")                                         # urutkan laporan dari yang paling lama
if len(view) > max_rows:                                                     # kalau data lebih banyak dari batas -> beri info
    st.caption(f"Showing the first {max_rows:,} of {len(view):,} rows. Download the CSV for all rows.")
view = view.head(max_rows)                                                   # potong ke max_rows baris pertama

# --- Tabel 1: Detailed Noon Reports (data operasional) ---
with st.container(border=True):
    ui.card_title("Detailed Noon Reports", "Operational fields · paired with cylinder detail below",
                  badge=f"{len(df):,} RECORDS")                              # badge = total record (sebelum dipotong)
    # kolom yang ditampilkan di tabel, berurutan dari kiri ke kanan
    cols = ["REPORT_DATE", "VESSEL_NAME", "Voyage_Label", "NEXT_PORT", "OPERATIONAL_SPEED", "AVG_SPEED", "RPM",
            "ME_MFO_CONS", "ME_MDO_CONS", "ME_TOTAL_CONS", "Anomaly_Status"]
    st.dataframe(
        view[cols], hide_index=True, width="stretch", height=380,           # tabel operasional: speed, RPM, BBM, status anomali
        # column_config = ganti judul kolom yang tampil + format angka/tanggal
        column_config={
            "REPORT_DATE": st.column_config.DatetimeColumn("REPORT_DATE", format="YYYY-MM-DD HH:mm"),
            "VESSEL_NAME": "Vessel", "Voyage_Label": "Voyage",
            "NEXT_PORT": st.column_config.TextColumn("NEXT_PORT"),
            "OPERATIONAL_SPEED": st.column_config.NumberColumn(f"{data.speed_col()} (knots)", format="%.2f"),
            "AVG_SPEED": st.column_config.NumberColumn("AVG_SPEED (knots)", format="%.1f"),
            "ME_TOTAL_CONS": st.column_config.NumberColumn("ME_TOTAL_CONS (MT)", format="%.2f"),
            "RPM": st.column_config.NumberColumn("RPM", format="%.0f"),
            "ME_MFO_CONS": st.column_config.NumberColumn("ME_MFO_CONS (MT)", format="%.2f"),
            "ME_MDO_CONS": st.column_config.NumberColumn("ME_MDO_CONS (MT)", format="%.2f"),
            "Anomaly_Status": "Thermal status",
        })
    # Tombol Download CSV: isi = df lengkap (semua baris & semua kolom hasil filter), bukan hanya yang tampil
    st.download_button("Download CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name="noon_reports.csv", mime="text/csv", icon=":material/download:")

st.write("")
# --- Tabel 2: lanjutan noon report, suhu gas buang (EGT) tiap silinder ---
# Baris & urutannya sama dengan tabel 1 (sama-sama pakai `view`), jadi bisa dibaca berdampingan.
with st.container(border=True):
    ui.card_title("Noon Report continuation · Cylinder detail",
                  "Same reports, same order · EXH_TEMP_CYL1–8 (°C) · empty = not reported / invalid",
                  badge="TEMPERATURE · °C")
    st.dataframe(
        view[["REPORT_DATE", "Voyage_Label", *EGT_COLS, "MEDIAN_EGT"]], hide_index=True,
        width="stretch", height=380,                                         # tabel suhu gas buang tiap silinder (CYL1-8) + median
        column_config={
            "REPORT_DATE": st.column_config.DatetimeColumn("REPORT_DATE", format="YYYY-MM-DD HH:mm"),
            "Voyage_Label": "Voyage",
            **{c: st.column_config.NumberColumn(c, format="%.0f") for c in EGT_COLS},  # suhu tiap silinder tanpa desimal
            "MEDIAN_EGT": st.column_config.NumberColumn("MEDIAN_EGT", format="%.1f"),   # median suhu semua silinder
        })

ui.page_footer(PAGE)                                                         # footer halaman
