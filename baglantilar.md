# PorsukRobot (ROB-24) — Kim Nereye Bağlanıyor? (Eksiksiz Bacak ve Kablo Haritası)

Bu dosya, robotun üzerindeki **her bir donanımın her bir bacağının tam olarak nereye bağlandığını ve NEDEN oraya bağlandığını** sade Türkçe ile tek yerde görmek için hazırlanmıştır.

> **Önce 3 Temel Kavramı Bil (Hepsi Bu Kadar!):**
> * **`+` / `VCC` / `VIN` / `5V` / `3V3` (Kırmızı Kablo):** Parçanın çalışmak için aldığı **artı elektrik girişidir**.
> * **`-` / `GND` (Siyah Kablo):** Elektriğin dönüş yolu (**toprak / eksi**) hattıdır. Robotun üzerindeki **tüm kartların `GND` uçları birbirine bağlı olmak zorundadır** (`Ortak GND`); yoksa sinyaller çalışmaz!
> * **`GPIO` (Renkli Jumper Kablolar):** İşlemcinin emir gönderdiği (ör. *"motoru döndür"*) veya bilgi okuduğu (ör. *"engel kaç cm?"*) **düşük akımlı sinyal bacaklarıdır**.

---

## Bölüm 1 — Görsel Akış Diyagramları (Büyük Resim)

### 1.1. Elektrik (Güç ve Şarj) Akışı
```mermaid
flowchart TD
    DOCK["Yerdeki Şarj İstasyonu (5V 3A + 2A Sigorta + 2 Bakır Plaka)"] --> SCREWS["Ön Tampon 2x M3 Şarj Vidası (+ Sol, - Sağ)"]
    SCREWS -->|"+5V (Diyot Öncesi Okuma)"| ADC_CHG["Beyaz Breadboard 22k/22k -> ESP32 GPIO 1"]
    SCREWS -->|"+5V"| DIODE["1N5822 Diyot (Gümüş çizgi şarj kartına)"]
    DIODE -->|"VIN+"| CHG["Yeşil 2S 8.4V Şarj Modülü"]
    SCREWS -->|"VIN- (GND)"| CHG
    CHG -->|"BAT+ / BAT-"| BMS["Yuvarlak Mavi 2S 5A BMS (P+ / P-)"]

    BAT["2x 18650 Pil Yuvası (7.4V - 8.4V)"] -->|"B+, B-, BM (3.7V orta)"| BMS
    BMS -->|"P+ (Korumalı Artı)"| SW["Siyah On/Off Anahtarı (2. Kat Sağ Kanat)"]
    SW -->|"Açıkken +8.4V"| DIST["5x10 cm Kahverengi Güç Dağıtım Plaketi + Ortak GND"]
    BMS -->|"P- (Ortak GND)"| DIST

    DIST -->|"+8.4V / GND"| L298N["Kırmızı L298N Motor Sürücü"]
    L298N -->|"OUT1-OUT4"| MOTORS["4x Sarı TT Motor (Sol 2 + Sağ 2)"]
    DIST -->|"+8.4V (Ölçüm)"| ADC_BAT["Beyaz Breadboard 47k/22k -> ESP32 GPIO 3"]

    DIST -->|"+8.4V / GND"| LM1["LM2596 #1 (Tam 5.00V Temiz)"]
    LM1 -->|"Klemens 2 (+5.00V + 470uF)"| CLEAN["ESP32-S3 CAM + 3x HC-SR04 Sensör"]

    DIST -->|"+8.4V / GND"| LM2["LM2596 #2 (Tam 5.00V Yük)"]
    LM2 -->|"Klemens 3 (+5.00V + 470uF)"| SERVO["2x SG90 Servo + L298N +5V Mantık"]
    LM2 -->|"Klemens 4 (+5.00V — Faz 2)"| FAZ2["Faz 2: LILYGO S3 + Mor MAX98357A Amfi"]
```

