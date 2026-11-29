# **PROJE TANITIM VE DETAYLI TASARIM RAPORU**

## **Uzaktan Sürülebilen Kameralı Ev İçi Gözetim Robotu ve Otomatik Hizalamalı Şarj İstasyonu**

**Proje Kodu:** ROB-24  
**Hazırlayan:** Çağrı Şahinkaya  
**Bölüm:** Bilgisayar Mühendisliği  
**Ders Kapsamı:** Robotik / Bilgisayar Tasarım Uygulamaları  
**Tarih:** Kasım 2026 (Güncel Sürüm — v2)

---

# **1\. Projenin Amacı, Kapsamı ve Çözülen Problem**

Standart ev içi güvenlik kameraları sabit bir duvara veya rafa monte edildiği için yalnızca tek bir açıyı görebilmekte; diğer odalar, masa altları, koltuk arkaları veya kapı girişleri gibi kör noktaları görüntüleyememektedir.

Bu projenin amacı; evdeki Wi-Fi ağına bağlı 4 tekerlekli (4WD) bir mobil robotu, kullanıcı evde yokken (okulda, işte veya şehir dışındayken) internet üzerinden öncelikli olarak HTML/CSS/JavaScript tabanlı web arayüzü (zaman kalırsa opsiyonel aşama olarak **Flutter** mobil uygulaması) aracılığıyla uzaktan sürerek (teleoperasyon) evi canlı olarak kontrol edebilmektir. Çift yönlü sesli iletişim donanımı bu dönemin çekirdek teslim kapsamı dışında tutulmuştur. Geliştirilecek sistem sayesinde kullanıcı:

* **Kapsamlı Gözetim:** Evde yalnız kalan evcil hayvanını (mama/su kabı kontrolü dahil) veya bakıma muhtaç/yaşlı bir yakınını kör nokta kalmadan uzaktan kontrol edebilecek,  
* **Açılandırılabilir Kamera:** Yukarı-aşağı (**Tilt**) ve isteğe bağlı sağa-sola (**Pan**) açılandırılabilen kamerasıyla hem zemin seviyesini (masa/koltuk altlarını) hem de yüksek yüzeyleri canlı izleyip anlık fotoğraf çekebilecek,  
* **Kademeli Engel Uyarı Sistemi:** Ön ve arkadaki ultrasonik mesafe sensörleri sayesinde yakın engellere karşı kademeli görsel uyarı ve acil çarpışma fren desteği alacak,  
* **Fail-Safe Güvenliği:** İnternet bağlantısı koptuğunda (**timeout/fail-safe**) robotun otomatik olarak durmasıyla ev içi güvenliği koruyacak,  
* **Otomatik Şarj Hizalaması:** Robotun pili azaldığında robotu şarj istasyonunun karşısına getirip ekrandaki **"Park Et"** butonuna basarak, kameranın istasyondaki ArUco karekodunu algılamasıyla robotun daralan kılavuz duvarlar (huni girişi) yardımıyla kendi kendine hizalanıp şarja girmesini sağlayacaktır.  
* **Kişisel Veri ve Gizlilik İlkesi:** Robot ev halkının bilgisi ve açık onayıyla çalışır, istemeyen kişinin odasına sokulmaz, sağlık değerlendirmesi yapmaz, fotoğraf arşivi yalnızca yerelde tutulur ve dönem sonunda silme yordamıyla temizlenir.

---

# **2\. Sistem Mimarisi ve Çalışma Mantığı (Kenar-Sunucu / Edge-Server İş Bölümü)**

Projede hem donanım maliyetini düşürmek hem de yüksek görüntü işleme performansı elde etmek amacıyla **Kenar-Sunucu (Edge-Server)** iş bölümü mimarisi tercih edilmiştir. Robot üzerine yüksek maliyetli ve yüksek güç tüketen bir mini bilgisayar (Raspberry Pi 5 vb.) koymak yerine, görüntü yakalama ve ağır görüntü işleme görevleri iki ayrı katmana ayrılmıştır:

## **2.1. Robot Üzerindeki Ana Gömülü Katman (ESP32-S3 WROOM CAM)**

