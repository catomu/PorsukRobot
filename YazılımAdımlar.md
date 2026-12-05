# PorsukRobot (ROB-24) — Yazılım Yol Haritası

Bu dosya projenin tüm yazılım adımlarını, donanım bağımlılıklarını ve her adımın doğrulama kriterlerini takip etmek için tutulur. Referans tasarım belgesi: `PROJECT_SPEC.md` (v3.2).

---

## Tamamlanan Temel Adımlar
- [x] **Hazırlık 1 — Güvenli Repo İskeleti ve Pin Haritası:** `.gitignore`, `.env.example`, `include/secrets.example.h`, `include/pins.h` (12 pinli Pan-Tilt v3.2 planı, derleme zamanı çakışma korumalı) ve klasör yapısı.
- [x] **Hazırlık 2 — ESP32-S3 OPI PSRAM + OV2640 Kamera Testi:** 8 MB OPI PSRAM, OV2640 (`0x26`), `320x240` (QVGA) yerel MJPEG yayını (`26–49 FPS`, `-48 dBm`) donanımda doğrulandı.

---

## Bölüm A — Donanım / Lehim Beklemeden Yapılacak Yazılım Adımları (PC + ESP32-S3 Kamera)

> Bu 4 adım, projenin yazılım omurgasının yaklaşık **%65–70'ini** oluşturur ve tornavida/lehim gerekmeden tamamlanabilir.

### [x] Yazılım Adım 1 — FastAPI + WebSocket Sunucusu ve ESP32 Canlı Bağlantı
- **Kapsam:** `server/` + `src/main.cpp` + proje içi `.venv` ve yerel `.env` (`.gitignore` içinde).
- **Yapılacaklar:**
  - Python FastAPI + Uvicorn + WebSocket aktarma sunucusu (`/ws/robot` ve `/ws/client`).
  - ESP32-S3'ün modemde port açmadan dışa doğru kalıcı WebSocket ile sunucuya bağlanması.
  - Video akışının **15–20 FPS** aralığında dengelenmesi (TCP tıkanması/takılma engelleme).
  - Mesaj sözleşmesinin temeli: `drive`, `servo`, `mode`, `heartbeat`, `ack (seq)` ve test telemetrisi.
  - Motor/servo henüz bağlı olmadığından gelen komutların Serial'e loglanması ve **1 sn heartbeat fail-safe** tetikleme doğrulaması.
- **Doğrulama:** ESP32-S3 sunucuya otomatik bağlanır, canlı kareler sunucudan geçer, `seq/ACK` gecikmesi (ms) ve 1 sn fail-safe logu doğrulanır. *(Donanımda doğrulandı: `17.2–18.1 FPS`, `15–47 ms` RTT.)*

### [x] Yazılım Adım 2 — Parola Korumalı, Mobil + PC Uyumlu Web Arayüzü
- **Kapsam:** `web/` (HTML/CSS/JS + PWA + vektörel SVG ikonlar) + `server/` kimlik doğrulama & dahili simülatör + `tests/mock_robot.py`.
- **Yapılacaklar:**
  - `.env` tabanlı parola korumalı giriş ekranı (parolasız erişim kapalı).
  - Hem bilgisayar (klavye/fare) hem telefon ekranına uyumlu (responsive + dokunmatik) kontrol paneli.
  - Canlı kamera görüntüsü, yön tuşları / sanal joystick, Pan (`45°–135°`) & Tilt (`75°–120°`) kontrolü.
  - Canlı telemetri kartları: ön-sol / ön-sağ / arka mesafe (cm), pil voltajı, şarj durumu, komut gecikmesi (ms), aktif FPS.
  - **"Anlık Fotoğraf"**, **"Park Et"**, **"Park İptal"** ve **"Engel Frenini Yok Say"** butonları.
- **Doğrulama:** Hem PC tarayıcısından hem aynı ağdaki telefon tarayıcısından giriş yapılıp canlı görüntü izlenir, tüm butonlar ESP32'ye `seq/ACK` ile ulaşır.

