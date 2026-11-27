# Yayına alma ve kullanım rehberi (teknik bilgi gerekmez)

Bu rehber, uygulamayı internete koyup topluluk üyelerinin telefondan kullanabileceği bir
link elde etmeniz için adım adım yol gösterir. Toplam süre yaklaşık 20–30 dakikadır ve
ücretsizdir.

## Neden şifre var?

Uygulama katılımcıların **TC kimlik numaralarını ve telefonlarını** işliyor. İnternete açık
bir sayfa şifresiz olursa linki bulan herkes kullanabilir; bu KVKK açısından risklidir.
Şifre sayesinde yalnızca şifreyi verdiğiniz kişiler (YK, etkinlik sorumluları) girebilir.
Herkese tek bir ortak şifre verilir; kişisel hesap açmak gerekmez.

## 1. GitHub'a yükleme

1. <https://github.com> adresinde hesap açın (varsa giriş yapın).
2. Sağ üstteki **+ → New repository** ile yeni bir repo oluşturun. Örnek ad:
   `ieee-ege-etkinlik-evraki`. Görünürlüğü **Public** (portfolyo için) ya da **Private**
   seçebilirsiniz.
3. Bilgisayarınızda proje klasöründe şu komutları çalıştırın (repo adresini kendi
   adresinizle değiştirin):

   ```bash
   git remote add origin https://github.com/KULLANICI-ADINIZ/ieee-ege-etkinlik-evraki.git
   git push -u origin main
   ```

   `config/yk.yaml` (gerçek YK bilgileri) `.gitignore`'da olduğu için GitHub'a **gitmez**.

## 2. Render'da uygulamayı açma

1. <https://render.com> adresine gidip **GitHub ile giriş yapın**.
2. **New + → Web Service** seçin ve az önce oluşturduğunuz repoyu seçin.
3. Ayarlar:
   - **Name:** `ieee-ege-evrak`. Linkiniz bu ada göre oluşur:
     `https://ieee-ege-evrak.onrender.com`.
   - **Region:** Frankfurt (Türkiye'ye en yakın).
   - **Runtime / Language:** Docker (otomatik seçilir).
   - **Instance Type:** **Free**.
4. **Environment Variables** bölümüne şunları ekleyin:

   | Anahtar | Değer |
   |---|---|
   | `APP_ENV` | `production` |
   | `SECRET_KEY` | Uzun, rastgele bir metin (en az 32 karakter). **Generate** düğmesi varsa onu kullanın. |
   | `APP_PASSWORD` | Topluluğun kullanacağı şifre: en az 10 karakter, tahmin edilmesi zor (kelime + sayı + işaret karışık) |
   | `TRUST_PROXY` | `1` |
   | `YK_CONFIG_PATH` | `/etc/secrets/yk.yaml` |

5. **Secret Files** bölümünde **Add Secret File**'a basın:
   - **Filename:** `yk.yaml`
   - **Contents:** bilgisayarınızdaki `config/yk.yaml` dosyasının tüm içeriği.
6. **Health Check Path** alanını `/healthz` yapın ve **Create Web Service**'e basın.
7. İlk kurulum 5–10 dakika sürebilir. Bitince sayfanın üstündeki linke tıklayın; Icarus'lu
   giriş ekranı açılmalı.

## 3. Linki paylaşma

YK veya etkinlik sorumlularının WhatsApp grubuna şöyle bir mesaj atabilirsiniz:

> Etkinlik evraklarını artık buradan hazırlıyoruz:
> https://ieee-ege-evrak.onrender.com
> Şifre: (şifreyi ayrı bir mesajla gönderin)
> Formu doldurun, en alttan **Dilekçe → PDF indir**'e basın, çıktı alıp SKS'ye götürün.

İpuçları:

- Şifreyi linkle aynı mesajda göndermeyin.
- Dönem değişince ya da şifre yayıldıysa Render'da `APP_PASSWORD`'ü değiştirin. Değişiklik
  birkaç dakika içinde geçerli olur ve eski şifre çalışmaz.
- Instagram veya WhatsApp içinden açılan tarayıcılar bazen dosya indirmez. Bu durumda
  sağ üstteki menüden **"Tarayıcıda aç"** seçilmeli.

## 4. Günlük kullanım

1. Linki açın ve şifreyle girin.
2. Etkinlik bilgilerini doldurun. Amaç metni otomatik yazılır; isterseniz düzenleyin.
3. Konuşmacı varsa ekleyin. Okul dışından gelen konuşmacılar için CV yükleyin (PDF, Word
   veya ekran görüntüsü).
4. Dilekçe tarihini ve imzalayacak YK üyesini seçin.
5. Gözetmen varsa anahtarı açın. Alanlar boş kalabilir; çıktıda elle doldurulacak çizgi
   olarak basılır.
6. Katılımcı listesi varsa Google Forms'tan indirdiğiniz CSV dosyasını yükleyin. Önizleme
   tablosunu kontrol edin.
7. **Dilekçe → PDF indir**. Dosyada bilgilendirme formu, katılım listesi ve özgeçmişler
   birlikte bulunur.

**Google Forms'tan CSV indirmek için:** Form → **Yanıtlar** sekmesi → üç nokta →
**Yanıtları indir (.csv)**. Bilgisayarda zip olarak inerse içinden `.csv` dosyasını
çıkarın.

## 5. YK değişince

Render → servisiniz → **Environment → Secret Files → yk.yaml** dosyasını düzenleyip
kaydedin. Servis kendini yeniden başlatır. Kendi bilgisayarınızdaki `config/yk.yaml`
dosyasını da aynı şekilde güncelleyin.

## 6. Bilmeniz gerekenler

- **Ücretsiz plan uyur:** 15 dakika kimse kullanmazsa sunucu uykuya geçer. Sonraki ilk
  açılış 30–60 saniye sürebilir; sayfa bir süre boş görünürse bekleyin.
- **Veri saklanmaz:** Yüklenen CSV'ler, TC'ler ve özgeçmişler sunucuda tutulmaz; yalnızca
  belge hazırlanırken bellekte işlenir.
- **İndirilen belgeler kişisel veri içerir:** Dilekçeyi SKS'ye teslim ettikten sonra
  telefonunuzdan veya bilgisayarınızdan silin, gereksiz yere paylaşmayın.
