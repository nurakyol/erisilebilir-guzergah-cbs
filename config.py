"""Proje yapılandırma sabitleri ve erişilebilirlik analizi parametreleri."""

from pathlib import Path

# Dizinler
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
OUTPUT_DIR = BASE_DIR / "output"
QGIS_OUTPUT_DIR = OUTPUT_DIR / "qgis"

for _d in (RAW_DATA_DIR, PROCESSED_DATA_DIR, OUTPUT_DIR, QGIS_OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Koordinat Referans Sistemleri (CRS)
CRS_WGS84 = "EPSG:4326"
CRS_METRIC = "EPSG:32636"  # WGS 84 / UTM Zone 36N (Karabük - Safranbolu için metrik CRS)

# Çalışma Alanı (Karabük Merkez - Safranbolu Koridoru)
# (min_lon, min_lat, max_lon, max_lat)
STUDY_BBOX_WGS84 = (32.600, 41.185, 32.710, 41.260)
DEM_BBOX_WGS84 = (32.585, 41.175, 32.725, 41.270)  # Kenar etkisini önlemek için tamponlu

# Başlangıç ve Varış Noktaları (WGS84: enlem, boylam)
BASLANGIC_NOKTASI = {
    "ad": "Karabük Merkez",
    "aciklama": "Karabük Merkez Başlangıç Noktası",
    "lat": 41.1955402,
    "lon": 32.6231154,
}
VARIS_NOKTASI = {
    "ad": "Safranbolu",
    "aciklama": "Safranbolu Varış Noktası",
    "lat": 41.2456658,
    "lon": 32.6929575,
}

# Copernicus DEM 30m (Copernicus Global Digital Elevation Model - AWS Open Data COG)
COPERNICUS_DEM_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_N41_00_E032_00_DEM/"
    "Copernicus_DSM_COG_10_N41_00_E032_00_DEM.tif"
)
DEM_PIXEL_SIZE_M = 30.0

# Dosya Yolları
OSM_GRAPH_FILE = RAW_DATA_DIR / "karabuk_safranbolu_osm.graphml"
OSM_FEATURES_FILE = RAW_DATA_DIR / "karabuk_safranbolu_osm_engeller.gpkg"
DEM_WGS84_FILE = RAW_DATA_DIR / "copernicus_dem_wgs84.tif"
DEM_UTM_FILE = RAW_DATA_DIR / "copernicus_dem_utm.tif"
SLOPE_PCT_FILE = QGIS_OUTPUT_DIR / "egim_slope_yuzde.tif"
SLOPE_DEG_FILE = QGIS_OUTPUT_DIR / "egim_slope_derece.tif"
SAHA_GOZLEMLERI_CSV = RAW_DATA_DIR / "saha_calismasi_verileri.csv"
SAHA_ENGELLERI_GEOJSON = RAW_DATA_DIR / "saha_engelleri.geojson"

GPKG_OUTPUT_FILE = QGIS_OUTPUT_DIR / "karabuk_safranbolu_cbs.gpkg"
QGIS_PROJECT_FILE = QGIS_OUTPUT_DIR / "erisilebilir_guzergah.qgs"

INTERACTIVE_MAP_FILE = OUTPUT_DIR / "karabuk_safranbolu_erisilebilir_harita.html"
STATIC_MAP_FILE = OUTPUT_DIR / "karabuk_safranbolu_guzergah_haritasi.png"
REPORT_JSON_FILE = OUTPUT_DIR / "analiz_raporu.json"

# ---------------------------------------------------------------------------
# Erişilebilirlik Analizi Kriter Eşikleri ve Maliyet Katsayıları (Tekerlekli Sandalye)
# ---------------------------------------------------------------------------
# Maksimum geçilebilir eğim (%) - üzerindeki dik yokuşlar erişilemez kabul edilir
MAX_GECILEBILIR_EGIM_YUZDE = 12.0
# Minimum geçilebilir kaldırım genişliği (metre)
MIN_KALDIRIM_GENISLIGI_M = 0.85

# Zemin kalitesi maliyet cezaları (0.0 = ideal, yüksek = zorlu/sarsıntılı)
ZEMIN_MALIYET_CEZALARI = {
    "asphalt": 0.00,
    "concrete": 0.00,
    "concrete:plates": 0.08,
    "paved": 0.05,
    "paving_stones": 0.12,
    "compacted": 0.35,
    "fine_gravel": 0.55,
    "sett": 0.70,          # Arnavut kaldırımı / tarihi taş zemin
    "cobblestone": 0.85,
    "gravel": 1.10,
    "unpaved": 1.35,
    "dirt": 1.50,
    "earth": 1.50,
    "mud": 2.20,
    "bilinmiyor": 0.25,
}