Robotun ana kontrolcüsü olarak dahili Wi-Fi, OPI PSRAM (zorunlu olarak açık tutulacaktır) ve OV2640 kamera barındıran ESP32-S3-N16R8 WROOM CAM mikrodenetleyicisi kullanılmaktadır. Başlangıç video çözünürlüğü 320x240 (QVGA, hedef en az 10 FPS; ardından 640x480 ölçümü yapılacaktır) olarak ayarlanacaktır. Robot, ev yönlendiricisinde kesinlikle port yönlendirme açmadan ev ağından sunucuya dışa doğru kalıcı tek bir WebSocket bağlantısı açacaktır. ESP32-S3 üzerinde ağır görüntü işleme (OpenCV) kodları çalıştırılmaz. Kartın temel görevleri:

* Kameradan aldığı canlı video akışını (**MJPEG**) ve 3 adet HC-SR04 ultrasonik sensörden ölçtüğü santimetrik mesafe verilerini Wi-Fi (**WebSocket**) üzerinden sunucuya aktarmak,  
* Sunucudan gelen sürüş komutlarını L298N motor sürücüye ve kamera açı komutlarını SG90 servo motora gecikmesiz uygulamak,  
* Acil engel sınırında yerel engel frenini devreye sokmak, 1 saniyelik kalp atışı (heartbeat) fail-safe korumasını kart üstünde çalıştırmak, her sürüş komutuna sıra numarasıyla (seq) onay (ACK) döndürmek ve iki ADC1 pini üzerinden pil voltajı ile şarj temas gerilimini okumaktır.

## **2.2. Yardımcı Ses ve Ekran Düğümü (Faz 2 — Dönem Sonrası Genişletme)**

Ana ESP32-S3 CAM kartı üzerinde kamera kullanıldığında geriye kalan kullanılabilir GPIO pinlerinin 10 tanesi motor sürücü (4 pin), servo (1–2 pin) ve ultrasonik sensörler (4 pin) tarafından doldurulmaktadır. Çift yönlü sesli iletişim (I2S mikrofon ve amfi) ve ek ekran modülleri mevcut dönem çekirdek tesliminin kapsamı dışında bırakılmış olup, dönemsel genişletme (Faz 2\) olarak iki alternatif mimariyle planlanmıştır:

* **Seçenek A (Önerilen ve Şemada Gösterilen — Yardımcı LILYGO ESP32-S3 Düğümü):** Elde mevcut olan ekranlı **LILYGO T-Display ESP32-S3** kartı, gevşek bağlı (*loose coupling*) ikinci bir düğüm olarak şasi üzerine yerleştirilir. INMP441 dijital mikrofon ve MAX98357A amfi \+ 3W hoparlör bu karta bağlanır. Kart kendi Wi-Fi bağlantısıyla doğrudan Python sunucusuna bağlanır; böylece ana karttan hiçbir pin harcanmaz ve ses işlemleri sürüş/kamera performansını etkilemez. Ayrıca LILYGO üzerindeki dahili renkli ekranda bağlantı durumu, IP adresi ve batarya bilgisi gösterilir.  
* **Seçenek B (Alternatif — PCA9685 I2C PWM Çoğaltıcı):** Tek ESP32-S3 CAM kullanılarak I2C hattı üzerinden 16 kanallı PCA9685 çoğaltıcı kart eklenir; motor ve servo sinyalleri bu çoğaltıcıya taşınarak ana kartta ses modülleri için pin açılır.

## **2.3. Sunucu ve Görüntü İşleme Katmanı (Python \+ FastAPI/Flask \+ OpenCV \+ WebSockets)**

Modem dış ağdan doğrudan robota erişime izin vermeyeceği için, ortada bir "buluşma noktası" olarak Python 3 \+ FastAPI \+ Uvicorn \+ WebSockets ve OpenCV 4.7+ (cv2.aruco.ArucoDetector, DICT\_5X5\_50) tabanlı sunucu çalışır. Uzak sunucu (VPS \+ TLS) kullanıldığında sunucu yalnızca aktarma (relay) görevi görür, görüntüyü diske yazmaz ve tüm kayıtlar yerel bilgisayarda tutulur.