### 1.2. Beyin ve Sinyal Akışı (Emirler ve Sensörler)
```mermaid
flowchart LR
    ESP["ESP32-S3 CAM (Ana Beyin - Faz 1)"]
    ESP -->|"GPIO 14, 21, 47, 48 (PWM)"| MDRV["L298N IN1-IN4 (Motor Yön/Hız)"]
    ESP -->|"GPIO 2, 42 (PWM)"| PT["SG90 Pan ve Tilt Servo"]
    ESP -->|"GPIO 38 (Ortak TRIG)"| US["3x HC-SR04 Sensör"]
    US -->|"3x ECHO (5V) -> Beyaz Breadboard (2.96V)"| ESP
    BATV["Pil +8.4V -> Beyaz Breadboard (2.68V)"] -->|"GPIO 3"| ESP
    CHGV["Şarj +5V -> Beyaz Breadboard (2.50V)"] -->|"GPIO 1"| ESP

    LILY["LILYGO T-Display S3 (Bağımsız Faz 2 - Ana ESP32'ye 0 Kablo)"]
    LILY -->|"I2S0: GPIO 1, 2, 17"| AMP["Mor MAX98357A Amfi"]
    AMP -->|"Yeşil Klemens +/-"| SPK["40mm 4Ω 3W Hoparlör"]
    MIC["Siyah INMP441 Mikrofon (SADECE 3.3V!)"] -->|"I2S1: GPIO 10, 11, 12"| LILY
```

---

## Bölüm 2 — Her Donanım Tek Tek: Bacak Bacak Bağlantı Listesi

---

### GRUP A — 1. Kat (Alt Kat) Güç, Şarj ve Motor Donanımları

#### 1. Siyah 2'li 18650 Pil Yuvası *(1. Kat En Arka — Yatay)*
* **Ne işe yarar?** 2 adet 3.7V pili seri bağlayıp `7.4V – 8.4V` ana enerjiyi üretir.
* **Bacakları / Kabloları nereye bağlanır?**
  * **Kırmızı Çıkış Kablosu (`+8.4V`):** Kısalıp doğrudan Yuvarlak BMS'in **`B+`** ucuna bağlanır.
  * **Siyah Çıkış Kablosu (`0V`):** Kısalıp doğrudan Yuvarlak BMS'in **`B-`** ucuna bağlanır.
  * **Arka Kısa Kenardaki Orta Metal Yay/Köprü (`3.7V`):** İki pilin birleştiği noktadır; buradan 1 kablo alınıp Yuvarlak BMS'in **`BM`** ucuna bağlanır *(iki pilin dengeli şarj olması için şarttır)*.

#### 2. Yuvarlak Mavi `2S 5A BMS` Koruma Kartı *(1. Kat Arka-Orta)*
* **Ne işe yarar?** Pilleri kısa devreye, aşırı şarja ve aşırı bitmeye karşı koruyan güvenlik kalkanıdır.
* **Üzerindeki 5 Bacak (Ped) Nereye Bağlanır?**
  * **`B+`:** Pil yuvası Kırmızı (`+8.4V`) ucu.
  * **`B-`:** Pil yuvası Siyah (`0V`) ucu. *(Dikkat: Şasinin genel eksisi buradan ALINMAZ!)*
  * **`BM`:** Pil yuvasının arka orta metal köprüsü (`3.7V`).
  * **`P+` (Korumalı Artı Çıkış — 2 kablo çıkar):**
    1. Birinci kırmızı `22 AWG` kablo → 2. kat sağ kanattaki **`On/Off` Anahtarının 1. bacağına** gider.
    2. İkinci kırmızı `22 AWG` kablo → 1. kat ön-sağdaki **Yeşil Şarj Modülü `BAT+`** ucuna gider *(anahtar kapalıyken bile pil şarj olabilsin diye)*.
  * **`P-` (Korumalı Ortak `GND` — 2 kablo çıkar):**
    1. Birinci siyah `22 AWG` kablo → 2. kattaki **`5×10` Plaketin `Ortak GND`** barasına gider.
    2. İkinci siyah `22 AWG` kablo → 1. kat ön-sağdaki **Yeşil Şarj Modülü `BAT-`** ucuna gider.

#### 3. Siyah `On/Off` Çıtçıt Anahtarı (`KCD1-11`) *(2. Kat Sağ Orta Kanat Hazır Dikdörtgen Yuva)*
* **Ne işe yarar?** Robotun tüm ana elektriğini açıp kapatır (`I` = Açık, `O` = Kapalı).
* **2 Bacağı Nereye Bağlanır?** *(Yön fark etmez, seri anahtardır)*
  * **1. Bacak:** 1. kattaki **BMS `P+`** ucundan gelen kırmızı `22 AWG` kablo.
  * **2. Bacak:** 2. kattaki **`5×10` Plaket `Klemens 1 (+8.4V Ana Bara)`** girişine giden kırmızı `22 AWG` kablo.

