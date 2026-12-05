# **PROJE TANITIM VE DETAYLI TASARIM RAPORU**

## **Uzaktan Sürülebilen Kameralı Ev İçi Gözetim Robotu ve Otomatik Hizalamalı Şarj İstasyonu**

**Proje Kodu:** ROB-24  
**Hazırlayan:** Çağrı Şahinkaya  
**Öğrenci No:** 23103021083  
**Kurum:** Kayseri Üniversitesi — Mühendislik ve Tasarım Fakültesi  
**Bölüm:** Bilgisayar Mühendisliği  
**Ders Kapsamı:** Robotik / Bilgisayar Tasarım Uygulamaları  
**Tarih:** Aralık 2026 (Güncel Sürüm — v3.3)

---

# **1\. Projenin Amacı, Kapsamı ve Çözülen Problem**

Standart ev içi güvenlik kameraları sabit bir duvara veya rafa monte edildiği için yalnızca tek bir açıyı görebilmekte; diğer odalar, masa altları, koltuk arkaları veya kapı girişleri gibi kör noktaları görüntüleyememektedir.

Bu projenin amacı; evdeki Wi-Fi ağına bağlı 4 tekerlekli (4WD) bir mobil robotu, kullanıcı evde yokken (okulda, işte veya şehir dışındayken) internet üzerinden öncelikli olarak HTML/CSS/JavaScript tabanlı web arayüzü (zaman kalırsa opsiyonel aşama olarak **Flutter** mobil uygulaması) aracılığıyla uzaktan sürerek (teleoperasyon) evi canlı olarak kontrol edebilmektir. Çift yönlü sesli iletişim donanımı bu dönemin çekirdek teslim kapsamı dışında tutulmuştur. Geliştirilecek sistem sayesinde kullanıcı:

* **Kapsamlı Gözetim:** Evde yalnız kalan evcil hayvanını (mama/su kabı kontrolü dahil) veya bakıma muhtaç/yaşlı bir yakınını kör nokta kalmadan uzaktan kontrol edebilecek,  
* **Açılandırılabilir Kamera:** 2 adet SG90 Pan-Tilt servo motor (açı sınırlı ve yavaş dönüş) yardımıyla yukarı-aşağı (**Tilt**) ve sağa-sola (**Pan**) açılandırılabilen kamerasıyla hem zemin seviyesini (masa/koltuk altlarını) hem de yüksek yüzeyleri canlı izleyip anlık fotoğraf çekebilecek,  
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
* Sunucudan gelen sürüş komutlarını L298N motor sürücüye ve kamera açı komutlarını 2 adet SG90 Pan-Tilt servo motora (açı sınırlı ve yavaş dönüş) uygulamak,  
* Acil engel sınırında yerel engel frenini devreye sokmak, 1 saniyelik kalp atışı (heartbeat) fail-safe korumasını kart üstünde çalıştırmak, her sürüş komutuna sıra numarasıyla (seq) onay (ACK) döndürmek ve iki ADC1 pini üzerinden pil voltajı ile şarj temas gerilimini okumaktır.

## **2.2. Yardımcı Ses ve Ekran Düğümü (Faz 2 — Dönem Sonrası Genişletme)**

Ana ESP32-S3 CAM kartı üzerinde kamera kullanıldığında geriye kalan 12 kullanılabilir GPIO pini motor sürücü (4 pin), Pan-Tilt servolar (2 pin), ultrasonik sensörler (4 pin) ve ADC voltaj/şarj okuma hatları (2 pin) tarafından doldurulmaktadır. Çift yönlü sesli iletişim (I2S mikrofon ve amfi) ve ek ekran modülleri mevcut dönem çekirdek tesliminin kapsamı dışında bırakılmış olup, dönemsel genişletme (Faz 2\) olarak iki alternatif mimariyle planlanmıştır:

* **Seçenek A (Önerilen ve Şemada Gösterilen — Yardımcı LILYGO ESP32-S3 Düğümü):** Elde mevcut olan ekranlı **LILYGO T-Display ESP32-S3** kartı, gevşek bağlı (*loose coupling*) ikinci bir düğüm olarak şasi üzerine yerleştirilir. INMP441 dijital mikrofon ve MAX98357A amfi \+ 4 Ohm 3W 40 mm hoparlör bu karta bağlanır. Kart kendi Wi-Fi bağlantısıyla doğrudan Python sunucusuna bağlanır; böylece ana karttan hiçbir pin harcanmaz ve ses işlemleri sürüş/kamera performansını etkilemez. Ayrıca LILYGO üzerindeki dahili renkli ekranda bağlantı durumu, IP adresi ve batarya bilgisi gösterilir.  
* **Seçenek B (Alternatif — PCA9685 I2C PWM Çoğaltıcı):** Tek ESP32-S3 CAM kullanılarak I2C hattı üzerinden 16 kanallı PCA9685 çoğaltıcı kart eklenir; motor ve servo sinyalleri bu çoğaltıcıya taşınarak ana kartta ses modülleri için pin açılır.

## **2.3. Sunucu ve Görüntü İşleme Katmanı (Python \+ FastAPI \+ OpenCV \+ WebSockets)**

Modem dış ağdan doğrudan robota erişime izin vermeyeceği için, ortada bir "buluşma noktası" olarak Python 3 \+ FastAPI \+ Uvicorn \+ WebSockets ve OpenCV 4.7+ (cv2.aruco.ArucoDetector, DICT\_5X5\_50) tabanlı sunucu çalışır. Uzak sunucu (VPS \+ TLS) kullanıldığında sunucu yalnızca aktarma (relay) görevi görür, görüntüyü diske yazmaz ve tüm kayıtlar yerel bilgisayarda tutulur. Çekirdek teslimde (Faz 1\) temel oturum, olay ve ölçüm loglaması ile CSV dışa aktarımı SQLite üzerinde çalıştırılır; 8 tablolu tam ilişkisel yetkilendirme ve yerel fotoğraf arşivi şeması ise Faz 2 / BTU aşamasında tamamlanır.