* **Otomatik Park Görüntü İşleme:** Şarj istasyonuna park etme sırasında kullanılan OpenCV (`cv2.aruco`, `DICT_5X5_50` sözlüğü) algoritması doğrudan güçlü Python sunucusunda çalışır. Poz kestirimi (uzaklık, yanal kayma, açı farkı) için kamera kalibrasyon matrisinin (camera\_matrix, dist\_coeffs) tanımlanması şarttır.  
* **Hizalama Komut Üretimi:** Park döngüsü sürekli hareketle değil "Adım-Dur-Bak-Düzelt" (Step-Stop-Look-Correct) yaklaşımıyla çalışır. Sunucu ArUco işaretçisinin koordinatlarını hesaplayıp robota adımlı komutlar gönderir; son 20 cm'de adımlar küçültülür. ArUco işaretçisi üst üste 5 karede tespit edilemezse robot körlemesine ilerlemeyip durur ve operatöre uyarı verir.

## **2.4. Web ve Mobil Kontrol Arayüzü (Web UI / Flutter)**

Öncelikli arayüz parola korumalı Web UI (HTML/CSS/JS) olup, kimlik doğrulama ve gizli bilgiler yalnızca .env dosyasında tutulur ve kod deposuna kesinlikle girmez. Kullanıcı arayüz üzerinden:

* Canlı kamera görüntüsünü izler,  
* Yön tuşları / sanal joystick ile robotu ve kamera açısını (öncelikle Tilt ekseni tamamlanacak, Pan ekseni sonraya bırakılacaktır) kontrol eder,  
* Ön/arka engellere olan mesafeyi (cm), pil durumunu ve komut gecikmesini (ms) anlık görür,  
* Anlık fotoğraf yakalar, bas-konuş ile ses gönderir veya tek tuşla ikaz sesi (korna/bip) çalar,  
* **"Park Et"** butonuyla otomatik şarj hizalamasını başlatır veya **"Park İptal"** / **"Engel Frenini Yok Say"** butonlarıyla manuel kontrole geçer.

---

# **3\. Donanım Tasarımı, Güç Bütçesi ve Güvenlik Mekanizmaları**

## **3.1. 4WD Şasi, L298N Motor Sürücü ve Ağırlık/Taşıma Kapasitesi Analizi**

* **Taşıma Kapasitesi ve Ağırlık Hesabı:** Robot üzerine eklenecek tüm bileşenlerin toplam ağırlığı yaklaşık **\~342 gramdır** (2× 18650 pil \+ yuva \+ BMS: \~120g, L298N: \~26g, ESP32-S3 CAM \+ LILYGO: \~35g, SG90 \+ tutucu: \~25g, 3× HC-SR04: \~36g, 2× LM2596 \+ şarj modülü \+ hoparlör/amfi: \~55g, kablolar ve mini breadboard: \~45g). 4WD şasideki 4 adet 1:48 redüktörlü sarı TT DC motor (\~0.8 kg·cm tork/motor), 4 çeker yapısıyla düz zeminde 1.200–1.500 gram ek yük taşıyabildiği için \~342 gramlık yükü hiçbir zorlanma olmadan taşır.  
* **L298N Gerilim Uyumu:** 2S pilden gelen 7.4V–8.4V gerilim doğrudan L298N motor beslemesine verilir. L298N'in \~1.8V–2.0V iç gerilim düşümü sayesinde 6V DC motorlara tam ideal çalışma gerilimi olan **\~5.6V–6.4V** ulaşır.  
* **L298N Jumper ve PWM Yapılandırması:** Harici LM2596 regülatörü ile çakışmaması için L298N üzerindeki dahili 5V regülatör jumper'ı sökülür. ENA ve ENB hız pinlerindeki jumper'lar takılı bırakılsa bile ESP32-S3 üzerinde IN1–IN4 pinlerinden PWM (LEDC) uygulanarak \~0,3 m/s kontrollü yaklaşma hızı ve 4WD kaymasını azaltan kısa dönüş darbeleri üretilir.

## **3.2. Güç Mimarisi: 2× 18650 Pil, 2S BMS, Regülasyon ve Koruma Devreleri**

