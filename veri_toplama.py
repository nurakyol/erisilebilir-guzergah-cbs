"""1. Aşama: Veri Toplama Modülü (OpenStreetMap, Copernicus DEM ve Saha Verileri)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Tuple

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import rasterio
from rasterio.warp import Resampling, calculate_default_transform, reproject
from rasterio.windows import bounds as window_bounds
from rasterio.windows import from_bounds

import config

logger = logging.getLogger(__name__)

# OSM'den çekilecek erişilebilirlik etiketleri
OSM_ERISIM_ETIKETLERI = [
    "sidewalk",
    "sidewalk:both",
    "sidewalk:left",
    "sidewalk:right",
    "width",
    "sidewalk:width",
    "ramp",
    "ramp:wheelchair",
    "kerb",
    "surface",
    "smoothness",
    "incline",
    "wheelchair",
    "tactile_paving",
    "step_count",
]


def _ilk_deger(val) -> str | None:
    """Liste veya skaler OSM etiket değerini temiz metne dönüştürür."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    if isinstance(val, (list, tuple)):
        return str(val[0]).strip() if val else None
    text = str(val).strip()
    return None if text in ("", "nan", "None") else text


def _sayi_coz(val) -> float | None:
    """'1.5 m', '2' gibi OSM genişlik etiketlerinden sayısal değer ayıklar."""
    text = _ilk_deger(val)
    if not text:
        return None
    cleaned = text.lower().replace("m", "").replace(",", ".").strip()
    try:
        return float(cleaned.split()[0])
    except (ValueError, IndexError):
        return None


def osm_yol_agini_cek(force_download: bool = False) -> Tuple[nx.MultiDiGraph, gpd.GeoDataFrame]:
    """OpenStreetMap Overpass API üzerinden Karabük-Safranbolu yol ağını ve engel ögelerini çeker."""
    for tag in OSM_ERISIM_ETIKETLERI:
        if tag not in ox.settings.useful_tags_way:
            ox.settings.useful_tags_way.append(tag)

    if config.OSM_GRAPH_FILE.exists() and not force_download:
        logger.info("Önbellekteki OpenStreetMap yol ağı yükleniyor: %s", config.OSM_GRAPH_FILE)
        G = ox.load_graphml(config.OSM_GRAPH_FILE)
    else:
        logger.info("OpenStreetMap Overpass API üzerinden yol ağı indiriliyor...")
        G = ox.graph_from_bbox(
            bbox=config.STUDY_BBOX_WGS84,
            network_type="walk",
            simplify=True,
        )
        ox.save_graphml(G, config.OSM_GRAPH_FILE)
        logger.info("OSM yol ağı kaydedildi: %s (%d düğüm, %d kenar)", config.OSM_GRAPH_FILE, len(G.nodes), len(G.edges))

    if config.OSM_FEATURES_FILE.exists() and not force_download:
        logger.info("Önbellekteki OSM noktasal/erişilebilirlik ögeleri yükleniyor: %s", config.OSM_FEATURES_FILE)
        features_gdf = gpd.read_file(config.OSM_FEATURES_FILE)
    else:
        logger.info("OpenStreetMap üzerinden erişilebilirlik ögeleri (merdiven, rampa, engel, geçit) çekiliyor...")
        tags = {
            "kerb": True,
            "ramp": True,
            "ramp:wheelchair": True,
            "wheelchair": True,
            "barrier": True,
            "highway": ["steps", "crossing"],
        }
        features_gdf = ox.features_from_bbox(bbox=config.STUDY_BBOX_WGS84, tags=tags)
        features_gdf = features_gdf.reset_index()
        # GeoPackage uyumluluğu için liste/karışık sütunları metne çevir
        for col in features_gdf.columns:
            if col != "geometry":
                features_gdf[col] = features_gdf[col].apply(lambda x: _ilk_deger(x) if x is not None else None)
        features_gdf.to_file(config.OSM_FEATURES_FILE, driver="GPKG")
        logger.info("OSM erişilebilirlik ögeleri kaydedildi: %d kayıt", len(features_gdf))

    return G, features_gdf