#### 4. Ön Tampon `2× M3` Metal Şarj Vidası + `1N5822` Schottky Diyot *(En Ön Burun `8×3 cm` Dekota Tampon)*
* **Ne işe yarar?** Robot şarj istasyonundaki 2 bakır plakaya değdiğinde `5V` elektriği içeri alır; `1N5822` diyot pilin dışarıdaki vidalara geri kaçmasını engeller.
* **Bağlantıları:**
  * **Sol Ön Vida (`+`):** Arkasındaki somuna kırmızı `22 AWG` kablo sıkışır → **`1N5822` Diyotun HALKASIZ (çizgisiz) bacağına** bağlanır.
  * **`1N5822` Halkasız Bacak (Diyot Öncesi Düğüm — 2. kablo):** Aynı noktadan 1 ince sinyal kablosu çıkıp 2. kattaki **Beyaz Breadboard `Sütun 14` (`GPIO 1` Şarj Algılama bölücüsü)** girişine gider.
  * **`1N5822` GÜMÜŞ HALKALI Bacak:** Doğrudan **Yeşil Şarj Modülü `VIN+`** girişine lehimlenir.
  * **Sağ Ön Vida (`-`):** Arkasındaki somuna siyah `22 AWG` kablo sıkışır → doğrudan **Yeşil Şarj Modülü `VIN-`** girişine gider.

#### 5. Yeşil `2S 8.4V 2A Type-C` Step-Up Şarj Modülü *(1. Kat Ön-Sağ)*
* **Ne işe yarar?** İstasyondan (veya acil durumda Type-C kabloyla adaptörden) gelen `5V`'u `8.4V`'a yükseltip 2 pili otomatik doldurur, dolunca keser.
* **4 Bacağı Nereye Bağlanır?**
  * **`VIN+`:** `1N5822` diyotun **gümüş halkalı** çıkış bacağı.
  * **`VIN-` (Giriş GND):** Sağ ön (`-`) şarj vidasından gelen siyah `22 AWG` kablo.
  * **`BAT+` (Çıkış Artı):** Yuvarlak **BMS `P+`** ucu.
  * **`BAT-` (Çıkış Eksi):** Yuvarlak **BMS `P-`** ucu.

#### 6. İki Adet Mavi `LM2596` Voltaj Düşürücü Regülatör *(1. Kat Orta Koridor — 4 Motorun Arası)*
* **Ne işe yarar?** Pilden gelen `7.4V–8.4V` gerilimi kartlar yanmasın diye tam **`5.00V`**'a düşürür. Parazit ve reset olmasın diye iki ayrı kart kullanılır.
* **`LM2596 #1` (Temiz Kamera & Sensör Hattı — `5.00V`):**
  * **`IN+`:** `5×10` Plaket **`+8.4V` Ana Barası** (`On/Off` sonrası).
  * **`IN-`:** `5×10` Plaket **`Ortak GND` Barası**.
  * **`OUT+`:** `5×10` Plaket **`Klemens 2 (+)`** (`ESP32-S3` ve `3× HC-SR04` beslemesi).
  * **`OUT-`:** `5×10` Plaket **`Ortak GND` Barası**.
* **`LM2596 #2` (Servo & Faz 2 Ses Hattı — `5.00V`):**
  * **`IN+`:** `5×10` Plaket **`+8.4V` Ana Barası**.
  * **`IN-`:** `5×10` Plaket **`Ortak GND` Barası**.
  * **`OUT+`:** `5×10` Plaket **`Klemens 3 (+)`** *(alttan **`Klemens 4 (+)`** ile köprülüdür → `2× SG90` + Faz 2 `LILYGO/Amfi`)*.
  * **`OUT-`:** `5×10` Plaket **`Ortak GND` Barası**.