* **Neden 2 Adet Seri 18650 Pil (2S — 7.4V–8.4V)?:** Güç kaynağı olarak 2 adet 18650 (2600 mAh) pil seri bağlanarak 7.4V–8.4V gerilim elde edilir. Tek bir lityum pil 3.7V ürettiği için L298N'in 2V kaybından sonra motorları ve LM2596 regülatörleri beslemeye yetmez.  
* **2S 5A Balanslı BMS ve Ana Güç Anahtarı:** Pilleri korumak ve dengeli doldurmak için 2S 5A balanslı BMS kartı (yuvarlak kart: B+, B-, BM, P+, P-) kullanılır. Pil yuvası çıkışına sistemi kapatabilmek için On/Off ana güç anahtarı eklenir.  
* **2 Adet Bağımsız LM2596 Regülatör ve Voltaj Ayarı:** Voltaj çökmelerini önlemek için iki adet LM2596 (8.4V → 5V) regülatör kullanılır ve ilk bağlantıda multimetre ile mutlaka tam 5,00 V'a ayarlanır:  
  * **LM2596 \#1 (5.0V):** Yalnızca ana ESP32-S3 CAM kartını ve 3 adet HC-SR04 sensörü besler (temiz ve kesintisiz güç hattı).  
  * **LM2596 \#2 (5.0V):** SG90 kamera servosunu ve LILYGO ses/ekran düğümünü besler.  
* **Uzun Süreli Açık Kalma ve Termal Yönetim:** Robot şarj istasyonunda günlerce (5–10 gün) beklerken OV2640 kameranın ısınmaması için "Talep Üzerine Yayın" (*On-Demand Streaming*) uygulanır; kullanıcı uygulamadan bağlanmadığı sürece kamera uyku modunda tutulur, yalnızca Wi-Fi dinlemede kalır. Tüm kartların toprak (GND) hatları ortak bağlanır.  
* **Brownout ve Parazit Koruması:** Her iki LM2596 regülatörünün çıkışına 470uF 16V elektrolitik kondansatör ile 100nF seramik kondansatör paralel bağlanır.  
* **Pil Voltajı Telemetrisi:** GPIO 2 (ADC1) pinine üstte 47 kΩ, altta 22 kΩ dirençle gerilim bölücü (8,4 V pil → en fazla 2,68 V) ve GPIO 2 \- GND arasına 100nF filtre kondansatörü bağlanır; yazılımda çoklu okuma ortalaması alınır.

## **3.3. Kademeli Ultrasonik Engel Algılama ve Echo Direnç Bölücü**

* 2 ön (sol ve sağ) ve 1 arka HC-SR04 sensör ortak 1 Trigger pini ve 3 ayrı Echo pini kullanır. Sensörler mavi plastik tutucu braketlerle (kısa devre riski olmadan) şasiye dik monte edilir.  
* **Direnç Bölücü Koruma:** HC-SR04 sensörlerinin 5V Echo çıkışını ESP32-S3'ün 3.3V toleransına düşürmek için her Echo hattında üstte 2,2 kΩ, altta seri bağlı 2,2 kΩ \+ 1 kΩ (toplam 3,2 kΩ) direnç kullanılarak sinyal 2,96 V güvenli seviyesine düşürülür.  
* **Kademeli Uyarı ve Esnek Fren Mantığı:** Robotun dar geçişlerde veya şarj istasyonuna yanaşırken kısıtlanmaması için 15–20 cm mesafede motorlar durdurulmaz, yalnızca arayüzde "Yakın Engel Uyarısı" gösterilir. Sadece acil çarpışma sınırında (\<6–8 cm) otomatik fren devreye girer. Ayrıca **"Park Et"** modunda veya kullanıcı **"Engel Frenini Yok Say"** butonuna bastığında bu fren yazılımsal olarak devre dışı bırakılır; böylece robot şarj istasyonuna 0 cm temas edene kadar rahatça yanaşabilir.

## **3.4. Bağlantı Kopması Koruması (Fail-Safe / Timeout)**

Sürüş sırasında Wi-Fi veya internet bağlantısı kesilirse, robotun son aldığı komutta takılı kalıp eşyalara çarpmaması için kalp atışı (heartbeat) kesildiğinde en geç 1 saniye (1000 ms) içinde motorlar yerel olarak durdurulur (hedef 500–1000 ms; 10/10 testte \<= 1 sn).

## **3.5. Kamera Destekli (ArUco) Şarj İstasyonu ve Elektriksel Güvenlik**

