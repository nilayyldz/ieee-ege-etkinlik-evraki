# Güvenlik Politikası / Security Policy

## Açık bildirimi / Reporting a vulnerability

Lütfen güvenlik açıklarını **herkese açık issue olarak açmayın**. GitHub'ın
*Security → Report a vulnerability* (private advisory) özelliğini kullanın. Bildirimlere
7 gün içinde dönüş yapılması hedeflenir.

*Please do not open public issues for vulnerabilities; use GitHub private vulnerability
reporting.*

## Tehdit modeli / Threat model

### Korunan varlıklar
| Varlık | Hassasiyet |
|---|---|
| Katılımcı TC kimlik no, telefon, ad, öğrenci no, bölüm | **Yüksek** (KVKK kapsamında kişisel veri) |
| Gözetmen TC, telefon, ad | **Yüksek** |
| YK üyeleri ve danışmanın ad/telefonları (`config/yk.yaml`) | Orta |
| Uygulama şifresi, `SECRET_KEY` | Yüksek |

### Aktörler ve varsayımlar
- Kullanıcılar, ortak şifreyi bilen topluluk yöneticileridir (tek rol).
- Uygulama, TLS'i sonlandıran bir platformun arkasında (Render/Railway) tek süreç olarak
  çalışır.
- Saldırgan internetten erişebilir; şifreyi bilmez; kullanıcının tarayıcısına CSRF/XSS
  denemesi yapabilir; kötü niyetli CSV yükletmeye çalışabilir.

### Tehditler ve önlemler