* **Otomatik Park Görüntü İşleme:** Şarj istasyonuna park etme sırasında kullanılan OpenCV (`cv2.aruco`, `DICT_5X5_50` sözlüğü) algoritması doğrudan güçlü Python sunucusunda çalışır. Poz kestirimi (uzaklık, yanal kayma, açı farkı) için kamera kalibrasyon matrisinin (camera\_matrix, dist\_coeffs) tanımlanması şarttır.  
* **Hizalama Komut Üretimi:** Park döngüsü sürekli hareketle değil "Adım-Dur-Bak-Düzelt" (Step-Stop-Look-Correct) yaklaşımıyla çalışır. Sunucu ArUco işaretçisinin koordinatlarını hesaplayıp robota adımlı komutlar gönderir; son 20 cm'de adımlar küçültülür. ArUco işaretçisi üst üste 5 karede tespit edilemezse robot körlemesine ilerlemeyip durur ve operatöre uyarı verir.

## **2.4. Web ve Mobil Kontrol Arayüzü (Web UI / Flutter)**

Öncelikli arayüz parola korumalı Web UI (HTML/CSS/JS) olup, kimlik doğrulama ve gizli bilgiler yalnızca .env dosyasında tutulur ve kod deposuna kesinlikle girmez. Kullanıcı arayüz üzerinden:

* Canlı kamera görüntüsünü izler,  
* Yön tuşları / sanal joystick ile robotu ve kamera açısını (Pan ±45° \[45°–135°\] ve Tilt \-15° / \+30° \[75°–120°\] eksenleri açı sınırlı ve yumuşak adımlı; park modunda her iki eksen 90° merkeze kilitlenir) kontrol eder,  
* Ön/arka engellere olan mesafeyi (cm), pil durumunu ve komut gecikmesini (ms) anlık görür,  
* Anlık fotoğraf yakalar (Faz 2 genişletmesi ile bas-konuş ses gönderir veya tek tuşla ikaz sesi çalar),  
* **"Park Et"** butonuyla otomatik şarj hizalamasını başlatır veya **"Park İptal"** / **"Engel Frenini Yok Say"** butonlarıyla manuel kontrole geçer.

---

# **3\. Donanım Tasarımı, Güç Bütçesi ve Güvenlik Mekanizmaları**

## **3.1. 4WD Şasi, L298N Motor Sürücü ve Ağırlık/Taşıma Kapasitesi Analizi**

* **Taşıma Kapasitesi ve Ağırlık Hesabı:** Robot üzerine eklenecek tüm bileşenlerin toplam ağırlığı yaklaşık **\~360 gramdır** (2× 18650 pil \+ yuva \+ BMS: \~120g, L298N: \~26g, ESP32-S3 CAM \+ LILYGO: \~35g, 2× SG90 \+ Mini Pan-Tilt kiti: \~40g, 3× HC-SR04: \~36g, 2× LM2596 \+ şarj modülü \+ hoparlör/amfi: \~55g, kablolar ve mini breadboard: \~45g). 4WD şasideki 4 adet 1:48 redüktörlü sarı TT DC motor (\~0.8 kg·cm tork/motor), 4 çeker yapısıyla düz zeminde 1.200–1.500 gram ek yük taşıyabildiği için \~360 gramlık yükü hiçbir zorlanma olmadan taşır.  
* **L298N Gerilim Uyumu:** 2S pilden gelen 7.4V–8.4V gerilim doğrudan L298N motor beslemesine verilir. L298N'in \~1.8V–2.0V iç gerilim düşümü sayesinde 6V DC motorlara tam ideal çalışma gerilimi olan **\~5.6V–6.4V** ulaşır.  
* **L298N Jumper ve PWM Yapılandırması:** Harici LM2596 regülatörü ile çakışmaması ve pil zayıfladığında mantık beslemesinin düşmemesi için L298N üzerindeki dahili 5V regülatör jumper'ı (`5V_EN`) sökülür; kartın mantık devresinin (`VSS`, ~36 mA) kararlı çalışması için `LM2596 #2` (`5,00 V` — Klemens 3) çıkışından L298N'in 3'lü mavi güç klemensindeki `+5V` gözüne 1 ince kırmızı kablo bağlanır. ENA ve ENB hız pinlerindeki jumper'lar takılı bırakılsa bile ESP32-S3 üzerinde IN1–IN4 pinlerinden PWM (LEDC) uygulanarak \~0,3 m/s kontrollü yaklaşma hızı ve 4WD kaymasını azaltan kısa dönüş darbeleri üretilir. 2S 5A BMS koruma kartının ani ters akımda (4A–5A üzeri) kilitlenmesini önlemek için gömülü yazılımda yön değişimlerinde yaklaşık 100 ms duraklama ve yumuşak PWM hızlanma rampası uygulanır.  
* **Mini Pan-Tilt ve Kısa Kamera Şerit Kablosu Montajı (Plan A):** 2 adet SG90 9g servo ve Robotistan Mini Pan Tilt Demonte Kit (\~38x36 mm üst platform) kullanılır. OV2640 şerit kablosu çok kısa olduğundan ESP32-S3 CAM kartının tamamı başlığa yerleştirilir. Pin başlıkları standart şekilde arkaya (kamera tersine) lehimlenir; pinlerin dik plakaya çarpmaması için kart sırtının orta boşluğuna \~1,5–2 cm kalınlığında dar dekota/çift taraflı köpük bant takozu (veya laboratuvarda 3D yazıcı imkânı varsa arkası açık kızak tutucu) uygulanır. Kablo demetinde arkada 6–8 cm gevşek S-kıvrımı bırakılır ve servo hareketleri yazılımla yavaşlatılıp sınırlandırılır. (B Planı: Yaklaşık 14 kabloluk demet 9g SG90 servoları mekanik olarak zorlarsa ince esnek silikon kablolara geçilir; gerekirse uzun şerit kablolu \[75–150 mm\] OV2640 modülüyle yalnızca lens hareket ettirilir veya sürüş/sensör görevleri şaside sabit duran LILYGO düğümüne aktarılır.)

## **3.2. Güç Mimarisi: 2× 18650 Pil, 2S BMS, Regülasyon ve Koruma Devreleri**

