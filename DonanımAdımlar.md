# PorsukRobot (ROB-24) — Sıfırdan Adım Adım Donanım Kurulum ve Öğrenme Rehberi

Bu rehber, **PorsukRobot (ROB-24)** projesinin tüm mekanik, elektriksel ve lehimleme adımlarını **hiç elektronik/lehim tecrübesi olmayan bir öğrencinin bile nedenini anlayarak ve sıfır parça yakarak** uygulayabilmesi için hazırlanmıştır.

> **Referans Dosyalar:** `PROJECT_SPEC.md` (v3.3), `baglantilar.md` (bacak bacak kablo haritası), `include/pins.h`, `docs/devre_semasi.png` ve `YazılımAdımlar.md`.
> **Kilitli Şasi Yönü (Asla Değişmez):** `3+3` dikdörtgen yarıklı geniş uç = **ÖN**, `4+4` dikdörtgen yarıklı uç = **ARKA**.
> **Faz 1 / Faz 2 Ayrım Kuralı:** **Bölüm 2'den Bölüm 6'ya kadar SADECE FAZ 1 (çekirdek dönem teslimi)** yapılır; arada hiçbir Faz 2 adımı karışmaz! **Faz 2 (LILYGO + Ses)** tamamen ayrı olarak en sonda **Bölüm 7**'dedir ve 1. katı bir daha hiç açmadan 2. katın açık üst yüzünden 15 dakikada eklenir.

---

## Bölüm 0 — Başlamadan Önce Büyük Resim: Ne, Ne İşe Yarıyor?

Robota tek bir kablo bile bağlamadan önce, elindeki parçaların **neden orada olduğunu** ve birbirleriyle **nasıl konuştuğunu** bilmelisin. Detaylı bacak bacak bağlantı listesi için ayrıca `baglantilar.md` dosyasına bakabilirsin.

### 0.1. Güç ve Şarj Katmanı ("Robotun Kalbi ve Damarları")
1. **`2× 18650 Pil (3.7V + 3.7V = 7.4V ortalama, tam dolu 8.4V)` + `Siyah 2'li Pil Yuvası`:**
   - **Ne işe yarar?** Tüm robotun enerji deposudur. Lityum piller doldukça voltajı yükselir: tek pil tam doluyken `4.2V`, ortadayken `3.7V`, bitince `3.0V`'tur. İki pil **seri** bağlanarak tam dolu `8.4V`, ortalama `7.4V` elde edilir (`L298N` motor sürücüsünün içerideki yaklaşık `2V` kaybından sonra motorlara tam ideal `~6V` ulaşır).
2. **`Yuvarlak Mavi 2S 5A BMS (Battery Management System)`:**
   - **Ne işe yarar?** Lityum pillerin "sigortası ve koruma kalkanıdır". Piller aşırı biterse (`<6.0V`), aşırı şarj olursa (`>8.4V`) veya kısa devre olup `5 Amper` üstü akım çekilirse elektriği milisaniyede keser.
   - **Nereye bağlanır?** Pil yuvasından gelen ham kablolar (`B+, B-, BM`) BMS'e girer; tüm robota giden korumalı elektrik BMS'in **`P+`** ve **`P-`** uçlarından çıkar.
3. **`Siyah Çıtçıt On/Off Anahtarı (KCD1-11 — 2. Kat Sağ Orta Kanat Hazır Yuva)`:**
   - **Ne işe yarar?** BMS `P+` çıkışından gelen ana artı hattı açıp kapatır (`I` = Açık, `O` = Kapalı). Şarj modülü BMS tarafına bağlı olduğu için anahtar kapalıyken bile piller şarj olabilir.
4. **`Yeşil 2S 8.4V 2A Type-C Şarj Modülü` + `1N5822 Diyot`:**
   - **Ne işe yarar?** Şarj istasyonu güvenli olsun diye dışarıya `5V` verir (Xiaomi adaptör). Bu yeşil kart, istasyondan gelen `5V`'u `8.4V`'a yükselterek (*step-up*) pilleri otomatik doldurur ve dolunca keser.
   - **`1N5822` diyot ne işe yarar?** Tek yönlü valftir: Elektriğin ön tampon vidalarından içeri girmesine izin verir ama içerideki pil elektriğinin dışarıdaki çıplak vidalara çıkmasını engeller.
5. **`2× Mavi LM2596 Voltaj Düşürücü Regülatör (8.4V → Tam 5.00V)`:**
   - **Ne işe yarar?** Motorlar `7.4V–8.4V` sever ama `ESP32-S3`, `LILYGO`, sensörler ve servolar `8.4V` görürse **anında yanar**; onlar tam **`5.00V`** ister.
   - **Neden 2 tane var?** Servolar ve hoparlör aniden çalıştığında anlık yüksek akım çekip voltajı sarsar; tek regülatör kullansaydık kamera ve `ESP32-S3` reset atardı (*brownout*). Bu yüzden:
     - **`LM2596 #1 (5.00V — Temiz Hat):`** Yalnızca `ESP32-S3 CAM` + `3× HC-SR04` sensör.
     - **`LM2596 #2 (5.00V — Yük Hattı):`** `2× SG90` Pan-Tilt servo + Faz 2'de `LILYGO` ve `MAX98357A` amfi.
6. **`5×10 cm Kahverengi/Bakır Delikli Plaket` + `4× Vidalı Klemens` + `Kondansatörler`:**
   - **Ne işe yarar?** Robotun **"Elektrik Dağıtım Panosu (Üçlü Prizi)"**dir. Yüksek akım (`2A–5A`) beyaz breadboard'u eriteceği için kalın güç hatları, parazit emici kondansatörler (`2× 470µF + 2× 100nF`) ve tüm kartların **Ortak Toprak (`GND`)** birleşimi bu plaket üzerinde lehimlenir. **4. Klemens** baştan lehimli ve boş bırakılır ki ileride Faz 2 eklenince 1. katı hiç açmadan sadece bu 2 vidaya kablo sıkılabilsin.

