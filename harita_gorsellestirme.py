"""5. Aşama: Sonuç Modülü (İnteraktif Folium Haritası, Statik CBS Haritası ve Karşılaştırma Raporu)."""

from __future__ import annotations

import json
import logging

import folium
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from matplotlib.gridspec import GridSpec
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Patch

import config

logger = logging.getLogger(__name__)


def _interaktif_harita_olustur(sonuc_paketi: dict) -> None:
    """Karabük Merkez -> Safranbolu güzergâhlarını gösteren etkileşimli Folium haritasını üretir."""
    normal_wgs = sonuc_paketi["normal_seg_gdf"].to_crs(config.CRS_WGS84)
    erisilebilir_wgs = sonuc_paketi["erisilebilir_seg_gdf"].to_crs(config.CRS_WGS84)
    engeller_nokta_wgs = sonuc_paketi["saha_engeller_gdf"].to_crs(config.CRS_WGS84)
    edges_wgs = sonuc_paketi["edges_gdf"].to_crs(config.CRS_WGS84)

    center_lat = (config.BASLANGIC_NOKTASI["lat"] + config.VARIS_NOKTASI["lat"]) / 2.0
    center_lon = (config.BASLANGIC_NOKTASI["lon"] + config.VARIS_NOKTASI["lon"]) / 2.0

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=13,
        tiles="OpenStreetMap",
        control_scale=True,
    )
    folium.TileLayer(
        tiles="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        attr="OpenTopoMap (CC-BY-SA)",
        name="Topografik Harita (OpenTopoMap)",
    ).add_to(m)

    # 1. Yol Ağı Erişilebilirlik Katmanı (Merdiven / Erişilemez ve Yüksek Erişilebilirlik kesimleri)
    yol_katmani = folium.FeatureGroup(name="Yol Ağı (Merdiven ve Dik Kesimler)", show=True)
    erisilemez_edges = edges_wgs[~edges_wgs["erisilebilir"]]
    for _, row in erisilemez_edges.iterrows():
        coords = [(y, x) for x, y in row.geometry.coords]
        folium.PolyLine(
            coords,
            color="#991b1b",
            weight=3.0,
            opacity=0.75,
            tooltip=f"Erişilemez: {row['gecilmez_neden']} | Eğim: %{row['egim_yuzde']}",
        ).add_to(yol_katmani)
    yol_katmani.add_to(m)

    # 2. Engel ve Merdiven Noktaları
    engel_katmani = folium.FeatureGroup(name="Engeller ve Merdivenler", show=True)
    for _, row in engeller_nokta_wgs.iterrows():
        gecilebilir = bool(row.get("gecilebilir_mi", False))
        renk = "#f59e0b" if gecilebilir else "#dc2626"
        popup_html = (
            f"<b>{row.get('engel_turu', 'Engel')}</b><br>"
            f"Kaynak: {row.get('kaynak', '-')}<br>"
            f"{row.get('aciklama', '')}"
        )
        folium.CircleMarker(
            location=[row.geometry.y, row.geometry.x],
            radius=5,
            color=renk,
            fill=True,
            fill_color=renk,
            fill_opacity=0.9,
            popup=folium.Popup(popup_html, max_width=280),
            tooltip=str(row.get("engel_turu", "Engel")),
        ).add_to(engel_katmani)
    engel_katmani.add_to(m)

    # 3. Normal En Kısa Güzergâh (Klasik Navigasyon)
    normal_katmani = folium.FeatureGroup(name="Normal En Kısa Güzergâh (Mesafe Odaklı)", show=True)
    for _, row in normal_wgs.iterrows():
        coords = [(y, x) for x, y in row.geometry.coords]
        durum_etiketi = "ERİŞİLEMEZ" if not row["erisilebilir"] else "Geçilebilir"
        folium.PolyLine(
            coords,
            color="#dc2626",
            weight=4.5,
            dash_array="8, 6",
            opacity=0.88,
            tooltip=(
                f"[Normal Yol] {row['yol_adi']} | {row['uzunluk_m']} m | "
                f"Eğim: %{row['egim_yuzde']} | Rampa: {'Var' if row['rampa_var'] else 'Yok'} | {durum_etiketi}"
            ),
        ).add_to(normal_katmani)
    normal_katmani.add_to(m)

    # 4. Erişilebilir Güzergâh (CBS + Dijkstra)
    erisilebilir_katmani = folium.FeatureGroup(name="Erişilebilir Güzergâh (Tekerlekli Sandalye)", show=True)
    for _, row in erisilebilir_wgs.iterrows():
        coords = [(y, x) for x, y in row.geometry.coords]
        folium.PolyLine(
            coords,
            color="#059669",
            weight=6.0,
            opacity=0.92,
            tooltip=(
                f"[Erişilebilir Yol] {row['yol_adi']} | {row['uzunluk_m']} m | "
                f"Eğim: %{row['egim_yuzde']} | Kaldırım: {row['kaldirim_genisligi_m']} m | "
                f"Rampa: {'Var' if row['rampa_var'] else 'Yok'} | Zemin: {row['zemin_kalitesi']}"
            ),
        ).add_to(erisilebilir_katmani)
    erisilebilir_katmani.add_to(m)

    # 5. Başlangıç ve Varış İşaretçileri
    folium.Marker(
        location=[config.BASLANGIC_NOKTASI["lat"], config.BASLANGIC_NOKTASI["lon"]],
        popup=f"<b>Başlangıç:</b> {config.BASLANGIC_NOKTASI['ad']}",
        tooltip="Başlangıç: Karabük Merkez",
        icon=folium.Icon(color="blue", icon="play", prefix="fa"),
    ).add_to(m)

    folium.Marker(
        location=[config.VARIS_NOKTASI["lat"], config.VARIS_NOKTASI["lon"]],
        popup=f"<b>Varış:</b> {config.VARIS_NOKTASI['ad']}",
        tooltip="Varış: Safranbolu",
        icon=folium.Icon(color="green", icon="flag-checkered", prefix="fa"),
    ).add_to(m)

    # Özet Karşılaştırma Paneli
    n_ozet = sonuc_paketi["normal_ozet"]
    e_ozet = sonuc_paketi["erisilebilir_ozet"]
    panel_html = f"""
    <div style="position: fixed; top: 18px; left: 54px; z-index: 9999; background: rgba(255,255,255,0.96);
                padding: 14px 16px; border-radius: 10px; box-shadow: 0 4px 16px rgba(15,23,42,0.20);
                border: 1px solid #cbd5e1; font-family: 'Segoe UI', Arial, sans-serif; font-size: 12px; width: 390px;">
      <div style="font-weight: 700; font-size: 14px; margin-bottom: 8px; color: #0f172a;">
        Karabük Merkez → Safranbolu Güzergâh Karşılaştırması
      </div>
      <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
        <thead>
          <tr style="background: #f1f5f9; color: #334155; text-align: left;">
            <th style="padding: 5px 6px;">Kriter</th>
            <th style="padding: 5px 6px; color: #dc2626;">Normal</th>
            <th style="padding: 5px 6px; color: #059669;">Erişilebilir</th>
          </tr>
        </thead>
        <tbody>
          <tr style="border-bottom: 1px solid #e2e8f0;"><td style="padding: 4px 6px;">Mesafe</td><td style="padding: 4px 6px;">{n_ozet['toplam_mesafe_km']} km</td><td style="padding: 4px 6px;"><b>{e_ozet['toplam_mesafe_km']} km</b></td></tr>
          <tr style="border-bottom: 1px solid #e2e8f0;"><td style="padding: 4px 6px;">Ortalama Eğim</td><td style="padding: 4px 6px;">%{n_ozet['ortalama_egim_yuzde']}</td><td style="padding: 4px 6px;"><b>%{e_ozet['ortalama_egim_yuzde']}</b></td></tr>
          <tr style="border-bottom: 1px solid #e2e8f0;"><td style="padding: 4px 6px;">Maksimum Eğim</td><td style="padding: 4px 6px; color:#dc2626;"><b>%{n_ozet['maksimum_egim_yuzde']}</b></td><td style="padding: 4px 6px; color:#059669;"><b>%{e_ozet['maksimum_egim_yuzde']}</b></td></tr>
          <tr style="border-bottom: 1px solid #e2e8f0;"><td style="padding: 4px 6px;">Rampa Kapsama</td><td style="padding: 4px 6px;">%{n_ozet['rampa_kapsama_yuzde']}</td><td style="padding: 4px 6px; color:#059669;"><b>%{e_ozet['rampa_kapsama_yuzde']}</b></td></tr>
          <tr style="border-bottom: 1px solid #e2e8f0;"><td style="padding: 4px 6px;">Merdiven / Engel</td><td style="padding: 4px 6px; color:#dc2626;"><b>{n_ozet['merdiven_segment_sayisi']} / {n_ozet['erisilemez_segment_sayisi']}</b></td><td style="padding: 4px 6px; color:#059669;"><b>{e_ozet['merdiven_segment_sayisi']} / {e_ozet['erisilemez_segment_sayisi']}</b></td></tr>
          <tr><td style="padding: 4px 6px;">Erişim Maliyeti</td><td style="padding: 4px 6px; color:#dc2626;"><b>Geçilemez</b></td><td style="padding: 4px 6px;"><b>{e_ozet['toplam_erisim_maliyeti']}</b></td></tr>
        </tbody>
      </table>
    </div>
    """
    m.get_root().html.add_child(folium.Element(panel_html))
    folium.LayerControl(collapsed=False).add_to(m)

    m.save(str(config.INTERACTIVE_MAP_FILE))
    logger.info("İnteraktif Folium haritası kaydedildi: %s", config.INTERACTIVE_MAP_FILE)


