"""3. Aşama: Erişilebilirlik Analizi Modülü (QGIS Uyumlu Slope Analizi ve Maliyet Modeli)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Tuple

import geopandas as gpd
import networkx as nx
import numpy as np
import rasterio
from scipy.ndimage import convolve, distance_transform_edt

import config

logger = logging.getLogger(__name__)


def _horn_slope_hesapla(dem: np.ndarray, cell_x: float, cell_y: float) -> Tuple[np.ndarray, np.ndarray]:
    """QGIS / GDAL Slope aracıyla aynı Horn (1981) 3x3 sonlu farklar yöntemiyle eğimi hesaplar."""
    # NaN kenarlarını en yakın geçerli piksel değeriyle doldur (yapay sınır uçurumu oluşmasını önler)
    nan_mask = np.isnan(dem)
    dem_filled = dem.copy()
    if np.any(nan_mask):
        _, nearest_idx = distance_transform_edt(nan_mask, return_distances=True, return_indices=True)
        dem_filled = dem_filled[tuple(nearest_idx)]

    kernel_x = np.array(
        [
            [-1.0, 0.0, 1.0],
            [-2.0, 0.0, 2.0],
            [-1.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    ) / (8.0 * abs(cell_x))

    kernel_y = np.array(
        [
            [1.0, 2.0, 1.0],
            [0.0, 0.0, 0.0],
            [-1.0, -2.0, -1.0],
        ],
        dtype=np.float64,
    ) / (8.0 * abs(cell_y))

    dz_dx = convolve(dem_filled.astype(np.float64), kernel_x, mode="nearest")
    dz_dy = convolve(dem_filled.astype(np.float64), kernel_y, mode="nearest")

    rise_run = np.hypot(dz_dx, dz_dy)
    slope_pct = (rise_run * 100.0).astype(np.float32)
    slope_deg = np.degrees(np.arctan(rise_run)).astype(np.float32)

    slope_pct[nan_mask] = np.nan
    slope_deg[nan_mask] = np.nan
    return slope_pct, slope_deg


def slope_analizi_hesapla(dem_utm_path: Path) -> Tuple[Path, Path]:
    """Copernicus DEM üzerinden Slope (Eğim) rasterlarını (%) ve (derece) üretir."""
    logger.info("Copernicus DEM üzerinde Slope (Eğim) analizi çalıştırılıyor...")

    with rasterio.open(dem_utm_path) as src:
        dem = src.read(1).astype(np.float32)
        if src.nodata is not None and not np.isnan(src.nodata):
            dem[dem == src.nodata] = np.nan
        res_x, res_y = src.res
        meta = src.meta.copy()

    slope_pct, slope_deg = _horn_slope_hesapla(dem, res_x, res_y)
    meta.update({"dtype": "float32", "nodata": np.nan})

    with rasterio.open(config.SLOPE_PCT_FILE, "w", **meta) as dst_pct:
        dst_pct.write(slope_pct, 1)

    with rasterio.open(config.SLOPE_DEG_FILE, "w", **meta) as dst_deg:
        dst_deg.write(slope_deg, 1)

    logger.info(
        "Slope analizi tamamlandı: medyan eğim=%%%0.2f, max eğim=%%%0.2f -> %s",
        float(np.nanmedian(slope_pct)),
        float(np.nanmax(slope_pct)),
        config.SLOPE_PCT_FILE,
    )
    return config.SLOPE_PCT_FILE, config.SLOPE_DEG_FILE


def _raster_deger_ornekle(raster_arr: np.ndarray, transform, x: float, y: float) -> float:
    """Verilen UTM (x, y) koordinatındaki raster değerini döndürür."""
    row, col = rasterio.transform.rowcol(transform, x, y)
    h, w = raster_arr.shape
    row = max(0, min(h - 1, int(row)))
    col = max(0, min(w - 1, int(col)))
    val = float(raster_arr[row, col])
    return val


def _osm_egim_etiketi_coz(incline_val: str | None) -> float | None:
    """OSM 'incline' etiketindeki yüzde değerini (ör. '7%', '-5%') çözer."""
    if not incline_val or not isinstance(incline_val, str):
        return None
    s = incline_val.strip().replace("%", "").replace(",", ".")
    try:
        return abs(float(s))
    except ValueError:
        return None


def _segment_egim_hesapla(
    geom,
    length_m: float,
    z_u: float,
    z_v: float,
    slope_pct_arr: np.ndarray,
    slope_tf,
    osm_incline: str | None,
) -> Tuple[float, float]:
    """Yol segmentinin hem arazi (Slope raster) eğimini hem boylamsal yol eğimini (%) hesaplar."""
    # Arazi eğimi (Slope rasterı boyunca örnekleme)
    n_samples = max(3, min(15, int(length_m / 25.0) + 2))
    sample_slopes = []
    for frac in np.linspace(0.0, 1.0, n_samples):
        pt = geom.interpolate(float(frac), normalized=True)
        val = _raster_deger_ornekle(slope_pct_arr, slope_tf, pt.x, pt.y)
        if not np.isnan(val):
            sample_slopes.append(val)
    arazi_egim = float(np.median(sample_slopes)) if sample_slopes else 0.0

    # Açık OSM eğim etiketi varsa öncelik ver
    explicit_incline = _osm_egim_etiketi_coz(osm_incline)
    if explicit_incline is not None:
        return round(explicit_incline, 2), round(arazi_egim, 2)

    # 30m DEM üzerinde boylamsal eğim hesabı: çok kısa kenarlarda (<25m) piksel sıçramasını yumuşat
    if length_m >= 25.0 and not (np.isnan(z_u) or np.isnan(z_v)):
        boylam_egim = abs(z_v - z_u) / length_m * 100.0
    elif length_m > 0 and not (np.isnan(z_u) or np.isnan(z_v)):
        ham_boylam = abs(z_v - z_u) / max(length_m, 25.0) * 100.0
        boylam_egim = 0.65 * ham_boylam + 0.35 * min(arazi_egim * 0.4, 15.0)
    else:
        boylam_egim = arazi_egim * 0.4

    # 30m DSM yüzey gürültüsüne karşı üst sınır
    boylam_egim = min(boylam_egim, 35.0)
    return round(float(boylam_egim), 2), round(float(arazi_egim), 2)


def maliyet_hesapla(
    length_m: float,
    egim_yuzde: float,
    kaldirim_genisligi_m: float,
    rampa_var: bool,
    zemin_kalitesi: str,
    merdiven_var: bool,
) -> dict:
    """5 erişilebilirlik kriterini değerlendirerek erişilebilirlik durumu ve maliyet değerini hesaplar."""
    if merdiven_var:
        return {
            "erisilebilir": False,
            "gecilmez_neden": "Merdiven",
            "maliyet_carpani": np.inf,
            "erisim_maliyeti": np.inf,
            "erisim_sinifi": "Erişilemez (Merdiven)",
        }

    if egim_yuzde > config.MAX_GECILEBILIR_EGIM_YUZDE:
        return {
            "erisilebilir": False,
            "gecilmez_neden": f"Aşırı Dik Eğim (%{egim_yuzde:.1f})",
            "maliyet_carpani": np.inf,
            "erisim_maliyeti": np.inf,
            "erisim_sinifi": "Erişilemez (Dik Yokuş)",
        }

    if kaldirim_genisligi_m < config.MIN_KALDIRIM_GENISLIGI_M:
        return {
            "erisilebilir": False,
            "gecilmez_neden": f"Dar Kaldırım ({kaldirim_genisligi_m:.2f} m)",
            "maliyet_carpani": np.inf,
            "erisim_maliyeti": np.inf,
            "erisim_sinifi": "Erişilemez (Dar Kaldırım)",
        }

    # 1. Eğim cezası
    if egim_yuzde <= 3.0:
        c_egim = 0.0
    elif egim_yuzde <= 5.0:
        c_egim = (egim_yuzde - 3.0) * 0.15
    elif egim_yuzde <= 8.0:
        c_egim = 0.30 + (egim_yuzde - 5.0) * 0.45
    else:
        c_egim = 1.65 + (egim_yuzde - 8.0) * 1.00

    # 2. Kaldırım genişliği cezası
    if kaldirim_genisligi_m >= 1.50:
        c_kaldirim = 0.0
    elif kaldirim_genisligi_m >= 1.20:
        c_kaldirim = 0.20
    else:
        c_kaldirim = 0.75

    # 3. Rampa cezası
    c_rampa = 0.0 if rampa_var else 1.40

    # 4. Zemin kalitesi cezası
    zemin_key = (zemin_kalitesi or "bilinmiyor").lower().strip()
    c_zemin = config.ZEMIN_MALIYET_CEZALARI.get(zemin_key, 0.30)

    carpan = 1.0 + c_egim + c_kaldirim + c_rampa + c_zemin
    erisim_maliyeti = max(length_m, 0.5) * carpan

    if carpan <= 1.35:
        sinif = "Yüksek Erişilebilirlik"
    elif carpan <= 2.25:
        sinif = "Orta Erişilebilirlik"
    else:
        sinif = "Düşük Erişilebilirlik (Zorlu)"

    return {
        "erisilebilir": True,
        "gecilmez_neden": "Yok",
        "maliyet_carpani": round(float(carpan), 3),
        "erisim_maliyeti": round(float(erisim_maliyeti), 2),
        "erisim_sinifi": sinif,
    }


def erisilebilirlik_analizi_calistir(veri_paketi: dict) -> dict:
    """DEM Slope analizi ve çok kriterli erişilebilirlik maliyetlerini yol ağına uygular."""
    dem_utm_path: Path = veri_paketi["dem_utm_path"]
    slope_pct_path, slope_deg_path = slope_analizi_hesapla(dem_utm_path)

    with rasterio.open(dem_utm_path) as dem_src, rasterio.open(slope_pct_path) as slp_src:
        dem_arr = dem_src.read(1)
        dem_tf = dem_src.transform
        slope_pct_arr = slp_src.read(1)
        slope_tf = slp_src.transform

    nodes_gdf: gpd.GeoDataFrame = veri_paketi["nodes_gdf"].copy()
    edges_gdf: gpd.GeoDataFrame = veri_paketi["edges_gdf"].copy()
    G_proj: nx.MultiDiGraph = veri_paketi["G_proj"].copy()

    # Düğüm yüksekliklerini DEM üzerinden çıkar
    node_elevations = {}
    for node_id, row in nodes_gdf.iterrows():
        z = _raster_deger_ornekle(dem_arr, dem_tf, row.geometry.x, row.geometry.y)
        node_elevations[node_id] = round(float(z), 2) if not np.isnan(z) else np.nan
    nodes_gdf["yukseklik_m"] = [node_elevations[nid] for nid in nodes_gdf.index]

    # Her kenar için eğim ve erişilebilirlik maliyetini hesapla
    egimler = []
    arazi_egimleri = []
    erisilebilir_list = []
    neden_list = []
    carpan_list = []
    maliyet_list = []
    sinif_list = []

    for (u, v, k), row in edges_gdf.iterrows():
        length_m = float(row.get("length", row.geometry.length))
        z_u = node_elevations.get(u, np.nan)
        z_v = node_elevations.get(v, np.nan)

        egim_yuzde, arazi_egim = _segment_egim_hesapla(
            row.geometry,
            length_m,
            z_u,
            z_v,
            slope_pct_arr,
            slope_tf,
            row.get("osm_incline"),
        )

        sonuc = maliyet_hesapla(
            length_m=length_m,
            egim_yuzde=egim_yuzde,
            kaldirim_genisligi_m=float(row["kaldirim_genisligi_m"]),
            rampa_var=bool(row["rampa_var"]),
            zemin_kalitesi=str(row["zemin_kalitesi"]),
            merdiven_var=bool(row["merdiven_var"]),
        )

        egimler.append(egim_yuzde)
        arazi_egimleri.append(arazi_egim)
        erisilebilir_list.append(sonuc["erisilebilir"])
        neden_list.append(sonuc["gecilmez_neden"])
        carpan_list.append(sonuc["maliyet_carpani"])
        maliyet_list.append(sonuc["erisim_maliyeti"])
        sinif_list.append(sonuc["erisim_sinifi"])

        # Grafik kenar özniteliklerini güncelle (Ağ analizi için)
        if G_proj.has_edge(u, v, k):
            edge_data = G_proj[u][v][k]
            edge_data["uzunluk_m"] = round(length_m, 2)
            edge_data["egim_yuzde"] = egim_yuzde
            edge_data["arazi_egim_yuzde"] = arazi_egim
            edge_data["kaldirim_genisligi_m"] = float(row["kaldirim_genisligi_m"])
            edge_data["rampa_var"] = bool(row["rampa_var"])
            edge_data["zemin_kalitesi"] = str(row["zemin_kalitesi"])
            edge_data["merdiven_var"] = bool(row["merdiven_var"])
            edge_data["erisilebilir"] = sonuc["erisilebilir"]
            edge_data["gecilmez_neden"] = sonuc["gecilmez_neden"]
            edge_data["maliyet_carpani"] = sonuc["maliyet_carpani"]
            edge_data["erisim_maliyeti"] = sonuc["erisim_maliyeti"]
            edge_data["erisim_sinifi"] = sonuc["erisim_sinifi"]

    edges_gdf["uzunluk_m"] = edges_gdf["length"].astype(float).round(2)
    edges_gdf["egim_yuzde"] = egimler
    edges_gdf["arazi_egim_yuzde"] = arazi_egimleri
    edges_gdf["erisilebilir"] = erisilebilir_list
    edges_gdf["gecilmez_neden"] = neden_list
    edges_gdf["maliyet_carpani"] = carpan_list
    edges_gdf["erisim_maliyeti"] = maliyet_list
    edges_gdf["erisim_sinifi"] = sinif_list

    # Engeller katmanını oluştur (merdivenler, dik yokuşlar, dar kaldırımlar, rampa eksikleri)
    engel_mask = (~edges_gdf["erisilebilir"]) | (~edges_gdf["rampa_var"])
    engeller_cizgi_gdf = edges_gdf[engel_mask].copy()

    logger.info(
        "Erişilebilirlik analizi tamamlandı: toplam=%d kenar, geçilebilir=%d, erişilemez=%d",
        len(edges_gdf),
        int(edges_gdf["erisilebilir"].sum()),
        int((~edges_gdf["erisilebilir"]).sum()),
    )

    return {
        **veri_paketi,
        "G_proj": G_proj,
        "nodes_gdf": nodes_gdf,
        "edges_gdf": edges_gdf,
        "engeller_cizgi_gdf": engeller_cizgi_gdf,
        "slope_pct_path": slope_pct_path,
        "slope_deg_path": slope_deg_path,
    }