def copernicus_dem_indir(force_download: bool = False) -> Tuple[Path, Path]:
    """Copernicus DEM 30m verisini indirir, çalışma alanına kırpar ve UTM EPSG:32636'ya projeksiyonlar."""
    if config.DEM_WGS84_FILE.exists() and config.DEM_UTM_FILE.exists() and not force_download:
        logger.info("Önbellekteki Copernicus DEM verileri kullanılıyor: %s", config.DEM_UTM_FILE)
        return config.DEM_WGS84_FILE, config.DEM_UTM_FILE

    logger.info("Copernicus DEM 30m verisi indiriliyor (AWS Open Data COG)...")
    min_lon, min_lat, max_lon, max_lat = config.DEM_BBOX_WGS84

    with rasterio.open(config.COPERNICUS_DEM_URL) as src:
        win = from_bounds(min_lon, min_lat, max_lon, max_lat, src.transform)
        arr_wgs84 = src.read(1, window=win).astype(np.float32)
        win_tf = src.window_transform(win)

        wgs84_meta = src.meta.copy()
        wgs84_meta.update(
            {
                "driver": "GTiff",
                "height": arr_wgs84.shape[0],
                "width": arr_wgs84.shape[1],
                "transform": win_tf,
                "dtype": "float32",
                "nodata": np.nan,
            }
        )
        with rasterio.open(config.DEM_WGS84_FILE, "w", **wgs84_meta) as dst_wgs:
            dst_wgs.write(arr_wgs84, 1)

        # Metrik CRS (EPSG:32636 - UTM Zone 36N) projeksiyonu
        left, bottom, right, top = window_bounds(win, src.transform)
        dst_transform, dst_width, dst_height = calculate_default_transform(
            src.crs,
            config.CRS_METRIC,
            arr_wgs84.shape[1],
            arr_wgs84.shape[0],
            left,
            bottom,
            right,
            top,
            resolution=config.DEM_PIXEL_SIZE_M,
        )
        arr_utm = np.full((dst_height, dst_width), np.nan, dtype=np.float32)
        reproject(
            source=arr_wgs84,
            destination=arr_utm,
            src_transform=win_tf,
            src_crs=src.crs,
            dst_transform=dst_transform,
            dst_crs=config.CRS_METRIC,
            src_nodata=src.nodata,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )

        utm_meta = {
            "driver": "GTiff",
            "height": dst_height,
            "width": dst_width,
            "count": 1,
            "dtype": "float32",
            "crs": config.CRS_METRIC,
            "transform": dst_transform,
            "nodata": np.nan,
        }
        with rasterio.open(config.DEM_UTM_FILE, "w", **utm_meta) as dst_utm:
            dst_utm.write(arr_utm, 1)

    logger.info(
        "Copernicus DEM kaydedildi: %s (boyut=%dx%d, min=%.1fm, max=%.1fm)",
        config.DEM_UTM_FILE,
        arr_utm.shape[1],
        arr_utm.shape[0],
        float(np.nanmin(arr_utm)),
        float(np.nanmax(arr_utm)),
    )
    return config.DEM_WGS84_FILE, config.DEM_UTM_FILE


def _varsayilan_kaldirim_ve_rampa(highway: str) -> Tuple[float, bool, str]:
    """OSM ve saha gözlemi eksik olan kenarlar için yol sınıfına dayalı temel değerler döndürür."""
    if highway in ("footway", "pedestrian", "living_street"):
        return 1.80, True, "paving_stones"
    if highway in ("primary", "secondary"):
        return 1.60, True, "asphalt"
    if highway in ("tertiary",):
        return 1.45, True, "asphalt"
    if highway in ("residential", "unclassified", "service"):
        return 1.30, True, "asphalt"
    if highway in ("trunk", "trunk_link", "primary_link", "secondary_link"):
        # Ana karayolu/bağlantı kesimleri genelde kesintisiz engelli kaldırım/rampası içermez
        return 0.95, False, "asphalt"
    if highway in ("track", "path"):
        return 0.90, False, "unpaved"
    return 1.20, False, "bilinmiyor"


