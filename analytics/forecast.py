"""
Forecasting konsumsi bahan bakar main engine dengan Double Exponential Smoothing (Holt).

Data yang diramal (per bulan):
    y_t = rata-rata konsumsi BBM main engine per laporan pada bulan t
        = Σ (ME_MFO_CONS + ME_MDO_CONS) / jumlah laporan valid
    Laporan valid: RPM > 0 (mesin beroperasi), konsumsi > 0 dan <= batas wajar (salah input dibuang).
    Bulan dengan laporan valid < batas minimum, dan bulan terakhir yang belum lengkap, tidak dipakai.

Rumus Holt (Double Exponential Smoothing):
    Level   : L_t = α · y_t + (1 − α) · (L_{t−1} + T_{t−1})
    Trend   : T_t = β · (L_t − L_{t−1}) + (1 − β) · T_{t−1}
    Ramalan : F_{t+m} = L_t + m · T_t
    Inisialisasi: L_1 = y_1, T_1 = y_2 − y_1
    α dan β dipilih dengan grid search (0,05 – 0,95) yang meminimalkan SSE pada data latih.

Evaluasi (k bulan terakhir sebagai data uji) — walk-forward / rolling-origin, 1 bulan ke depan:
    Untuk setiap bulan uji t: model dilatih HANYA dengan data sebelum t (α, β dicari ulang),
    lalu meramal bulan t (F_t), dibandingkan dengan aktual y_t. Ini sama dengan cara model dipakai
    sungguhan (meramal bulan depan dari data yang sudah ada), dan tidak ada data uji yang "bocor".
    MAE      = (1/n) Σ |y_t − F_t|
    MAPE     = (100%/n) Σ |(y_t − F_t) / y_t|
    Akurasi  = 100% − MAPE
    Interpretasi MAPE (Lewis, 1982): <10% sangat baik, 10–20% baik, 20–50% layak, >50% buruk.
    Model dinyatakan AKURAT bila MAPE <= 20% (kategori "baik" atau "sangat baik").
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

GRID = np.round(np.arange(0.05, 0.951, 0.05), 2)  # grid α dan β: 0.05, 0.10, ..., 0.95
ACCURATE_MAPE = 20.0                               # batas "akurat": MAPE <= 20% (Lewis: baik / sangat baik)


@dataclass
class HoltModel:
    alpha: float
    beta: float
    level: float
    trend: float
    fitted: np.ndarray            # ramalan 1-langkah untuk t = 2..n
    sse: float                    # Sum of Squared Errors — makin kecil makin bagus


@dataclass
class ForecastResult:
    history: pd.DataFrame          # kolom: period (Timestamp awal bulan), value, reports
    fitted: pd.Series              # ramalan 1-langkah pada data historis
    test: pd.DataFrame             # period, actual, forecast (evaluasi)
    forecast: pd.DataFrame         # period, forecast
    alpha: float
    beta: float
    mae: float
    mape: float
    rating: str
    accuracy: float                # 100 − MAPE (%), dibatasi minimal 0
    accurate: bool                 # True bila MAPE <= ACCURATE_MAPE
    notes: list[str] = field(default_factory=list)


def holt_fit(y: np.ndarray, alpha: float, beta: float) -> HoltModel:
    """Jalankan Holt DES dengan α dan β tertentu, return model beserta SSE-nya."""
    y = np.asarray(y, dtype=float)
    level, trend = y[0], y[1] - y[0]   # inisialisasi: L_1 = y_1, T_1 = y_2 - y_1
    fitted = []
    for v in y[1:]:
        fitted.append(level + trend)                            # F_t = L_{t-1} + T_{t-1}
        new_level = alpha * v + (1 - alpha) * (level + trend)  # L_t = α·y_t + (1-α)·(L_{t-1}+T_{t-1})
        trend = beta * (new_level - level) + (1 - beta) * trend # T_t = β·(L_t-L_{t-1}) + (1-β)·T_{t-1}
        level = new_level
    fitted = np.array(fitted)
    sse = float(np.sum((y[1:] - fitted) ** 2))                 # SSE = Σ(aktual - prediksi)²
    return HoltModel(alpha, beta, level, trend, fitted, sse)


def holt_optimize(y: np.ndarray) -> HoltModel:
    """Grid search: coba semua kombinasi α & β (0.05–0.95), pilih yang SSE-nya terkecil."""
    best = None
    for a in GRID:
        for b in GRID:
            m = holt_fit(y, float(a), float(b))
            if best is None or m.sse < best.sse:
                best = m
    return best  # model terbaik = α & β yang meminimalkan SSE


def holt_forecast(model: HoltModel, horizon: int) -> np.ndarray:
    """F_{t+m} = L_t + m · T_t  —  prediksi m bulan ke depan dari level & trend terakhir."""
    return np.array([model.level + (k + 1) * model.trend for k in range(horizon)])


def mae(actual, pred) -> float:
    """MAE = (1/n) Σ |y_t - F_t|  —  rata-rata error absolut dalam satuan MT."""
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    return float(np.mean(np.abs(a - p)))


def mape(actual, pred) -> float:
    """MAPE = (100%/n) Σ |(y_t - F_t) / y_t|  —  rata-rata % error (abaikan bulan y_t=0)."""
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    ok = a != 0
    return float(np.mean(np.abs((a[ok] - p[ok]) / a[ok])) * 100) if ok.any() else float("nan")


def mape_rating(v: float) -> str:
    """Skala Lewis (1982): <10% sangat baik · 10-20% baik · 20-50% layak · >50% buruk."""
    if not np.isfinite(v):
        return "—"
    if v < 10:
        return "Sangat baik"
    if v < 20:
        return "Baik"
    if v <= 50:
        return "Layak"
    return "Buruk"


def run_forecast(monthly: pd.DataFrame, horizon: int = 3, test_months: int = 3,
                 min_reports: int = 15) -> ForecastResult | None:
    """monthly: kolom Year_Month ('YYYY-MM'), Avg_Cons, Valid_Reports.
    Return None jika data terlalu sedikit (< test_months + 6 bulan)."""
    notes: list[str] = []
    df = monthly.copy()
    df["period"] = pd.to_datetime(df["Year_Month"] + "-01")
    df = df.sort_values("period")

    # bulan terakhir yang belum lengkap (data terpotong di tengah bulan) tidak dipakai
    if "Last_Report" in df.columns and len(df):
        last_dt = pd.to_datetime(df["Last_Report"].iloc[-1])
        month_end = df["period"].iloc[-1] + pd.offsets.MonthEnd(0)
        if pd.notna(last_dt) and last_dt.normalize() < month_end.normalize() - pd.Timedelta(days=2):
            notes.append(f"Incomplete last month {df['Year_Month'].iloc[-1]} (data until {last_dt:%d %b %Y}) "
                         "excluded")
            df = df.iloc[:-1]

    # bulan dengan laporan valid < min_reports dibuang (data tidak representatif)
    dropped = df[df["Valid_Reports"] < min_reports]
    if len(dropped):
        notes.append(f"{len(dropped)} month(s) with fewer than {min_reports} valid reports excluded: "
                     + ", ".join(dropped["Year_Month"].tolist()))
    df = df[df["Valid_Reports"] >= min_reports]
    df = df[df["Avg_Cons"].notna() & (df["Avg_Cons"] > 0)]
    if len(df) < test_months + 6:
        return None  # data terlalu sedikit untuk membuat model yang bermakna

    # bulan yang hilang di tengah deret (mis. kapal docking) ditandai, deret tetap berurutan
    full = pd.date_range(df["period"].min(), df["period"].max(), freq="MS")
    missing = sorted(set(full) - set(df["period"]))
    if missing:
        notes.append(f"{len(missing)} month(s) without data were skipped: "
                     + ", ".join(m.strftime("%Y-%m") for m in missing))

    y = df["Avg_Cons"].to_numpy(dtype=float)   # y_t: array konsumsi BBM rata-rata per bulan
    periods = df["period"].reset_index(drop=True)

    # --- STEP 1: evaluasi akurasi (walk-forward, 1 bulan ke depan) ---
    # untuk tiap bulan uji: latih ulang dengan data sebelum bulan itu, ramal 1 bulan, bandingkan dengan aktual
    test = y[-test_months:]
    test_pred = np.array([max(holt_forecast(holt_optimize(y[:i]), 1)[0], 0.0)
                          for i in range(len(y) - test_months, len(y))])
    err_mae, err_mape = mae(test, test_pred), mape(test, test_pred)  # hitung error vs aktual

    # --- STEP 2: model akhir untuk prediksi ---
    # latih ulang dengan SEMUA data (termasuk bulan uji) → prediksi horizon bulan ke depan
    m_full     = holt_optimize(y)                            # α & β terbaik dari seluruh data
    fc         = holt_forecast(m_full, horizon)              # F_{t+1}, F_{t+2}, ..., F_{t+horizon}
    last       = periods.iloc[-1]
    fc_periods = [last + pd.DateOffset(months=k + 1) for k in range(horizon)]

    return ForecastResult(
        history=pd.DataFrame({"period": periods, "value": y,
                              "reports": df["Valid_Reports"].to_numpy()}),
        fitted=pd.Series(m_full.fitted, index=periods.iloc[1:].to_numpy()),
        test=pd.DataFrame({"period": periods.iloc[-test_months:].to_numpy(), "actual": test,
                           "forecast": test_pred}),
        forecast=pd.DataFrame({"period": fc_periods, "forecast": np.maximum(fc, 0)}),
        # np.maximum(..., 0): prediksi tidak boleh negatif (konsumsi BBM tidak mungkin < 0)
        alpha=m_full.alpha, beta=m_full.beta, mae=err_mae, mape=err_mape,
        rating=mape_rating(err_mape), accuracy=max(0.0, 100 - err_mape) if np.isfinite(err_mape) else float("nan"),
        accurate=bool(np.isfinite(err_mape) and err_mape <= ACCURATE_MAPE), notes=notes,
    )