### 0.2. Hareket ve Algılama Katmanı — Faz 1 ("Beyin, Kaslar ve Gözler")
1. **`ESP32-S3-N16R8 WROOM CAM` (Ana Beyin ve Kamera — 2. Kat Ön-Orta):** Canlı görüntüyü Wi-Fi ile sunucuya yollar, sensörleri ve pil/şarj gerilimini okur, motorları ve servoları yönetir, bağlantı koparsa `1 saniye` içinde motorları durdurur (*fail-safe*).
2. **`Kırmızı L298N Motor Sürücü` + `4× Sarı TT DC Motor` (1. Kat):** `ESP32-S3`'ün zayıf sinyallerini (`IN1–IN4`) alıp pilden yüksek akım çekerek 4 tekerleği sürer.
3. **`Mini Pan-Tilt` + `2× SG90 Servo` (2. Kat Ön-Orta):** Kamerayı sağa-sola (`45°–135°`) ve yukarı-aşağı (`75°–120°`) çevirir; parkta `90° / 90°` merkeze kilitlenir.
4. **`3× HC-SR04 Ultrasonik Sensör` (Ön-Sol, Ön-Sağ, Arka):** Engel mesafesini `cm` olarak ölçer; `<6–8 cm` sınırında acil fren yaptırır.
5. **`Beyaz Mini Breadboard` + `13 Direnç` + `2× 100nF Mercimek Kondansatör`:** `ESP32-S3` pinleri en fazla `3.3V` dayanıklıdır. `HC-SR04`'ten gelen `5V`, pilden gelen `8.4V` ve şarjdan gelen `5V` voltajları burada lehimsiz olarak güvenli `2.50V–2.96V` seviyesine düşürülür.

### 0.3. Ses ve Ekran Katmanı — Faz 2 (Opsiyonel — En Sonda Bölüm 7'de!)
* **`Yeşil Mini Breadboard` + `LILYGO T-Display ESP32-S3` + `Mor MAX98357A Amfi` + `Siyah INMP441 Mikrofon` + `40 mm Hoparlör`:** Tümü **2. katın açık üst yüzündedir**. Ana `ESP32-S3 CAM`'e **`0` kablo**, 1. kata **`0` kablo** bağlanır. Önce Faz 1 tamamen bitirilip test edilir; sonra 1. katı hiç açmadan Bölüm 7 ile 15 dakikada eklenir.

### 0.4. Tek Bakışta: Kim Nereye Bağlanıyor? (Özet)
* **Elektrik Zinciri:** `Pil Yuvası` → `BMS` → (`Yeşil Şarj Modülü` + `On/Off Anahtar`) → `5×10 Güç Panosu` → `L298N (8.4V)` + `LM2596 #1 (5.00V → ESP32 & HC-SR04)` + `LM2596 #2 (5.00V → SG90 Servolar & Faz 2 Klemens 4)`.
* **Sinyal Zinciri:** `ESP32-S3` emir verir → `L298N (IN1–IN4)`, `2× SG90`, `3× HC-SR04 (Ortak TRIG)`. `ESP32-S3` bilgi okur ← `Beyaz Breadboard (Direnç Bölücüler)` ← `3× HC-SR04 Echo`, `Pil 8.4V`, `Şarj +5V`.
* *(Her bir bacağın tek tek şeması ve listesi: **`baglantilar.md`**)*

### 0.5. Elimizdeki 3 Farklı Kablo Türünü Karıştırma!

