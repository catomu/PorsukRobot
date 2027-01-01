# PorsukRobot (ROB-24)

**ESP32-S3 ve ArUco Tabanlı, Bulut Kontrollü ve Otonom Şarj Parklı Mobil Robot**

Kayseri Üniversitesi · Bilgisayar Mühendisliği Bölümü  
Robotik Dersi Dönem Projesi · 2026–2027 Güz Yarıyılı  
**Proje Yürütücüsü:** Çağrı ŞAHİNKAYA  
**Proje Danışmanı:** Dr. Öğr. Üyesi Melih ERŞEN

<p align="center">
  <img src="docs/prototip_on.jpg" alt="PorsukRobot ön görünüm" height="320" />
  &nbsp;&nbsp;
  <img src="docs/prototip_istasyon.jpg" alt="PorsukRobot ve ArUco şarj istasyonu" height="320" />
</p>

---

## Proje Özeti

PorsukRobot; yerel ağ, şifreli bulut sunucu (`WSS/TLS`) veya kurtarıcı erişim noktası (`SoftAP`) üzerinden gerçek zamanlı kontrol edilebilen, yakın engellerde kart üzerinde otomatik fren yapan ve `ArUco` işaretçisi kullanarak şarj istasyonuna otonom park edebilen dört çeker (`4WD`) bir mobil robottur.

- **Canlı Web Paneli:** Tarayıcıdan `WASD` ile sürüş, ok tuşlarıyla `Pan–Tilt` kamera kontrolü, canlı video akışı (`QVGA`, `320×240`) ve tek tıkla otonom park.
- **Ayrık Mimari:** Görüntü işleme (`OpenCV`, `solvePnP`) ve park kararları sunucuda; `22 cm` yerel engel freni ve `800 ms` bağlantı kopma koruması (`Fail-Safe`) doğrudan `ESP32-S3` üzerinde çalışır.
- **Doğrulamalı Şarj İstasyonu:** Sünger destekli `+5 V / GND` bakır plakalara fiziksel temas, donanımsal gerilim algılamasıyla (`GPIO 1`) doğrulanır.

---

## Temel Özellikler

| Özellik | Açıklama |
| --- | --- |
| **3 Katmanlı Ağ Mimarisi** | **Mod 1:** Yerel ağ (LAN) · **Mod 2:** TLS şifreli bulut (`WSS`) · **Mod 0:** Wi-Fi yokken kurtarıcı `SoftAP` |
| **Görsel 3B Poz Kestirimi** | `9×6` dama tahtası kalibrasyonu (`0,19 px` hata) + `DICT_5X5_50` (`7,7 cm`) ArUco `solvePnP` |
| **Otonom Park Algoritması** | Diferansiyel sürüşle (`v_L, v_R, ω`) çapraz yaklaşımda (`±8°` eşiği, \|ψ\| ≥ 8°) kavis düzeltme, sıralı Pan–gövde el devri ve yaklaşımda Tilt yukarı takibi |
| **Yerel Güvenlik** | Ön iki `HC-SR04` kesmesiyle (ISR) `32 cm` uyarı, `22 cm` ani fren, `800 ms` Fail-Safe duruşu |
| **Kararlı Sürüş & Güç** | `135 PWM` ölü bölge atlama rampası, `450 ms` boşta Pan PWM kesme, kontrol/kamera ve servo hatlarını ayıran çift `LM2596` izole `5 V` regülatör |
| **Veri Kaydı** | `SQLite` üzerinde gecikme, park denemeleri, telemetri ve olay kayıtları (`CSV` dışa aktarma) |

---

## Donanım ve Yazılım Bileşenleri

- **Denetleyici & Kamera:** `ESP32-S3-CAM` (`OV2640`, `8 MB PSRAM`, `320×240` QVGA)
- **Motor & Sürücü:** `4×` redüktörlü DC motor (`4WD`), `L298N` motor sürücü
- **Algılayıcılar:** `3× HC-SR04` ultrasonik mesafe sensörü (2 ön, 1 arka)
- **Kamera Hareketi:** `2× SG90` mikro servo (`Pan–Tilt`, 2 eksen)
- **Güç & Şarj:** `2S Li-Ion` (`7,4 V`), `BMS`, `2× LM2596` (`5 V` izole), direnç gerilim bölücüler, `2S 2A` şarj modülü, bakır plakalı istasyon
- **Yazılım Yığını:** `C++ / PlatformIO`, `Python 3`, `FastAPI`, `WebSockets`, `OpenCV`, `SQLite`, `HTML/CSS/JS`

---

## Ölçülen Başarım Sonuçları