def _zemin_ozeti_metni(zemin_dagilimi: dict) -> str:
    """Zemin türlerini iki satırlık kısa Türkçe özet olarak biçimlendirir."""
    etiketler = {
        "asphalt": "Asfalt",
        "paving_stones": "Parke",
        "sett": "Arnavut Taşı",
        "concrete": "Beton",
        "gravel": "Çakıl",
        "unpaved": "Toprak",
    }
    toplam = sum(zemin_dagilimi.values()) or 1.0
    parcalar = []
    for k, v in list(zemin_dagilimi.items())[:2]:
        ad = etiketler.get(k, k)
        parcalar.append(f"{ad} %{v / toplam * 100:.0f}")
    return "\n".join(parcalar)


def _statik_harita_olustur(sonuc_paketi: dict, ekranda_goster: bool = True) -> None:
    """Copernicus DEM Slope altlığı üzerinde harita ve yanında güzergâh karşılaştırma paneli üretir."""
    edges_gdf: gpd.GeoDataFrame = sonuc_paketi["edges_gdf"]
    normal_gdf: gpd.GeoDataFrame = sonuc_paketi["normal_seg_gdf"]
    erisilebilir_gdf: gpd.GeoDataFrame = sonuc_paketi["erisilebilir_seg_gdf"]
    baslangic_varis_gdf: gpd.GeoDataFrame = sonuc_paketi["baslangic_varis_gdf"]
    engeller_nokta = sonuc_paketi["saha_engeller_gdf"].to_crs(config.CRS_METRIC)

    with rasterio.open(sonuc_paketi["slope_pct_path"]) as src:
        slope_arr = src.read(1)
        bounds = src.bounds

    fig = plt.figure(figsize=(16.5, 9.2), dpi=135, facecolor="#f8fafc")
    if fig.canvas.manager is not None:
        fig.canvas.manager.set_window_title(
            "Engelli Bireyler İçin CBS Tabanlı Erişilebilir Güzergâh Analizi"
        )

    gs = GridSpec(1, 2, figure=fig, width_ratios=[1.58, 1.0], wspace=0.08, left=0.06, right=0.98, top=0.90, bottom=0.07)
    ax = fig.add_subplot(gs[0, 0])
    ax_info = fig.add_subplot(gs[0, 1])

    extent = [bounds.left, bounds.right, bounds.bottom, bounds.top]
    im = ax.imshow(
        np.clip(slope_arr, 0, 50),
        extent=extent,
        origin="upper",
        cmap="YlOrBr",
        alpha=0.45,
    )
    cbar = fig.colorbar(im, ax=ax, shrink=0.72, pad=0.02)
    cbar.set_label("Arazi Eğimi - Slope (%)", fontsize=9.5)

    # Tüm yol ağı
    edges_gdf.plot(ax=ax, color="#64748b", linewidth=0.5, alpha=0.45)
    # Erişilemez yol kesimleri
    edges_gdf[~edges_gdf["erisilebilir"]].plot(ax=ax, color="#991b1b", linewidth=1.3, alpha=0.8)

    # Normal en kısa yol ve Erişilebilir güzergâh
    normal_gdf.plot(ax=ax, color="#dc2626", linewidth=2.6, linestyle="--", zorder=4)
    erisilebilir_gdf.plot(ax=ax, color="#059669", linewidth=3.4, zorder=5)

    # Engeller (merdiven ve dar/rampasız kritik noktalar)
    gecilmez_noktalar = engeller_nokta[~engeller_nokta["gecilebilir_mi"]]
    if not gecilmez_noktalar.empty:
        gecilmez_noktalar.plot(ax=ax, color="#b91c1c", marker="x", markersize=55, linewidth=1.8, zorder=6)

    # Başlangıç ve Varış noktaları
    baslangic_varis_gdf.iloc[[0]].plot(ax=ax, color="#2563eb", edgecolor="white", markersize=140, zorder=7)
    baslangic_varis_gdf.iloc[[1]].plot(ax=ax, color="#047857", edgecolor="white", markersize=140, zorder=7)

    for _, pt in baslangic_varis_gdf.iterrows():
        ax.annotate(
            pt["ad"],
            xy=(pt.geometry.x, pt.geometry.y),
            xytext=(8, 8),
            textcoords="offset points",
            fontsize=10,
            fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#334155", alpha=0.92),
            zorder=8,
        )

    xmin, ymin, xmax, ymax = edges_gdf.total_bounds
    ax.set_xlim(xmin - 300, xmax + 300)
    ax.set_ylim(ymin - 300, ymax + 300)
    ax.set_title(
        "Karabük Merkez – Safranbolu Erişilebilir Güzergâh Haritası",
        fontsize=12.5,
        fontweight="bold",
        color="#0f172a",
        pad=10,
    )
    ax.set_xlabel("Doğu Koordinatı (UTM 36N - metre)", fontsize=9)
    ax.set_ylabel("Kuzey Koordinatı (UTM 36N - metre)", fontsize=9)
    ax.ticklabel_format(style="plain", useOffset=False)
    ax.tick_params(axis="both", labelsize=8)

    n_ozet = sonuc_paketi["normal_ozet"]
    e_ozet = sonuc_paketi["erisilebilir_ozet"]
    lejand_ogeleri = [
        Line2D([0], [0], color="#059669", lw=3.4, label=f"Erişilebilir Güzergâh ({e_ozet['toplam_mesafe_km']} km)"),
        Line2D([0], [0], color="#dc2626", lw=2.6, ls="--", label=f"Normal En Kısa Yol ({n_ozet['toplam_mesafe_km']} km)"),
        Line2D([0], [0], color="#991b1b", lw=1.5, label="Erişilemez Kesim (Merdiven / >%12 Eğim)"),
        Line2D([0], [0], marker="x", color="#b91c1c", ls="None", markersize=8, label="Merdiven / Geçilmez Engel"),
        Patch(facecolor="#d97706", alpha=0.45, label="Copernicus DEM Eğim (Slope) Katmanı"),
    ]
    ax.legend(handles=lejand_ogeleri, loc="lower right", fontsize=8.2, framealpha=0.94)

    # Sağ Panel: Güzergâh Karşılaştırma ve CBS Analiz Bilgileri
    ax_info.set_xlim(0, 1)
    ax_info.set_ylim(0, 1)
    ax_info.axis("off")

    kart = FancyBboxPatch(
        (0.01, 0.01),
        0.98,
        0.98,
        boxstyle="round,pad=0.015,rounding_size=0.025",
        facecolor="white",
        edgecolor="#cbd5e1",
        linewidth=1.3,
        zorder=0,
    )
    ax_info.add_patch(kart)

    ax_info.text(0.50, 0.945, "GÜZERGÂH KARŞILAŞTIRMA ANALİZİ", ha="center", va="top", fontsize=12, fontweight="bold", color="#0f172a", zorder=4)
    ax_info.text(0.50, 0.905, "Karabük Merkez  →  Safranbolu (Tekerlekli Sandalye)", ha="center", va="top", fontsize=9.5, color="#475569", zorder=4)

    # Tablo verisi
    tablo_satirlari = [
        ["Kriter", "Normal En Kısa", "Erişilebilir"],
        ["Toplam Mesafe", f"{n_ozet['toplam_mesafe_km']} km", f"{e_ozet['toplam_mesafe_km']} km"],
        ["Ortalama Eğim", f"%{n_ozet['ortalama_egim_yuzde']}", f"%{e_ozet['ortalama_egim_yuzde']}"],
        ["Maksimum Eğim", f"%{n_ozet['maksimum_egim_yuzde']}", f"%{e_ozet['maksimum_egim_yuzde']}"],
        ["Toplam Tırmanış", f"{n_ozet['toplam_tirmanis_m']} m", f"{e_ozet['toplam_tirmanis_m']} m"],
        ["Rampa Kapsama", f"%{n_ozet['rampa_kapsama_yuzde']}", f"%{e_ozet['rampa_kapsama_yuzde']}"],
        ["Merdivenli Kesim", f"{n_ozet['merdiven_segment_sayisi']} adet", f"{e_ozet['merdiven_segment_sayisi']} adet"],
        ["Erişilemez Kesim", f"{n_ozet['erisilemez_segment_sayisi']} adet", f"{e_ozet['erisilemez_segment_sayisi']} adet"],
        ["Ana Zemin", _zemin_ozeti_metni(n_ozet["zemin_dagilimi_m"]), _zemin_ozeti_metni(e_ozet["zemin_dagilimi_m"])],
        ["Erişim Maliyeti", "Geçilemez", f"{e_ozet['toplam_erisim_maliyeti']}"],
    ]

    tablo = ax_info.table(
        cellText=tablo_satirlari[1:],
        colLabels=tablo_satirlari[0],
        loc="upper center",
        bbox=[0.04, 0.395, 0.92, 0.48],
        cellLoc="center",
        colWidths=[0.34, 0.33, 0.33],
    )
    tablo.set_zorder(5)
    tablo.auto_set_font_size(False)
    tablo.set_fontsize(8.6)

    for (r, c), cell in tablo.get_celld().items():
        cell.set_zorder(5)
        cell.set_edgecolor("#e2e8f0")
        cell.set_linewidth(0.8)
        if r == 0:
            cell.set_facecolor("#0f172a")
            cell.set_text_props(color="white", fontweight="bold")
        else:
            cell.set_facecolor("#f8fafc" if r % 2 == 0 else "white")
            if c == 0:
                cell.set_text_props(ha="left", fontweight="bold", color="#334155")
            elif c == 1 and r in (3, 6, 7, 9):
                cell.set_text_props(color="#b91c1c", fontweight="bold")
            elif c == 2 and r in (3, 5, 6, 7, 9):
                cell.set_text_props(color="#047857", fontweight="bold")

    # Ağ ve Veri Özeti Kutusu
    toplam_seg = len(edges_gdf)
    erisilebilir_seg = int(edges_gdf["erisilebilir"].sum())
    cikarilan_seg = toplam_seg - erisilebilir_seg
    merdiven_say = int(edges_gdf["merdiven_var"].sum())

    ozet_kutu = FancyBboxPatch(
        (0.04, 0.160),
        0.92,
        0.210,
        boxstyle="round,pad=0.0,rounding_size=0.02",
        facecolor="#f1f5f9",
        edgecolor="#cbd5e1",
        linewidth=0.9,
        zorder=2,
    )
    ax_info.add_patch(ozet_kutu)
    ax_info.text(0.06, 0.352, "CBS Veri ve Ağ Analizi Özeti", fontsize=9.4, fontweight="bold", color="#0f172a", va="top", zorder=4)
    ax_info.text(
        0.06,
        0.312,
        (
            f"• Yol Ağı (OpenStreetMap + Saha): {toplam_seg:,} kesim\n"
            f"• Analize Dahil / Çıkarılan: {erisilebilir_seg:,} geçilebilir / {cikarilan_seg:,} erişilemez ({merdiven_say} merdiven)\n"
            f"• Yükseklik & Eğim: Copernicus DEM 30m (Slope medyan %{float(np.nanmedian(slope_arr)):.2f})\n"
            f"• Kriterler: Eğim, Kaldırım Genişliği, Rampa, Zemin, Merdiven\n"
            f"• Güzergâh Algoritması: Dijkstra (Maliyet Ağırlıklı Ağ Analizi)"
        ),
        fontsize=8.0,
        color="#334155",
        va="top",
        linespacing=1.45,
        zorder=4,
    )

    # Sonuç Yorumu Kutusu
    sonuc_kutu = FancyBboxPatch(
        (0.04, 0.030),
        0.92,
        0.108,
        boxstyle="round,pad=0.0,rounding_size=0.02",
        facecolor="#ecfdf5",
        edgecolor="#6ee7b7",
        linewidth=1.0,
        zorder=2,
    )
    ax_info.add_patch(sonuc_kutu)
    mesafe_fark = round(e_ozet["toplam_mesafe_km"] - n_ozet["toplam_mesafe_km"], 2)
    ax_info.text(
        0.06,
        0.118,
        (
            f"Değerlendirme: Normal rota {mesafe_fark} km daha kısa olsa da {n_ozet['merdiven_segment_sayisi']} merdiven ve\n"
            f"%{n_ozet['maksimum_egim_yuzde']} eğimli {n_ozet['erisilemez_segment_sayisi']} erişilemez kesim içerir. Sistem daha güvenli, %{e_ozet['rampa_kapsama_yuzde']}\n"
            f"rampa kapsamalı ve engelsiz alternatifi seçmiştir."
        ),
        fontsize=8.1,
        color="#065f46",
        fontweight="bold",
        va="top",
        linespacing=1.42,
        zorder=4,
    )

    fig.suptitle(
        "Engelli Bireyler İçin CBS Tabanlı Erişilebilir Güzergâh Belirleme Sistemi",
        fontsize=14,
        fontweight="bold",
        color="#0f172a",
        y=0.97,
    )

    fig.savefig(config.STATIC_MAP_FILE, dpi=180)
    logger.info("Statik CBS haritası kaydedildi: %s", config.STATIC_MAP_FILE)
    if ekranda_goster:
        plt.show()
    else:
        plt.close(fig)