* **Neden 2 Adet Seri 18650 Pil (2S — 7.4V–8.4V)?:** Güç kaynağı olarak 2 adet 18650 (2600 mAh) pil seri bağlanarak 7.4V–8.4V gerilim elde edilir. Tek bir lityum pil 3.7V ürettiği için L298N'in 2V kaybından sonra motorları ve LM2596 regülatörleri beslemeye yetmez.  
* **2S 5A BMS Koruma Modülü (B+, B-, BM, P+, P-) ve Ana Güç Anahtarı:** Pilleri aşırı şarj, aşırı deşarj ve aşırı akıma karşı korumak için yuvarlak 2S 5A BMS Koruma Modülü (B+, B-, BM, P+, P-) kullanılır (pil yuvasının iki pil arasındaki orta metal köprüsü `BM` ucuna bağlanır). Pil yuvasındaki ince fabrikasyon kablolar 3–4 cm'ye kısaltılıp BMS çıkışından itibaren 22 AWG silikon güç kablosuna geçirilir; 5x10 cm delikli plaket (`+8.4V` ve `Ortak GND` bakır baraları), 4 adet 2 pinli vidalı PCB klemens (kalın güç kabloları için) ve `1×40` şeritten kesilen erkek pin header blokları (ince sensör/servo/ESP32 fişleri için) ile temiz güç dağıtımı sağlanır. `BMS P+` çıkışına sistemi açıp kapatabilmek için 2. kat sağ orta yan kanattaki fabrikasyon dikdörtgen yuvaya oturan `KCD1-11` (`15×21 mm`) tırnaklı On/Off ana güç anahtarı eklenir.  
* **2 Adet Bağımsız LM2596 Regülatör ve Voltaj Ayarı:** Voltaj çökmelerini önlemek için iki adet LM2596 (8.4V → 5V) regülatör kullanılır ve ilk bağlantıda multimetre ile mutlaka tam 5,00 V'a ayarlanır:  
  * **LM2596 \#1 (5.0V):** Yalnızca ana ESP32-S3 CAM kartını ve 3 adet HC-SR04 sensörü besler (temiz ve kesintisiz güç hattı).  
  * **LM2596 \#2 (5.0V):** 2 adet SG90 Pan-Tilt servosunu ve L298N'in harici `+5V` mantık beslemesini (~36 mA) besler; çıkışına baştan boş bir 2 pinli vidalı klemens bağlanarak Faz 2'de LILYGO T-Display S3 ve MAX98357A amfi \+ 4 Ohm 3W hoparlörün sök-tak yapılmadan bağlanması sağlanır.  
