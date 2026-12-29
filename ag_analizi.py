"""4. Aşama: Ağ Analizi (Network Analysis) ve Dijkstra Algoritması ile Güzergâh Belirleme."""

from __future__ import annotations

import heapq
import logging
from typing import Dict, List, Tuple

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pyproj
from shapely.geometry import LineString, Point

import config

logger = logging.getLogger(__name__)


def dijkstra_en_uygun_yol(
    graf: nx.MultiDiGraph,
    baslangic_dugum: int,
    varis_dugum: int,
    agirlik_alani: str,
    sadece_erisilebilir: bool = False,
) -> Tuple[List[int], List[Tuple[int, int, int]], float]:
    """Dijkstra algoritması ile verilen ağırlık alanına göre en düşük maliyetli güzergâhı hesaplar."""
    mesafeler: Dict[int, float] = {baslangic_dugum: 0.0}
    onceki: Dict[int, Tuple[int, int]] = {}  # dugum -> (onceki_dugum, edge_key)
    oncelik_kuyrugu: List[Tuple[float, int]] = [(0.0, baslangic_dugum)]
    ziyaret_edilen = set()

    while oncelik_kuyrugu:
        mevcut_maliyet, mevcut_dugum = heapq.heappop(oncelik_kuyrugu)
        if mevcut_dugum in ziyaret_edilen:
            continue
        ziyaret_edilen.add(mevcut_dugum)

        if mevcut_dugum == varis_dugum:
            break

        for komsu, kenarlar in graf[mevcut_dugum].items():
            # Çoklu kenarlar arasında en düşük geçerli ağırlığa sahip kenarı seç
            en_iyi_key = None
            en_iyi_agirlik = np.inf
            for key, data in kenarlar.items():
                if sadece_erisilebilir and not data.get("erisilebilir", False):
                    continue
                agirlik = float(data.get(agirlik_alani, np.inf))
                if np.isfinite(agirlik) and agirlik < en_iyi_agirlik:
                    en_iyi_agirlik = agirlik
                    en_iyi_key = key

            if en_iyi_key is None or not np.isfinite(en_iyi_agirlik):
                continue

            yeni_maliyet = mevcut_maliyet + en_iyi_agirlik
            if yeni_maliyet < mesafeler.get(komsu, np.inf):
                mesafeler[komsu] = yeni_maliyet
                onceki[komsu] = (mevcut_dugum, en_iyi_key)
                heapq.heappush(oncelik_kuyrugu, (yeni_maliyet, komsu))

    if varis_dugum not in mesafeler:
        raise nx.NetworkXNoPath(
            f"{baslangic_dugum} ile {varis_dugum} arasında uygun güzergâh bulunamadı."
        )

    dugum_yolu: List[int] = []
    kenar_anahtarlari: List[Tuple[int, int, int]] = []
    aktif = varis_dugum
    while aktif != baslangic_dugum:
        dugum_yolu.append(aktif)
        prev_u, prev_k = onceki[aktif]
        kenar_anahtarlari.append((prev_u, aktif, prev_k))
        aktif = prev_u
    dugum_yolu.append(baslangic_dugum)
    dugum_yolu.reverse()
    kenar_anahtarlari.reverse()

    return dugum_yolu, kenar_anahtarlari, float(mesafeler[varis_dugum])