#### 7. Kırmızı `L298N` Motor Sürücü + `4× Sarı TT Motor` *(1. Kat Ön-Orta ve 4 Köşe)*
* **Ne işe yarar?** `ESP32-S3`'ten gelen zayıf sinyalleri alıp 4 tekerleğe güçlü sürüş voltajı (`~6V`) verir.
* **Tüm Bacak ve Klemens Bağlantıları:**
  * **Sol Yan Klemens (`OUT1` ve `OUT2`):** **Ön-Sol** ve **Arka-Sol** sarı motorların kabloları paralel bağlanır (ikisinin kırmızısı `OUT1`'e, ikisinin siyahı `OUT2`'ye).
  * **Sağ Yan Klemens (`OUT3` ve `OUT4`):** **Ön-Sağ** ve **Arka-Sağ** sarı motorların kabloları paralel bağlanır (ikisinin kırmızısı `OUT3`'e, ikisinin siyahı `OUT4`'e).
  * **Orta 3'lü Güç Klemensi:**
    * **`+12V` (Sol yuva):** `5×10` Plaket **`+8.4V` Ana Barası** (kırmızı `22 AWG` — motor beslemesi).
    * **`GND` (Orta yuva):** `5×10` Plaket **`Ortak GND` Barası** (siyah `22 AWG`).
    * **`+5V` (Sağ yuva — KRİTİK!):** `5×10` Plaket **Klemens 3 Pin Header (`LM2596 #2 — 5.00V`)** çıkışından gelen ince kırmızı kablo *(`5V_EN` sökülü olduğundan `L298N` mantık devresinin ~36 mA'lik beslemesi buradan verilir; aksi hâlde motorlar dönmez!)*.
  * **Jumper Kapakları:**
    * **`ENA` ve `ENB`:** Siyah jumper kapakları **TAKILI** olacak.
    * **`5V_EN` (3'lü mavi klemensin hemen arkasındaki 2 pin):** Jumper kapağı **SÖKÜLÜ (BOŞ)** olacak *(çünkü `+5V` harici olarak `LM2596 #2`'den veriliyor)*.
  * **4 Kontrol Pini (`IN1, IN2, IN3, IN4` — Dişi Jumper ile 2. Kata Çıkar):**
    * **`IN1`** ← `ESP32-S3 GPIO 14`
    * **`IN2`** ← `ESP32-S3 GPIO 21`
    * **`IN3`** ← `ESP32-S3 GPIO 47`
    * **`IN4`** ← `ESP32-S3 GPIO 48`

---

### GRUP B — 2. Kat Güç Dağıtım Panosu ve Direnç Koruma Tablası

#### 8. `5×10 cm` Kahverengi Delikli Plaket *(2. Kat Orta Göbek — Dikine, Düz Yüzü Yukarı)*
* **Ne işe yarar?** Robotun tüm kalın elektrik hatlarının toplandığı, parazit kondansatörlerinin bulunduğu ve tüm eksilerin birleştiği **dağıtım panosu**dur.
* **Üzerindeki Elemanlar ve Bağlantıları:**
  * **Alt Bakır Yüzde 2 Ana Bara (Kalın Lehim Yolu):**
    * **`+8.4V` Ana Bara:** `On/Off` çıkışı **Klemens 1 (`+`)** üzerinden girer; aynı baranın yan deliklerinden `L298N +12V`, `LM2596 #1 IN+`, `LM2596 #2 IN+` ve Beyaz Breadboard'a giden ince pil ölçüm kablosu (`47k` girişi) dağılır.
    * **`Ortak GND` Barası:** 4 klemensin tüm **`-` (eksi)** bacakları, `BMS P-`, `L298N GND`, iki `LM2596`'nın `IN-/OUT-` uçları, Beyaz Breadboard `GND`'si ve tüm kondansatörlerin `-` bacakları bu tek bakır yolda birleşir!
  * **4 Adet 2 Pinli Vidalı Klemens + Erkek Pin Header Şeritleri (Sıfır Kablo Sıkışması!):**
    * **Klemens 1:** Ana `+8.4V` ve `Ortak GND` girişi (`On/Off` + `BMS P-` kalın kabloları).
    * **Klemens 2 (`LM2596 #1` — `5.00V`):** Kalın `LM2596 #1 OUT+` buraya girer; yanına lehimlenen **`5'li Erkek Pin Header`** üzerinden `ESP32-S3 5V` ve `3× HC-SR04 VCC` fiş gibi beslenir. Paralel **`1× 470µF`** (`+` uzun bacak `+5V`, şeritli kısa bacak `GND`) + **`1× 100nF`** lehimlenir.
    * **Klemens 3 (`LM2596 #2` — `5.00V`):** Kalın `LM2596 #2 OUT+` buraya girer; yanına lehimlenen **`4'lü Erkek Pin Header`** üzerinden `2× SG90 Servo` kırmızı fişleri ve `L298N +5V` ince kablosu beslenir. Paralel **`1× 470µF`** + **`1× 100nF`** lehimlenir.
    * **Klemens 4 (`LM2596 #2` — `5.00V` Faz 2):** Alttan Klemens 3'ün `+` bacağına köprülüdür. **Faz 1'de boş bekler**; Faz 2 eklenince `LILYGO 5V` ve `MAX98357A VIN` sadece bu 2 vidaya sıkılır!
    * **`8'li Ortak GND Erkek Pin Header`:** Alttaki `Ortak GND` barasına bağlıdır; `ESP32`, `3× HC-SR04`, `2× SG90`, `Beyaz Breadboard` ve Faz 2 `GND` fişleri temizce buraya takılır.

#### 9. Beyaz Mini Breadboard *(2. Kat Orta-Arka — Yatay, 17 Sütun Üst Yarı + 17 Sütun Alt Yarı)*
* **Ne işe yarar?** **Üst yarısındaki 17 sütun** yalnızca Faz 1'in düşük akımlı direnç bölücülerini taşır (`5V` ve `8.4V` sinyalleri `ESP32` yanmasın diye `2.5V–2.96V`'a indirir). **Alt yarısındaki 17 sütun** Faz 2'de yalnızca `Mor MAX98357A` amfiye (7 sütun) ayrılmıştır.
* **Üst Yarı — Sıfır Atlamalı Sütun Sütun Kesin Dizilim *(Her direnç sadece 1 delik yanına oturur; `+8.4V` üzerinden bacak atlaması YOKTUR! Direnç bacaklarını kısa kesip gövdeye sıfır oturt!)*:**
  * **Önce Ortak `GND` Köprüleri:** `Sütun 4`, `Sütun 11` ve `Sütun 16`'yı birbirine kısa **siyah yalıtımlı jumper kablolarla** bağla ve `Sütun 16`'dan `5×10` Plaket `Ortak GND` header'ına 1 siyah kablo çek.
  * **1) Ön-Sol `HC-SR04 ECHO` (`5V → 2.96V`):**
    * `Sütun 1`: Ön-Sol sensör `Echo` kablosu girer.
    * `Sütun 1` ↔ `Sütun 2`: `1× 2.2k` direnç.
    * `Sütun 2` ↔ `Sütun 3`: `1× 2.2k` direnç.
    * `Sütun 3` ↔ **`Sütun 4 (GND)`**: `1× 1k` direnç.
    * **`Sütun 2` çıkışı** → **`ESP32-S3 GPIO 39`**.
  * **2) Ön-Sağ `HC-SR04 ECHO` (`5V → 2.96V` — Ayna Yönlü, Sıfır Atlama!):**
    * **`Sütun 7`**: Ön-Sağ sensör `Echo` kablosu girer.
    * `Sütun 7` ↔ `Sütun 6`: `1× 2.2k` direnç.
    * `Sütun 6` ↔ `Sütun 5`: `1× 2.2k` direnç.
    * `Sütun 5` ↔ **`Sütun 4 (GND)`**: `1× 1k` direnç.
    * **`Sütun 6` çıkışı** → **`ESP32-S3 GPIO 40`**.
  * **3) Arka `HC-SR04 ECHO` (`5V → 2.96V`):**
    * `Sütun 8`: Arka sensör `Echo` kablosu girer.
    * `Sütun 8` ↔ `Sütun 9`: `1× 2.2k` direnç.
    * `Sütun 9` ↔ `Sütun 10`: `1× 2.2k` direnç.
    * `Sütun 10` ↔ **`Sütun 11 (GND)`**: `1× 1k` direnç.
    * **`Sütun 9` çıkışı** → **`ESP32-S3 GPIO 41`**.
  * **4) Pil Voltajı Ölçümü (`8.4V → maks. 2.68V` — Ayna Yönlü, `+8.4V` Üstünden Atlama Yok!):**
    * **`Sütun 13`**: `5×10` Plaket `+8.4V` barasından gelen ince ölçüm kablosu girer.
    * `Sütun 13` ↔ `Sütun 12`: `1× 47k` direnç.
    * `Sütun 12` ↔ **`Sütun 11 (GND)`**: `1× 22k` direnç + **`1× 100nF`** mercimek kondansatör.
    * **`Sütun 12` çıkışı** → **`ESP32-S3 GPIO 3`**.
  * **5) Şarj Temas Algılama (`5.0V → 2.50V`):**
    * `Sütun 14`: Ön `+` şarj vidası (`1N5822` diyot **öncesi**) ince sinyal kablosu girer.
    * `Sütun 14` ↔ `Sütun 15`: `1× 22k` direnç.
    * `Sütun 15` ↔ **`Sütun 16 (GND)`**: `1× 22k` direnç + **`1× 100nF`** mercimek kondansatör.
    * **`Sütun 15` çıkışı** → **`ESP32-S3 GPIO 1`**.
  * **6) Ortak `TRIG` Çoklayıcı:**
    * **`Sütun 17`**: `ESP32-S3 GPIO 38` kablosu 1. deliğe girer; aynı sütundaki diğer 3 delikten 3 jumper çıkıp **3 adet HC-SR04 sensörün `Trig` bacağına** gider.

