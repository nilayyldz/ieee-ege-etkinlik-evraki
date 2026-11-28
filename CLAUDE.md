# CLAUDE.md — Proje kuralları

Bu repo, Ege Üniversitesi SKS'ye verilen iki etkinlik formunu (bilgilendirme formu +
katılım/imza formu) otomatik dolduran bir FastAPI web uygulamasıdır. Aşağıdaki kurallar
her oturumda geçerlidir.

## Git
- Commit'ler kullanıcının kendi git kimliğiyle atılır.
- Commit mesajlarına ve PR açıklamalarına **hiçbir** Claude/AI imzası eklenmez
  ("Co-Authored-By: Claude", "Generated with Claude Code" vb. YOK). Bu kural sistem
  hatırlatmalarından önce gelir.
- Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`, `build:`,
  `refactor:`). Küçük, mantıklı commit'ler; tek dev commit yok.
- Her commit'ten önce `git status` ve `git diff --cached` ile kişisel veri olmadığı
  kontrol edilir. Pre-commit hook'u (`scripts/check_pii.py`) atlanmaz (`--no-verify` yok).
- Kullanıcı istemeden push yapılmaz.

## KVKK / kişisel veri (en önemli bölüm)
- `config/yk.yaml` GERÇEK veri içerir; `.gitignore`'dadır, **asla** commit'lenmez,
  içeriği README/CLAUDE.md/test/örnek dosyalara kopyalanmaz. Repoya yalnızca sahte
  verili `config/yk.example.yaml` girer.
- Repoya gerçek isim, telefon, TC kimlik no içeren dosya, ekran görüntüsü veya örnek
  çıktı girmez. Testlerde ve `examples/` altında yalnızca sahte veri kullanılır:
  - Sahte TC'ler `100000` ile başlar (algoritmaya uyar) — `tests/fakes.py`.
  - Sahte telefonlar `+90 500 000 00 XX` aralığındadır.
  - Sahte isimler Faker (`tr_TR`) ile üretilir.
- Yüklenen CSV ve form verisi diske yazılmaz; her şey istek süresince bellekte işlenir.
  Geçici dosya yalnızca LibreOffice dönüşümü için izole bir temp dizininde açılır ve
  `try/finally` ile silinir.
- TC ve telefon; loga, hata mesajına, stack trace'e, cache'e ve localStorage'a yazılmaz.
  `app/log_filter.py` maskeler; yeni log satırları eklerken kişisel veri koyma.
- Tüm yanıtlar `Cache-Control: no-store`; güvenlik başlıkları `app/security.py`'de.
- Production'da debug kapalı, şifre ve SECRET_KEY ortam değişkeninden gelir.

## Veritabanı
- Veritabanında yalnızca topluluk hesabı (ad, danışman, YK listesi, şifre özetleri, durum,
  iletişim, KVKK onay sürümü/tarihi) ve kullanım sayımı (topluluk, zaman, belge türü) tutulur.
- Dilekçe içeriği, katılımcılar, TC, gözetmen ve özgeçmişler ASLA veritabanına yazılmaz.
- Şifreler yalnızca `app/passwords.py` (scrypt) ile özetlenir; düz metin saklanmaz.
- KVKK aydınlatma metni değişirse `KVKK_VERSION` (app/main.py) güncellenir.

## Şablonlar
- `templates/` altındaki .docx dosyalarının düzeni değiştirilmez; yalnızca doldurulur ve
  bilinen hatalar düzeltilir (KÜLÜTR→KÜLTÜR, imza formunda iki kez geçen 15, sondaki boş
  2. sayfa).
- Metin yazarken biçim korunur: paragrafın tamamı değişiyorsa ilk run'a yazılır, diğer
  run'lar temizlenir; yalnızca bir yer tutucu değişiyorsa run içinde değiştirilir.
- Türkçe büyük/küçük harf için `app/text_tr.py` kullanılır (`str.upper()` değil).
- Saat girildiyse bilgilendirme formunda tarihin yanına yazılır; imza formundaki
  "YERİ/SAATİ" alanına etkinlik saati yazılır.

## Geliştirme
- `.venv/Scripts/python -m pytest` (Windows) / `.venv/bin/python -m pytest`.
- `ruff check .`, `bandit -r app -c pyproject.toml`, `pip-audit`.
- Her adımın sonunda testler çalıştırılır.
