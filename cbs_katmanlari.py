"""2. Aşama: CBS Ortamına Aktarma Modülü (QGIS Katmanları, GeoPackage ve QGIS Proje Dosyası)."""

from __future__ import annotations

import logging
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

import geopandas as gpd
import numpy as np
import pandas as pd

import config

logger = logging.getLogger(__name__)


def _gpkg_temizle(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """GeoPackage ve QGIS uyumluluğu için sütun tiplerini temizler."""
    clean = gdf.copy()
    if clean.index.name is not None or isinstance(clean.index, pd.MultiIndex):
        clean = clean.reset_index()

    for col in clean.columns:
        if col == "geometry":
            continue
        # Liste/sözlük tiplerini metne dönüştür
        if clean[col].apply(lambda v: isinstance(v, (list, dict, tuple, set))).any():
            clean[col] = clean[col].apply(
                lambda v: ", ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else str(v)
            )
        # Sonsuz değerleri GeoPackage'da sorun çıkarmaması için -1 veya NaN yap
        if pd.api.types.is_numeric_dtype(clean[col]):
            clean[col] = clean[col].replace([np.inf, -np.inf], np.nan)

    return clean


def _qgis_vektor_katman_xml(
    layer_id: str,
    name: str,
    datasource: str,
    geom_type: str,
    color_rgb: str,
    width: str = "0.6",
    line_style: str = "solid",
    marker_size: str = "3.2",
) -> ET.Element:
    """Tek bir GeoPackage vektör katmanı için QGIS <maplayer> XML düğümü oluşturur."""
    ml = ET.Element("maplayer", {"type": "vector", "geometry": geom_type})
    ET.SubElement(ml, "id").text = layer_id
    ET.SubElement(ml, "datasource").text = datasource
    ET.SubElement(ml, "layername").text = name
    ET.SubElement(ml, "provider", {"encoding": "UTF-8"}).text = "ogr"

    srs = ET.SubElement(ml, "srs")
    sref = ET.SubElement(srs, "spatialrefsys")
    ET.SubElement(sref, "authid").text = config.CRS_METRIC

    renderer = ET.SubElement(ml, "renderer-v2", {"type": "singleSymbol", "symbollevels": "0"})
    symbols = ET.SubElement(renderer, "symbols")

    if geom_type == "Line":
        sym = ET.SubElement(symbols, "symbol", {"type": "line", "name": "0", "alpha": "1"})
        layer_el = ET.SubElement(sym, "layer", {"class": "SimpleLine", "enabled": "1"})
        ET.SubElement(layer_el, "prop", {"k": "line_color", "v": f"{color_rgb},255"})
        ET.SubElement(layer_el, "prop", {"k": "line_width", "v": width})
        ET.SubElement(layer_el, "prop", {"k": "line_width_unit", "v": "MM"})
        ET.SubElement(layer_el, "prop", {"k": "line_style", "v": line_style})
    else:
        sym = ET.SubElement(symbols, "symbol", {"type": "marker", "name": "0", "alpha": "1"})
        layer_el = ET.SubElement(sym, "layer", {"class": "SimpleMarker", "enabled": "1"})
        ET.SubElement(layer_el, "prop", {"k": "color", "v": f"{color_rgb},255"})
        ET.SubElement(layer_el, "prop", {"k": "outline_color", "v": "255,255,255,255"})
        ET.SubElement(layer_el, "prop", {"k": "outline_width", "v": "0.4"})
        ET.SubElement(layer_el, "prop", {"k": "size", "v": marker_size})

    return ml


def _qgis_raster_katman_xml(layer_id: str, name: str, datasource: str) -> ET.Element:
    """GeoTIFF raster katmanı için QGIS <maplayer> XML düğümü oluşturur."""
    ml = ET.Element("maplayer", {"type": "raster"})
    ET.SubElement(ml, "id").text = layer_id
    ET.SubElement(ml, "datasource").text = datasource
    ET.SubElement(ml, "layername").text = name
    ET.SubElement(ml, "provider").text = "gdal"
    srs = ET.SubElement(ml, "srs")
    sref = ET.SubElement(srs, "spatialrefsys")
    ET.SubElement(sref, "authid").text = config.CRS_METRIC
    return ml


def _qgis_projesi_olustur(
    gpkg_name: str,
    dem_name: str,
    slope_name: str,
    extent_bounds: Iterable[float],
) -> Path:
    """Tüm coğrafi katmanları gruplanmış halde açan QGIS (.qgs) proje dosyasını yazar."""
    xmin, ymin, xmax, ymax = extent_bounds

    qgis = ET.Element("qgis", {"projectname": "Erisilebilir Guzergah CBS", "version": "3.34.0-Prizren"})
    ET.SubElement(qgis, "title").text = "Karabük - Safranbolu Erişilebilir Güzergâh CBS Analizi"

    # Proje CRS ve görünüm kapsamı
    canvas = ET.SubElement(qgis, "mapcanvas", {"name": "theMapCanvas"})
    ET.SubElement(canvas, "units").text = "meters"
    ext = ET.SubElement(canvas, "extent")
    ET.SubElement(ext, "xmin").text = f"{xmin:.2f}"
    ET.SubElement(ext, "ymin").text = f"{ymin:.2f}"
    ET.SubElement(ext, "xmax").text = f"{xmax:.2f}"
    ET.SubElement(ext, "ymax").text = f"{ymax:.2f}"
    dest_srs = ET.SubElement(canvas, "destinationsrs")
    sref = ET.SubElement(dest_srs, "spatialrefsys")
    ET.SubElement(sref, "authid").text = config.CRS_METRIC

    # Katman Ağacı (Layer Tree)
    tree = ET.SubElement(qgis, "layer-tree-group")
    grp_rotalar = ET.SubElement(tree, "layer-tree-group", {"name": "Güzergâh Sonuçları", "expanded": "1", "checked": "Qt::Checked"})
    grp_engel = ET.SubElement(tree, "layer-tree-group", {"name": "Erişilebilirlik ve Engeller", "expanded": "1", "checked": "Qt::Checked"})
    grp_temel = ET.SubElement(tree, "layer-tree-group", {"name": "Temel Coğrafi Katmanlar", "expanded": "1", "checked": "Qt::Checked"})

    katman_tanimlari = [
        (grp_rotalar, "baslangic_varis_id", "Başlangıç ve Varış (Karabük - Safranbolu)", f"./{gpkg_name}|layername=baslangic_varis", "Point", "15,23,42", "0.6", "solid", "4.5"),
        (grp_rotalar, "erisilebilir_id", "Erişilebilir Güzergâh (Dijkstra)", f"./{gpkg_name}|layername=erisilebilir_guzergah", "Line", "16,185,129", "1.4", "solid", "3.0"),
        (grp_rotalar, "normal_id", "Normal En Kısa Güzergâh (Mesafe)", f"./{gpkg_name}|layername=normal_en_kisa_guzergah", "Line", "220,38,38", "1.1", "dash", "3.0"),
        (grp_engel, "engeller_nokta_id", "Engeller (Merdiven / Rampa Eksikliği)", f"./{gpkg_name}|layername=engeller_nokta", "Point", "245,158,11", "0.6", "solid", "3.2"),
        (grp_engel, "engeller_cizgi_id", "Engelli ve Zorlu Kesimler", f"./{gpkg_name}|layername=engeller_cizgi", "Line", "239,68,68", "0.7", "solid", "3.0"),
        (grp_engel, "kaldirimlar_id", "Kaldırımlar ve Rampalı Yollar", f"./{gpkg_name}|layername=kaldirimlar", "Line", "59,130,246", "0.5", "solid", "3.0"),
        (grp_temel, "yol_agi_id", "Yol Ağı (OpenStreetMap + Saha)", f"./{gpkg_name}|layername=yol_agi", "Line", "148,163,184", "0.35", "solid", "3.0"),
    ]

    proj_layers = ET.SubElement(qgis, "projectlayers")

    for grp, lid, lname, dsrc, gtype, rgb, width, lstyle, msize in katman_tanimlari:
        ET.SubElement(
            grp,
            "layer-tree-layer",
            {"id": lid, "name": lname, "source": dsrc, "providerKey": "ogr", "checked": "Qt::Checked"},
        )
        proj_layers.append(_qgis_vektor_katman_xml(lid, lname, dsrc, gtype, rgb, width, lstyle, msize))

    # Raster katmanlar (Slope & Copernicus DEM)
    for lid, lname, fname, checked in [
        ("slope_pct_id", "Eğim Analizi (Slope %)", f"./{slope_name}", "Qt::Checked"),
        ("dem_utm_id", "Yükseklik Verisi (Copernicus DEM)", f"./{dem_name}", "Qt::Unchecked"),
    ]:
        ET.SubElement(
            grp_temel,
            "layer-tree-layer",
            {"id": lid, "name": lname, "source": fname, "providerKey": "gdal", "checked": checked},
        )
        proj_layers.append(_qgis_raster_katman_xml(lid, lname, fname))

    tree_xml = ET.ElementTree(qgis)
    ET.indent(tree_xml, space="  ")
    tree_xml.write(config.QGIS_PROJECT_FILE, encoding="utf-8", xml_declaration=True)
    return config.QGIS_PROJECT_FILE


def cbs_katmanlarini_aktar(sonuc_paketi: dict) -> dict:
    """Tüm veri ve analiz çıktılarını ayrı CBS katmanları olarak GeoPackage ve QGIS projesine aktarır."""
    logger.info("CBS katmanları GeoPackage ve QGIS proje formatına aktarılıyor...")

    edges_gdf: gpd.GeoDataFrame = sonuc_paketi["edges_gdf"]
    kaldirimlar_gdf = edges_gdf[
        (~edges_gdf["merdiven_var"]) & (edges_gdf["kaldirim_genisligi_m"] >= 1.20)
    ].copy()
    engeller_cizgi_gdf: gpd.GeoDataFrame = sonuc_paketi["engeller_cizgi_gdf"]

    # Noktasal engeller: saha engelleri + OSM engeller birleşimi
    saha_engeller = sonuc_paketi["saha_engeller_gdf"].to_crs(config.CRS_METRIC)
    engeller_nokta_gdf = saha_engeller.copy()

    baslangic_varis_gdf: gpd.GeoDataFrame = sonuc_paketi["baslangic_varis_gdf"]
    normal_seg_gdf: gpd.GeoDataFrame = sonuc_paketi["normal_seg_gdf"]
    erisilebilir_seg_gdf: gpd.GeoDataFrame = sonuc_paketi["erisilebilir_seg_gdf"]

    if config.GPKG_OUTPUT_FILE.exists():
        config.GPKG_OUTPUT_FILE.unlink()

    katmanlar = {
        "yol_agi": _gpkg_temizle(edges_gdf),
        "kaldirimlar": _gpkg_temizle(kaldirimlar_gdf),
        "engeller_cizgi": _gpkg_temizle(engeller_cizgi_gdf),
        "engeller_nokta": _gpkg_temizle(engeller_nokta_gdf),
        "baslangic_varis": _gpkg_temizle(baslangic_varis_gdf),
        "normal_en_kisa_guzergah": _gpkg_temizle(normal_seg_gdf),
        "erisilebilir_guzergah": _gpkg_temizle(erisilebilir_seg_gdf),
    }

    for katman_adi, gdf in katmanlar.items():
        gdf.to_file(config.GPKG_OUTPUT_FILE, layer=katman_adi, driver="GPKG")
        logger.info("  GeoPackage katmanı yazıldı: %s (%d kayıt)", katman_adi, len(gdf))

    # Copernicus DEM UTM kopyasını QGIS klasörüne de yerleştir (tek klasörde taşınabilirlik için)
    qgis_dem_copy = config.QGIS_OUTPUT_DIR / config.DEM_UTM_FILE.name
    if Path(sonuc_paketi["dem_utm_path"]).resolve() != qgis_dem_copy.resolve():
        shutil.copy2(sonuc_paketi["dem_utm_path"], qgis_dem_copy)

    qgis_file = _qgis_projesi_olustur(
        gpkg_name=config.GPKG_OUTPUT_FILE.name,
        dem_name=qgis_dem_copy.name,
        slope_name=config.SLOPE_PCT_FILE.name,
        extent_bounds=edges_gdf.total_bounds,
    )

    # Opsiyonel PyQGIS doğrulaması (QGIS Python ortamında çalıştırılırsa)
    pyqgis_kullanildi = False
    try:
        from qgis.core import QgsProject  # type: ignore

        proj = QgsProject.instance()
        if proj.read(str(qgis_file)):
            pyqgis_kullanildi = True
            logger.info("PyQGIS ile QGIS projesi doğrulandı (%d katman).", len(proj.mapLayers()))
    except ImportError:
        logger.info("QGIS proje dosyası (.qgs) ve GeoPackage (.gpkg) standart OGR/GDAL yapısıyla üretildi.")

    return {
        **sonuc_paketi,
        "gpkg_path": config.GPKG_OUTPUT_FILE,
        "qgis_project_path": qgis_file,
        "pyqgis_kullanildi": pyqgis_kullanildi,
    }
