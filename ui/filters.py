"""Filter bar global (Vessel, mode periode [Date range | Voyage], Voyage atau Start/End Date + Apply/Reset).

Nilai yang *diterapkan* disimpan di st.session_state["applied_filters"] sehingga
tetap sama ketika berpindah halaman. Widget hanya mengubah pilihan; data baru
dimuat ulang setelah tombol Apply ditekan.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from config.settings import get_app_settings
from services import data
from services.data import ALL, Filters

# Kunci widget di session_state — harus unik dan konsisten
W_VESSEL, W_VOYAGE, W_START, W_END, W_MODE = "w_vessel", "w_voyage", "w_start", "w_end", "w_mode"
APPLIED = "applied_filters"             # kunci filter yang sudah di-Apply (dipakai semua halaman)

# Mode filter periode: pilih SALAH SATU, supaya Voyage dan Start/End Date tidak saling bertabrakan.
#   MODE_DATE   -> user memilih Start/End Date sendiri, voyage = semua voyage
#   MODE_VOYAGE -> user memilih 1 voyage, Start/End Date otomatis = tanggal laporan pertama/terakhir voyage itu
MODE_DATE, MODE_VOYAGE = "Date range", "Voyage"


def _defaults(opts: dict) -> Filters:
    """Filter awal: semua kapal, semua voyage, 30 hari terakhir hingga tanggal terbaru di data."""
    end = opts["max_date"]
    start = max(opts["min_date"], end - dt.timedelta(days=get_app_settings().default_window_days))
    return Filters(ALL, ALL, start, end)


def _to_date(v) -> dt.date | None:
    return None if v is None or pd.isna(v) else pd.Timestamp(v).date()


def _voyage_dates(voyages: pd.DataFrame) -> dict:
    """Voyage_Key -> (tanggal laporan pertama, tanggal laporan terakhir)."""
    return {r.Voyage_Key: (_to_date(r.First_Report_Date), _to_date(r.Last_Report_Date))
            for r in voyages.itertuples()}


def _pending(vdates: dict) -> Filters:
    """Filter sesuai pilihan widget saat ini (belum tentu sudah di-Apply)."""
    ss = st.session_state
    if ss[W_MODE] == MODE_VOYAGE and ss[W_VOYAGE] != ALL:
        start, end = vdates.get(ss[W_VOYAGE], (None, None))
        return Filters(ss[W_VESSEL], ss[W_VOYAGE], start, end)       # tanggal ikut voyage
    s, e = ss[W_START], ss[W_END]
    if s and e and s > e:
        s, e = e, s                                                    # swap otomatis jika start > end
    return Filters(ss[W_VESSEL], ALL, s, e)                           # mode tanggal: semua voyage


def _apply(vdates: dict) -> None:
    """Callback tombol Apply: simpan pilihan widget saat ini sebagai filter aktif."""
    f = _pending(vdates)
    if st.session_state[W_MODE] == MODE_DATE:
        st.session_state[W_START], st.session_state[W_END] = f.start, f.end
    st.session_state[APPLIED] = f


def _reset(defaults: Filters) -> None:
    """Callback tombol Reset: kembalikan filter ke default dan sinkronkan widget."""
    st.session_state[APPLIED] = defaults
    st.session_state[W_VESSEL] = defaults.vessel
    st.session_state[W_VOYAGE] = defaults.voyage
    st.session_state[W_START] = defaults.start
    st.session_state[W_END] = defaults.end
    st.session_state[W_MODE] = MODE_DATE


def render_filter_bar(apply_label: str = "Apply Filters") -> Filters:
    """Render kotak filter: Vessel / Filter by (Date range | Voyage) / Voyage atau Start-End / Apply / Reset.
    Return: filter yang sedang AKTIF (sudah di-Apply), bukan pilihan widget saat ini."""
    opts = data.filter_options()                # daftar vessel, voyage, min/max date dari DW
    defaults = _defaults(opts)
    applied: Filters = st.session_state.setdefault(APPLIED, defaults)  # inisialisasi jika belum ada
    mn, mx = opts["min_date"], opts["max_date"]
    voyages: pd.DataFrame = opts["voyages"]
    vdates = _voyage_dates(voyages)

    # Pulihkan state widget (mis. setelah pindah halaman) dari filter yang diterapkan
    for key, val in ((W_VESSEL, applied.vessel), (W_VOYAGE, applied.voyage),
                     (W_START, applied.start), (W_END, applied.end),
                     (W_MODE, MODE_VOYAGE if applied.voyage != ALL else MODE_DATE)):
        if key not in st.session_state:
            st.session_state[key] = val
    for key in (W_START, W_END):                # pastikan tanggal masih dalam rentang data
        v = st.session_state.get(key)
        if not isinstance(v, dt.date) or v < mn or v > mx:
            st.session_state[key] = defaults.start if key == W_START else defaults.end

    vessels: pd.DataFrame = opts["vessels"]
    vessel_names = dict(zip(vessels["Vessel_Key"], vessels["NAME"].fillna("")))
    vessel_opts = [ALL, *vessels["Vessel_Key"].tolist()]
    if st.session_state[W_VESSEL] not in vessel_opts:
        st.session_state[W_VESSEL] = ALL        # reset bila kapal terpilih sudah tidak ada di DW

    with st.container(border=True):
        c1, c2, c3, c4, c5, c6 = st.columns([1.2, 1.05, 1.25, 1.1, 0.62, 0.42], vertical_alignment="bottom")
        c1.selectbox(
            "Vessel", vessel_opts, key=W_VESSEL,
            format_func=lambda k: "All Vessels" if k == ALL else f"{vessel_names.get(k, '')} ({k})".strip())
        c2.radio("Filter period by", [MODE_DATE, MODE_VOYAGE], key=W_MODE, horizontal=True,
                 help="Date range: choose any start/end date (all voyages). "
                      "Voyage: choose one voyage, its period is filled in automatically.")

        if st.session_state[W_MODE] == MODE_VOYAGE:
            sel_vessel = st.session_state[W_VESSEL]
            # voyage filter: semua voyage atau hanya voyage milik kapal yang dipilih (wajib pilih 1 voyage)
            voy = voyages if sel_vessel == ALL else voyages[voyages["Vessel_Key"] == sel_vessel]
            voy_labels = {r.Voyage_Key: f"{r.Voyage_Label}  ({int(r.Report_Count)} reports)"
                          for r in voy.itertuples()}
            voyage_opts = voy["Voyage_Key"].tolist()
            if st.session_state[W_VOYAGE] not in voyage_opts:
                st.session_state[W_VOYAGE] = voyage_opts[0] if voyage_opts else ALL
            c3.selectbox("Voyage / FID_VOYAGE", voyage_opts, key=W_VOYAGE,
                         format_func=lambda k: voy_labels.get(k, k), disabled=not voyage_opts)
            vs, ve = vdates.get(st.session_state[W_VOYAGE], (None, None))
            c4.date_input("Period (from voyage)", value=(vs, ve) if vs and ve else (),
                          format="DD/MM/YYYY", disabled=True, key=f"w_voy_period_{st.session_state[W_VOYAGE]}")
        else:
            c3.date_input("Start Date", key=W_START, min_value=mn, max_value=mx, format="DD/MM/YYYY")
            c4.date_input("End Date", key=W_END, min_value=mn, max_value=mx, format="DD/MM/YYYY")
        c5.button(apply_label, type="primary", on_click=_apply, args=(vdates,), width="stretch")  # terapkan
        c6.button("Reset", on_click=_reset, args=(defaults,), width="stretch")    # kembalikan ke default

    # peringatan kuning bila ada perubahan yang belum di-Apply
    if _pending(vdates) != st.session_state[APPLIED]:
        st.caption(f":orange[Filter changes are not applied yet — click **{apply_label}**.]")
    return st.session_state[APPLIED]            # selalu return filter AKTIF, bukan widget saat ini


def describe_filters(f: Filters) -> str:
    from ui.components import fmt_date_range
    return fmt_date_range(f.start, f.end)