def _guzergah_ozeti_cikar(
    G_proj: nx.MultiDiGraph,
    nodes_gdf: gpd.GeoDataFrame,
    kenar_anahtarlari: List[Tuple[int, int, int]],
    guzergah_adi: str,
) -> Tuple[dict, gpd.GeoDataFrame]:
    """Hesaplanan güzergâhın segmentlerini GeoDataFrame olarak ve özet istatistiklerini döndürür."""
    satirlar = []
    toplam_uzunluk = 0.0
    toplam_maliyet = 0.0
    toplam_tirmanis = 0.0
    egim_agirlikli_toplam = 0.0
    maks_egim = 0.0
    rampali_uzunluk = 0.0
    merdiven_sayisi = 0
    erisilemez_segment_sayisi = 0
    zemin_uzunluklari: Dict[str, float] = {}

    for sira, (u, v, k) in enumerate(kenar_anahtarlari, start=1):
        data = G_proj[u][v][k]
        uzunluk = float(data.get("uzunluk_m", data.get("length", 0.0)))
        egim = float(data.get("egim_yuzde", 0.0))
        carpan = float(data.get("maliyet_carpani", np.inf))
        maliyet = float(data.get("erisim_maliyeti", np.inf))
        rampa = bool(data.get("rampa_var", False))
        merdiven = bool(data.get("merdiven_var", False))
        erisilebilir = bool(data.get("erisilebilir", False))
        zemin = str(data.get("zemin_kalitesi", "bilinmiyor"))

        z_u = float(nodes_gdf.loc[u, "yukseklik_m"]) if u in nodes_gdf.index else np.nan
        z_v = float(nodes_gdf.loc[v, "yukseklik_m"]) if v in nodes_gdf.index else np.nan
        if not (np.isnan(z_u) or np.isnan(z_v)) and z_v > z_u:
            toplam_tirmanis += (z_v - z_u)

        toplam_uzunluk += uzunluk
        if np.isfinite(maliyet):
            toplam_maliyet += maliyet
        egim_agirlikli_toplam += egim * uzunluk
        maks_egim = max(maks_egim, egim)
        if rampa:
            rampali_uzunluk += uzunluk
        if merdiven:
            merdiven_sayisi += 1
        if not erisilebilir:
            erisilemez_segment_sayisi += 1
        zemin_uzunluklari[zemin] = zemin_uzunluklari.get(zemin, 0.0) + uzunluk

        geom = data.get("geometry")
        if geom is None:
            p1 = nodes_gdf.loc[u].geometry
            p2 = nodes_gdf.loc[v].geometry
            geom = LineString([(p1.x, p1.y), (p2.x, p2.y)])

        satirlar.append(
            {
                "sira": sira,
                "u": u,
                "v": v,
                "key": k,
                "guzergah": guzergah_adi,
                "yol_adi": str(data.get("name") or "İsimsiz Yol"),
                "yol_sinifi": str(data.get("highway")),
                "uzunluk_m": round(uzunluk, 2),
                "egim_yuzde": round(egim, 2),
                "kaldirim_genisligi_m": float(data.get("kaldirim_genisligi_m", 0.0)),
                "rampa_var": rampa,
                "zemin_kalitesi": zemin,
                "merdiven_var": merdiven,
                "erisilebilir": erisilebilir,
                "gecilmez_neden": str(data.get("gecilmez_neden", "Yok")),
                "maliyet_carpani": carpan if np.isfinite(carpan) else -1.0,
                "erisim_maliyeti": maliyet if np.isfinite(maliyet) else -1.0,
                "geometry": geom,
            }
        )

    seg_gdf = gpd.GeoDataFrame(satirlar, geometry="geometry", crs=config.CRS_METRIC)
    ort_egim = egim_agirlikli_toplam / toplam_uzunluk if toplam_uzunluk > 0 else 0.0
    rampa_orani = (rampali_uzunluk / toplam_uzunluk * 100.0) if toplam_uzunluk > 0 else 0.0

    ozet = {
        "guzergah_adi": guzergah_adi,
        "segment_sayisi": len(satirlar),
        "toplam_mesafe_m": round(toplam_uzunluk, 1),
        "toplam_mesafe_km": round(toplam_uzunluk / 1000.0, 2),
        "toplam_erisim_maliyeti": round(toplam_maliyet, 1) if erisilemez_segment_sayisi == 0 else None,
        "ortalama_egim_yuzde": round(ort_egim, 2),
        "maksimum_egim_yuzde": round(maks_egim, 2),
        "toplam_tirmanis_m": round(toplam_tirmanis, 1),
        "rampa_kapsama_yuzde": round(rampa_orani, 1),
        "merdiven_segment_sayisi": merdiven_sayisi,
        "erisilemez_segment_sayisi": erisilemez_segment_sayisi,
        "zemin_dagilimi_m": {k: round(v, 1) for k, v in sorted(zemin_uzunluklari.items(), key=lambda x: -x[1])},
    }
    return ozet, seg_gdf


