"""Halaman: Forecasting konsumsi bahan bakar main engine (Double Exponential Smoothing / Holt)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics.forecast import ACCURATE_MAPE, run_forecast
from config.settings import get_analytics_settings
from services import data
from services.data import ALL
from ui import charts, theme
from ui import components as ui
from ui.layout import dataset_chip, require_warehouse

PAGE = "Forecasting"
A = get_analytics_settings()

ui.topbar(PAGE)
require_warehouse(PAGE)
ui.page_header("Fuel Consumption Forecasting",
               "Monthly main engine fuel consumption (ME_MFO_CONS + ME_MDO_CONS) forecast with "
               "Double Exponential Smoothing (Holt)", dataset_chip())

# ------------------------------------------------------------------ filter --
opts = data.filter_options()
vessels = opts["vessels"]
names = dict(zip(vessels["Vessel_Key"], vessels["NAME"].fillna("")))
with st.container(border=True):
    c1, c2, c3 = st.columns([1.6, 1, 1], vertical_alignment="bottom")
    vessel = c1.selectbox("Scope", [ALL, *vessels["Vessel_Key"].tolist()], key="fc_vessel",
                          format_func=lambda k: "All Vessels (fleet)" if k == ALL else f"{names.get(k, '')} ({k})")
    # scope: All Vessels = forecast armada (lebih stabil); 1 kapal = lebih volatile
    horizon = c2.number_input("Forecast horizon (months)", 1, 12, int(A.forecast_horizon), key="fc_h")
    # horizon: berapa bulan ke depan yang diprediksi (1-12)
    test_m = c3.number_input("Test months (accuracy)", 3, 12, max(6, int(A.forecast_test_months)), key="fc_test")
    # test_m: berapa bulan terakhir dipakai untuk uji akurasi (walk-forward: tiap bulan diramal dari data sebelumnya)

ui.note("Value per month = average ME fuel consumption per valid noon report (≈ MT per day) · valid = RPM > 0, "
        f"consumption > 0 and ≤ {A.fuel_valid_max:g} MT · source: dw.FACT_NOON_REPORT")

monthly = data.fuel_monthly(vessel)                                          # ambil data konsumsi BBM bulanan dari DW
res = run_forecast(monthly, horizon=int(horizon), test_months=int(test_m),
                   min_reports=int(A.forecast_min_reports)) if not monthly.empty else None
# run_forecast: jalankan Holt DES → return history, fitted, test, forecast, alpha, beta, MAPE, MAE
if res is None:
    ui.empty_state("Not enough monthly data to build a forecast for this scope "
                   f"(need at least {int(test_m) + 6} months with ≥ {A.forecast_min_reports} valid reports).")
    ui.page_footer(PAGE)
    st.stop()

if vessel != ALL:
    st.caption(":orange[Per-vessel consumption follows each vessel's voyage schedule and is much more "
               "volatile than the fleet series, so the forecast error is usually higher. "
               "The fleet scope is the main forecast used in this study.]")

# -------------------------------------------------------------------- KPIs --
next_fc = res.forecast.iloc[0]                                               # prediksi bulan pertama
last = res.history.iloc[-1]                                                  # nilai aktual bulan terakhir
# ------------------------------------------------------- accuracy verdict --
# Jawaban langsung "apakah forecast ini akurat?": akurasi = 100% − MAPE, akurat bila MAPE <= 20%.
verdict = "ACCURATE" if res.accurate else "NOT ACCURATE"
ui.callout(f"Forecast accuracy: {res.accuracy:.1f}% · {verdict} ({res.rating})",
           f"Back-tested on the last {int(test_m)} months: each month was forecast using only the data before it, "
           f"then compared with the actual value. Average error (MAPE) = {res.mape:.2f}% "
           f"(± {res.mae:.2f} MT per report), so accuracy = 100% − MAPE = {res.accuracy:.1f}%. "
           f"Criterion: accurate if MAPE ≤ {ACCURATE_MAPE:g}% (Lewis, 1982: good / very good).",
           bad=not res.accurate)
st.write("")

k1, k2, k3, k4 = st.columns(4)
with k1:
    ui.kpi(f"Forecast {next_fc['period']:%b %Y}", f"{next_fc['forecast']:.2f} MT",
           "average ME consumption per report")                              # prediksi bulan depan (MT per laporan)
with k2:
    chg = (next_fc["forecast"] - last["value"]) / last["value"] * 100 if last["value"] else 0
    ui.kpi(f"Last actual ({last['period']:%b %Y})", f"{last['value']:.2f} MT", f"{chg:+.1f}% to next forecast")
    # nilai aktual terakhir + % perubahan ke prediksi
with k3:
    ui.kpi("Accuracy (100 − MAPE)", f"{res.accuracy:.1f}%", f"MAPE {res.mape:.2f}% · {res.rating}")
    # MAPE: akurasi model; <10% sangat baik, 10-20% baik, 20-50% cukup, >50% buruk
with k4:
    ui.kpi("MAE (test)", f"{res.mae:.2f} MT", f"α = {res.alpha:.2f} · β = {res.beta:.2f}")
    # MAE: rata-rata error dalam MT; alpha=smoothing level, beta=smoothing trend
st.write("")

# ------------------------------------------------------------------- chart --
with st.container(border=True):
    ui.card_title("Main engine fuel consumption · history and forecast",
                  "Monthly average per valid noon report · purple band = accuracy test period · red dashed = forecast")
    fig = go.Figure()
    h = res.history
    fig.add_trace(go.Scatter(x=h["period"], y=h["value"], name="Actual", mode="lines+markers",
                             line=dict(color=theme.PRIMARY, width=2), marker=dict(size=5),
                             customdata=h["reports"],
                             hovertemplate="%{x|%b %Y}: %{y:.2f} MT<br>%{customdata} reports<extra>Actual</extra>"))
    # garis biru solid = data aktual historis konsumsi BBM per bulan
    fx = [h["period"].iloc[-1], *res.forecast["period"]]
    fy = [h["value"].iloc[-1], *res.forecast["forecast"]]
    fig.add_trace(go.Scatter(x=fx, y=fy, name="Forecast", mode="lines+markers",
                             line=dict(color=theme.BAD_FG, width=2, dash="dash"), marker=dict(size=6),
                             hovertemplate="%{x|%b %Y}: %{y:.2f} MT<extra>Forecast</extra>"))
    # garis merah putus-putus = prediksi ke depan (dimulai dari titik aktual terakhir)
    fig.add_trace(go.Scatter(x=res.test["period"], y=res.test["forecast"], name="Back-test forecast",
                             mode="lines+markers", line=dict(color="#8C7AA9", width=1.5, dash="dot"),
                             marker=dict(color="#8C7AA9", size=8, symbol="x"),
                             hovertemplate="%{x|%b %Y}: %{y:.2f} MT<extra>Back-test forecast</extra>"))
    # garis ungu titik-titik = ramalan model di bulan uji (dibanding garis biru aktual → dasar MAPE/MAE)
    fig.add_vrect(x0=res.test["period"].iloc[0] - pd.Timedelta(days=15),
                  x1=res.test["period"].iloc[-1] + pd.Timedelta(days=15),
                  fillcolor="#8C7AA9", opacity=0.07, line_width=0)
    # area ungu tipis = periode uji akurasi
    fig = charts._base(fig, 380, "MT per report")
    fig.update_xaxes(tickformat="%b %Y")
    charts.show(fig, key="fc_chart")
    for n in res.notes:
        ui.foot(n)

# ------------------------------------------------------------------ tables --
c1, c2 = st.columns(2)
with c1, st.container(border=True):
    ui.card_title("Forecast", f"Next {int(horizon)} month(s)")
    st.dataframe(res.forecast.assign(Month=res.forecast["period"].dt.strftime("%b %Y"))[["Month", "forecast"]],
                 hide_index=True, width="stretch",
                 column_config={"forecast": st.column_config.NumberColumn("Forecast (MT / report)", format="%.2f")})
    # tabel angka prediksi per bulan ke depan
with c2, st.container(border=True):
    ui.card_title("Accuracy test (back-test)",
                  f"Last {int(test_m)} months · each forecast made only from earlier months")
    t = res.test.assign(Month=res.test["period"].dt.strftime("%b %Y"),
                        error_pct=lambda d: (d["actual"] - d["forecast"]).abs() / d["actual"] * 100)
    t["accuracy_pct"] = (100 - t["error_pct"]).clip(lower=0)
    st.dataframe(t[["Month", "actual", "forecast", "error_pct", "accuracy_pct"]], hide_index=True, width="stretch",
                 column_config={"actual": st.column_config.NumberColumn("Actual", format="%.2f"),
                                "forecast": st.column_config.NumberColumn("Forecast", format="%.2f"),
                                "error_pct": st.column_config.NumberColumn("|Error| %", format="%.1f"),
                                "accuracy_pct": st.column_config.NumberColumn("Accuracy %", format="%.1f")})
    ui.foot(f"Average: MAPE {res.mape:.2f}% → accuracy {res.accuracy:.1f}% · MAE {res.mae:.2f} MT")
    # tabel evaluasi: aktual vs prediksi per bulan uji + % error + % akurasi

with st.expander("Monthly data used", icon=":material/table_view:"):
    st.dataframe(monthly, hide_index=True, width="stretch",
                 column_config={"Avg_Cons": st.column_config.NumberColumn("Avg ME cons / report", format="%.2f"),
                                "Total_Cons": st.column_config.NumberColumn("Total ME cons (MT)", format="%.2f")})
    # data mentah bulanan yang dipakai model (bisa expand untuk lihat)

# ------------------------------------------------------ calculation context --
st.write("")
with st.container(border=True):
    ui.card_title("Calculation context", "Double Exponential Smoothing (Holt) and error metrics")
    a, b = st.columns(2)
    with a:
        st.latex(r"y_t = \frac{\sum (ME\_MFO\_CONS + ME\_MDO\_CONS)}{n_{\text{valid reports}}}")
        # y_t: rata-rata konsumsi BBM per laporan valid per bulan
        st.latex(r"L_t = \alpha\,y_t + (1-\alpha)(L_{t-1} + T_{t-1})")
        # L_t: level (nilai terkini yang diperhalus); alpha = bobot data baru vs prediksi lama
        st.latex(r"T_t = \beta\,(L_t - L_{t-1}) + (1-\beta)\,T_{t-1}")
        # T_t: trend (arah naik/turun); beta = bobot trend baru vs trend lama
        st.latex(r"F_{t+m} = L_t + m\,T_t")
        # F_{t+m}: prediksi m bulan ke depan = level sekarang + m × trend
    with b:
        st.latex(r"MAE = \frac{1}{n}\sum |y_t - F_t|")
        # MAE: rata-rata selisih absolut aktual vs prediksi (dalam MT)
        st.latex(r"MAPE = \frac{100\%}{n}\sum \left|\frac{y_t - F_t}{y_t}\right|")
        st.latex(r"Accuracy = 100\% - MAPE")
        # MAPE: rata-rata % error; skala Lewis (1982): <10% sangat baik, 10-20% baik, 20-50% cukup
        st.markdown(
            f"""
- Initial values: L₁ = y₁, T₁ = y₂ − y₁. α and β are chosen by grid search (0.05–0.95) minimising SSE.
- Selected: **α = {res.alpha:.2f}**, **β = {res.beta:.2f}**.
- MAPE scale (Lewis, 1982): < 10% very good · 10–20% good · 20–50% reasonable · > 50% poor.
- Accuracy test = walk-forward back-test: for each of the last {int(test_m)} months the model is re-fitted on
  the months before it and forecasts one month ahead, exactly how it is used in practice.
- The forecast is called **accurate** when MAPE ≤ {ACCURATE_MAPE:g}% (accuracy ≥ {100 - ACCURATE_MAPE:g}%).
- Reports with RPM = 0, zero consumption or consumption > {A.fuel_valid_max:g} MT (input error) are excluded.
- MFO and MDO are added because vessels switch between the two fuels.
""")

ui.page_footer(PAGE)