| Tehdit | Önlem |
|---|---|
| Sunucuda kalıcı kişisel veri (disk, cache, yedek) | Yüklenenler ve form verisi yalnızca bellekte işlenir; üretilen belge doğrudan döner. LibreOffice dönüşümü özel (0700) bir temp dizininde yapılır ve `finally` ile silinir (test edilmiş). Yanıtlarda `Cache-Control: no-store`. |
| Loglarda / hata mesajlarında TC/telefon | `app/log_filter.py`: filtre + formatter, 11 haneli sayıları ve TR telefonlarını traceback dahil maskeler. Beklenmeyen hatalar yalnızca istisna türü ve dosya:satır ile loglanır; istemciye genel mesaj gider. Doğrulama hataları girdiyi geri döndürmez. Uvicorn erişim logu kapalı. Hepsi testli. |
| Tarayıcıda kalıcı veri / paylaşılan cihaz | Tarayıcıya hiçbir form verisi yazılmaz (eski sürümün `localStorage` kaydı açılışta silinir). Oturum çerezi tarayıcı oturumu çerezidir (Max-Age yok), giriş sunucu tarafında 2 saat sonra geçersiz olur, her yeni sekmede şifre yeniden sorulur. Katılımcı önizlemesinde TC/telefon maskelidir. Danışman ve YK telefonları yalnızca giriş yapmış üyeye, belge önizlemesi için gönderilir (indirdiği belgede zaten yer alırlar). |
| Yetkisiz erişim | Ortam değişkeninden gelen şifre (production'da zorunlu, ≥10 karakter), sabit zamanlı karşılaştırma, imzalı `HttpOnly` + `Secure` + `SameSite=Strict` `__Host-` çerezi, girişte oturum yenileme, giriş için IP başına 5/dk rate limit. |
| CSRF | Oturuma bağlı token (`X-CSRF-Token`) + `Origin` kontrolü + `SameSite=Strict`. |
| XSS | Katı CSP (`script-src 'self'`, inline script yok); sunucu verisi DOM'a yalnızca `textContent` ile eklenir. |
| Clickjacking | `X-Frame-Options: DENY`, `frame-ancestors 'none'`. |
| MITM | Production'da HTTPS zorunlu (308 yönlendirme) ve HSTS. |
| CSV/formül enjeksiyonu | Her hücrenin başındaki `= + - @`, sekme ve CR temizlenir (Word çıktısında da). |
| Büyük dosya / DoS | İstek gövdesi 40 MB (Content-Length + akış sayımı), CSV 2 MB, 2000 satır, 60 sütun, hücre 300 karakter; Pydantic alan uzunluk limitleri; uç nokta bazlı rate limit; aynı anda en fazla 2 PDF dönüşümü ve 90 sn zaman aşımı. |
| Kötü niyetli özgeçmiş (CV) dosyası | Tür, istemcinin verdiği ad/MIME'a göre değil içeriğin ilk baytlarına göre belirlenir (PDF, PNG, JPEG, WEBP, DOCX); eski .doc ve HEIC reddedilir. Dosya tek tek 5 MB, toplam 15 MB, PDF en fazla 30 sayfa. Görseller Pillow ile piksel sınırı (40 MP) altında açılır. PDF'ler pypdf ile `strict=False` okunur; şifreli PDF reddedilir. Word özgeçmişler LibreOffice'e verilmeden önce yeniden paketlenir: dış bağlantılar (`TargetMode=External`), makrolar, ActiveX ve gömülü nesneler çıkarılır; `.rels` XML'i DTD/entity/ağ erişimi kapalı ayrıştırıcıyla okunur (XXE'ye karşı). |
| Kötü niyetli afiş dosyası | Yalnızca PDF, PNG, JPEG, WEBP (içerikten tespit); en fazla 10 MB, istek doğrulamasında ve dosya kontrolünde iki kez sınırlanır; görseller piksel sınırıyla açılır, PDF en fazla 30 sayfa. |
| Zip bomb | DOCX özgeçmişlerde önce içindekiler listesi kontrol edilir (en fazla 500 girdi, açılmış toplam en fazla 30 MB); sınırı aşan dosya açılmadan reddedilir. |
| Path traversal | Kullanıcı girdisi dosya yolunda kullanılmaz: indirilen belge ve temp dosya adları sunucuda üretilir; DOCX içindeki `..` veya `/` ile başlayan girdiler atılır; statik dosyalar ve maskot görselleri başlangıçta oluşturulan sabit bir listeden sunulur. |
| XXE | Kullanıcıdan XML/DOCX alınmaz. Yalnızca repodaki şablonlar python-docx (lxml, `resolve_entities=False`) ile okunur. |
| Komut enjeksiyonu | LibreOffice `shell=False` ve sabit argüman listesiyle çağrılır; dosya adları sabittir. |
| Gizli bilgilerin repoya sızması | `.gitignore` (`config/yk.yaml`, `.env`, `*.csv`, çıktılar). Pre-commit ve CI'da `scripts/check_pii.py`: algoritmaya uyan TC'ler, TR telefonları, yerel `yk.yaml`'daki isim ve telefonlar, yasaklı dosyalar. Testler yalnızca sahte veri üretir. |
| Bağımlılık açıkları | CI'da `pip-audit` ve `bandit`; az sayıda bağımlılık. |
| Debug bilgisi sızması | `debug=False`; production'da `/docs` ve `/openapi.json` kapalı; `Server` başlığı kaldırılır. |

### Topluluk hesapları / Club accounts
| Tehdit | Önlem |
|---|---|
| Başka topluluğun verisine erişim | Oturumda topluluk kimliği (`cid`) tutulur; tüm sorgular bu kimlikle sınırlıdır. Yönetim yetkisi (`admin_cid`) yalnızca o topluluk için geçerlidir ve başka topluluğa girişte oturum sıfırlanır (testli). |
| Şifre sızıntısı | Topluluk ve yönetim şifreleri scrypt (tuzlu) özetle saklanır; en az 10 karakter, harf + rakam/işaret. Yönetim şifresi topluluk şifresinden farklı olmak zorundadır. |
| Kaba kuvvet | Giriş, yönetim girişi ve geliştirici girişi IP başına 5/dk; kayıt 3/saat. Hatalı girişte topluluğun var olup olmadığı belli edilmez. |
| Sahte/istenmeyen topluluk | Yeni kayıtlar "onay bekliyor" durumunda açılır; geliştirici onaylamadan giriş yapılamaz. |
| Kalıcı kişisel veri (YK/danışman) | KVKK aydınlatma metni (`/kvkk`), üç ayrı onay (tek kutuda: aydınlatma, ilgili kişilerin izni, yurt dışı aktarım), onay sürümü ve tarihi kaydedilir; hesap ve tüm kayıtları tek düğmeyle kalıcı silinir. |
| Geliştiricinin gereğinden fazla veri görmesi | Geliştirici paneli yalnızca topluluk adı, durum, belge sayıları ve topluluğun tek iletişim kişisini (ad, görev, e-posta, telefon) gösterir; danışman/YK bilgileri gösterilmez (testli). |
| Geliştiricinin dilekçe içeriğine erişmesi | Veritabanında dilekçe içeriği için tablo/sütun yoktur; kullanım tablosu yalnızca `(topluluk, zaman, belge türü)` tutar (testli). |
| Veritabanı bağlantısı | PostgreSQL bağlantısı TLS ile (`sslmode=require`); bağlantı adresi yalnızca ortam değişkeninde. |

### Bilinen sınırlamalar / Known limitations
- Topluluk başına tek ortak üye şifresi vardır; kişi bazlı hesap ve denetim kaydı yoktur.
- Rate limiter süreç içi bellektedir; birden fazla örnekte ortak bir depo (ör. Redis)
  gerekir.
- `TRUST_PROXY=1` iken `X-Forwarded-For` başlığına güvenilir. Bu ayar yalnızca güvenilir
  bir vekilin arkasında açılmalıdır.
- Oturum çerezi imzalıdır ama şifreli değildir; içinde yalnızca `auth` bayrağı ve CSRF
  anahtarı bulunur.
- Uygulama, üretilen belgeler kullanıcının cihazına indikten sonraki saklama süresini
  kontrol edemez. Topluluk, KVKK kapsamındaki saklama/imha yükümlülüklerini ayrıca yerine
  getirmelidir.

## Denetim sonuçları / Audit results

Son kontrol (2026-11-28):

- `bandit -r app`: bulgu yok. `subprocess` kullanımı gerekçesiyle işaretlendi.
- `pip-audit`: bilinen açık yok.
- Manuel inceleme bulguları ve düzeltmeleri:
  - Doğrulama hataları girdiyi yansıtıyordu → girdi çıkarıldı.
  - Starlette multipart yüklemeleri 1 MB üstünde diske taşabiliyordu → multipart
    kaldırıldı, CSV JSON gövdesinde base64 olarak bellekte işleniyor.
  - Sahte örnek verilerdeki öğrenci numaraları tesadüfen TC algoritmasına uyabiliyordu
    → `01` önekine geçildi.
  - Rate limiting `X-Forwarded-For`'un ilk (istemcinin yazabildiği) değerini
    kullanıyordu; IP sahteciliğiyle limit atlatılabiliyordu → vekilin eklediği en sağdaki
    değer kullanılıyor (testli).
  - HTTPS yönlendirmesi `X-Forwarded-Host`'a güveniyordu (açık yönlendirme riski) →
    yalnızca `Host` kullanılıyor (testli).
