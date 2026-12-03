"""Komponen UI reusable (HTML ringan + elemen Streamlit)."""
from __future__ import annotations

import html
from typing import Iterable

import pandas as pd
import streamlit as st

from config.settings import get_app_settings
from ui import theme


def _e(x) -> str:
    """Escape HTML untuk mencegah XSS saat memasukkan teks pengguna ke dalam HTML."""
    return html.escape("" if x is None else str(x))


def md(s: str) -> None:
    """Render HTML/Markdown dengan unsafe_allow_html (komponen HTML kustom)."""
    st.markdown(s, unsafe_allow_html=True)


def topbar(page: str) -> None:
    """Navbar atas: breadcrumb 'Analytics › NamaHalaman' + versi di kanan."""
    md(f"""<div class="mbi-topbar">
      <div class="mbi-crumb">Analytics<span class="sep">›</span><b>{_e(page)}</b></div>
      <div class="mbi-top-right"><span>HISTORICAL WORKSPACE</span>
        <span class="mbi-version">{_e(get_app_settings().version_label)}</span></div></div>""")


def page_header(title: str, subtitle: str, chip: str | None = None) -> None:
    """Header halaman: judul besar + subtitle + chip dataset di kanan atas."""
    chip_html = f'<div class="mbi-chip">{_e(chip)}</div>' if chip else ""
    md(f"""<div class="mbi-head"><div><h1>{_e(title)}</h1><p>{_e(subtitle)}</p></div>{chip_html}</div>""")


def note(text: str) -> None:
    """Kotak catatan abu-abu di bawah header: sumber data, rentang waktu, dll."""
    md(f'<div class="mbi-note">{_e(text)}</div>')


def section(text: str) -> None:
    """Judul seksi (lebih kecil dari h1) sebagai pemisah bagian halaman."""
    md(f'<div class="mbi-section">{_e(text)}</div>')


def kpi(label: str, value: str, caption: str = "") -> None:
    """Tile KPI: label kecil di atas, nilai besar di tengah, caption kecil di bawah."""
    md(f"""<div class="mbi-kpi"><div class="l">{_e(label)}</div>
        <div class="v">{_e(value)}</div><div class="c">{_e(caption)}</div></div>""")


def info_strip(items: Iterable[tuple[str, str]]) -> None:
    """Strip informasi horizontal: (label, nilai) berderet. Dipakai di ringkasan Noon Report."""
    cells = "".join(f'<div><div class="l">{_e(k)}</div><div class="v" title="{_e(v)}">{_e(v)}</div></div>'
                    for k, v in items)
    md(f'<div class="mbi-strip">{cells}</div>')


def card_title(title: str, subtitle: str = "", badge: str | None = None) -> None:
    """Judul kartu (di dalam st.container): judul + subtitle + badge kolom di kanan."""
    b = f'<span class="mbi-badge blue" style="float:right">{_e(badge)}</span>' if badge else ""
    md(f'{b}<div class="mbi-card-title">{_e(title)}</div><div class="mbi-card-sub">{_e(subtitle)}</div>')


def foot(text: str) -> None:
    """Teks kaki kartu: catatan kecil di bawah chart/tabel (sumber, cara baca, dll)."""
    md(f'<div class="mbi-foot">{_e(text)}</div>')


def callout(title: str, body: str, bad: bool = False) -> None:
    """Kotak callout: bad=True → merah (anomali), bad=False → hijau/netral (normal/tidak valid)."""
    md(f"""<div class="mbi-callout{' bad' if bad else ''}"><div class="t">{_e(title)}</div>
        <div class="b">{_e(body)}</div></div>""")


def cylinder_tiles(values: list, statuses: list[str] | None = None) -> None:
    """8 kotak suhu silinder (CYL1–8): merah=ANOMALY, abu=tidak ada data, biru=normal."""
    statuses = statuses or [""] * len(values)
    cells = []
    for i, (v, s) in enumerate(zip(values, statuses), start=1):
        cls = "bad" if s == "ANOMALY" else ("na" if v is None or pd.isna(v) else "")
        txt = "—" if v is None or pd.isna(v) else f"{v:.0f}"
        cells.append(f'<div class="{cls}"><div class="n">CYL{i}</div><div class="t">{txt}</div></div>')
    md(f'<div class="mbi-cyl">{"".join(cells)}</div>')


def _compass_svg(deg: float | None) -> str:
    """Render kompas SVG mini. Panah menunjuk sudut `deg` dari Utara (searah jarum jam). None = tanpa panah."""
    ticks = "".join(
        f'<line x1="22" y1="3.5" x2="22" y2="{7 if a % 90 == 0 else 5.5}" transform="rotate({a} 22 22)" />'
        for a in range(0, 360, 45))                                 # garis jam di 8 arah mata angin
    arrow = ("" if deg is None else
             f'<g transform="rotate({deg:g} 22 22)"><polygon points="22,7 26.5,22 22,19 17.5,22" class="hd"/>'
             '<line x1="22" y1="20" x2="22" y2="34" class="tl"/></g>')  # kepala panah + ekor
    return (f'<svg viewBox="0 0 44 44" width="44" height="44" aria-hidden="true">'
            f'<circle cx="22" cy="22" r="19.5" class="ring"/><g class="tk">{ticks}</g>'
            f'<text x="22" y="15.5" class="nl">N</text>{arrow}</svg>')