### [x] Yazılım Adım 3 — SQLite Loglama, Fotoğraf Arşivi ve CSV Dışa Aktarma
- **Kapsam:** `server/storage.py`, `server/cleanup.py`, `server/app.py`, `server/hub.py`, `web/` + `tests/test_storage_step3.py`.
- **Yapılacaklar:**
  - Faz 1 SQLite veritabanı (`data/porsukrobot.db`, `.gitignore` içinde): oturum, olay (`engel_uyarisi`, `baglanti_koptu`, `park_denemesi`, `dusuk_pil`), park detayları ve gecikme kayıtları.
  - Arayüzden anlık fotoğraf yakalayıp yalnızca yerel `captures/photos/` klasörüne kaydetme + dönem sonu temizleme yordamı.
  - Ölçüm verilerini rapor/grafik için CSV olarak dışa aktarma endpoint/betiği.
  - Temel `pytest` birim testleri (mesaj doğrulama, auth, SQLite/CSV).
- **Doğrulama:** Oturum açılıp fotoğraf çekildiğinde dosya yerelde oluşur, SQLite kayıtları CSV'ye hatasız aktarılır, `pytest` yeşil geçer.

### [x] Yazılım Adım 4 — OpenCV Kamera Kalibrasyonu ve ArUco Poz/Park Mantığı
- **Kapsam:** `docking/` (`calibration.py`, `aruco_pose.py`, `controller.py`, `desktop_test.py`) + `server/` entegrasyonu + `docs/` mat A4 baskı dosyaları + `tests/test_docking_step4.py`.
- **Yapılacaklar:**
  - Satranç tahtası (mat A4 çıktı) ile OV2640 kamera kalibrasyon betiği (`camera_matrix`, `dist_coeffs`).
  - `cv2.aruco.ArucoDetector` (`DICT_5X5_50`) ile canlı uzaklık (cm), yanal kayma (cm) ve açı farkı hesabı.
  - **"Adım-Dur-Bak-Düzelt"** park durum makinesi (son 20 cm'de küçük adımlar, üst üste 5 kare kayıpta güvenli durma).
  - Kayıtlı kareler / canlı kamera ile masaüstü simülasyon testi (araba toplanmadan doğrulama).
- **Doğrulama:** ESP32-S3 kamerası ekrandaki veya A4 kâğıttaki ArUco işaretçisine tutulduğunda gerçek zamanlı mesafe/açı ve doğru düzeltme komutları (sol/sağ/ileri/dur) üretilir.

---

## Bölüm B — Donanım / Lehim Hazır Olunca Eklenecek Yazılım Adımları

### [x] Yazılım Adım 5 — ESP32-S3 Gerçek Donanım Sürücüleri ve Mod 0 (SoftAP)
- **Kapsam:** `include/config.h` + `src/` (`motor_driver`, `servo_driver`, `ultrasonic_sensor`, `power_monitor`, `softap_server`, `robot_state`, `ws_protocol`, `main`). *(PlatformIO `pio run` sıfır hata / sıfır uyarı ile derlendi: RAM `%18.9`, Flash `%20.2`; donanım toplandığında tekerlek yönü ve sensör kalibrasyonu yapılacak.)*
- **Yapılacaklar:**
  - **L298N Motor Sürücü (`GPIO 14, 21, 47, 48`):** LEDC PWM (~0,3 m/s yaklaşma hızı), 5A BMS kilitlenmesini önleyen `~100 ms` yön değişim duraklaması ve PWM rampa, 1 sn yerel fail-safe.
  - **2× SG90 Pan-Tilt (`GPIO 2, 42`):** Açı sınırlı ve yumuşak adımlı hareket (`Pan: 45–135`, `Tilt: 75–120`, parkta `90°` kilit).
  - **3× HC-SR04 (`GPIO 38–41`):** Ortak TRIG + 3 ECHO okuma, 15–20 cm yakın engel uyarısı, `<6–8 cm` yerel acil fren ve yazılım baypası.
  - **ADC1 Telemetri (`GPIO 1` şarj temas, `GPIO 3` pil voltajı):** Çoklu okuma ortalaması ve kalibrasyon.
  - **Termal Yönetim & Kurtarıcı Mod:** Talep Üzerine Yayın (*On-Demand Streaming*) ve ev Wi-Fi'si yokken devreye giren **Mod 0 (SoftAP)** acil web arayüzü.
- **Doğrulama:** Her alt sistem (motor, servo, ultrasonik, ADC, SoftAP) masaüstünde ve zeminde tek tek donanımda doğrulanır.

### [ ] Yazılım Adım 6 — Uçtan Uca ArUco Otomatik Park Entegrasyonu
- **Kapsam:** `docking/` + `server/` + `src/`.
- **Yapılacaklar:**
  - Web UI **"Park Et"** butonuyla Pan/Tilt 90° kilitleme + acil engel freni baypası + sunucu park döngüsünü başlatma.
  - Gerçek 4WD şaside adım süreleri ve dönüş darbelerinin zemin sürtünmesine göre ince ayarı.
  - `GPIO 1` ADC şarj gerilimi algılandığında parkın otomatik sonlandırılıp SQLite'a başarı kaydı yazılması.
- **Doğrulama:** İstasyonun 1 m önünden `0°`, `+20°`, `-20°` açılardan toplam 20 denemede en az 16 başarı (`<= 90 sn`).

### [ ] Yazılım Adım 7 — Mod 2 Bulut Dağıtımı (Azure VPS + TLS) ve Ölçüm Grafikleri
- **Kapsam:** `server/` (deploy ayarları) + `tests/` + `docs/`.
- **Yapılacaklar:**
  - Azure VPS üzerinde HTTPS/WSS (TLS) aktarma sunucusu kurulumu (ev modeminde sıfır port yönlendirme, bulutta görüntü diske yazılmaz).
  - 640×480 (VGA) ve 320×240 (QVGA) FPS karşılaştırma ölçümü.
  - Ders başarı ölçütü betikleri: yerel/uzak 200'er komut gecikmesi (medyan `< 300 ms`, 95. yüzdelik), 10/10 fail-safe, 10/10 engel freni, 30 ekran-saat video gecikmesi ve Matplotlib grafikleri.
- **Doğrulama:** Dış internetten (ör. mobil veri) parola korumalı Web UI ile robot sorunsuz sürülür ve tüm CSV/grafik çıktıları `docs/` altına alınır.

---

## Kapsam Dışı / Faz 2 (BTU Genişletmeleri — Çekirdek Bitmeden Girilmez)
- Yardımcı **LILYGO T-Display ESP32-S3** çift yönlü ses düğümü (`INMP441` + `MAX98357A` + Bas-Konuş).
- 8 tablolu tam ilişkisel rol yetkilendirme (`kullanicilar`, `yetkiler`, `kullanici_yetki`).
- Opsiyonel **Flutter** mobil uygulaması.

---

## Nihai Aşamada Tahmini Toplam Kod Boyutu (Çekirdek Faz 1)

| Katman | Klasör | Tahmini Satır Sayısı |
| :--- | :--- | :---: |
| ESP32-S3 Gömülü Yazılım (C++) | `src/`, `include/` | ~900 – 1.400 |
| Python FastAPI + WebSocket + SQLite | `server/` | ~600 – 950 |
| Mobil + PC Uyumlu Web Arayüzü (HTML/CSS/JS) | `web/` | ~700 – 1.100 |
| OpenCV Kalibrasyon + ArUco Park Kontrolcü | `docking/` | ~350 – 550 |
| Pytest Testleri + Ölçüm / Matplotlib Grafikleri | `tests/` | ~300 – 500 |
| **TOPLAM (Çekirdek Sistem)** | **Tüm Repo** | **~2.850 – 4.500 satır *(ort. ~3.500 satır)*** |