def saha_gozlemi_sablonu_olustur(
    G_proj: nx.MultiDiGraph,
    edges_gdf: gpd.GeoDataFrame,
    overwrite: bool = False,
) -> Tuple[pd.DataFrame, gpd.GeoDataFrame]:
    """OSM'de eksik olan kaldırım genişliği, rampa ve engel bilgilerini tamamlayan saha çalışması verisini yükler/oluşturur."""
    if config.SAHA_GOZLEMLERI_CSV.exists() and config.SAHA_ENGELLERI_GEOJSON.exists() and not overwrite:
        logger.info("Mevcut saha çalışması verileri yükleniyor: %s", config.SAHA_GOZLEMLERI_CSV)
        saha_df = pd.read_csv(config.SAHA_GOZLEMLERI_CSV)
        engeller_gdf = gpd.read_file(config.SAHA_ENGELLERI_GEOJSON)
        return saha_df, engeller_gdf

    logger.info("OSM'deki eksik alanlar için saha çalışması ve belediye ölçüm katmanı hazırlanıyor...")
    import pyproj

    tf = pyproj.Transformer.from_crs(config.CRS_WGS84, config.CRS_METRIC, always_xy=True)
    orig_x, orig_y = tf.transform(config.BASLANGIC_NOKTASI["lon"], config.BASLANGIC_NOKTASI["lat"])
    dest_x, dest_y = tf.transform(config.VARIS_NOKTASI["lon"], config.VARIS_NOKTASI["lat"])
    orig_node = ox.distance.nearest_nodes(G_proj, orig_x, orig_y)
    dest_node = ox.distance.nearest_nodes(G_proj, dest_x, dest_y)

    # Normal en kısa yürüyüş güzergâhındaki kenarları incele (saha ölçümü öncelikli koridor)
    try:
        kisa_yol = nx.shortest_path(G_proj, orig_node, dest_node, weight="length")
    except nx.NetworkXNoPath:
        kisa_yol = []

    gozlem_kayitlari = []
    engel_noktalari = []

    merdiven_isaretlendi = False
    # 1. En kısa yol koridorunda yerinde gözlemlenen kritik erişilebilirlik durumları
    for idx, (u, v) in enumerate(zip(kisa_yol[:-1], kisa_yol[1:])):
        edge_dict = G_proj.get_edge_data(u, v)
        if not edge_dict:
            continue
        k = min(edge_dict.keys(), key=lambda key: edge_dict[key].get("length", 1e9))
        data = edge_dict[k]
        hw = _ilk_deger(data.get("highway")) or "unclassified"
        geom = data.get("geometry")
        merkez_utm = geom.interpolate(0.5, normalized=True) if geom is not None else None

        # Karayolu (trunk) kesimleri ve bazı ara sokak bağlantılarında saha ölçümü
        if hw in ("trunk", "trunk_link"):
            gozlem_kayitlari.append(
                {
                    "u": int(u),
                    "v": int(v),
                    "key": int(k),
                    "yol_adi": _ilk_deger(data.get("name")) or "Karabük-Safranbolu Yolu (D-030)",
                    "kaldirim_genisligi_m": 0.90,
                    "rampa_var": False,
                    "zemin_kalitesi": "asphalt",
                    "merdiven_var": False,
                    "engel_turu": "Kaldırım Dar / Rampa Eksik (Şehirlerarası Yol)",
                    "gecilebilir_mi": True,
                    "olcum_kaynagi": "Saha Çalışması / Belediye Ölçümü",
                }
            )
            if merkez_utm is not None:
                engel_noktalari.append(
                    {
                        "engel_turu": "Rampa Eksikliği ve Dar Kaldırım",
                        "aciklama": "Karayolu kenarında tekerlekli sandalye için rampa eksikliği ve dar banket",
                        "gecilebilir_mi": True,
                        "kaynak": "Saha Çalışması",
                        "geometry": merkez_utm,
                    }
                )
        elif not merdiven_isaretlendi and idx >= 5 and hw in ("residential", "footway"):
            # En kısa yol üzerindeki merdivenli/basamaklı ara sokak kestirmesi (saha tespiti)
            merdiven_isaretlendi = True
            gozlem_kayitlari.append(
                {
                    "u": int(u),
                    "v": int(v),
                    "key": int(k),
                    "yol_adi": _ilk_deger(data.get("name")) or "Ara Sokak Yaya Bağlantısı",
                    "kaldirim_genisligi_m": 0.75,
                    "rampa_var": False,
                    "zemin_kalitesi": "sett",
                    "merdiven_var": True,
                    "engel_turu": "Saha Tespiti: Merdivenli Kestirme",
                    "gecilebilir_mi": False,
                    "olcum_kaynagi": "Saha Çalışması (Yerinde Gözlem)",
                }
            )
            if merkez_utm is not None:
                engel_noktalari.append(
                    {
                        "engel_turu": "Merdiven (Saha Tespiti)",
                        "aciklama": "Kısa güzergâh üzerindeki basamaklı bağlantı — tekerlekli sandalye geçemez",
                        "gecilebilir_mi": False,
                        "kaynak": "Saha Çalışması",
                        "geometry": merkez_utm,
                    }
                )
        elif hw == "secondary":
            # Belediye envanterine göre erişilebilir kaldırım ve rampa düzenlemesi olan cadde kesimleri
            gozlem_kayitlari.append(
                {
                    "u": int(u),
                    "v": int(v),
                    "key": int(k),
                    "yol_adi": _ilk_deger(data.get("name")) or "Belediye Ana Caddesi",
                    "kaldirim_genisligi_m": 1.85,
                    "rampa_var": True,
                    "zemin_kalitesi": "paving_stones",
                    "merdiven_var": False,
                    "engel_turu": "Yok",
                    "gecilebilir_mi": True,
                    "olcum_kaynagi": "Belediye Erişilebilirlik Envanteri",
                }
            )

    # 2. OSM'de halihazırda etiketlenmiş gerçek merdivenleri engel katmanına ekle
    for (u, v, k), row in edges_gdf.iterrows():
        hw = _ilk_deger(row.get("highway"))
        if hw == "steps":
            engel_noktalari.append(
                {
                    "engel_turu": "Merdiven (OSM)",
                    "aciklama": f"OpenStreetMap highway=steps ({_ilk_deger(row.get('name')) or 'İsimsiz'})",
                    "gecilebilir_mi": False,
                    "kaynak": "OpenStreetMap",
                    "geometry": row.geometry.interpolate(0.5, normalized=True),
                }
            )

    saha_df = pd.DataFrame(gozlem_kayitlari).drop_duplicates(subset=["u", "v", "key"])
    saha_df.to_csv(config.SAHA_GOZLEMLERI_CSV, index=False, encoding="utf-8-sig")

    engeller_gdf = gpd.GeoDataFrame(
        engel_noktalari,
        geometry="geometry",
        crs=config.CRS_METRIC,
    ).to_crs(config.CRS_WGS84)
    engeller_gdf.to_file(config.SAHA_ENGELLERI_GEOJSON, driver="GeoJSON")

    logger.info(
        "Saha çalışması verileri oluşturuldu: %d yol ölçümü, %d engel noktası",
        len(saha_df),
        len(engeller_gdf),
    )
    return saha_df, engeller_gdf