| Ölçüt | Hedef | Ölçülen |
| --- | --- | --- |
| Yerel gecikme — Mod 1 (`RTT/2`, ortanca) | `< 300 ms` | **`8,2 ms`** |
| Bulut gecikmesi — Mod 2 (`RTT/2`, ortanca) | `< 300 ms` | **`49,7 ms`** |
| Bulut gecikmesi — Mod 2 (`RTT/2`, `P95` sınır) | `< 300 ms` | **`124,3 ms`** |
| Canlı video akışı (`QVGA`, `320×240`) | `≥ 10 FPS` | **`13,3 FPS`** |
| Kamera kalibrasyon hatası | `< 0,50 px` | **`0,19 px`** |
| Ön engel freni (`22 cm`) | `10/10` | **`10/10 (%100)`** |
| `Fail-Safe` duruş eşiği | `≤ 1000 ms` | **`800 ms (10/10)`** |
| Otonom şarj park başarısı | `≥ 16/20` | **`18/20 (%90)`** |

> *Not:* Gecikme değerleri, Mod 1 ve Mod 2'de ölçülen toplam `20.681` komutun gidiş-dönüş süresinin yarısı (`RTT/2`) alınarak hesaplanmıştır. **Ortanca** (medyan) tipik gecikmeyi, **`P95`** ise komutların `%95`'inin altında kaldığı üst sınırı ifade eder.

---

## Hızlı Kurulum

### 1. Sunucu (Python)

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

`.env` içindeki `ADMIN_PASSWORD`, `SESSION_SECRET` ve `ROBOT_AUTH_TOKEN` alanlarını doldurduktan sonra sunucuyu başlatın:

```powershell
.\basla.bat
```

veya doğrudan:

```powershell
uvicorn server.app:app --host 0.0.0.0 --port 8000
```

Ardından tarayıcıdan `http://localhost:8000` adresine gidin. Donanım olmadan arayüzü denemek için paneldeki **Simülatör** modu kullanılabilir.

### 2. Gömülü Yazılım (`ESP32-S3-CAM`)

1. `include/secrets.example.h` dosyasını `include/secrets.h` olarak kopyalayıp kendi Wi-Fi ve sunucu bilgilerinizi girin (`WS_AUTH_TOKEN`, `.env` içindeki `ROBOT_AUTH_TOKEN` ile aynı olmalıdır).
2. PlatformIO ile derleyip karta yükleyin:

```powershell
pio run -t upload
```

### 3. Otomatik Testler

```powershell
pytest
```

---

## Depo Yapısı

```text
├── src/                  # ESP32-S3 gömülü yazılım (motor, servo, sensör, kamera, WS, SoftAP)
├── include/              # Pin haritası (pins.h), kalibrasyon sabitleri (config.h) ve secrets.example.h
├── server/               # FastAPI sunucu, WebSocket hub, kimlik doğrulama ve SQLite veri katmanı
├── docking/              # Kamera kalibrasyonu (OV2640), ArUco 3B poz kestirimi ve park denetleyicisi
├── web/                  # Kontrol paneli arayüzü (HTML, CSS, JS, PWA)
├── tests/                # Otomatik birim/regresyon testleri ve ölçüm araçları
├── docs/                 # Prototip fotoğrafları, devre/yerleşim şemaları, ArUco ve dama tahtası
├── .env.example          # Örnek ortam değişkenleri
├── platformio.ini        # PlatformIO yapılandırması
└── requirements.txt      # Python bağımlılıkları
```

---

## Teknik Şemalar ve Görseller (`docs/`)

- **Genel Devre Şeması:** [PNG](docs/devre_semasi.png) · [SVG](docs/devre_semasi.svg)
- **Çift `LM2596` Güç Dağıtım Plaketi:** [plaket_yerlesimi.png](docs/plaket_yerlesimi.png)
- **Gerilim Bölücü Breadboard v2 Yerleşimi:** [breadboard_yerlesimi_v2.png](docs/breadboard_yerlesimi_v2.png)
- **Üst Kat (2. Kat) Bileşen Yerleşimi:** [ustkatyerlesim.png](docs/ustkatyerlesim.png)
- **Otonom Park İşaretçisi (`ArUco 5×5, ID: 0`):** [aruco_5x5_id0.png](docs/aruco_5x5_id0.png)
- **Kamera Kalibrasyon Dama Tahtası (`9×6`):** [chessboard_9x6.png](docs/chessboard_9x6.png)
- **Prototip Fotoğrafları:** [Ön görünüm](docs/prototip_on.jpg) · [Şarj istasyonu ile görünüm](docs/prototip_istasyon.jpg)

---

## Güvenlik ve Gizlilik Notu

Aşağıdaki dosya ve klasörler `.gitignore` ile sürüm kontrolü dışında tutulmaktadır:

- Gizli bilgiler ve anahtarlar: `.env`, `include/secrets.h`, `*.pem`, `*.key`
- Çalışma zamanı verileri: `data/`, `*.db`, `captures/`, `photos/`
- Derleme ve sanal ortam dosyaları: `.pio/`, `.venv/`, `__pycache__/`
