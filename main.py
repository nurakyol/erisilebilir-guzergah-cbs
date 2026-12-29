"""Engelli Bireyler İçin CBS Tabanlı Erişilebilir Güzergâh Belirleme Sistemi - Ana Çalıştırıcı."""

from __future__ import annotations

import argparse
import logging
import sys

from ag_analizi import guzergahlari_hesapla
from cbs_katmanlari import cbs_katmanlarini_aktar
from erisilebilirlik_analizi import erisilebilirlik_analizi_calistir
from harita_gorsellestirme import sonuclari_uret
from veri_toplama import verileri_topla


def log_ayarla() -> None:
    """Konsol loglama biçimini yapılandırır."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )


def main(force_download: bool = False, ekranda_goster: bool = True) -> dict:
    """Projenin 5 aşamasını sırasıyla yürütür."""
    log_ayarla()
    logger = logging.getLogger("main")

    logger.info("=== 1. AŞAMA: VERİ TOPLAMA (OSM + Copernicus DEM + Saha Çalışması) ===")
    veri_paketi = verileri_topla(force_download=force_download)

    logger.info("=== 3. AŞAMA: ERİŞİLEBİLİRLİK ANALİZİ (Slope + Maliyet Modeli) ===")
    analiz_paketi = erisilebilirlik_analizi_calistir(veri_paketi)

    logger.info("=== 4. AŞAMA: AĞ ANALİZİ VE DİJKSTRA GÜZERGÂH BELİRLEME ===")
    guzergah_paketi = guzergahlari_hesapla(analiz_paketi)

    logger.info("=== 2. AŞAMA: CBS ORTAMINA AKTARMA (GeoPackage + QGIS Projesi) ===")
    cbs_paketi = cbs_katmanlarini_aktar(guzergah_paketi)

    logger.info("=== 5. AŞAMA: SONUÇ HARİTALARI VE RAPORLAMA ===")
    sonuc = sonuclari_uret(cbs_paketi, ekranda_goster=ekranda_goster)

    n = sonuc["normal_ozet"]
    e = sonuc["erisilebilir_ozet"]
    print("\n" + "=" * 72)
    print("KARABÜK MERKEZ -> SAFRANBOLU ERİŞİLEBİLİR GÜZERGÂH KARŞILAŞTIRMASI")
    print("=" * 72)
    print(f"{'Kriter':<35} | {'Normal En Kısa':<16} | {'Erişilebilir':<16}")
    print("-" * 72)
    print(f"{'Toplam Mesafe (km)':<35} | {n['toplam_mesafe_km']:<16} | {e['toplam_mesafe_km']:<16}")
    print(f"{'Ortalama Eğim (%)':<35} | {n['ortalama_egim_yuzde']:<16} | {e['ortalama_egim_yuzde']:<16}")
    print(f"{'Maksimum Eğim (%)':<35} | {n['maksimum_egim_yuzde']:<16} | {e['maksimum_egim_yuzde']:<16}")
    print(f"{'Rampa Kapsama Oranı (%)':<35} | {n['rampa_kapsama_yuzde']:<16} | {e['rampa_kapsama_yuzde']:<16}")
    print(f"{'Merdivenli Kesim Sayısı':<35} | {n['merdiven_segment_sayisi']:<16} | {e['merdiven_segment_sayisi']:<16}")
    print(f"{'Erişilemez Kesim Sayısı':<35} | {n['erisilemez_segment_sayisi']:<16} | {e['erisilemez_segment_sayisi']:<16}")
    print(f"{'Toplam Erişilebilirlik Maliyeti':<35} | {'Geçilemez':<16} | {e['toplam_erisim_maliyeti']:<16}")
    print("=" * 72)
    print(f"QGIS Projesi      : {sonuc['qgis_project_path']}")
    print(f"GeoPackage (CBS)  : {sonuc['gpkg_path']}")
    print(f"İnteraktif Harita : {sonuc['rapor']['ciktilar']['interaktif_harita']}")
    print(f"Statik Harita     : {sonuc['rapor']['ciktilar']['statik_harita']}")
    print("=" * 72)

    return sonuc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Engelli Bireyler İçin CBS Tabanlı Erişilebilir Güzergâh Sistemi")
    parser.add_argument(
        "--yeniden-indir",
        action="store_true",
        help="OpenStreetMap ve Copernicus DEM verilerini önbelleği yoksayarak yeniden indirir.",
    )
    parser.add_argument(
        "--ekran-gosterme",
        action="store_true",
        help="Harita penceresini ekranda açmadan yalnızca dosyaları üretir.",
    )
    args = parser.parse_args()
    main(force_download=args.yeniden_indir, ekranda_goster=not args.ekran_gosterme)