def guzergahlari_hesapla(analiz_paketi: dict) -> dict:
    """Normal en kısa yol ve CBS tabanlı erişilebilir güzergâhı Dijkstra algoritmasıyla hesaplar."""
    G_proj: nx.MultiDiGraph = analiz_paketi["G_proj"]
    nodes_gdf: gpd.GeoDataFrame = analiz_paketi["nodes_gdf"]

    tf = pyproj.Transformer.from_crs(config.CRS_WGS84, config.CRS_METRIC, always_xy=True)
    orig_x, orig_y = tf.transform(config.BASLANGIC_NOKTASI["lon"], config.BASLANGIC_NOKTASI["lat"])
    dest_x, dest_y = tf.transform(config.VARIS_NOKTASI["lon"], config.VARIS_NOKTASI["lat"])

    baslangic_dugum = ox.distance.nearest_nodes(G_proj, orig_x, orig_y)
    varis_dugum = ox.distance.nearest_nodes(G_proj, dest_x, dest_y)

    logger.info(
        "Ağ Analizi (Dijkstra) başlıyor: %s (düğüm=%s) -> %s (düğüm=%s)",
        config.BASLANGIC_NOKTASI["ad"],
        baslangic_dugum,
        config.VARIS_NOKTASI["ad"],
        varis_dugum,
    )

    # 1. Normal Navigasyon (En Kısa Mesafe - erişilebilirlik kısıtı olmadan)
    _, normal_kenarlar, _ = dijkstra_en_uygun_yol(
        G_proj,
        baslangic_dugum,
        varis_dugum,
        agirlik_alani="uzunluk_m",
        sadece_erisilebilir=False,
    )
    normal_ozet, normal_seg_gdf = _guzergah_ozeti_cikar(
        G_proj, nodes_gdf, normal_kenarlar, "Normal En Kısa Güzergâh"
    )

    # 2. Erişilebilir Güzergâh (Merdiven/erişilemez yollar çıkarılmış, erişim maliyeti odaklı)
    _, erisilebilir_kenarlar, _ = dijkstra_en_uygun_yol(
        G_proj,
        baslangic_dugum,
        varis_dugum,
        agirlik_alani="erisim_maliyeti",
        sadece_erisilebilir=True,
    )
    erisilebilir_ozet, erisilebilir_seg_gdf = _guzergah_ozeti_cikar(
        G_proj, nodes_gdf, erisilebilir_kenarlar, "Erişilebilir Güzergâh"
    )

    # Birleştirilmiş tek çizgi katmanları (QGIS'te kolay gösterim için)
    baslangic_varis_gdf = gpd.GeoDataFrame(
        [
            {
                "rol": "Başlangıç",
                "ad": config.BASLANGIC_NOKTASI["ad"],
                "aciklama": config.BASLANGIC_NOKTASI["aciklama"],
                "geometry": Point(orig_x, orig_y),
            },
            {
                "rol": "Varış",
                "ad": config.VARIS_NOKTASI["ad"],
                "aciklama": config.VARIS_NOKTASI["aciklama"],
                "geometry": Point(dest_x, dest_y),
            },
        ],
        geometry="geometry",
        crs=config.CRS_METRIC,
    )

    logger.info(
        "Normal En Kısa Yol: %.2f km | Erişilemez kesim: %d | Rampa kapsama: %%%.1f",
        normal_ozet["toplam_mesafe_km"],
        normal_ozet["erisilemez_segment_sayisi"],
        normal_ozet["rampa_kapsama_yuzde"],
    )
    logger.info(
        "Erişilebilir Güzergâh: %.2f km | Erişilemez kesim: %d | Rampa kapsama: %%%.1f | Toplam maliyet: %.1f",
        erisilebilir_ozet["toplam_mesafe_km"],
        erisilebilir_ozet["erisilemez_segment_sayisi"],
        erisilebilir_ozet["rampa_kapsama_yuzde"],
        erisilebilir_ozet["toplam_erisim_maliyeti"],
    )

    return {
        **analiz_paketi,
        "baslangic_dugum": baslangic_dugum,
        "varis_dugum": varis_dugum,
        "baslangic_varis_gdf": baslangic_varis_gdf,
        "normal_ozet": normal_ozet,
        "normal_seg_gdf": normal_seg_gdf,
        "erisilebilir_ozet": erisilebilir_ozet,
        "erisilebilir_seg_gdf": erisilebilir_seg_gdf,
    }