* **Fiziksel Huni ve İstasyon Gövdesi:** 5 mm siyah Dekota (veya fotoblok) L-tipi açık üstlü gövde, alçak huni kılavuz çıtaları, mat kâğıda basılı ArUco çıktısı, aralıklı 2 adet FR2 bakır plaket temas yüzeyi ve arkada gizli kablo bölmesi yer alır.  
* **İstasyon Beslemesi ve PTC Sigorta:** İstasyona 5V 2A USB-A şarj başlığı \+ USB-A-to-Type-C kablo \+ Type-C Breakout kartı (alternatif olarak 5.5x2.1 mm Dişi DC Barrel Jack) bağlanır. Adaptör çıkışında seri 2A/2,5A PTC kendini sıfırlayan sigorta (sarı mercimek Polyswitch) zorunludur. Tampon vidalarından giren gerilim, araç içindeki 2S 2A Type-C (5V → 8.4V) step-up şarj modülüne iletilir.  
* **Schottky Diyot (Ters Akım Koruması):** Ön tamponun (+) vidası ile şarj modülünün VIN girişi arasına seri olarak 1N5819 Schottky diyot (yüksek şarj akımında tercihen 3A 1N5822 Schottky diyot) bağlanır. Standart 1N5408 diyot yüksek voltaj düşümü nedeniyle kullanılmaz. Diyot pil geriliminin dışarıdaki vidalara çıkmasını engeller.  
* **Şarj Temas Algılama (ADC — Zorunlu) ve Kablolama:** Tampon temaslarından gelen 5V şarj gerilimi, üstte 22 kΩ ve altta 22 kΩ gerilim bölücü (5 V → 2,50 V) ile 100nF filtre üzerinden GPIO 1 (ADC1) pinine okunur. Gerilim algılandığında kenetlenme başarılı sayılır ve SQLite'a kaydedilir. Güç hatlarında 2x0,50 mm² veya 2x0,75 mm² (20–22 AWG) kalın güç kablosu kullanılır.

# **4\. Sistem ve Donanım Yerleşim Şeması (Tam Sayfa Görünüm)**