def sonuclari_uret(sonuc_paketi: dict, ekranda_goster: bool = True) -> dict:
    """Haritaları ve JSON karşılaştırma raporunu oluşturur."""
    _interaktif_harita_olustur(sonuc_paketi)
    _statik_harita_olustur(sonuc_paketi, ekranda_goster=ekranda_goster)

    rapor = {
        "proje": "Engelli Bireyler İçin CBS Tabanlı Erişilebilir Güzergâh Belirleme Sistemi",
        "baslangic": config.BASLANGIC_NOKTASI,
        "varis": config.VARIS_NOKTASI,
        "veri_kaynaklari": {
            "yol_agi": "OpenStreetMap (Overpass API / OSMnx)",
            "yukseklik_dem": "Copernicus DEM 30m (Copernicus_DSM_COG_10_N41_00_E032_00_DEM)",
            "yerel_tamamlama": str(config.SAHA_GOZLEMLERI_CSV.name),
        },
        "ag_istatistikleri": {
            "toplam_yol_segmenti": int(len(sonuc_paketi["edges_gdf"])),
            "erisilebilir_yol_segmenti": int(sonuc_paketi["edges_gdf"]["erisilebilir"].sum()),
            "analizden_cikarilan_segment": int((~sonuc_paketi["edges_gdf"]["erisilebilir"]).sum()),
            "merdiven_sayisi": int(sonuc_paketi["edges_gdf"]["merdiven_var"].sum()),
        },
        "normal_en_kisa_guzergah": sonuc_paketi["normal_ozet"],
        "erisilebilir_guzergah": sonuc_paketi["erisilebilir_ozet"],
        "ciktilar": {
            "qgis_projesi": str(sonuc_paketi["qgis_project_path"]),
            "geopackage": str(sonuc_paketi["gpkg_path"]),
            "slope_raster_yuzde": str(sonuc_paketi["slope_pct_path"]),
            "interaktif_harita": str(config.INTERACTIVE_MAP_FILE),
            "statik_harita": str(config.STATIC_MAP_FILE),
        },
    }

    with open(config.REPORT_JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(rapor, f, ensure_ascii=False, indent=2)

    logger.info("Analiz raporu kaydedildi: %s", config.REPORT_JSON_FILE)
    return {**sonuc_paketi, "rapor": rapor}