---

### GRUP C — 2. Kat Ana Beyin, Kamera ve Sensörler (Faz 1)

#### 10. `ESP32-S3-N16R8 WROOM CAM` *(2. Kat Ön-Orta — Pan-Tilt Başlığı Üzerinde)*
* **Ne işe yarar?** Robotun ana beyni, kamerası ve Wi-Fi iletişim merkezidir. *(Kamera, OPI PSRAM, USB ve UART pinleri hariç kalan **12/12** güvenli GPIO pininin tamamı aşağıda tanımlıdır.)*
* **Bağlı Tüm 14 Bacağı:**
  * **`5V`** ← `5×10` Plaket **Klemens 2 Pin Header (`+5.00V`)** *(temiz `LM2596 #1` hattı)*
  * **`GND`** ← `5×10` Plaket **`Ortak GND` Pin Header**
  * **`GPIO 1`** ← Beyaz Breadboard **`Sütun 15`** *(Şarj temas algılama — `2.50V`)*
  * **`GPIO 3`** ← Beyaz Breadboard **`Sütun 12`** *(Pil voltajı ölçümü — maks. `2.68V`)*
  * **`GPIO 14`** → 1. Kat `L298N` **`IN1`** *(Sol motor yön/PWM 1)*
  * **`GPIO 21`** → 1. Kat `L298N` **`IN2`** *(Sol motor yön/PWM 2)*
  * **`GPIO 47`** → 1. Kat `L298N` **`IN3`** *(Sağ motor yön/PWM 1)*
  * **`GPIO 48`** → 1. Kat `L298N` **`IN4`** *(Sağ motor yön/PWM 2)*
  * **`GPIO 2`** → **Pan (Alt) `SG90` Servo** Turuncu/Sarı sinyal kablosu *(Sağa-sola `45°–135°`)*
  * **`GPIO 42`** → **Tilt (Üst) `SG90` Servo** Turuncu/Sarı sinyal kablosu *(Yukarı-aşağı `75°–120°`)*
  * **`GPIO 38`** → Beyaz Breadboard **`Sütun 17`** *(3× HC-SR04 ortak `Trig`)*
  * **`GPIO 39`** ← Beyaz Breadboard **`Sütun 2`** *(Ön-Sol `HC-SR04 Echo` — `2.96V`)*
  * **`GPIO 40`** ← Beyaz Breadboard **`Sütun 6`** *(Ön-Sağ `HC-SR04 Echo` — `2.96V`)*
  * **`GPIO 41`** ← Beyaz Breadboard **`Sütun 9`** *(Arka `HC-SR04 Echo` — `2.96V`)*