| Kablo Türü | Nasıl Görünür? | Nerede Kullanılacak? | Nerede KULLANILMAZ? |
| :--- | :--- | :--- | :--- |
| **1. Motor Kabloları (8 adet, ~15 cm)** | Şasi kitinden çıkan ince, uçları hazır kalaylı 4 kırmızı + 4 siyah tel | **Ön 2 sarı motordan** (ve yetişiyorsa arka 2 motordan) 1. kattaki **Kırmızı `L298N`** mavi yan klemenslerine (`OUT1–OUT4`) | Pil yuvası / BMS ana güç hattında **kullanılmaz** |
| **2. Kalın `22 AWG` Silikon Güç Kablosu (Motorobit — 2m Kırmızı + 2m Siyah)** | Yumuşak silikon kılıflı, kalın çok telli bakır kablo | **Tüm yüksek akımlı güç ve şarj hatlarında:** Pil ↔ BMS ↔ On/Off ↔ `5×10` Plaket ↔ L298N güç ↔ 2× LM2596 ↔ Şarj modülü *(15 cm yetmezse arka 2 motorda)* | Breadboard deliklerine zorla sokulmaz |
| **3. Renkli Jumper Kablolar (80'li şerit)** | Ucunda siyah plastik fiş/iğne olan renkli kablolar | **Düşük akımlı sinyal hatlarında:** `ESP32-S3` ↔ Beyaz Breadboard ↔ `HC-SR04` ↔ `L298N IN1–IN4` ↔ `LILYGO` | Ana pil / motor gücü taşımak için **kesinlikle kullanılmaz** |

---

## Bölüm 1 — Gerekli Aletler ve 6 Altın Güvenlik Kuralı

### Gerekli Aletler
- Havya + reçineli lehim teli (`60/40` veya `63/37`) *(evde yoksa okul laboratuvarında/atölyede yap)*
- **Dijital Multimetre (Ölçü Aleti) — ZORUNLU!** (`LM2596`'ları `5.00V`'a ayarlamak ve kısa devre testi için)
- Yan keski / kablo soyucu + çakmak (makaron daraltmak için)
- İnce yıldız tornavida (`PH0/PH1` — klemensler ve Pan-Tilt için) + normal yıldız tornavida (`M3` şasi vidaları için)
- 1 adet kupa bardak veya küçük kutu (motor testinde tekerlekleri yerden kesmek için)

### ⚠️ Parça Yakmamak İçin 7 Altın Kural
1. **Piller en son takılır:** Lehim ve kablolama bitene kadar `2× 18650` pil **kesinlikle kutusunda dursun!**
2. **USB kablosuyla kod yüklerken `On/Off` anahtarı KAPALI (`O`) tutulur:** Bilgisayardan `ESP32-S3`'e USB kablosu bağlayacağın her an robotun pil anahtarını `O` konumuna al ki bilgisayar USB `5V`'u ile `LM2596 #1` (`5.00V`) hattı çakışmasın ve motorlar istemsiz dönmesin!
3. **Akrilik şasi üstünde lehim yapılmaz:** Tüm lehimler dışarıda masada yapılır, soğuyunca şasiye monte edilir.
4. **Yönlü parçalara dikkat:**
   - **Siyah silindir `470µF` kondansatör:** Gövdesinde beyaz/gri `-` şeridi olan **kısa bacak = `GND`**, **uzun bacak = `+5V`**. *(Ters takılırsa patlar!)*
   - **Siyah `1N5822` diyot:** **Gümüş halkalı uç** = Çıkış (`Yeşil Şarj Modülü VIN+`), **halkasız uç** = Giriş (`Ön + Şarj Vidası`).
5. **`BMS B-` ile `BMS P-` farkı:** Pilin eksisi sadece `BMS B-`'ye girer. Tüm robotun ortak eksisi (`GND`) her zaman **`BMS P-`** ucundan alınır!
6. **`INMP441` mikrofona ASLA `5V` verme (Faz 2):** Sadece **`3.3V`** (`LILYGO 3V3`) ile çalışır; `5V` değerse yanar.
7. **Kablo renk kuralı:** **Kırmızı** = Sadece `+` Güç, **Siyah** = Sadece `GND`, **Renkli** = Sinyal (`GPIO`).

---

# KISIM I — FAZ 1: ÇEKİRDEK ROBOT VE ŞARJ İSTASYONU *(Sadece Faz 1!)*

## Bölüm 2 — Aşama 1: Şasi Dışında (Masaüstünde) Faz 1 Lehim Hazırlıkları

> **Hedef:** 1. kat ve 2. katı henüz birbirine bağlamadan, tüm Faz 1 lehimlerini masada tek seferde bitirmek.

### Adım 1.1 — 4 Adet Sarı TT Motorun Kablolarını Lehimleme
- Şasideki 4 sarı motoru geçici söküp masaya al.
  - **Ön 2 motor:** Şasi kitinden çıkan `~15 cm` kırmızı/siyah motor kablolarını kullan.
  - **Arka 2 motor:** `15 cm` kablo öndeki `L298N`'e gergin gelirse Motorobit `22 AWG` silikon kablodan **2 adet `22 cm` kırmızı + 2 adet `22 cm` siyah** kesip kullan.
- **Lehim tekniği:** Motorun bakır kulakçığına havyayı **en fazla 2 saniye** değdir (uzun tutarsan plastik erir!). Her motorda üst bakır kulağa **kırmızı**, alt bakır kulağa **siyah** lehimle.
- Bitince 4 motoru (bakır kulakları şasinin **içine** bakacak şekilde) 1. kata geri vidala.

### Adım 1.2 — Pil Yuvası ve Yuvarlak Mavi `2S 5A BMS` Lehimlemesi *(PİLLER TAKILI DEĞİLKEN!)*
1. **`BMS B+`:** Siyah pil yuvasının fabrikasyon **kırmızı** kablosunu `3–4 cm` kısaltıp doğrudan **`B+`** pedine lehimle.
2. **`BMS B-`:** Siyah pil yuvasının fabrikasyon **siyah** kablosunu `3–4 cm` kısaltıp doğrudan **`B-`** pedine lehimle.
3. **`BMS BM` (`3.7V` Orta Nokta):** Pil yuvasının kabloların çıkmadığı karşı ucunda iki pili seri birleştiren **tek parça metal yay/köprü** vardır. O metal köprünün dış tırnağına `~10 cm` ince bir kablo lehimleyip diğer ucunu **`BM`** pedine lehimle.
4. **`BMS P+` (Korumalı Artı — 2 kırmızı `22 AWG` kablo çıkar):**
   - **Kablo 1 (`~22 cm` Kırmızı):** Serbest uçlu bırak → en son iki kat yaklaştırılırken 2. kattaki `On/Off` anahtarının giriş kablosuyla birleşecek *(şimdiden anahtara lehimleme ki 1. ve 2. kat birbirine erken kilitlenmesin!)*.
   - **Kablo 2 (`~22 cm` Kırmızı):** 1. kat ön-sağdaki **Yeşil Şarj Modülü `BAT+`** ucuna gidecek.
5. **`BMS P-` (Korumalı Ortak `GND` — 2 siyah `22 AWG` kablo çıkar):**
   - **Kablo 1 (`~22 cm` Siyah):** 2. kattaki `5×10` Plaket `Klemens 1 (- / Ortak GND)` girişine çıkacak.
   - **Kablo 2 (`~22 cm` Siyah):** 1. kat ön-sağdaki **Yeşil Şarj Modülü `BAT-`** ucuna gidecek.

### Adım 1.3 — `On/Off` Ana Güç Anahtarı Hazırlığı (`KCD1-11`) *(1. Kattan Bağımsız!)*
- Siyah `I / O` anahtarını 2. kattan çıkarıp masaya al.
- İki metal bacağına dışarıda **iki adet serbest `15 cm` kırmızı `22 AWG` kablo** lehimle *(lehimden önce kablolara `2 cm` boyunda `3 mm` makaron geçir; soğuyunca bacakların üstüne itip ısıt!)*.
- İki serbest kablo ucunu 2. katın sağ orta kanadındaki dikdörtgen delikten aşağı geçirip anahtarı üstten **"tık"** diye yuvasına oturt:
  - **1. Serbest Uç (`Çıkış`):** Hemen yanındaki `5×10` Plaketin **`Klemens 1 (+8.4V)`** vidasına girecek.
  - **2. Serbest Uç (`Giriş`):** İki kat **masada yan yana ve tamamen açıkken** (`20–25 cm` kablo payıyla, iki şeffaf plaka arasına havya/çakmak sokmadan!) 1. kattaki **`BMS P+` Kablo 1** ile dışarıda lehimlenip makaronla (veya araya tek bir sökülebilir ek soket/klemensle) birleştirilecek.

### Adım 1.4 — Yeşil `2S 8.4V` Şarj Modülü + `1N5822` Diyot + Şarj Algılama Kablosu
- **5 Saniyelik Ön Kontrol (Buzzer):** Lehimden önce multimetreyi **Buzzer (Bip Sesi)** moduna alıp yeşil modülün giriş `GND` (`VIN-`) ve çıkış `GND` (`BAT-`) uçlarının içeriden birbirine bağlı (ortak toprak) olduğunu doğrula *(böylece `GPIO 1` okumasının referansı garanti altına alınır)*.
- *(Kart etiketi notu: Elindeki yeşil modülün çıkış uçlarında `BAT+ / BAT-` yerine **`BAT`** (`+`) ve **`GND`** (`-`) yazar; giriş tarafında `VIN` ve `GND` yazar.)*
1. **`BAT` (`+`) ve Çıkış `GND` (`-`):** Adım 1.2'de `BMS P+` ve `BMS P-`'den ayırdığımız 2. kırmızı/siyah kabloları lehimle.
2. **Giriş `GND` (`VIN-`):** `~12 cm` siyah `22 AWG` kablo lehimle → ileride **Ön Tampon Sağ (`-`) Şarj Vidasına** bağlanacak.
3. **`VIN` (`+`) + `1N5822` Diyot + `GPIO 1` Kablosu:**
   - `1N5822` diyotun **gümüş halkalı bacağını** doğrudan yeşil modülün **`VIN`** (`+`) deliğine lehimle.
   - Diyotun **halkasız (çizgisiz) bacağına** aynı anda **2 kablo** lehimle:
     - **Kablo A (`~12 cm` Kırmızı `22 AWG`):** İleride **Ön Tampon Sol (`+`) Şarj Vidasına** gidecek.
     - **Kablo B (`~25 cm` Sarı/Turuncu Sinyal Kablosu):** 2. kattaki **Beyaz Breadboard `Sütun 14`** (`GPIO 1` şarj algılama) girişine çıkacak *(diyot öncesinden alındığı için pil gerilimi buraya sızmaz)*.
   - Diyotun gövdesini **`8 mm` makaron** ile kapatıp ısıt.

### Adım 1.5 — İki Adet Mavi `LM2596` Regülatörün Kabloları
Her iki kartta (`IN+`, `IN-`, `OUT+`, `OUT-`) şu kabloları lehimle ve karışmaması için kartların altına **`#1 (KAMERA)`** ve **`#2 (SERVO/FAZ2)`** yaz:
- `IN+` → `18 cm` Kırmızı `22 AWG` | `IN-` → `18 cm` Siyah `22 AWG`
- `OUT+` → `18 cm` Kırmızı `22 AWG` | `OUT-` → `18 cm` Siyah `22 AWG`

### Adım 1.6 — `5×10 cm` Kahverengi Delikli Plaket (Güç Dağıtım Panosu Lehimi)
Plaketin **kahverengi düz yüzü ÜST**, **bakır halkalı yüzü ALT** (lehim yapılacak yüz) olacak. Üst yüze **4 adet yeşil 2 pinli vidalı klemensi** (aralarında 3–4 delik boşlukla) dizip alttan lehimle:

| Klemens | Görevi | `+` Hattı Bağlantısı | `-` Hattı Bağlantısı | Paralel Kondansatör |
| :--- | :--- | :--- | :--- | :--- |
| **Klemens 1** | Ana Pil Girişi (`+8.4V / GND`) | `On/Off` anahtar çıkışı bu vidaya girer; alttaki **`+8.4V` Ana Bakır Barasını** besler | `BMS P-` bu vidaya girer; alttaki **`Ortak GND` Bakır Barasını** besler | Yok |
| **Klemens 2** | **`LM2596 #1` (`5.00V` Temiz)** | `LM2596 #1 OUT+` kalın kablosu girer → yanındaki **5'li Erkek Pin Header** ile `ESP32-S3 5V` ve `3× HC-SR04 VCC` beslenir | Alttaki **`Ortak GND` Barasına** bağlı | **`1× 470µF`** (uzun `+`, şeritli kısa `GND`) + **`1× 100nF`** |
| **Klemens 3** | **`LM2596 #2` (`5.00V` Servo & L298N Mantık)** | `LM2596 #2 OUT+` kalın kablosu girer → yanındaki **4'lü Erkek Pin Header** ile `2× SG90 Servo VCC` ve `L298N +5V` mantık girişi (`~36 mA`) beslenir | Alttaki **`Ortak GND` Barasına** bağlı | **`1× 470µF`** (uzun `+`, şeritli kısa `GND`) + **`1× 100nF`** |
| **Klemens 4** | **`LM2596 #2` (`5.00V` Faz 2 Rezerv)** | Alttan lehimle **Klemens 3'ün `+` bacağına köprülenir** *(Faz 1 boyunca boş bekler!)* | Alttaki **`Ortak GND` Barasına** bağlı | *(Klemens 3 kondansatörü ile ortak)* |

* **Kalın Kablolar Klemense, İnce Jumper/Servo Fişleri Pin Header'a! (Sıfır Sıkışma):**
  * Tek bir yeşil klemens deliğine en fazla 2 kalın kablo sığar ve `SG90` servoların ucunda zaten siyah dişi fiş vardır. Bu yüzden elindeki **`1×40` erkek pin header şeridinden** 3 küçük parça kesip plaketin üstüne lehimle:
    1. **Klemens 2 (`+5.00V Temiz`) Yanına `5'li Erkek Pin Header`:** Alttan Klemens 2 `+` yoluna birleşir (`ESP32-S3 5V` + `3× HC-SR04 VCC` + `1` yedek fiş gibi takılır).
    2. **Klemens 3 (`+5.00V Servo/L298N`) Yanına `4'lü Erkek Pin Header`:** Alttan Klemens 3 `+` yoluna birleşir (`2× SG90` kırmızı fişleri + `L298N +5V` ince kırmızı kablosu + `1` yedek).
    3. **`Ortak GND` Barası Yanına `8'li Erkek Pin Header`:** Alttan `Ortak GND` barasına birleşir (`ESP32 GND`, `3× HC-SR04 GND`, `2× SG90 GND`, `Beyaz Breadboard GND` ve Faz 2 `GND`'leri fiş gibi takılır).
  * Plaketin altında 2 kalın bakır tel yatırıp lehimle: **`+8.4V` Ana Barası** (`Klemens 1 +`, `L298N +12V`, `2× LM2596 IN+`, pil ölçüm kablosu) ve **`Ortak GND` Barası** (tüm `-` bacaklar + `8'li GND header` + kondansatörlerin kısa `-` bacakları).
* **Kısa Devre Kontrolü (ŞART!):** Lehim bitince multimetreyi **Buzzer (Bip Sesi)** moduna al; hiçbir klemensin `+` vidası ile `Ortak GND` arasında **bip sesi ötmeyecek!**

### Adım 1.7 — `ESP32-S3 CAM` Pin Header Kontrolü
* `ESP32-S3-N16R8 WROOM CAM` kartının 2 sıra erkek pinleri henüz lehimli değilse, pinler **kameranın ters yönüne (arkaya)** bakacak şekilde lehimle. *(Faz 2 parçaları olan `MAX98357A` ve `INMP441`'e şu an dokunmuyoruz, Bölüm 7'de yapılacak!)*

---

## Bölüm 3 — Aşama 2: 1. Kat (Alt Kat) Montajı ve KAPI 1 (`5.00V`) Testi

Üst şeffaf plaka henüz **sökülüyken** 1. katı tamamlıyoruz:

### Adım 2.1 — 1. Kat Parçalarını Sabitleme
1. **Ön-Orta (`3+3` tarafı):** **`Kırmızı L298N`** → Altına elindeki `~1 mm` şeffaf çift taraflı silikon banttan **2 kat üst üste (`~2 mm`)** yapıştırıp oturt (**asla `10 mm` plastik ayak takma**, `30 mm` tavana çarpar!).
   - **`ENA` ve `ENB`:** 2 siyah plastik jumper kapağı **TAKILI** olacak!
   - **`5V_EN`** (3'lü mavi klemensin arkası): **SÖKÜLÜ (BOŞ)** olacak! *(Dahili regülatör kapalı olduğu için aşağıda Adım 2.2'de `+5V` gözüne `Klemens 3`'ten harici `5.00V` mantık beslemesi vereceğiz — bu kablo olmazsa motorlar dönmez!)*
2. **Ön-Sağ:** **`Yeşil 2S Şarj Modülü`** → Çift taraflı silikon bantla sabitle (Type-C girişi dışarıdan erişilir olsun).
3. **Orta Koridor (4 motorun arası):** **`2× Mavi LM2596`** → Çift taraflı silikon bantla (veya delik uyarsa `10 mm` plastik ayakla) alt alta sabitle. *(Yan kulakçıklara koyma, tekerleğe sürter! Not: İstersen `L298N` ile `2× LM2596`'nın yerini değiştirebilirsin; sadece kablolama boşluğunu kuru provada doğrula.)*
4. **Arka-Orta:** **`Yuvarlak Mavi 2S 5A BMS`** → Çift taraflı silikon bantla sabitle.
5. **En Arka (`4+4` tarafı):** **`Siyah 2'li 18650 Pil Yuvası`** → Yatay olarak çift taraflı silikon bant + alttaki yarıklardan geçen **1 adet ince kablo bağı (cırt)** ile sabitle.

### Adım 2.2 — Motorları ve Gücü `L298N`'e Bağlama
- **Sol 2 Motor (Paralel):** İki kırmızıyı burup **`OUT1`**, iki siyahı burup **`OUT2`** klemensine sık.
- **Sağ 2 Motor (Paralel):** İki kırmızıyı burup **`OUT3`**, iki siyahı burup **`OUT4`** klemensine sık.
- **Orta 3'lü Güç Klemensi:**
  - **`+12V` (Sol yuva):** `22 cm` Kırmızı `22 AWG` → 2. kat `5×10` Plaket **`+8.4V` Ana Barasına** *(motor gücü)*.
  - **`GND` (Orta yuva):** `22 cm` Siyah `22 AWG` → 2. kat `5×10` Plaket **`Ortak GND` Barasına**.
  - **`+5V` (Sağ yuva — KRİTİK!):** `22 cm` ince kırmızı kablo → 2. kat `5×10` Plaket **Klemens 3 (`LM2596 #2` — `5.00V`)** pin header'ına! *(`5V_EN` sökülü olduğu için `L298N` entegresinin beyni ~36 mA'lik mantık beslemesini buradan alır; pil azalsa bile kararlı çalışır!)*

### 🛑 KONTROL KAPISI 1 — Duman Testi ve `5.00V` Multimetre Ayarı (5 Dakika!)
> **UYARI:** Bu testte **`ESP32-S3 CAM` kesinlikle bağlı olmayacak!**

1. `5×10` Güç Dağıtım Plaketine 1. kattan gelen `BMS P-`, `L298N` ve iki `LM2596` kablolarını bağla; 1. kattaki `BMS P+` serbest ucunu da `2. kat` yan yana masada dururken `On/Off` giriş kablosuna geçici tuttur (veya doğrudan `Klemens 1 +` üzerinden test edip ayar bitince ayır; `On/Off` anahtarı **`O` Kapalı** konumda olsun!).
2. `2× 18650` pili kutuplarına (`+ / -`) iki kez bakarak pil yuvasına tak. *(Isınma/duman/koku yok → devam.)*
3. Multimetreyi **`20V DC`** kademesine al ve `BMS P+` ile `P-` arasında **`7.4V–8.4V`** ölç *(ilk takışta `0V` çıkarsa BMS uykudadır; yeşil şarj modülüne 1 saniye telefon Type-C kablosu takıp çıkarınca BMS uyanır!)*.
4. `On/Off` anahtarını **`I` (Açık)** yap.
5. **Multimetre siyah prob `Ortak GND`, kırmızı prob Klemens 2 (`+`):** `LM2596 #1` üstündeki sarı vidayı **saat yönünün tersine** çevirerek ekranda **tam `5.00 V`** (`4.98V–5.05V`) ayarla *(ilk 5–10 turda kıpırdamayabilir, sabırla çevir)*.
6. **Kırmızı prob Klemens 3 / Klemens 4 (`+`):** `LM2596 #2` sarı vidasını çevirerek **tam `5.00 V`** ayarla.
7. `On/Off` anahtarını **`O` (Kapalı)** yap ve **pilleri yuvasından çıkar!** *(Artık hiçbir kart yüksek voltajdan yanamaz!)*

---

## Bölüm 4 — Aşama 3: 2. Kat (Üst Kat) Faz 1 Montajı ve Sinyal Bağlantıları

### Adım 3.1 — Mini Pan-Tilt + `2× SG90` + `ESP32-S3 CAM` (Ön-Orta)
1. Hocayla/atölyede Mini Pan-Tilt'in 4 siyah parçasını ve `2× SG90` servoyu birleştir.
   - **⚠️ Altın Kural:** 2 servonun dişli milindeki **ortadaki 2 minik mil vidasını ŞİMDİ SIKMA** (Kapı 2'de `90°` merkez komutu verince sıkacağız).
2. Pan-Tilt'in siyah kare alt tabanını 2. katın **Ön-Ortasındaki** büyük yuvarlak deliğin tam üstüne **sadece çift taraflı silikon bant veya plastik M3 vida** ile sabitle *(altında `L298N` metal soğutucusu varsa metal vida kullanma!)*.
3. `ESP32-S3 CAM` kartının arka orta boşluğuna pinler çarpmasın diye `~1.5–2 cm` köpük bant takozu koyup kamera düz karşıya bakacak şekilde üst tablaya sabitle; `Type-C USB` girişinin önü açık kalsın ve arkadaki kablolarda **`6–8 cm` gevşek S-kıvrımı** bırak.

### Adım 3.2 — 2. Kat Faz 1 Parçalarını Sabitleme
1. **Orta Göbek (Dikine):** **`5×10 cm` Güç Dağıtım Plaketi** → Altına 4 köşeden `10 mm` plastik aralayıcı + somun (veya kalın köpük bant) koyarak lehimli alt yüzün şasiye basmamasını sağla.
2. **İki Arka Motorun Üst Ortası (Yatay):** **`Beyaz Mini Breadboard`** → Kendi arka yapışkanı veya şeffaf silikon bantla sabitle.
3. **Ön-Sol, Ön-Sağ ve Arka-Orta:** **`3× Mavi HC-SR04 Tutucu + Sensörler`** → Kahverengi koruyucu kâğıtları soyulmuş olarak, şasinin ön burun ve tekerlek dış hizasından dışarı taşmayacak (şarj hunisine sürtmeyecek) konumda şeffaf silikon bant (+ gerekirse ince cırt) ile sabitle.

### Adım 3.3 — Beyaz Mini Breadboard Üst Yarısı (Faz 1 — Sıfır Atlamalı Güvenli Direnç Dizilimi!)

> **Güvenlik Kuralı:** Aşağıdaki dizilimde her direnç **yalnızca hemen yanındaki bitişik deliğe (`1` delik mesafe!)** girer — hiçbir çıplak metal bacak `+8.4V` veya sinyal sütunlarının üstünden **atlamaz**! Dirençlerin metal bacaklarını yan keskiyle kısa kesip breadboard gövdesine tam sıfır oturt ki robot sarsılınca çıkmasın. *(Beyaz Breadboard'un alt yarısındaki 17 sütun Faz 1 boyunca tamamen boş bırakılır.)*

1. **Önce Ortak `GND` Köprüleri:** Kısa siyah yalıtımlı jumper kablolarla **`Sütun 4` ↔ `Sütun 11` ↔ `Sütun 16`** sütunlarını birbirine bağla ve **`Sütun 16`**'dan `5×10` Plaket `Ortak GND` header'ına 1 siyah kablo çek.
2. **Ön-Sol `HC-SR04 ECHO` (`5V → 2.96V` → `GPIO 39`):**
   - `Sütun 1`: Ön-Sol `Echo` kablosu girer.
   - `Sütun 1` ↔ `Sütun 2`: `2.2k` direnç | `Sütun 2` ↔ `Sütun 3`: `2.2k` direnç | `Sütun 3` ↔ **`Sütun 4 (GND)`**: `1k` direnç.
   - **`Sütun 2` çıkışı** → **`ESP32-S3 GPIO 39`**.
3. **Ön-Sağ `HC-SR04 ECHO` (`5V → 2.96V` → `GPIO 40` — Ayna Yönlü, Sıfır Atlama!):**
   - **`Sütun 7`**: Ön-Sağ `Echo` kablosu girer.
   - `Sütun 7` ↔ `Sütun 6`: `2.2k` direnç | `Sütun 6` ↔ `Sütun 5`: `2.2k` direnç | `Sütun 5` ↔ **`Sütun 4 (GND)`**: `1k` direnç.
   - **`Sütun 6` çıkışı** → **`ESP32-S3 GPIO 40`**.
4. **Arka `HC-SR04 ECHO` (`5V → 2.96V` → `GPIO 41`):**
   - `Sütun 8`: Arka `Echo` kablosu girer.
   - `Sütun 8` ↔ `Sütun 9`: `2.2k` direnç | `Sütun 9` ↔ `Sütun 10`: `2.2k` direnç | `Sütun 10` ↔ **`Sütun 11 (GND)`**: `1k` direnç.
   - **`Sütun 9` çıkışı** → **`ESP32-S3 GPIO 41`**.
5. **Pil Voltajı Ölçümü (`8.4V → maks. 2.68V` → `GPIO 3` — Ayna Yönlü, `+8.4V` Üstünden Atlama Yok!):**
   - **`Sütun 13`**: `5×10` Plaket `+8.4V` barasından gelen ince ölçüm kablosu girer.
   - `Sütun 13` ↔ `Sütun 12`: `47k` direnç | `Sütun 12` ↔ **`Sütun 11 (GND)`**: `22k` direnç + `100nF` mercimek kondansatör.
   - **`Sütun 12` çıkışı** → **`ESP32-S3 GPIO 3`**.
6. **Şarj Temas Algılama (`5.0V → 2.50V` → `GPIO 1`):**
   - `Sütun 14`: Adım 1.4'te `1N5822` diyot **öncesinden** gelen ince sinyal kablosu girer.
   - `Sütun 14` ↔ `Sütun 15`: `22k` direnç | `Sütun 15` ↔ **`Sütun 16 (GND)`**: `22k` direnç + `100nF` mercimek kondansatör.
   - **`Sütun 15` çıkışı** → **`ESP32-S3 GPIO 1`**.
7. **Ortak `TRIG` Çoklayıcı (`GPIO 38` → 3 Sensör):**
   - **`Sütun 17`**: `ESP32-S3 GPIO 38` 1. deliğe girer; diğer 3 delikten 3 jumper çıkıp **3 sensörün `Trig` bacağına** gider.

### Adım 3.4 — Ana `ESP32-S3 CAM` + Sensör + Servo Bağlantıları (`include/pins.h`)

| `ESP32-S3` Pini | Nereye Bağlanacak? | Görevi |
| :--- | :--- | :--- |
| **`5V`** | `5×10` Plaket **Klemens 2 Pin Header (`+5.00V`)** | Temiz `LM2596 #1` beslemesi |
| **`GND`** | `5×10` Plaket **`Ortak GND` Pin Header** | Ortak Toprak |
| **`GPIO 1`** | Beyaz Breadboard **`Sütun 15`** | Şarj temas algılama (`2.50V`) |
| **`GPIO 3`** | Beyaz Breadboard **`Sütun 12`** | Pil voltajı ölçümü (maks. `2.68V`) |
| **`GPIO 14, 21, 47, 48`** | 1. Kat `L298N` **`IN1, IN2, IN3, IN4`** | Sol ve sağ motor yön/PWM sürüşü |
| **`GPIO 2`** | Alt `SG90` (**Pan**) Turuncu/Sarı kablo | Sağa-sola (`45°–135°`, merkez `90°`) |
| **`GPIO 42`** | Üst `SG90` (**Tilt**) Turuncu/Sarı kablo | Yukarı-aşağı (`75°–120°`, merkez `90°`) |
| **`GPIO 38`** | Beyaz Breadboard **`Sütun 17`** | 3× `HC-SR04` ortak `Trig` |
| **`GPIO 39, 40, 41`** | Beyaz Breadboard **`Sütun 2, 6, 9`** | Ön-Sol, Ön-Sağ, Arka `Echo` (`2.96V`) |

* **`3× HC-SR04` Güç:** Tüm `VCC` → `5×10` **Klemens 2 Pin Header (`+5.00V`)**; tüm `GND` → kesinlikle `5×10` **`Ortak GND` Pin Header** *(Beyaz Breadboard GND sütunlarına takma, yer yok!)*.
* **`2× SG90` Güç:** İki kırmızı fiş → `5×10` **Klemens 3 Pin Header (`+5.00V` — `LM2596 #2`)**; iki kahverengi fiş → `5×10` **`Ortak GND` Pin Header**.

---

## Bölüm 5 — Aşama 4: İki Katı Birleştirme, Ön Tampon ve Kapı 2–3 Testleri

### Adım 4.1 — Kat Arası Kablo Geçişi
1. Önce 1. ve 2. kat **masada yan yana ve tamamen açıkken** (`20–25 cm` kablo payıyla!) `BMS P+` kablosu ile `On/Off` giriş kablosunu dışarıda lehimleyip makaronla (veya küçük ek klemensle birleştir) — iki şeffaf plaka üst üste yaklaşmışken arasına asla havya/çakmak sokma!
2. Ardından 2. katı `30 mm` pirinç direklerin üstüne yaklaştır (henüz 4 köşe vidasını sıkma!) ve 1. kattan yukarı çıkan tüm kabloları (`BMS P-`, `L298N +12V/GND/+5V`, `L298N IN1–IN4`, `2× LM2596` kabloları ve `1N5822` öncesi `GPIO 1` kablosu) sarı motorların yanındaki **4 büyük `+` yarıktan** 2. kata çıkarıp yerlerine tak.
3. `L298N IN1–IN4` dişi jumper fişlerinin soğutucuya değil, orta koridora eğimli durup üst plakaya çarpmadığını kontrol et.

### 🛑 KONTROL KAPISI 2 — Tekerlek Yönü ve Servo `90°` Merkezleme (5 Dakika!)
1. **Önce USB kod yükleme güvenliği:** `Yazılım Adım 5` kodunu bilgisayardan USB ile `ESP32-S3`'e yüklerken robotun `On/Off` anahtarı kesinlikle **`O` (Kapalı)** konumda olsun; yükleme bitince **USB kablosunu çıkar**!
2. **Robotun altına bir kupa/kutu koy** (4 tekerlek havada boşa dönsün!).
3. Pilleri tak, `On/Off` anahtarını **`I` (Açık)** yap:
   - **Servo `90°` Merkezleme:** Kod açılışta her iki servoyu **`90°`** ortaya getirdiğinde kamera başlığını tam düz karşıya hizalayıp Pan-Tilt'in ortasındaki **o 2 küçük servo mil vidasını** (servo poşetindeki **en kısa** vidalarla) sık!
   - **Tekerlek Yön Kontrolü:** Arayüzden **"İleri"** ver. Geriye dönen taraf varsa 1. kattaki `L298N`'in o taraftaki `OUT1–OUT2` (veya `OUT3–OUT4`) kablolarını yer değiştir.
3. Şimdi 2. katın **4 köşe M3 vidasını** pirinç direklere sık!

### Adım 4.2 — Ön Şarj Tamponu (`8×3 cm` Dekota + `2× M3` Yatay Şarj Vidası)
1. `4–5 mm mat siyah Dekota`'dan **`8 cm × 3 cm`** dikdörtgen tampon kes, aralarında **`5–6 cm`** boşlukla `2× 3 mm` delik aç.
2. İki gümüş `M3` vidayı başları **öne yatay** bakacak şekilde geçir:
   - **Sol Vida (`+`):** Arkasında iki somun arasına Adım 1.4'teki kırmızı `22 AWG` kablo (`1N5822` girişi).
   - **Sağ Vida (`-`):** Arkasında iki somun arasına yeşil şarj modülü `VIN-` siyah kablosu.
3. Bu tamponu **1. ve 2. katın en ön burun ağzının arasına** (vida başları öndeki mavi HC-SR04 sensörlerden **en az `0.5–1 cm` daha önde** duracak şekilde) sabitle.

### 🛑 KONTROL KAPISI 3 — Faz 1 Tam Sistem Kontrolü (5 Dakika)
Web Arayüzünden doğrula: (1) Canlı kamera `15–20 FPS`, (2) Pan/Tilt yumuşak ve takılmıyor, (3) 3× HC-SR04 elini yaklaştırınca `cm` düşüyor ve `<8 cm`'de frenliyor, (4) Pil voltajı (`7.4V–8.4V`) ekranda doğru görünüyor!

---

## Bölüm 6 — Aşama 5: Otomatik Hizalamalı Şarj İstasyonu İnşası *(Faz 1 Bitişi!)*

1. **Dekota Gövde (`4–5 mm Mat Siyah Dekota` + `Somafix S663`):**
   - `25×25 cm` Alt Taban + `25×25 cm` Arka Dik Duvar (`90°`) + `10×10 cm` kareden çapraz kesilen `2` Arka Destek Üçgeni + girişte `~24 cm`, arka duvarda `~17 cm`'e daralan `2× 25×5 cm` Huni Kılavuz Çıtaları.
2. **Bakır Temas Plakaları (`2× 10×10 cm FR2`):** Zımparayla parlat, arka duvarın alt kısmına **ortalarında en az `2 cm` boşlukla** yapıştır: Robot karşıdan gelirken **Sol Bakır = `+5V`**, **Sağ Bakır = `GND`** *(köşelerine kablo lehimle)*.
3. **Besleme ve Sigorta:** `Xiaomi 5V 3A Adaptör` → `1.5m USB-C Kablo` → `Type-C Breakout` → `VBUS` üzerinden **`2A 5×20mm Cam Sigorta + Yuva`** → **Sol Bakır (`+5V`)**; `Type-C Breakout GND` → **Sağ Bakır (`GND`)**.
4. **ArUco Etiketi (`DICT_5X5_50`, ID `0`):** Mat A4 kâğıda basılı (`8×8` veya `10×10 cm`, etrafında `1.5 cm` beyaz çerçeve!) etiketi arka duvarın üst-ortasına (kamera `90°` düz bakarken tam karşı hizaya) yapıştır.
5. **Temas Testi:** Robotu elinle istasyona değdir → Multimetrede yeşil şarj modülü `VIN+` ucunda **`>= 4.5V`**, şarj LED'inin yandığını ve Web Arayüzünde **`Şarj Oluyor (GPIO 1 ≈ 2.50V)`** bilgisini doğrula!

---

# KISIM II — FAZ 2: SES VE EKRAN EKLEMESİ *(Tamamen Bağımsız — 1. Katı Açmadan!)*

## Bölüm 7 — Aşama 6: `LILYGO` + `MAX98357A` + `INMP441` + `40 mm Hoparlör` (15 Dakika)

> **Ne Zaman Yapılır?** Kısım I (Faz 1) tamamen bitip çalıştığında! Bu aşamada **1. katın 4 köşe vidasını SÖKMENE GEREK YOKTUR** ve **ana `ESP32-S3 CAM` kartına TEK BİR KABLO BİLE TAKILMAZ.**

1. **Masaüstü Pin Lehimleri (Henüz lehimli değilse):**
   - Mor `MAX98357A`: `7 pin` erkek header alta, yeşil 2'li hoparlör klemensi üste lehimlenir.
   - Siyah `INMP441`: `6 pin` erkek header alta lehimlenir *(ses deliğine lehim/pasta kaçırma!)*.
   - *(`LILYGO T-Display S3` bacakları zaten lehimli ve Yeşil Breadboard üstünde hazır.)*
2. **2. Katın Açık Üst Yüzüne Yerleştirme:**
   - **Arka-Sağ:** **`Yeşil Mini Breadboard` + Üstünde `LILYGO T-Display S3`** (orta oluk dikine, USB-C soketi arkaya bakacak şekilde çift taraflı bantla sabitle).
   - **Arka-Sol:** **`40 mm 4Ω 3W Hoparlör`** (mıknatısından çift taraflı bantla, zarı yukarı bakacak şekilde sabitle; 2 kablosunu Mor `MAX98357A` yeşil klemensine vidala).
   - **Beyaz Breadboard'un Boş Alt Yarısı:** **Mor `MAX98357A` Amfi** (7 bacak yan yana 7 ayrı sütuna dik saplanır — üst yarıdaki Faz 1 dirençlerine değmez!).
   - **Siyah `INMP441` Mikrofon (Breadboard'a SAPLANMAZ!):** Yeşil Breadboard'da `LILYGO` üstünde sadece 2 sıra kaldığı için, `INMP441`'in 6 bacağına doğrudan **6 adet dişi-erkek jumper kablo** takıp mikrofonun kendisini çift taraflı bantla şasiye (ses deliği yukarı/öne açık!) yapıştır.
3. **Elektrik Bağlantıları (`On/Off` Anahtarı `O` Kapalıyken!):**
   - `LILYGO 5V` ve `MAX98357A VIN` → `5×10` Plakette baştan hazır bekleyen **Klemens 4 (`+5.00V`)**.
   - `LILYGO GND`, `MAX98357A GND`, `INMP441 GND` ve `INMP441 L/R` → **Klemens 4 (`Ortak GND`)**.
   - 🔥 **`INMP441 VDD` → SADECE `LILYGO 3V3` (`3.3V`) PİNİ!** *(ASLA `5V` verme, anında yanar!)*
4. **I2S Ses Kabloları (Ayrı İki Donanım Kanalı — Sıfır Saat Çakışması ve Her Pinde Tek Delik!):**
   - **Hoparlör Amfisi (`MAX98357A` — `I2S_NUM_0`):**
     - `LILYGO GPIO 1` → `MAX98357A BCLK`
     - `LILYGO GPIO 2` → `MAX98357A LRC`
     - `LILYGO GPIO 17` → `MAX98357A DIN`
   - **Dijital Mikrofon (`INMP441` — `I2S_NUM_1`, Sol Pin Başlığındaki Boş Pinler):**
     - `LILYGO GPIO 10` → `INMP441 SCK`
     - `LILYGO GPIO 11` → `INMP441 WS`
     - `LILYGO GPIO 12` ← `INMP441 SD`
   - *Yazılım hatırlatması:* `LILYGO` `5V` pinden çalışırken ekranın açılması için kodun başında `pinMode(15, OUTPUT); digitalWrite(15, HIGH);` eklenir.
