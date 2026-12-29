"""Erişilebilir Güzergâh CBS Sistemi birim ve entegrasyon testleri."""

import sys
from pathlib import Path

import networkx as nx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ag_analizi import dijkstra_en_uygun_yol
from erisilebilirlik_analizi import _horn_slope_hesapla, maliyet_hesapla


def test_horn_slope_egimli_yuzey():
    """30m piksel aralığında %10 eğimli düzlem için Horn slope hesabı %10 döndürmelidir."""
    dem = np.zeros((5, 5), dtype=np.float32)
    for col in range(5):
        dem[:, col] = col * 3.0  # her 30 m'de 3 m yükselme -> %10 eğim
    slope_pct, slope_deg = _horn_slope_hesapla(dem, 30.0, 30.0)
    assert np.isclose(slope_pct[2, 2], 10.0, atol=0.1)
    assert np.isclose(slope_deg[2, 2], np.degrees(np.arctan(0.1)), atol=0.1)


def test_merdiven_ve_dik_egim_erisilemez():
    """Merdivenli, aşırı dik (>%12) veya çok dar (<0.85m) yollar analizden çıkarılmalıdır."""
    merdiven = maliyet_hesapla(100, 2.0, 1.8, True, "asphalt", merdiven_var=True)
    assert merdiven["erisilebilir"] is False
    assert merdiven["gecilmez_neden"] == "Merdiven"

    dik = maliyet_hesapla(100, 15.0, 1.8, True, "asphalt", merdiven_var=False)
    assert dik["erisilebilir"] is False

    dar = maliyet_hesapla(100, 2.0, 0.65, True, "asphalt", merdiven_var=False)
    assert dar["erisilebilir"] is False


def test_duzgun_rampali_yol_daha_dusuk_maliyetli():
    """Düşük eğimli, rampalı ve asfalt yol; bozuk ve rampasız yoldan düşük maliyetli olmalıdır."""
    iyi = maliyet_hesapla(100, 1.5, 1.8, True, "asphalt", merdiven_var=False)
    zor = maliyet_hesapla(100, 7.0, 1.0, False, "sett", merdiven_var=False)
    assert iyi["erisilebilir"] and zor["erisilebilir"]
    assert iyi["erisim_maliyeti"] < zor["erisim_maliyeti"]


def test_dijkstra_merdivenli_kisa_yol_yerine_uzun_erisilebilir_yolu_secer():
    """Normal navigasyon kısa merdivenli yolu seçerken erişilebilir Dijkstra uzun ve uygun yolu seçmelidir."""
    G = nx.MultiDiGraph()
    # Kısa ama merdivenli yol: 1 -> 2 -> 3 (100 m)
    G.add_edge(1, 2, key=0, uzunluk_m=50.0, erisim_maliyeti=np.inf, erisilebilir=False)
    G.add_edge(2, 3, key=0, uzunluk_m=50.0, erisim_maliyeti=50.0, erisilebilir=True)
    # Uzun ama rampalı/düzgün yol: 1 -> 4 -> 3 (180 m)
    G.add_edge(1, 4, key=0, uzunluk_m=90.0, erisim_maliyeti=95.0, erisilebilir=True)
    G.add_edge(4, 3, key=0, uzunluk_m=90.0, erisim_maliyeti=95.0, erisilebilir=True)

    normal_yol, _, normal_len = dijkstra_en_uygun_yol(G, 1, 3, "uzunluk_m", sadece_erisilebilir=False)
    erisim_yol, _, erisim_cost = dijkstra_en_uygun_yol(G, 1, 3, "erisim_maliyeti", sadece_erisilebilir=True)

    assert normal_yol == [1, 2, 3]
    assert normal_len == 100.0
    assert erisim_yol == [1, 4, 3]
    assert erisim_cost == 190.0