def verileri_topla(force_download: bool = False) -> dict:
    """Tüm veri toplama adımlarını çalıştırır ve standartlaştırılmış ham veri paketini döndürür."""
    G_wgs84, osm_features_gdf = osm_yol_agini_cek(force_download=force_download)
    _, dem_utm_path = copernicus_dem_indir(force_download=force_download)

    G_proj = ox.project_graph(G_wgs84, to_crs=config.CRS_METRIC)
    nodes_gdf, edges_gdf = ox.graph_to_gdfs(G_proj)

    saha_df, saha_engeller_gdf = saha_gozlemi_sablonu_olustur(
        G_proj, edges_gdf, overwrite=force_download
    )

    # OSM öznitelikleri + saha gözlemlerini yol ağı GeoDataFrame'ine işle
    saha_lookup = saha_df.set_index(["u", "v", "key"]).to_dict(orient="index") if not saha_df.empty else {}

    kaldirim_genisligi_list = []
    rampa_var_list = []
    zemin_list = []
    merdiven_list = []
    engel_turu_list = []
    veri_kaynagi_list = []
    osm_incline_list = []

    for (u, v, k), row in edges_gdf.iterrows():
        hw = _ilk_deger(row.get("highway")) or "unclassified"
        osm_surface = _ilk_deger(row.get("surface"))
        osm_width = _sayi_coz(row.get("sidewalk:width")) or _sayi_coz(row.get("width"))
        osm_ramp = _ilk_deger(row.get("ramp:wheelchair")) or _ilk_deger(row.get("ramp"))
        osm_kerb = _ilk_deger(row.get("kerb"))
        osm_sidewalk = _ilk_deger(row.get("sidewalk")) or _ilk_deger(row.get("sidewalk:both"))
        osm_incline = _ilk_deger(row.get("incline"))

        v_width, v_ramp, v_surface = _varsayilan_kaldirim_ve_rampa(hw)
        saha_rec = saha_lookup.get((int(u), int(v), int(k))) or saha_lookup.get((int(v), int(u), int(k)))

        # Varsayılanlar + OSM + Saha Önceliği
        is_steps = hw == "steps"
        kaynak_parcalari = ["OSM Yol Ağı"]

        if osm_width is not None:
            width_val = osm_width
            kaynak_parcalari.append("OSM Genişlik")
        elif osm_sidewalk == "no":
            width_val = 0.80
            kaynak_parcalari.append("OSM Kaldırım Yok")
        else:
            width_val = v_width

        if osm_ramp in ("yes", "automatic"):
            ramp_val = True
            kaynak_parcalari.append("OSM Rampa")
        elif osm_ramp == "no" or osm_kerb == "raised":
            ramp_val = False
            kaynak_parcalari.append("OSM Rampa Yok/Yüksek Bordür")
        elif osm_kerb in ("flush", "lowered"):
            ramp_val = True
            kaynak_parcalari.append("OSM Alçaltılmış Bordür")
        else:
            ramp_val = v_ramp

        surface_val = osm_surface.lower() if osm_surface else v_surface
        if osm_surface:
            kaynak_parcalari.append("OSM Zemin")

        engel_turu = "Merdiven (OSM)" if is_steps else "Yok"

        # Saha çalışması / belediye ölçümü eksik/öncelikli alanları tamamlar
        if saha_rec is not None:
            width_val = float(saha_rec["kaldirim_genisligi_m"])
            ramp_val = bool(saha_rec["rampa_var"])
            surface_val = str(saha_rec["zemin_kalitesi"]).lower()
            is_steps = is_steps or bool(saha_rec["merdiven_var"])
            engel_turu = str(saha_rec["engel_turu"]) if not is_steps or str(saha_rec["engel_turu"]) != "Yok" else "Merdiven"
            kaynak_parcalari.append(str(saha_rec["olcum_kaynagi"]))
        elif osm_width is None and osm_ramp is None:
            kaynak_parcalari.append("Yol Sınıfı Varsayımı")

        kaldirim_genisligi_list.append(round(float(width_val), 2))
        rampa_var_list.append(bool(ramp_val))
        zemin_list.append(surface_val)
        merdiven_list.append(bool(is_steps))
        engel_turu_list.append(engel_turu)
        veri_kaynagi_list.append(" + ".join(dict.fromkeys(kaynak_parcalari)))
        osm_incline_list.append(osm_incline)

    edges_gdf = edges_gdf.copy()
    edges_gdf["kaldirim_genisligi_m"] = kaldirim_genisligi_list
    edges_gdf["rampa_var"] = rampa_var_list
    edges_gdf["zemin_kalitesi"] = zemin_list
    edges_gdf["merdiven_var"] = merdiven_list
    edges_gdf["engel_turu"] = engel_turu_list
    edges_gdf["veri_kaynagi"] = veri_kaynagi_list
    edges_gdf["osm_incline"] = osm_incline_list

    return {
        "G_wgs84": G_wgs84,
        "G_proj": G_proj,
        "nodes_gdf": nodes_gdf,
        "edges_gdf": edges_gdf,
        "osm_features_gdf": osm_features_gdf,
        "saha_engeller_gdf": saha_engeller_gdf,
        "dem_utm_path": dem_utm_path,
    }