#### 11. İki Adet Mavi `SG90` Pan-Tilt Servo *(2. Kat Ön-Orta)*
* **3'er Kablosu Nereye Bağlanır?**
  * **Kırmızı Kablo (`VCC`):** `5×10` Plaket **Klemens 3 Pin Header (`+5.00V` — `LM2596 #2`)** *(ESP32'nin kendi pininden BESLENMEZ!)*.
  * **Kahverengi Kablo (`GND`):** `5×10` Plaket **`Ortak GND` Pin Header**.
  * **Turuncu/Sarı Kablo (Sinyal):** Alt servo (Pan) → **`ESP32 GPIO 2`**; Üst servo (Tilt) → **`ESP32 GPIO 42`**.

#### 12. Üç Adet `HC-SR04` Ultrasonik Sensör *(Ön-Sol, Ön-Sağ, Arka-Orta)*
* **Her Sensörün 4 Bacağı Nereye Bağlanır?**
  * **`VCC`:** `5×10` Plaket **Klemens 2 Pin Header (`+5.00V` — `LM2596 #1`)**.
  * **`GND`:** Kesinlikle `5×10` Plaket **`Ortak GND` Pin Header** *(Beyaz Breadboard GND sütunlarında 3 sensörlük boş delik yoktur!)*.
  * **`Trig`:** Üç sensörünki de Beyaz Breadboard **`Sütun 17`**'ye (oradan `ESP32 GPIO 38`'e).
  * **`Echo`:** Doğrudan `ESP32`'ye **ASLA bağlanmaz!** Önce Beyaz Breadboard'a girer:
    * Ön-Sol `Echo` → **`Sütun 1`** (bölünüp `Sütun 2 → GPIO 39`)
    * Ön-Sağ `Echo` → **`Sütun 7`** (bölünüp `Sütun 6 → GPIO 40`)
    * Arka `Echo` → **`Sütun 8`** (bölünüp `Sütun 9 → GPIO 41`)