* **Uzun Süreli Açık Kalma ve Termal Yönetim:** Robot şarj istasyonunda günlerce (5–10 gün) beklerken OV2640 kameranın ısınmaması için "Talep Üzerine Yayın" (*On-Demand Streaming*) uygulanır; kullanıcı uygulamadan bağlanmadığı sürece kamera uyku modunda tutulur, yalnızca Wi-Fi dinlemede kalır. Tüm kartların toprak (GND) hatları ortak bağlanır.  
* **Brownout ve Parazit Koruması:** Her iki LM2596 regülatörünün çıkışına 470uF 16V elektrolitik kondansatör ile 100nF seramik kondansatör paralel bağlanır.  
* **Pil Voltajı Telemetrisi:** GPIO 3 (ADC1\_CH2) pinine üstte 47 kΩ, altta 22 kΩ dirençle gerilim bölücü (8,4 V pil → en fazla 2,68 V) ve GPIO 3 \- GND arasına 100nF filtre kondansatörü bağlanır (GPIO 2 üzerindeki dahili IO2 LED'inin yüksek dirençli gerilim bölücüyü bozmaması için saf ADC1 pini olan GPIO 3 seçilmiştir); yazılımda çoklu okuma ortalaması alınır.

## **3.3. Kademeli Ultrasonik Engel Algılama ve Echo Direnç Bölücü**

* 2 ön (sol ve sağ) ve 1 arka HC-SR04 sensör ortak 1 Trigger pini ve 3 ayrı Echo pini kullanır. Sensörler mavi plastik tutucu braketlerle (kısa devre riski olmadan) şasinin üst katına / ön alçak braket konumuna, huni ve şarj vidası hizasından taşmayacak şekilde dik monte edilir.  
* **Direnç Bölücü Koruma:** HC-SR04 sensörlerinin 5V Echo çıkışını ESP32-S3'ün 3.3V toleransına düşürmek için her Echo hattında üstte 2,2 kΩ, altta seri bağlı 2,2 kΩ \+ 1 kΩ (toplam 3,2 kΩ) direnç kullanılarak sinyal 2,96 V güvenli seviyesine düşürülür.  
* **Kademeli Uyarı ve Esnek Fren Mantığı:** Robotun dar geçişlerde veya şarj istasyonuna yanaşırken kısıtlanmaması için 15–20 cm mesafede motorlar durdurulmaz, yalnızca arayüzde "Yakın Engel Uyarısı" gösterilir. Sadece acil çarpışma sınırında (\<6–8 cm) otomatik fren devreye girer. Ayrıca **"Park Et"** modunda veya kullanıcı **"Engel Frenini Yok Say"** butonuna bastığında bu fren yazılımsal olarak devre dışı bırakılır; böylece robot şarj istasyonuna 0 cm temas edene kadar rahatça yanaşabilir.

## **3.4. Bağlantı Kopması Koruması (Fail-Safe / Timeout)**

Sürüş sırasında Wi-Fi veya internet bağlantısı kesilirse, robotun son aldığı komutta takılı kalıp eşyalara çarpmaması için kalp atışı (heartbeat) kesildiğinde en geç 1 saniye (1000 ms) içinde motorlar yerel olarak durdurulur (hedef 500–1000 ms; 10/10 testte \<= 1 sn).

## **3.5. Kamera Destekli (ArUco) Şarj İstasyonu ve Elektriksel Güvenlik**

* **Fiziksel Huni ve İstasyon Gövdesi:** 4–5 mm mat siyah Dekota/Foreks veya fotoblok (ilk prototipte çift kat kalın karton) kullanılarak 25x25 cm alt taban, 25x25 cm arka dik duvar, 2 adet 25x5 cm içe daralan huni kılavuz çıtası ve 10x10 cm kareden çapraz kesilen 90° arka destek üçgenleri oluşturulur; istasyonda 2 adet 10x10 cm FR2 bakır plaket temas şeridi ve mat A4 kâğıda basılı ArUco DICT\_5X5\_50 etiketi yer alır.  
* **İstasyon Beslemesi ve Sigorta:** İstasyona Xiaomi 5V 3A (33W MDY-16-EF) USB-A adaptör \+ 1,5 m USB-A to Type-C kablo \+ Type-C Breakout kartı (alternatif 5.5x2.1 mm Dişi DC Jack) bağlanır. Adaptör çıkışında birincil kısa devre koruması olarak 2A 5x20 mm cam sigorta \+ kablolu sigorta yuvası (yedek/alternatif 1,5A PTC termistör) kullanılır. 1. ve 2. kat en ön burun ağzı arasına yerleştirilen `8×3 cm` dikey siyah Dekota ön tampon üzerindeki (aralarında `5–6 cm` mesafe ile öne yatay bakan) `2× M3` metal temas vidasından (`Sol = +`, `Sağ = -`) giren gerilim, araç içindeki 2S 8.4V 2A Type-C step-up şarj modülüne iletilir.  
* **Schottky Diyot (Ters Akım Koruması):** Ön tampon (+) vidası ile 2S 8.4V 2A Type-C şarj modülü VIN+ girişi arasına birincil olarak 3A 40V 1N5822 Schottky diyot (düşük akım yedeği 1N5819; yüksek kayıplı 1N5408 kullanılmaz) seri bağlanır (`gümüş halkalı uç` şarj modülü `VIN+` tarafına). Diyot pil geriliminin dışarıdaki vidalara çıkmasını engeller. Montaj sırasında 5 V adaptör çıkışından sigorta, kablo, bakır temas yüzeyi ve 1N5822 diyot (\~0,35–0,45 V) kayıpları geçildikten sonra şarj yükü altında 2S şarj modülü VIN+ girişinde en az 4,5 V gerilim kaldığı multimetre ile doğrulanır.  
* **Şarj Temas Algılama ve Kablolama:** Kenetlenme doğrulaması doğrudan `GPIO 1 (ADC1_CH0)` üzerinden, `1N5822` diyottan **önce** (ön `+` şarj vidası tarafından) alınan 5 V temas geriliminin `22k/22k` gerilim bölücü \+ `100nF` filtre kondansatörü ile `2,50 V` seviyesine düşürülerek okunmasıyla yapılır. (Önceki taslaklarda düşünülen MC-38 manyetik reed anahtarı, pin ekonomisi ve hoparlör mıknatısı etkileşimi nedeniyle tasarımdan tamamen çıkarılmıştır.) Güç hatlarında 22 AWG kırmızı/siyah silikon güç kablosu ve 3 mm / 8 mm ısıyla daralan makaron kullanılır.

# **4\. Sistem ve Donanım Yerleşim Şeması ile İki Katlı Fiziksel Montaj Planı**

\[TAM SAYFA ŞEMA ALANI: Aşağıdaki "A4 Tam Sayfa Dikey Şema" görselini (`docs/devre_semasi.png`) buraya yapıştırınız — Bu sayfa Şekil 1'e ayrılmıştır\]  
*Şekil 1: ROB-24 Sistem, Elektrik ve Donanım Yerleşim Şeması — Ayrıntılı IEC-60617 elektrik şeması `docs/devre_semasi.png`, adım adım montaj planı `DonanımAdımlar.md` ve bacak bacak bağlantı haritası `baglantilar.md` dosyalarında sunulmuştur.*

## **4.1. İki Katlı 4WD Şasi Fiziksel Yerleşim, Sabitleme ve Kablolama Planı**

4WD şeffaf akrilik şasinin iki katı birbirine köşelerdeki **4 adet `L30` (`30 mm`) pirinç aralayıcı** ile bağlanır. Şasi yönü kesin olarak sabitlenmiştir: **`3+3` dikdörtgen yarıklı geniş uç = ÖN**, **`4+4` dikdörtgen yarıklı uç = ARKA**. İki kat arasındaki kablolar, sarı motorların iç yanındaki **4 adet büyük `+` şeklindeki fabrika yarığından** geçirilir.

### **1. Kat (Alt Kat — 30 mm Tavan Boşluğu: Güç, Şarj ve Sürüş Katı)**

| Bileşen | 1. Kattaki Konumu | Sabitleme Yöntemi | Elektrik / Bağlantı Özeti |
| :--- | :--- | :--- | :--- |
| **4× Sarı TT DC Motor + Tekerlekler** | 4 köşe (alt plaka üst yüzeyi, bakır kulaklar şasi içine dönük) | Kendi `M3×30` metal vidaları + somun | Sol 2 motor paralel `L298N OUT1–OUT2`; sağ 2 motor paralel `L298N OUT3–OUT4` |
| **Kırmızı `L298N` Motor Sürücü** | Ön-Orta (`3+3` tarafı) | Altına `~1 mm` şeffaf çift taraflı silikon bant **2 kat üst üste (`~2 mm`)** *(10 mm ayak TAKILMAZ, 30 mm tavana çarpar)* | `ENA/ENB` jumper kapakları TAKILI, `5V_EN` SÖKÜLÜ; `+12V/GND` → `5×10` `+8.4V/GND`; **`+5V` gözü ← `5×10` Klemens 3 (`5.00V`, ~36 mA)**; `IN1–IN4` → `ESP32 GPIO 14, 21, 47, 48` |
| **Yeşil `2S 8.4V 2A` Şarj Modülü** | Ön-Sağ (`L298N` yanı, Type-C erişilebilir) | Şeffaf çift taraflı silikon bant | `VIN` ← `1N5822` diyot gümüş uç; giriş `GND` ← Sağ `-` şarj vidası; çıkış `BAT/GND` → `BMS P+/P-` *(montaj öncesi giriş/çıkış GND ortaklığı buzzer ile teyit edilir)* |
| **Ön Şarj Tamponu (`2× M3` Vida) + `1N5822`** | 1. ve 2. kat en ön burun ağzı arası (`8×3 cm` dikey siyah Dekota) | Şeffaf çift taraflı silikon bant / Dekota destek (`1N5822` kablo üstü `8 mm` makaronlu) | Aralarında `5–6 cm` boşluk: Sol `+` → `1N5822` (diyot öncesi düğüm → 2. kat `GPIO 1` bölücüsü); Sağ `-` → Şarj giriş `GND` |
| **2× Mavi `LM2596` Regülatör (`5,00 V`)** | Orta Koridor (4 sarı motorun tam ortası, alt alta — *yan kanatlara konulmaz*) | Şeffaf çift taraflı silikon bant (veya delik uyarsa `10 mm` M3 plastik ayak) | `IN+/IN-` ← `5×10` `+8.4V / Ortak GND`; `#1 OUT+` → Klemens 2 (`ESP32 + HC-SR04`); `#2 OUT+` → Klemens 3 & 4 (`SG90 + L298N +5V + Faz 2`) |
| **Yuvarlak Mavi `2S 5A BMS`** | Arka-Orta (pil yuvası önü) | Şeffaf çift taraflı silikon bant | `B+, B-, BM (3.7V orta)` ← Pil Yuvası; `P+` → `On/Off` + Şarj `BAT`; `P-` → `5×10 Ortak GND` + Şarj çıkış `GND` |
| **Siyah 2'li `18650` Pil Yuvası** | En Arka (`4+4` tarafı, iki arka pirinç direk arası, yatay) | Şeffaf çift taraflı silikon bant + alttaki yarıklardan `1` ince kablo bağı (cırt) | Kırmızı/siyah uçlar 3–4 cm kısaltılarak `BMS B+/B-`'ye; arka orta metal köprü `BMS BM`'ye bağlanır |

### **2. Kat (Üst Kat — Faz 1 Beyin/Sensör/Güç Dağıtım + Faz 2 Ayrılmış Ses/Ekran Alanı)**

| Bileşen | Faz | 2. Kattaki Konumu | Sabitleme Yöntemi | Elektrik / Bağlantı Özeti |
| :--- | :---: | :--- | :--- | :--- |
| **Mini Pan-Tilt + `2× SG90` + `ESP32-S3 CAM`** | Faz 1 | Ön-Orta (büyük yuvarlak deliğin tam üstü) | **Sadece şeffaf silikon bant veya plastik M3 vida** *(altta `L298N` soğutucusu olduğu için metal vida kullanılmaz)*; ESP32 sırtında `1,5–2 cm` köpük/Dekota takoz | `5V/GND` ← `5×10` Klemens 2 Pin Header; Servolar güç ← Klemens 3 Pin Header; Sinyaller: `GPIO 2, 42` ve `include/pins.h` (12/12 pin) |
| **`5×10 cm` Delikli Plaket (Güç Panosu)** | Faz 1 | Orta Göbek (**dikine**, kahverengi düz yüz yukarı) | 4 köşede `10 mm` M3 plastik aralayıcı + somun (veya kalın köpük/silikon takoz) | `4× 2 pinli klemens` (kalın `22 AWG`) + **`5'li / 4'lü / 8'li erkek pin header`** (ince fişler), `2× 470µF`, `2× 100nF`, `+8.4V` ve `Ortak GND` baraları (**Klemens 4** Faz 2 hazır) |
| **Siyah `KCD1-11` On/Off Anahtarı** | Faz 1 | Sağ Orta Yan Kanat (fabrikasyon `13×19 mm` dikdörtgen yuva) | Tırnaklı geçme (*dışarıda masada lehimlenip makaronlandıktan sonra oturtulur*) | `BMS P+` → Anahtar → `5×10` Plaket `Klemens 1 (+8.4V)` *(USB'den kod atılırken daima `O` Kapalı tutulur)* |
| **Beyaz Mini Breadboard** | Faz 1 *(+Faz 2 alt)* | İki arka motorun üst ortası (yatay) | Kendi alt yapışkanı / şeffaf silikon bant | **Üst 17 sütun (Faz 1 — sıfır atlamalı dizilim):** `Sütun 4, 11, 16 = GND`, Ön-Sağ `7→6→5→4`, Pil `13(+8.4V)→12(GPIO3)→11(GND)`, direnç bacakları kısa kesilir. **Alt 17 sütun:** Faz 2 `MAX98357A` |
| **3× `HC-SR04` + Mavi Tutucular** | Faz 1 | Ön-Sol, Ön-Sağ ve En Arka-Orta *(ön ikisi huni ve şarj vidası hizasından taşmayacak şekilde içeri alınır)* | Şeffaf çift taraflı silikon bant (+ isteğe bağlı ince cırt) | `VCC/GND` ← kesinlikle `5×10` Klemens 2 / `Ortak GND` Pin Header'ı; Ortak `Trig` ← Beyaz Breadboard `Sütun 17` (`GPIO 38`); `Echo`'lar → `2.2k/3.2k` bölücü → `GPIO 39, 40, 41` |
| **Yeşil Mini Breadboard + `LILYGO T-Display S3`** | Faz 2 | Arka-Sağ (orta oluk **dikine**, USB-C soketi arkaya dönük) | Alt yapışkan / silikon bant (`LILYGO` 24 pinle doğrudan breadboarda oturur) | `5V/GND` ← `5×10` **Klemens 4**; `I2S_NUM_0`: `GPIO 1, 2, 17` (Amfi); `I2S_NUM_1`: `GPIO 10, 11, 12` (Mikrofon) *(1. kata 0 kablo, ana ESP32'ye 0 kablo!)* |
| **Mor `MAX98357A` + `40 mm` Hoparlör + `INMP441`** | Faz 2 | `MAX98357A`: Beyaz Breadboard alt yarısı; `Hoparlör`: Arka-Sol; `INMP441`: 6 dişi-erkek jumperla üst yüzeyde | `MAX98357A` breadboarda saplı; Hoparlör ve `INMP441` silikon bantla *(ses deliği açık)* | `MAX98357A VIN` ← Klemens 4 (`5.00V`); **`INMP441 VDD` ← SADECE `LILYGO 3V3` (`3.3V`)**; Hoparlör → `MAX98357A` klemensi |

# **5\. Kullanılacak Donanım, Pin Planı ve Tahmini Bütçe Tabloları**

## **5.1. Ana ESP32-S3-N16R8 WROOM CAM Pin Dağılım Tablosu (Tablo 1\)**

**Tablo 1:** Ana ESP32-S3-N16R8 GPIO pin planı (tüm pinler kök dizindeki include/pins.h içinde tanımlanır; OV2640 \[GPIO 4–13, 15–18\], PSRAM \[GPIO 35–37\], USB \[GPIO 19,20\], UART0 \[GPIO 43,44\] ve kullanılmayan Strapping \[GPIO 0,45,46\] pinleri ayrılmıştır; toplam 12 kullanılabilir GPIO pini tanımlıdır. Not: MicroSD yuvasına bağlı GPIO 38–40 pull-up dirençleri \[kart takılı olmadan\] ve GPIO 48 dahili RGB LED hattı ilk donanım testinde doğrulanır.)

| Donanım / Fonksiyon | Pin Bağlantısı / Açıklama |
| :---- | :---- |
| Şarj Temas Algılama (ADC) | GPIO 1 (ADC1\_CH0) — 22k / 22k gerilim bölücü \+ 100nF (5 V → 2,50 V) |
| Pil Voltajı Ölçümü (ADC) | GPIO 3 (ADC1\_CH2) — 47k / 22k gerilim bölücü \+ 100nF (maks. 2,68 V; dahili LED yükü yok, fabrika çıkışında JTAG eFuse yakılı olmadığından normal boot'u etkilemez) |
| L298N Motor Sürücü (IN1, IN2, IN3, IN4) | GPIO 14, 21, 47, 48 (PWM / LEDC destekli) |
| 3× HC-SR04 Ortak TRIG | GPIO 38 |
| 3× HC-SR04 ECHO (Ön-Sol, Ön-Sağ, Arka) | GPIO 39, 40, 41 — 2,2k / 3,2k direnç bölücülü (5 V → 2,96 V) |
| Kamera Pan Servo (SG90, Sağ-Sol) | GPIO 2 — 45°–135° (±45°, merkez 90°; dijital PWM çıkışı olduğundan dahili IO2 LED'i sürüşü etkilemez). (B Planı: Donanım çakışması olursa arka HC-SR04 iptal edilip GPIO 41 kullanılır.) |
| Kamera Tilt Servo (SG90, Yukarı-Aşağı) | GPIO 42 — 75°–120° (-15° / \+30°, merkez 90°) |
| Yardımcı Ses Modülü (Faz 2\) | LILYGO T-Display ESP32-S3 üzerinde bağımsız (Ana karttan 0 pin) |

## **5.2. Donanım Bileşenleri ve Gerçekleşen Maliyet Tablosu (Tablo 2\)**

**Tablo 2:** ROB-24 donanım bileşenleri, adetleri ve fatura bazlı gerçekleşen maliyet dökümü (Trudyo, Robolink ve Motorobit faturaları baz alınmıştır; KDV dahildir)

| Bileşen / Açıklama | Miktar | Gerçekleşen / Tahmini Tutar (TL) |
| :---- | :---- | :---- |
| **Kontrol ve Kamera:** ESP32-S3-N16R8 WROOM CAM Geliştirme Kartı \+ OV2640 Kamera | 1 Adet | 1.202,68 TL (Fatura) |
| **Gövde ve Sürüş:** 4WD Robot Araba Şasi Kiti (459,38 TL) \+ 3× HC-SR04 Sensör Tutucu (76,50 TL) | 1 Set | 535,88 TL (Fatura) |
| **Motor Sürücü:** L298N Çift Kanallı DC Motor Sürücü Kartı | 1 Adet | 84,19 TL (Fatura) |
| **Kamera Hareketi:** 2× SG90 9g 180° Servo Motor (114,34 TL) \+ Robotistan Mini Pan Tilt Demonte Kit (\~38x36 mm, temin edildi) | 1 Set | 114,34 TL \+ Pan-Tilt Kiti (Mevcut, \~120–160 TL) |
| **Mesafe ve Voltaj Bölücüler:** 3× HC-SR04 Sensör (143,94 TL) \+ Dirençler \[2.2k(8), 1k(9), 22k(10), 47k(10): 26,62 TL\] *(MC-38 iptal edildi)* | 1 Set | 170,56 TL (Fatura) |
| **Güç ve Koruma:** 2× 18650 2600mAh Pil (392,68 TL), 2'li Pil Yuvası (25,53 TL), 2S 5A BMS (67,50 TL), 2× LM2596 (82,62 TL), 470uF(3) & 100nF(10) Kondansatör (27,00 TL), KCD1-11 On/Off Anahtar (mevcut) | 1 Set | 595,33 TL \+ Anahtar (Mevcut) |
| **Şarj ve İstasyon:** 2× 10x10cm FR2 Bakır Plaket (52,52 TL), 2S 8.4V 2A Type-C Şarj Modülü (79,50 TL), 4× 1N5819 (24,00 TL), Type-C Breakout (24,00 TL), 2× Sigorta Yuvası \+ 10× 2A Cam Sigorta (31,20 TL), 4× 1N5822 3A Diyot (19,97 TL), 4× 1.5A PTC (9,98 TL), 1,5m USB-A to Type-C Kablo (56,16 TL); Xiaomi 5V 3A Adaptör (mevcut), Somafix S663 Yapıştırıcı (mevcut), 4–5mm Siyah Dekota/Fotoblok (yerel temin) | 1 Set | 297,33 TL \+ Yerel Dekota (\~100–200 TL) |
| **Montaj, Kablolama ve Prototipleme:** 4m 22 AWG Silikon Kablo (87,36 TL), 3mm & 8mm Makaron (36,19 TL), Delikli Plaketler 5x5 & 5x10cm (33,88 TL), 4× 2 Pinli Klemens (27,46 TL), Breadboardlar \[2 orta \+ 2 mini: 96,82 TL\], Erkek/Dişi Pin Headerlar (29,36 TL), 80 Jumper Kablo (73,78 TL), 2× İzole Bant (57,20 TL), M3 Metal/Plastik Aralayıcı-Somun-Vidalar (60,54 TL), Şeffaf Çift Taraflı Silikon Bant (mevcut) | 1 Set | 502,59 TL (Fatura) |
| **Ses Grubu (Faz 2 Genişletme):** 4 Ohm 3W 40 mm Hoparlör (109,20 TL); LILYGO T-Display ESP32-S3, INMP441 Mikrofon ve MAX98357A Amfi halihazırda mevcuttur | 1 Set | 109,20 TL (Yeni) \+ Mevcut Modüller |
| **Kargo ve İndirim (3 Fatura):** Trudyo İndirimi (-50,00 TL, kargo ücretsiz) \+ Robolink Kargo (119,00 TL) \+ Motorobit Kargo (137,00 TL) | 3 Sipariş | \+206,00 TL (Net) |
| **Proje Kapsamı Dışı Yedek / Deney Bileşenleri (Trudyo):** DHT11 (51,20 TL), HC-SR501 PIR (42,10 TL), 5V Röle (37,34 TL), SW-520D (9,44 TL), 4× 1N5408 Diyot (14,32 TL), 3× 5mm Beyaz LED (1,59 TL) | 1 Grup | 155,99 TL (Çekirdek hariç) |
| **GENEL TOPLAM** | **3 Fatura Ödenen / Proje Toplamı** | **3 Fatura Ödenen: 3.974,09 TL (Yedekler hariç 3.818,10 TL) \| Pan-Tilt ve yerel Dekota dahil tahmini toplam: \~4.050 – 4.350 TL (Halihazırda mevcut LILYGO/ses/adaptör/anahtar/bant hariç)** |

# **6\. Gelecek Geliştirmeler ve Genişletme Yolu (İkinci Aşama ve Bilgisayar Tasarım Uygulamaları \[BTU\] Hedefleri)**

Temel uzaktan sürüş, canlı görüntü ve otomatik şarj istasyonu çekirdeği tamamlandıktan sonra (veya Bilgisayar Tasarım Uygulamaları dersi kapsamında) sisteme şu iki ana modül entegre edilecektir:

## **6.1. Çift Yönlü Sesli İletişim (Telsiz / Bas-Konuş ve İkaz Sesleri)**

Yardımcı LILYGO T-Display ESP32-S3 kontrol düğümü (Seçenek A) veya PCA9685 I2C çoğaltıcı (Seçenek B) üzerinden sisteme INMP441 I2S dijital mikrofon ve MAX98357A I2S ses amfisi \+ 4 Ohm 3W 40 mm hoparlör entegre edilir. Seçenek A'da tüm Faz 2 bileşenleri 2. katın açık üst yüzünde yer alıp enerjisini 5×10 cm güç dağıtım plaketindeki hazır 4. klemens (`LM2596 #2`, `5,00 V`) üzerinden aldığından 1. kat açılmadan ve ana ESP32-S3 CAM'den 0 pin harcayarak sonradan eklenebilir. LILYGO üzerinde ekran pinleriyle çakışmayan iki ayrı I2S donanım kanalı kullanılır: `I2S_NUM_0` (`MAX98357A`: `GPIO 1` BCLK, `GPIO 2` LRC, `GPIO 17` DIN) ve `I2S_NUM_1` (`INMP441`: `GPIO 10` SCK, `GPIO 11` WS, `GPIO 12` SD) — böylece saat/bit-genişliği çakışması yaşanmaz. `INMP441 VDD` yalnızca `LILYGO 3V3 (3,3 V)` pininden beslenir ve pilden çalışırken ekran güç anahtarı için yazılımda `GPIO 15 = HIGH` aktif edilir. Akustik yankıyı (echo) önlemek amacıyla arayüzde "Bas-Konuş" (konuşurken mikrofonun susturulması, dinlerken hoparlörün kapatılması) mantığı kullanılır. Ayrıca arayüzdeki butonlarla evde yalnız kalan yakına veya evcil hayvana önceden tanımlı sesli uyarılar (korna/çağrı sesi) çalınabilir.

## **6.2. İlişkisel Veritabanı Katmanı (SQLite — 1:1, 1:N ve M:N Mimari)**

Çekirdek teslimde (Faz 1\) yalnızca temel oturum, park/olay loglaması ve CSV dışa aktarımı için kullanılan SQLite veritabanı, ikinci aşamada (BTU kapsamı) PRAGMA foreign\_keys \= ON; kısıtıyla çalışan rol tabanlı yetkilendirme ve fotoğraf arşivi dahil 8 tablolu tam ilişkisel mimariye genişletilir:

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

* **Kök dizin (PlatformIO / ESP32-S3 Gömülü Kodlar):** platformio.ini, src/, include/pins.h ve include/secrets.example.h doğrudan depo kökünde yer alır (ayrı bir firmware/ alt klasörü yerine standart PlatformIO kök yapısı kullanılır).  
* **server/:** Python FastAPI \+ WebSockets \+ SQLite arka plan servisi.  
* **web/:** HTML/CSS/JS tabanlı parola korumalı kontrol arayüzü.  
* **docking/:** OpenCV kamera kalibrasyon ve ArUco Adım-Dur-Bak-Düzelt park kontrolcü modülü.  
* **tests/:** pytest birim/kayıtlı-kare testleri ve Matplotlib ölçüm/grafik betikleri.  
* **docs/ ve Kök Rehber Belgeleri:** `docs/devre_semasi.{svg,png}` elektrik şeması ile ölçüm CSV dosyaları `docs/` altında; `PROJECT_SPEC.md`, `DonanımAdımlar.md`, `baglantilar.md`, `YazılımAdımlar.md`, `.env.example` ve `.gitignore` kök dizinde yer alır.

**Çalışma Modları (Kademeli Geliştirme ve Sunum Güvencesi):**

* **Mod 0 (Direkt ESP32 / SoftAP Kurtarıcı Mod):** Ev Wi-Fi'si veya internet olmadığında ESP32-S3 kendi SoftAP ağını (ör. ROB24\_AP) açarak gömülü hafif web arayüzünden canlı MJPEG video, sürüş, Pan-Tilt, yerel engel freni ve 1 sn fail-safe ile bağımsız çalışır.  
* **Mod 1 (Yerel Python Sunucu):** Ev ağında FastAPI \+ Uvicorn \+ WebSockets \+ OpenCV \+ SQLite çalışır; geliştirme ve ArUco park testleri burada yapılır.  
* **Mod 2 (Bulut VPS \+ TLS):** Robot ev Wi-Fi'sinden modemde sıfır port yönlendirme ile HTTPS/WSS bulut sunucusuna bağlanır; dış ağdan parola korumalı kontrol sağlanır.

## **7.2. WebSocket Mesaj Sözleşmesi (Özet)**

**Robot \-\> Sunucu:** Binary JPEG video kareleri; JSON telemetri (type: telemetry, dist\_fl, dist\_fr, dist\_rear, v\_bat, charging, brake\_active, pan\_angle, tilt\_angle); Komut onayı (type: ack, seq).  
**Sunucu \-\> Robot:** JSON sürüş komutları (type: drive, seq, left, right, duration\_ms — gömülü tarafta yön değişiminde \~100 ms duraklama ve PWM rampa uygulanır); Servo komutları (type: servo, seq, pan, tilt — yazılımsal sınırlar pan: 45–135, tilt: 75–120 ve yavaş adımlı dönüş); Mod/fren komutları (type: mode, brake\_override, docking\_active — docking\_active true olduğunda Pan ve Tilt otomatik 90° merkeze kilitlenir ve acil engel freni devre dışı bırakılır); Kalp atışı (type: heartbeat, ts — \<= 1000 ms zaman aşımında yerel motor durdurma).

## **7.3. Başarı Ölçütleri ve Ölçüm Planı**

* **Park Başarısı:** İstasyonun 1 m önünden 0, \+20 ve \-20 derece açılardan toplam 20 denemede en az 16 başarı, her deneme \<= 90 sn, ADC şarj algılama ve cetvelle son hizalama hatası kaydı.  
* **Bağlantı Kesme (Fail-Safe):** 10/10 denemede \<= 1 saniye içinde durma.  
* **Engel Freni:** 0,3 m/s hızla yaklaşmada 10/10 engele değmeden durma ve şeritmetre ölçümü.  
* **Görüntü ve Gecikme:** 320x240 çözünürlükte internet üzerinden \>= 10 FPS; yerel ve uzak sunucuda 200'er komut gecikmesi ölçümü (medyan \< 300 ms ve 95\. yüzdelik); ekran-saat yöntemiyle 30 fotoğraflık görüntü gecikmesi ölçümü.  
* **Güvenlik, Depo Disiplini ve AI Beyanı:** Router'da sıfır açık port, parolasız erişim kapalı, gizli bilgi depoya girmez, dönem boyunca küçük ve düzenli Git commit'leri atılır, tüm ölçüm verileri SQLite'tan CSV'ye aktarılır ve final raporunda yapay zekâ araç kullanım beyanı eklenir.  
* **Teslim Paketi İçeriği:** Final teslim paketinde rapor (PDF), kod deposu, ölçüm CSV dosyaları, güç/şarj şeması ve ev halkından kimsenin görünmediği en fazla 2–3 dakikalık demo videosu yer alır.

# **8\. Önemli Montaj, Donanım ve Uygulama Notları**

Fiziksel montaj, kablolama ve test aşamalarında unutulmaması gereken kritik mühendislik noktaları aşağıda özetlenmiştir:

* **ESP32-S3 CAM Pin Sıkışıklığı ve LILYGO Kullanımı:** Ana ESP32-S3-N16R8 CAM kartında kamera ve OPI PSRAM pinleri ayrıldıktan sonra kalan boş GPIO pinleri motor sürücü (L298N), 3 adet HC-SR04 sensör, 2 adet SG90 Pan-Tilt servo ve ADC voltaj/şarj okuma hatlarıyla neredeyse tamamen dolmaktadır. Ses genişletmesi için yardımcı LILYGO T-Display S3 düğümü (Bölüm 2.2 — Seçenek A) kullanıldığında INMP441 mikrofon ve MAX98357A amfi \+ hoparlör doğrudan LILYGO pinlerine bağlanır; böylece ana ESP32-S3 CAM kartında pin sıkışıklığı yaşanmaz ve harici pin genişleticiye (PCF8574 / PCA9685) gerek kalmaz.  
* **Güç Hattı İzolasyonu ve Brownout Koruması (2× LM2596):** 40 mm 4 Ohm 3W hoparlör ve amfi yüksek seste anlık 700 mA üzeri akım çekebileceğinden ana ESP32-S3 CAM kartını besleyen LM2596 \#1 hattına kesinlikle bağlanmamalıdır. LM2596 \#1 (5,00 V) yalnızca ESP32-S3 CAM ve 3× HC-SR04 sensörleri; LM2596 \#2 (5,00 V) ise 2 adet SG90 Pan-Tilt servo, LILYGO T-Display S3 ve MAX98357A hoparlör amfisini beslemelidir. LILYGO kartı 1S uyumlu olduğundan doğrudan 2S (8,4 V) pile bağlanmamalı, mutlaka 5 V regüle hattan beslenmelidir.  
* **Kenetlenme Algılama (MC-38 İptali) ve Faz 2 Voltaj Güvenliği:** Önceki taslakta opsiyonel olarak düşünülen MC-38 manyetik reed sensörü projeden tamamen çıkarıldığı için `40 mm` hoparlör mıknatısının kenetlenme algılamasını yanlış tetikleme riski ortadan kalkmıştır; şarj kenetlenmesi yalnızca `GPIO 1 (ADC1_CH0)` üzerinden `1N5822` diyot öncesi gerilim okumasıyla doğrulanır. Faz 2'de siyah `INMP441` mikrofonu **yalnızca `3,3 V`** (`LILYGO 3V3`) ile beslenmelidir (`5 V` verilirse hasar görür); `LILYGO T-Display S3` harici `5 V` pininden beslenirken dahili LCD'nin açılması için yazılımda `GPIO 15` pini `HIGH` yapılmalıdır.  
* **Pil Yuvasının İnce Kablolarının Değiştirilmesi:** 2'li 18650 pil yuvası üzerinde fabrikasyon olarak gelen ince kablolar (\~26 AWG) 4 motor, kamera ve ses yükü altında ısınıp voltaj düşümüne yol açar. Montaj sırasında yuvanın kendi kabloları mümkün olduğunca kısaltılmalı ve pil, BMS, anahtar, L298N ve şarj hatlarında 22 AWG (veya 20 AWG) silikon güç kablosu kullanılmalıdır.  
* **5A BMS Kilitlenmesi ve Yazılımsal PWM Rampa:** 4WD araç tam hız ileri giderken aniden tam hız geri komutu verilirse 4 motorun çekeceği anlık ters pik akım (4A–5A üzeri) 2S 5A BMS koruma kartını kilitleyebilir (BMS korumaya geçtiğinde şarja takılmadan tekrar açılmayabilir). Bunu önlemek için gömülü yazılımda yön değişimlerinde yaklaşık 100 ms duraklama ve yumuşak hızlanma (PWM rampa) uygulanmalıdır.  
* **Şarj İstasyonu Sigorta, Diyot ve Montaj Bağlantıları:** İstasyon Xiaomi 5V 3A besleme çıkışında kısa devre koruması olarak 2A 5×20 mm cam sigorta \+ kablolu yuva (alternatif olarak 1,5A–2A PTC sigorta) ve robotun ön şarj (+) girişinde düşük voltaj kayıplı 1N5822 (3A) Schottky diyot kullanılmalıdır. Delikli plaket üzerindeki kalın güç/şarj bağlantılarında lehim sökmeden kolay bakım için 2 pinli vidalı PCB klemens, ESP32-S3 kartı içinse sökülüp takılabilir dişi pin header kullanılması önerilir.  
* **Laboratuvar Çalışmaları ve Pan-Tilt Montaj Notu:** ESP32-S3 pin header lehimleme, pil/BMS/şarj kablolaması ve LM2596 5,00 V hassas ayarları laboratuvarda 1–2 oturumda multimetre ile tamamlanır. Pan-Tilt aparatında pinlerin dik plakaya çarpmaması için kart sırtına orta köpük bant takozu veya 3D yazıcı kızak tutucu uygulanır.