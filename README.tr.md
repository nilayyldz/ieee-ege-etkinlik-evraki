# Etkinlik Evrakı: SKS Etkinlik Formu Doldurucu

[![Canlı demo](https://img.shields.io/badge/demo-hemen%20dene-f28c28?logo=render&logoColor=white)](https://ieee-ege-evrak-demo.onrender.com)
[![CI](https://github.com/nilayyldz/ieee-ege-etkinlik-evraki/actions/workflows/ci.yml/badge.svg)](https://github.com/nilayyldz/ieee-ege-etkinlik-evraki/actions/workflows/ci.yml)
[![Lisans: MIT](https://img.shields.io/badge/Lisans-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](pyproject.toml)

**🇬🇧 English:** [README.md](README.md)

> **▶ Hemen dene: [ieee-ege-evrak-demo.onrender.com](https://ieee-ege-evrak-demo.onrender.com)**  
> Sahte örnek verilerle çalışır, şifre gerekmez. *“Örnek katılımcı listesiyle dene”*
> düğmesiyle örnek bir liste yükleyip **Dilekçe** PDF'ini indirebilirsiniz.
> Ücretsiz sunucu boştayken uyur; ilk açılış bir dakika kadar sürebilir.
>
> **IEEE Ege'nin kullandığı sürüm:** [ieee-ege-etkinlik-evraki.onrender.com](https://ieee-ege-etkinlik-evraki.onrender.com)
> (şifreli, gerçek topluluk yapılandırması).

**Ege Üniversitesi** öğrenci toplulukları her etkinlik için Sağlık Kültür ve Spor Daire
Başkanlığı'na (SKS) iki Word formu verir. Bu küçük, gizlilik öncelikli web uygulaması o
iki formu otomatik doldurur:

1. **Etkinlik Bilgilendirme Formu:** etkinlik bilgileri, amaç, konuşmacılar, danışman ve
   topluluk yöneticisi imza bloğu, isteğe bağlı gözetmen bloğu.
2. **Etkinlik Katılım (İmza) Formu:** Google Forms CSV'sinden katılımcı listesi; her blokta
   30 kişi, kesintisiz numaralandırma.

IEEE Ege Öğrenci Topluluğu için yazıldı. Başka topluluklar da tek bir YAML dosyasını
düzenleyerek kullanabilir.

> **Ekran görüntüleri** (yalnızca sahte veri)
>
> | Form | Önizleme | Çıktı |
> |---|---|---|
> | `docs/screenshots/form.png` | `docs/screenshots/preview.png` | `docs/screenshots/output.png` |
>
> *Yer tutucular: Ekran görüntülerini örnek (sahte) yapılandırma ve
> `examples/katilimcilar.example.csv` ile alın. Gerçek katılımcı verisi kullanmayın.*

## Özellikler

- Resmi şablonları **düzenini bozmadan** doldurur. Biçim (font, boyut, kalınlık, renk,
  boşluklarla yapılmış hizalama) korunur. Şablondaki bilinen hatalar düzeltilir: `KÜLÜTR`
  yazımı, iki kez geçen 15. satır, boş 2. sayfa.
- Türkçe büyük/küçük harf dönüşümü (`i ↔ İ`, `ı ↔ I`) ve Türk alfabesine göre sıralama
  yapılır. Amaç cümlesi doğru bulunma ekiyle otomatik üretilir (`Salonu'nda`, `İzmir'de`).
- Esnek CSV desteği:
  - Kodlamalar: UTF-8, UTF-8 BOM, UTF-16 ve Windows-1254.
  - Ayraçlar: `,`, `;` ve sekme.
  - Başlıklar esnek eşleşir (`"Öğrenci Numarası"`, `"ogrenci no"`…). Eşleşmeyen sütunlar
    arayüzden elle eşleştirilebilir.
  - Öğrenci numarasına göre tekrar eden kayıtlar ayıklanır; isteğe bağlı olarak isme göre
    sıralanır.
- 30'dan fazla katılımcı varsa katılım bloğu doğru numaralarla yeni sayfalarda tekrarlanır.
  CSV yüklenmezse başlıkları dolu, satırları boş bir form üretilir.
- İsteğe bağlı gözetmen bloğu:
  - Alanların hiçbiri zorunlu değildir; boş alanlar elle doldurulacak çizgi olarak basılır.
  - TC algoritması kontrol edilir; geçersizse uyarı verilir, üretim engellenmez.
- Ege Üniversitesi dışından gelen konuşmacılar için özgeçmiş (CV) eklenebilir: PDF, Word
  veya ekran görüntüsü, en fazla 5 MB. Dosya türü içeriğinden kontrol edilir.
- Afiş "Var" seçilirse afiş dosyası (PDF veya görsel, en fazla 10 MB) yüklenebilir.
- Tek tıkla **Dilekçe**: iki form tek belgede birleşir (dikey bilgilendirme formu + yatay
  katılım sayfaları), ardından ekler EK-1, EK-2… olarak gelir (önce özgeçmişler, en son
  afiş). PDF'te her ek eklenir ve ilk sayfasına EK numarası basılır; Word'de her ek kendi
  başlıklı sayfasındadır, görseller gömülür (PDF/Word ekler orada yalnızca adıyla anılır).
  Formlar ayrı ayrı da indirilebilir.
- Saatler 24 saat biçiminde girilir (ör. 18:30).
- **Topluluk hesapları:** Her öğrenci topluluğu KVKK onayıyla kayıt olabilir; yeni
  toplulukları geliştirici onaylar. Her topluluk kendi şifresiyle girer ve yalnızca kendi
  bilgilerini görür.
- **Yönetim paneli** (ayrı şifre): topluluk adı, danışman ve YK üyeleri düzenlenir,
  şifreler değiştirilir veya hesap silinir. İmzalayan YK üyesi boş da bırakılabilir.
- **Geliştirici paneli** (`/dev`): toplulukları onaylama/kapatma ve her topluluğun kaç belge
  ürettiğini görme. Dilekçe içerikleri saklanmaz, yalnızca kullanım sayıları tutulur.
- IEEE Ege maskotu **Icarus** ve arkadaşlarıyla mobil öncelikli arayüz. Link paylaşılarak
  telefondan doldurulabilir.
- Tarayıcıda hiçbir bilgi hatırlanmaz: her yeni sekmede form boş açılır ve şifre yeniden
  sorulur (giriş en geç 2 saat sonra sona erer).

## Güvenlik ve KVKK

Katılımcıların TC kimlik numaraları ve telefonları işlendiği için uygulama şu önlemlerle
tasarlandı:

- **Saklama yok:**
  - Yüklenen dosyalar ve form verisi istek süresince bellekte işlenir.
  - Üretilen belge doğrudan döndürülür, sunucuda tutulmaz.
  - Yalnızca PDF dönüşümü özel bir temp dizini kullanır; bu dizin `try/finally` ile her
    durumda silinir.
- **Sızıntı yok:**
  - Log filtresi TC ve telefon numaralarını maskeler; stack trace'ler de buna dahil.
  - Doğrulama hataları girilen değeri geri döndürmez.
  - Beklenmeyen hatalarda genel bir mesaj gösterilir.
  - Danışman ve YK telefonları yalnızca giriş yapmış üyeye (belge önizlemesi için) gönderilir.
- **Sıkılaştırma:**
  - Ortam değişkeninden gelen şifre.
  - CSRF anahtarı ve origin kontrolü.
  - Rate limiting.
  - `Cache-Control: no-store`.
  - CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy` ve HSTS başlıkları; zorunlu HTTPS.
  - İstek boyutu, CSV boyutu ve satır sayısı limitleri.
  - CSV injection temizliği.
  - Sabit listeyle sunulan statik dosyalar.
- **Repo hijyeni:**
  - Gerçek yapılandırma, `.env`, CSV'ler ve çıktılar `.gitignore`'dadır.
  - Pre-commit hook'u TC/telefon desenlerini ve yerel yapılandırmadaki isimleri yakalar.
  - Testler ve örnekler yalnızca üretilmiş sahte veri kullanır.

Tehdit modeli için: [SECURITY.md](SECURITY.md).

## Hızlı başlangıç (yerel)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp config/yk.example.yaml config/yk.yaml   # kendi bilgilerinizle doldurun
APP_ENV=development APP_PASSWORD=yerel-sifre-123 uvicorn app.main:get_app --factory --reload
```

<http://localhost:8000> adresini açın. `config/yk.yaml` yoksa uygulama **örnek (sahte)
yapılandırmayla** açılır ve bir uyarı gösterir.

### Docker

```bash
cp .env.example .env               # SECRET_KEY ve APP_PASSWORD değerlerini girin
docker compose up --build
```

İmajda yalnızca sahte örnek yapılandırma bulunur. Gerçek `config/yk.yaml` salt okunur
olarak bağlanır. LibreOffice'siz (daha küçük, PDF'siz) imaj için:
`docker build --build-arg WITH_PDF=0 .`

## Yapılandırma

### `config/yk.yaml` (asla commit'lenmez)

```yaml
topluluk_adi: "ÖRNEK ÖĞRENCİ TOPLULUĞU"        # tüm form başlıklarında kullanılır
topluluk_adi_metin: "Örnek Öğrenci Topluluğu"  # isteğe bağlı, amaç cümlesinde kullanılır
danisman:
  unvan_ad: "DR. AYŞE ÖRNEK"
  telefon: "+90 500 000 00 01"
yonetim_kurulu:
  - { ad: "ALİ ÖRNEK", gorev: "YÖNETİM KURULU BAŞKANI", telefon: "+90 500 000 00 02" }
```

Yapılandırma, uygulama açılırken doğrulanır (eksik alan ve telefon biçimi kontrolü). Aynı
telefon birden fazla kişide görünüyorsa uyarı verilir.

### Ortam değişkenleri

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `APP_ENV` | `production` | `production`'da `SECRET_KEY` (≥32) ve `APP_PASSWORD` (≥10) zorunludur; API dokümanları kapanır |
| `SECRET_KEY` | — | Oturum çerezini imzalar |
| `APP_PASSWORD` | — | Arayüz şifresi |
| `FORCE_HTTPS` | production'da `1` | HTTP → HTTPS yönlendirmesi ve HSTS |
| `TRUST_PROXY` | `0` | `X-Forwarded-*` başlıklarına güven (Render/Railway'de `1`) |
| `YK_CONFIG_PATH` | `config/yk.yaml` | Yapılandırma dosyasının yolu |
| `YK_CONFIG_YAML` | — | Alternatif: YAML içeriğinin tamamı |
| `ENABLE_PDF` | `1` | LibreOffice varsa PDF ekle |
| `DATABASE_URL` | — | PostgreSQL adresi (ör. ücretsiz Neon). Yoksa bellek içi veritabanı kullanılır ve yeniden başlatmada silinir |
| `ADMIN_PASSWORD` | — | İlk açılışta `yk.yaml`'dan aktarılan topluluğun yönetim paneli şifresi |
| `DEV_PASSWORD` | — | `/dev` geliştirici panelini açar |
| `OPERATOR_CONTACT` | — | KVKK aydınlatma metninde (`/kvkk`) gösterilen iletişim adresi |

## Ücretsiz yayına alma


**Render** (Docker, ücretsiz web servisi):

1. Repoyu GitHub'a gönderin. *New → Web Service* ile repoyu seçin; `Dockerfile` otomatik
   algılanır.
2. Ortam değişkenlerini ekleyin: `SECRET_KEY`, `APP_PASSWORD`, `TRUST_PROXY=1`.
3. *Secret Files* bölümüne gerçek `yk.yaml` dosyasını ekleyin ve
   `YK_CONFIG_PATH=/etc/secrets/yk.yaml` değişkenini tanımlayın.
4. Health check yolunu `/healthz` yapın. TLS'i Render sonlandırır; düz HTTP istekleri
   uygulama tarafından HTTPS'e yönlendirilir.

**Railway:** *New project → Deploy from GitHub* ile repoyu seçin. Aynı değişkenleri ekleyin,
yapılandırmayı `YK_CONFIG_YAML` değişkenine (çok satırlı) koyun. Railway'in verdiği `PORT`
değişkeni imaj tarafından kullanılır.

Ücretsiz sunucular boştayken uyur ve tek bir süreç çalıştırır. Bu, bellek içi rate limiter
ile uyumludur.

Asıl sunucu gündüz uyumaz: zamanlanmış bir GitHub Action (`.github/workflows/keep-awake.yml`)
Türkiye saatiyle 07:00–01:00 arasında 10 dakikada bir `/healthz` adresini yoklar. 7/24
yoklamak, ayda 750 olan ücretsiz saatin 744'ünü harcar ve demoya yer bırakmazdı; gündüz
penceresi ayda yaklaşık 560 saat kullanır. Gece ilk gelen kişi yine bir dakika kadar bekler.
Demo yoklanmaz.

## Geliştirme

```bash
pytest                      # birim, API ve güvenlik testleri (LibreOffice yoksa PDF testleri atlanır)
ruff check .
bandit -r app -c pyproject.toml
pip-audit --skip-editable
pre-commit install          # her commit öncesi kişisel veri kontrolü ve ruff
```

## Katkı

[CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bakın. Repoya asla gerçek kişisel veri
eklemeyin.

## Lisans

[MIT](LICENSE)
