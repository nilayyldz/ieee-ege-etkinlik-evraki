# Katkı Rehberi / Contributing

Katkılarınız memnuniyetle karşılanır. *Contributions are welcome. The rules below are
mandatory, especially the personal-data rules.*

## Kişisel veri kuralları (zorunlu)

- `config/yk.yaml`, `.env`, katılımcı CSV'leri ve üretilen belgeler **asla** commit'lenmez
  (`.gitignore`'da).
- Testlerde, örneklerde, issue'larda ve ekran görüntülerinde yalnızca sahte veri
  kullanın:
  - Sahte TC'ler `100000` ile başlar ve algoritmaya uyar (`tests/fakes.py::fake_tc`).
  - Sahte telefonlar `+90 500 000 00 XX` aralığındadır.
  - Sahte öğrenci numaraları `01` ile başlar.
  - İsimler Faker (`tr_TR`) ile üretilir.
- Kod içinde TC/telefon/isim loglamayın. Hata mesajlarına kullanıcı girdisi koymayın.
- Pre-commit hook'u kurun ve atlamayın (`--no-verify` kullanmayın):

  ```bash
  pip install -e ".[dev]"
  pre-commit install
  ```

## Geliştirme akışı

1. Bir dal açın: `git switch -c feat/kisa-aciklama`.
2. Değişikliği ve testlerini yazın. Şablon dolduran koddaysanız üretilen `.docx`'i tekrar
   okuyup doğrulayan bir test ekleyin.
3. Şunları çalıştırın:

   ```bash
   ruff check .
   pytest
   bandit -r app -c pyproject.toml
   ```

4. Commit'lerden önce `git status` ve `git diff --cached` çıktılarını kontrol edin.
5. [Conventional Commits](https://www.conventionalcommits.org/) kullanın: `feat:`, `fix:`,
   `test:`, `docs:`, `refactor:`, `chore:`, `ci:`, `build:`.
6. Küçük ve odaklı PR'lar açın.

## Şablonlar

`templates/` altındaki `.docx` dosyalarının düzenini değiştirmeyin. Metni değiştirirken
`app/docx_utils.py` yardımcılarını kullanın: paragrafın tamamı değişiyorsa ilk run'a yazılır
ve diğerleri temizlenir; yalnızca yer tutucu değişiyorsa run içinde değiştirilir.
Büyük/küçük harf için `app/text_tr.py` kullanın, `str.upper()` kullanmayın.

## Güvenlik açığı bildirimi

Güvenlik açıklarını herkese açık issue olarak değil, [SECURITY.md](SECURITY.md)'deki yolla
bildirin.