\[TAM SAYFA ŞEMA ALANI: Aşağıdaki "A4 Tam Sayfa Dikey Şema" görselini buraya yapıştırınız — Bu sayfa yalnızca Şekil 1'e ayrılmıştır\]  
*Şekil 1: ROB-24 Kuşbakışı Sistem ve Donanım Yerleşim Şeması — Üstte otomatik hizalamalı şarj istasyonu (13–15), altta 4WD gözetim robotu (1–12) ve 1–15 numaralı tam donanım görev tablosu (lejant).*

# **5\. Kullanılacak Donanım, Pin Planı ve Tahmini Bütçe Tabloları**

## **5.1. Ana ESP32-S3-N16R8 WROOM CAM Pin Dağılım Tablosu (Tablo 1\)**

**Tablo 1:** Ana ESP32-S3-N16R8 GPIO pin planı (tüm pinler firmware/include/pins.h içinde tanımlanır; OV2640 \[GPIO 4–18\], PSRAM \[GPIO 35–37\], USB \[GPIO 19,20\], UART0 \[GPIO 43,44\] ve Strapping \[GPIO 0,3,45,46\] pinleri ayrılmıştır)

| Donanım / Fonksiyon | Pin Bağlantısı / Açıklama |
| :---- | :---- |
| Şarj Temas Algılama (ADC) | GPIO 1 (ADC1\_CH0) — 22k / 22k gerilim bölücü \+ 100nF (5 V → 2,50 V) |
| Pil Voltajı Ölçümü (ADC) | GPIO 2 (ADC1\_CH1) — 47k / 22k gerilim bölücü \+ 100nF (maks. 2,68 V) |
| L298N Motor Sürücü (IN1, IN2, IN3, IN4) | GPIO 14, 21, 47, 48 (PWM / LEDC destekli) |
| 3× HC-SR04 Ortak TRIG | GPIO 38 |
| 3× HC-SR04 ECHO (Ön-Sol, Ön-Sağ, Arka) | GPIO 39, 40, 41 — 2,2k / 3,2k direnç bölücülü (5 V → 2,96 V) |
| Kamera Tilt Servo (SG90) | GPIO 42 (Pan ekseni sonraya bırakılmıştır) |
| Yardımcı Ses Modülü (Faz 2\) | LILYGO T-Display ESP32-S3 üzerinde bağımsız (Ana karttan 0 pin) |

## **5.2. Donanım Bileşenleri ve Tahmini Maliyet Tablosu (Tablo 2\)**

**Tablo 2:** ROB-24 donanım bileşenleri, adetleri ve tahmini bütçesi

| Bileşen / Açıklama | Miktar | Tahmini Fiyat (TL) |
| :---- | :---- | :---- |
| **Kontrol ve Kamera:** ESP32-S3-N16R8 WROOM CAM Geliştirme Kartı \+ OV2640 Kamera | 1 Adet | 750 \- 950 TL |
| **Gövde ve Sürüş:** 4WD Robot Araba Şasi Kiti \+ 3x Mavi Plastik HC-SR04 Tutucu | 1 Set | 450 \- 600 TL |
| **Motor Sürücü:** L298N Çift Kanallı DC Motor Sürücü Kartı | 1 Adet | 90 \- 120 TL |
| **Kamera Hareketi:** SG90 Servo Motor \+ Tilt Kamera Tutucu Aparat | 1 Set | 150 \- 220 TL |
| **Mesafe Algılama ve Dirençler:** 3× HC-SR04 Sensör \+ 22k / 47k / 2.2k / 1k Direnç Seti | 3 Adet | 150 \- 200 TL |
| **Güç ve Koruma:** 2× 18650 Pil, 2S 5A Balanslı BMS, 2× LM2596 Regülatör, 470uF/100nF Kondansatörler | 1 Set | 350 \- 480 TL |
| **Şarj ve İstasyon:** 2S 2A Type-C Boost Modülü, 1N5819/1N5822 Schottky Diyot, 2A/2.5A PTC Sigorta, Type-C Breakout & DC Jack, FR2 Bakır Plaket, 5mm Siyah Dekota | 1 Set | 350 \- 500 TL |
| **Ses Grubu (Faz 2 Genişletme):** LILYGO T-Display ESP32-S3, INMP441 I2S Mikrofon, MAX98357A Amfi \+ 3W Hoparlör | 1 Set | 220 \- 320 TL |
| **Montaj ve Kablolama:** 2x0.50/0.75 mm² Güç Kablosu, Elektrik Bandı, 1x40 Erkek Header, Jumper Kablo | 1 Set | 100 \- 150 TL |
| **TOPLAM** | **Tahmini Genel Toplam** | **\~2.610 \- 3.540 TL (Çekirdek sistem: \~2.290 \- 3.070 TL)** |

# **6\. Gelecek Geliştirmeler ve Genişletme Yolu (İkinci Aşama ve BTÜ Hedefleri)**

Temel uzaktan sürüş, canlı görüntü ve otomatik şarj istasyonu çekirdeği tamamlandıktan sonra (veya Bilgisayar Tasarım Uygulamaları dersi kapsamında) sisteme şu iki ana modül entegre edilecektir:

## **6.1. Çift Yönlü Sesli İletişim (Telsiz / Bas-Konuş ve İkaz Sesleri)**

Yardımcı LILYGO ESP32-S3 kontrol düğümü (Seçenek A) veya PCA9685 I2C çoğaltıcı (Seçenek B) üzerinden sisteme INMP441 I2S dijital mikrofon ve MAX98357A I2S ses amfisi \+ 3W hoparlör entegre edilir. Akustik yankıyı (echo) önlemek amacıyla arayüzde "Bas-Konuş" (konuşurken mikrofonun susturulması, dinlerken hoparlörün kapatılması) mantığı kullanılır. Ayrıca arayüzdeki butonlarla evde yalnız kalan yakına veya evcil hayvana önceden tanımlı sesli uyarılar (korna/çağrı sesi) çalınabilir.

## **6.2. İlişkisel Veritabanı Katmanı (SQLite — 1:1, 1:N ve M:N Mimari)**

Python sunucusu üzerinde `PRAGMA foreign_keys = ON;` kısıtıyla çalışan 8 tablolu ilişkisel bir SQLite veritabanı kurularak sistemin tüm geçmişi kayıt altına alınır:

* **1\. kullanicilar (id, kullanici\_adi, sifre\_hash):** Sisteme giriş yapan kullanıcılar.  
* **2\. yetkiler (id, ad):** 'surus', 'izleme', 'fotograf\_silme' gibi yetki tanımları.  
* **3\. kullanici\_yetki (kullanici\_id, yetki\_id) \[M:N Çoka-Çok İlişki\]:** Rol tabanlı yetkilendirme ("Yönetici" robotu sürebilirken, "İzleyici" rolündeki aile üyesi yalnızca kamerayı izleyebilir).  
* **4\. oturumlar (id, kullanici\_id, baslangic, bitis, ort\_gecikme\_ms) \[1:N Bire-Çok İlişki\]:** Her kullanıcının sürüş oturumları ve ortalama gecikme istatistikleri.  
* **5\. olay\_turleri (id, ad):** 'engel\_uyarisi', 'baglanti\_koptu', 'park\_denemesi', 'dusuk\_pil' kategorileri.  
* **6\. olaylar (id, oturum\_id, tur\_id, zaman, not\_metni) \[1:N Bire-Çok İlişki\]:** Oturum sırasında gerçekleşen tüm sistem olayları.  
* **7\. park\_detaylari (olay\_id \[PK & FK\], hizalama\_hatasi\_cm, sure\_sn, basarili) \[1:1 Bire-Bir İlişki\]:** Yalnızca park denemesi olaylarına ait ArUco hizalanma süresi ve başarı kaydı.  
* **8\. fotograflar (id, oturum\_id, olay\_id, dosya\_yolu, zaman) \[1:N Bire-Çok İlişki\]:** Arayüzden yakalanan anlık fotoğrafların zaman damgalı dosya yolu arşivi.

# **7\. Yazılım Mimarisi, İletişim Protokolü ve Ders Başarı Ölçütleri**

## **7.1. Kod Deposu Klasör Yapısı**

Projenin Antigravity IDE ve versiyon kontrol disiplinine uygun dizin mimarisi:

* **firmware/:** ESP32-S3 PlatformIO/Arduino C++ gömülü kodları (include/pins.h, include/secrets.example.h içerir).  
* **server/:** Python FastAPI \+ WebSockets \+ SQLite arka plan servisi.  
* **web/:** HTML/CSS/JS tabanlı parola korumalı kontrol arayüzü.  
* **docking/:** OpenCV kamera kalibrasyon ve ArUco Adım-Dur-Bak-Düzelt park kontrolcü modülü.  
* **tests/:** pytest birim/kayıtlı-kare testleri ve Matplotlib ölçüm/grafik betikleri.  
* **docs/:** Şemalar ve ölçüm CSV dosyaları (.env.example ve .gitignore kökte yer alır).

## **7.2. WebSocket Mesaj Sözleşmesi (Özet)**

**Robot \-\> Sunucu:** Binary JPEG video kareleri; JSON telemetri (type: telemetry, dist\_fl, dist\_fr, dist\_rear, v\_bat, charging, brake\_active, tilt\_angle); Komut onayı (type: ack, seq).  
**Sunucu \-\> Robot:** JSON sürüş komutları (type: drive, seq, left, right, duration\_ms); Servo komutları (type: servo, seq, tilt); Mod/fren komutları (type: mode, brake\_override, docking\_active); Kalp atışı (type: heartbeat, ts).

## **7.3. Başarı Ölçütleri ve Ölçüm Planı**

* **Park Başarısı:** İstasyonun 1 m önünden 0, \+20 ve \-20 derece açılardan toplam 20 denemede en az 16 başarı, her deneme \<= 90 sn, ADC şarj algılama ve cetvelle son hizalama hatası kaydı.  
* **Bağlantı Kesme (Fail-Safe):** 10/10 denemede \<= 1 saniye içinde durma.  
* **Engel Freni:** 0,3 m/s hızla yaklaşmada 10/10 engele değmeden durma ve şeritmetre ölçümü.  
* **Görüntü ve Gecikme:** 320x240 çözünürlükte internet üzerinden \>= 10 FPS; yerel ve uzak sunucuda 200'er komut gecikmesi ölçümü (medyan \< 300 ms ve 95\. yüzdelik); ekran-saat yöntemiyle 30 fotoğraflık görüntü gecikmesi ölçümü.  
* **Güvenlik, Depo Disiplini ve AI Beyanı:** Router'da sıfır açık port, parolasız erişim kapalı, gizli bilgi depoya girmez, dönem boyunca küçük ve düzenli Git commit'leri atılır, tüm ölçüm verileri SQLite'tan CSV'ye aktarılır ve final raporunda yapay zekâ araç kullanım beyanı eklenir.