---

### GRUP D — 2. Kat Bağımsız Ses ve Ekran Grubu (Faz 2 — 1. Kata 0 Kablo, Ana ESP32'ye 0 Kablo!)

> **Önemli Güvence:** Bu 4 parçanın tamamı **2. katın açık üst yüzünde** durur ve elektriğini doğrudan 2. kattaki **`5×10` Plaket Klemens 4**'ten alır. Robotun 1. ve 2. katını kapattıktan sonra bile alt katı hiç açmadan sonradan 10 dakikada bağlayabilirsin!

#### 13. `LILYGO T-Display ESP32-S3` *(2. Kat Arka-Sağ — Yeşil Mini Breadboard Üstünde Dikine, USB-C Arkada)*
* **Bağlı Tüm Bacakları (Yeşil Breadboard'da her pinin yanında kalan 1 boş delikten — ayrı 2 I2S kanalı, sıfır saat çakışması!):**
  * **`5V`** ← `5×10` Plaket **Klemens 4 (`+5.00V` — `LM2596 #2`)**
  * **`GND`** ← `5×10` Plaket **`Ortak GND` Pin Header** (veya Klemens 4 `-`)
  * **`3V3`** → Siyah `INMP441` Mikrofon **`VDD`** bacağına *(SADECE `3.3V`!)*
  * **`GPIO 1`** → Mor `MAX98357A BCLK` *(`I2S_NUM_0` Hoparlör Saati)*
  * **`GPIO 2`** → Mor `MAX98357A LRC` *(`I2S_NUM_0` Hoparlör Kanalı)*
  * **`GPIO 17`** → Mor `MAX98357A DIN` *(`I2S_NUM_0` Hoparlör Verisi)*
  * **`GPIO 10`** → Siyah `INMP441 SCK` *(`I2S_NUM_1` Mikrofon Saati)*
  * **`GPIO 11`** → Siyah `INMP441 WS` *(`I2S_NUM_1` Mikrofon Kanalı)*
  * **`GPIO 12`** ← Siyah `INMP441 SD` *(`I2S_NUM_1` Mikrofon Verisi)*
  * *(İç Not: Pilden çalışırken ekranın aydınlanması için kodda `GPIO 15 = HIGH` açılır — harici kablo gerekmez.)*

#### 14. Mor `MAX98357A` I2S Ses Amfisi *(Beyaz Mini Breadboard'un Boş Alt Yarısında — 7 Sütun)*
* **7 Bacağı ve Hoparlör Klemensi:**
  * **`VIN`** ← `5×10` Plaket **Klemens 4 (`+5.00V`)**
  * **`GND`** ← **`Ortak GND`**
  * **`BCLK`** ← `LILYGO GPIO 1`
  * **`LRC`** ← `LILYGO GPIO 2`
  * **`DIN`** ← `LILYGO GPIO 17`
  * **`GAIN` ve `SD`:** Boş bırakılır *(varsayılan kazanç ve normal açık modda çalışır)*.
  * **Yeşil 2'li Vidalı Klemens (`+ / -`):** Doğrudan **`40 mm 4Ω 3W` Hoparlörün** 2 kablosu buraya vidalanır.

#### 15. Siyah Yuvarlak `INMP441` Dijital Mikrofon *(Breadboard'a Saplanmadan — 6 Dişi-Erkek Jumper Kablo ile!)*
* **Neden breadboard'a saplamıyoruz?** Yeşil Breadboard'da `LILYGO`'nun üstünde sadece 2 sıra açık delik kaldığı ve Beyaz Breadboard'un üst yarısı Faz 1 dirençleriyle dolu olduğu için, `INMP441`'in 6 erkek bacağına doğrudan **6 adet dişi-erkek jumper** takıp mikrofonu çift taraflı bantla şasiye (ses deliği yukarı bakacak şekilde) yapıştırmak en temiz ve %0 çakışmalı yoldur!
* **6 Bacağı Nereye Bağlanır?**
  * **`VDD`** ← **SADECE `LILYGO 3V3` (`3.3V`) PİNİ!** *(ASLA `5V` VERME, YANAR!)*
  * **`GND`** ← **`Ortak GND`** (veya `LILYGO GND`)
  * **`L/R`** ← **`GND`** *(Sol kanal seçimi)*
  * **`SCK`** ← `LILYGO GPIO 10` *(`I2S_NUM_1`)*
  * **`WS`** ← `LILYGO GPIO 11` *(`I2S_NUM_1`)*
  * **`SD`** → `LILYGO GPIO 12` *(`I2S_NUM_1`)*

#### 16. `40 mm 4Ω 3W` Yuvarlak Hoparlör *(2. Kat Arka-Sol — Zarı Yukarı)*
* **2 Kablosu:** Doğrudan Mor `MAX98357A` amfinin üzerindeki 2'li yeşil vidalı klemense bağlanır (`+` ve `-`).

---

### GRUP E — Yerdeki Sabit Şarj İstasyonu *(Robottan Bağımsız)*

#### 17. İstasyon Besleme ve Temas Hattı
* **`Xiaomi 5V 3A` Adaptör** → **`1.5 m USB-A to Type-C Kablo`** → **`Type-C Breakout Kartı`**
* **`Type-C Breakout VBUS (+5V)`** → **`2A 5×20mm Cam Sigorta + Sigorta Yuvası`** → **İstasyon Sol Bakır Plaket (`+5V`)**
* **`Type-C Breakout GND`** → **İstasyon Sağ Bakır Plaket (`GND`)**
* *(Robot karşıdan istasyona girdiğinde Sol Ön Vida `+` → Sol Bakır Plakete `+5V`, Sağ Ön Vida `-` → Sağ Bakır Plakete `GND` değer!)*

---

## Bölüm 3 — Tek Bakışta Katlar Arası Kablo Sayımı

1. **1. Kattan 2. Kata Çıkan Toplam Kablo Sayısı (Toplam `16–18` Kablo — Motor Yanındaki `4` Büyük `+` Yarıktan Geçer):**
   * `BMS P+` → `On/Off` anahtarına (**1 kırmızı**)
   * `BMS P-` → `5×10` Plaket `Ortak GND`'ye (**1 siyah**)
   * `L298N +12V`, `GND` ve **`+5V` mantık beslemesi** → `5×10` Plaket (`+8.4V`, `GND`, `Klemens 3 +5.00V`) (**3 kablo**)
   * `L298N IN1, IN2, IN3, IN4` → `ESP32-S3 GPIO 14, 21, 47, 48`'e (**4 jumper**)
   * `LM2596 #1` ve `#2` → `2× IN+`, `2× OUT+` ve `2–4× GND` (**6–8 kablo**; `LM2596`'larda `IN-` ile `OUT-` kart içinde ortak olduğundan her karttan tek siyah `GND` çıkarırsan `6`, ayrı çıkarırsan `8` kablo olur)
   * `1N5822` diyot öncesi `+5V` okuma → Beyaz Breadboard `Sütun 14`'e (**1 ince sinyal kablosu**)
2. **Faz 2 İçin 1. Kata İnen Kablo Sayısı:** **`0` Kablo!**
3. **Faz 2 İçin Ana `ESP32-S3 CAM` Kartına Giden Kablo Sayısı:** **`0` Kablo!**
