# Engelli Bireyler İçin CBS Tabanlı Erişilebilir Güzergâh Belirleme Sistemi

Karabük Merkez'den Safranbolu'ya gitmek isteyen tekerlekli sandalye kullanıcıları için Coğrafi Bilgi Sistemleri (CBS) tabanlı, fiziksel koşullara uygun ve güvenli güzergâh belirleyen Python sistemi.

![Karabük Merkez - Safranbolu Erişilebilir Güzergâh Haritası](output/karabuk_safranbolu_guzergah_haritasi.png)

## Karabük Merkez → Safranbolu Güzergâh Karşılaştırması

| Kriter | Normal En Kısa Güzergâh | Erişilebilir Güzergâh |
| :--- | :---: | :---: |
| **Toplam Mesafe** | `9.2 km` | `12.1 km` |
| **Ortalama Eğim** | `%3.87` | `%4.22` |
| **Maksimum Eğim** | `%35.0` | `%11.35` |
| **Toplam Tırmanış** | `275.5 m` | `345.1 m` |
| **Rampa Kapsama Oranı** | `%58.9` | `%91.9` |
| **Merdivenli Kesim** | `1 adet` | `0 adet` |
| **Erişilemez Kesim** | `6 adet` | `0 adet` |
| **Erişilebilirlik Maliyeti** | Geçilemez | `22448.8` |

## Proje Aşamaları ve Kullanılan Yöntemler

1. **Veri Toplama ([veri_toplama.py](veri_toplama.py))**
   - **OpenStreetMap:** Overpass API / `osmnx` ile Karabük–Safranbolu yürünebilir yol ağı (`10.224` kesim), merdiven (`highway=steps`), zemin (`surface`), eğim (`incline`), kaldırım ve rampa/bordür etiketleri çekilir.
   - **Copernicus DEM (30m):** AWS Open Data COG üzerinden sayısal yükseklik modeli indirilir ve `EPSG:32636` (UTM 36N) metrik sistemine projeksiyonlanır.
   - **Saha Çalışması ve Belediye Verisi:** Eksik kaldırım genişliği, rampa, zemin ve engel gözlemleri [data/raw/saha_calismasi_verileri.csv](data/raw/saha_calismasi_verileri.csv) ve [data/raw/saha_engelleri.geojson](data/raw/saha_engelleri.geojson) ile birleştirilir.

2. **CBS Ortamına Aktarma ([cbs_katmanlari.py](cbs_katmanlari.py))**
   - Yol ağı, yükseklik (DEM), eğim (Slope), kaldırımlar, engeller ve güzergâhlar ayrı katmanlar halinde [output/qgis/karabuk_safranbolu_cbs.gpkg](output/qgis/karabuk_safranbolu_cbs.gpkg) (GeoPackage) ve QGIS Desktop'ta doğrudan açılabilen [output/qgis/erisilebilir_guzergah.qgs](output/qgis/erisilebilir_guzergah.qgs) proje dosyasına aktarılır.

3. **Erişilebilirlik Analizi ([erisilebilirlik_analizi.py](erisilebilirlik_analizi.py))**
   - **Slope (Eğim) Analizi:** Copernicus DEM üzerinde Horn (1981) 3×3 yöntemiyle eğim rasterları (`egim_slope_yuzde.tif`, `egim_slope_derece.tif`) hesaplanır.
   - Her yol segmenti; **yol eğimi**, **kaldırım genişliği**, **rampa varlığı**, **zemin kalitesi** ve **merdiven** kriterlerine göre değerlendirilerek `erisim_maliyeti` atanır. Merdivenli ve geçilemez yollar (`> %12` eğim veya `< 0.85 m` kaldırım) analiz dışı bırakılır.

4. **Ağ Analizi ve Güzergâh Belirleme ([ag_analizi.py](ag_analizi.py))**
   - **Dijkstra Algoritması** ile hem mesafe odaklı *Normal En Kısa Güzergâh* hem de merdiven/engellerden arındırılmış maliyet odaklı *Erişilebilir Güzergâh* hesaplanıp karşılaştırılır.

5. **Sonuç ([harita_gorsellestirme.py](harita_gorsellestirme.py) & [main.py](main.py))**
   - Yan yana harita + karşılaştırma tablosu penceresi ekranda açılır ve [output/karabuk_safranbolu_guzergah_haritasi.png](output/karabuk_safranbolu_guzergah_haritasi.png), etkileşimli [output/karabuk_safranbolu_erisilebilir_harita.html](output/karabuk_safranbolu_erisilebilir_harita.html) ve [output/analiz_raporu.json](output/analiz_raporu.json) dosyaları üretilir.

## Kurulum ve Çalıştırma

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Birim ve entegrasyon testlerini çalıştırmak için:

```powershell
pytest -v
```