def env_tiles(wind_direction, force, air_temp, sea_temp) -> None:
    """4 stat tile kondisi lingkungan untuk 1 laporan. Nilai kosong -> '—' (tidak error)."""
    from analytics import environment as env   # import lokal: ui tetap ringan saat diimpor

    # --- arah angin ---
    norm = env.normalize_one(wind_direction)        # normalisasi ke format standar: 'N', 'NE', 'SSW', dll
    deg = env.DIRECTION_DEG.get(norm) if norm else None
    if norm is None:
        dir_txt, dir_sub = "—", "not reported"
    elif deg is None:
        dir_txt, dir_sub = "—", f"unrecognised: {txt(wind_direction)}"
    else:
        dir_txt, dir_sub = norm, f"{deg:g}° from north"

    # --- kekuatan angin (Beaufort 0–12) ---
    lvl = env.beaufort_level(force)                 # level integer 0–12
    sev = env.beaufort_severity(force)              # kelas: 'calm', 'moderate', 'strong', 'severe'
    force_txt = "—" if force is None or pd.isna(force) else f"{force:g}"
    segs = "".join(f'<i class="{sev if lvl is not None and i <= lvl else ""}"></i>' for i in range(13))
    # bar segmen 0–12: terisi sesuai level, warna sesuai severity

    # --- suhu ---
    def _t(v) -> str:
        return "—" if v is None or pd.isna(v) else f"{v:.1f}"
    has_both = not (air_temp is None or pd.isna(air_temp) or sea_temp is None or pd.isna(sea_temp))
    delta = f"Δ air − sea {air_temp - sea_temp:+.1f} °C" if has_both else "Δ air − sea —"
    # selisih suhu udara vs laut — berguna untuk estimasi kondisi penguapan

    md(f"""<div class="mbi-env"><div class="g">
      <div class="tile"><div class="l">Wind direction</div>
        <div class="row">{_compass_svg(deg)}<div><div class="v">{_e(dir_txt)}</div>
        <div class="c">{_e(dir_sub)}</div></div></div></div>
      <div class="tile"><div class="l">Force · Beaufort</div>
        <div class="v">{_e(force_txt)}<span class="u">/ 12</span></div>
        <div class="bft" title="Beaufort 0–12">{segs}</div>
        <div class="c">{_e(env.beaufort_desc(force))}</div></div>
      <div class="tile"><div class="l">Air temperature</div>
        <div class="v">{_t(air_temp)}<span class="u">°C</span></div><div class="c">{_e(delta)}</div></div>
      <div class="tile"><div class="l">Sea temperature</div>
        <div class="v">{_t(sea_temp)}<span class="u">°C</span></div></div>
    </div></div>""")


def completeness_grid(rows: pd.DataFrame) -> None:
    """Grid bar progress kelengkapan data: satu baris per variabel, panjang bar = % terisi."""
    cells = []
    for _, r in rows.iterrows():
        pct_valid = (r["N_Valid"] / r["N_Total"] * 100) if r["N_Total"] else 0
        extra = f" · {int(r['N_Invalid'])} invalid" if r["N_Invalid"] else ""
        cells.append(
            f'<div><div class="l">{_e(r["Variable"])}</div>'
            f'<div class="v">{int(r["N_Valid"]):,} / {int(r["N_Total"]):,} valid'
            f'<span>{r["Missing_Pct"]:.1f}% missing{_e(extra)}</span></div>'
            f'<div class="mbi-bar"><i style="width:{pct_valid:.1f}%"></i></div></div>')
    md(f'<div class="mbi-comp">{"".join(cells)}</div>')


def page_footer(page: str) -> None:
    """Footer halaman: nama aplikasi di kiri, versi + nama halaman di kanan."""
    md(f"""<div class="mbi-pagefoot"><span>{_e(get_app_settings().app_name)} · Historical analysis</span>
        <span>{_e(get_app_settings().version_label.title())} / {_e(page)}</span></div>""")


def empty_state(message: str) -> None:
    """Pesan info kosong (blue info box) saat tidak ada data yang cocok dengan filter."""
    st.info(message, icon=":material/info:")


# ------------------------------------------------------------ formatting ---
def fmt_num(v, d: int = 2) -> str:
    """Format angka ke string dengan separator ribuan. None/NaN → '—'."""
    return "—" if v is None or pd.isna(v) else f"{v:,.{d}f}"


def txt(v) -> str:
    """Konversi nilai ke string. None/NaN/string kosong → '—'."""
    return "—" if v is None or (not isinstance(v, str) and pd.isna(v)) or str(v).strip() == "" else str(v)


def fmt_date_range(start, end) -> str:
    """Format rentang tanggal yang ringkas: '01–15 Jan 2024' atau '01 Jan–15 Feb 2024'."""
    if start is None or end is None:
        return "—"
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    if s.year == e.year and s.month == e.month:
        return f"{s:%d}–{e:%d %b %Y}"          # bulan sama: hanya tampilkan tanggal pertama
    if s.year == e.year:
        return f"{s:%d %b}–{e:%d %b %Y}"       # tahun sama, bulan beda
    return f"{s:%d %b %Y}–{e:%d %b %Y}"        # tahun berbeda: tampilkan lengkap


def status_style(v: str) -> str:
    """CSS inline untuk mewarnai sel status: merah=ANOMALY, hijau=NORMAL, abu=DATA_NOT_VALID."""
    return {
        "ANOMALY": f"background-color:{theme.BAD_BG};color:{theme.BAD_FG};font-weight:700",
        "NORMAL": f"background-color:{theme.OK_BG};color:{theme.OK_FG};font-weight:700",
        "DATA_NOT_VALID": f"background-color:{theme.NA_BG};color:{theme.NA_FG};font-weight:700",
    }.get(v, "")
