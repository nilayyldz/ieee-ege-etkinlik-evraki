# Etkinlik Evrakı — SKS Event Form Filler

[![Live demo](https://img.shields.io/badge/demo-try%20it%20live-f28c28?logo=render&logoColor=white)](https://ieee-ege-evrak-demo.onrender.com)
[![CI](https://github.com/nilayyldz/ieee-ege-etkinlik-evraki/actions/workflows/ci.yml/badge.svg)](https://github.com/nilayyldz/ieee-ege-etkinlik-evraki/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](pyproject.toml)

**🇹🇷 Türkçe:** [README.tr.md](README.tr.md)

> **▶ Try it live: [ieee-ege-evrak-demo.onrender.com](https://ieee-ege-evrak-demo.onrender.com)**  
> Runs with fake sample data, no password needed. Use the *“Örnek katılımcı listesiyle
> dene”* button to load a sample participant list, then download the **Dilekçe** PDF.
> The free server sleeps when idle, so the first load can take up to a minute.
>
> **In use by IEEE Ege:** [ieee-ege-etkinlik-evraki.onrender.com](https://ieee-ege-etkinlik-evraki.onrender.com) (password-protected,
> real club configuration).

A small, privacy-first web app that fills the two Word forms student clubs at
**Ege University** submit to the Health, Culture and Sports Department (SKS) for every
event:

1. **Event information form** (*Etkinlik Bilgilendirme Formu*): event details, purpose,
   speakers, advisor/manager signature block, optional supervisor block.
2. **Attendance / signature form** (*Etkinlik Katılım Formu*): participant list built from
   a Google Forms CSV export, 30 people per block, continuous numbering.

It was built for the IEEE Ege Student Branch, but any club can use it by editing one YAML
file.

> **Screenshots** (fake data only)
>
> | Form | Preview | Output |
> |---|---|---|
> | `docs/screenshots/form.png` | `docs/screenshots/preview.png` | `docs/screenshots/output.png` |
>
> *Placeholders: add screenshots taken with the fake example config and
> `examples/katilimcilar.example.csv`. Never use real participant data.*

## Features

- Fills the official templates **without changing their layout**: formatting (font, size,
  bold, colour, space-based alignment) is preserved; known template bugs are fixed
  (`KÜLÜTR` typo, duplicated row 15, blank second page).
- Turkish-aware casing (`i ↔ İ`, `ı ↔ I`), Turkish collation for name sorting and an
  auto-generated purpose sentence with a correct locative suffix (`Salonu'nda`, `İzmir'de`).
- Flexible CSV import: UTF-8 / UTF-8 BOM / UTF-16 / Windows-1254, `,` `;` or tab
  delimiters, fuzzy header matching (`"Öğrenci Numarası"`, `"ogrenci no"`…), manual column
  mapping in the UI, de-duplication by student number, optional sort by name.
- More than 30 participants: the attendance block is repeated on new pages with correct
  numbering. No CSV: an empty sheet with filled headers.
- Optional supervisor block; every field optional (blank lines are printed for handwriting);
  TC ID checksum validation that warns but never blocks.
- Speakers from outside Ege University can get a CV attached (PDF, Word or a screenshot,
  ≤5 MB). The type is checked by content.
- When the event has a poster, it can be uploaded (PDF or image, ≤10 MB).
- One-click **Dilekçe**: both forms merged into a single document (portrait info form +
  landscape attendance pages), followed by the attachments labelled EK-1, EK-2… (CVs in
  order, poster last). In the PDF every attachment is appended and its first page is
  stamped; in Word each attachment gets its own titled page with images embedded (PDF/Word
  attachments can only be named there). Each form can also be downloaded separately.
- Times are entered in 24-hour format (e.g. 18:30).
- **Club accounts:** any student club can register (with KVKK consent); the developer
  approves new clubs. Each club logs in with its own password and only sees its own data.
- **Admin panel** (separate password): edit the club name, advisor and board members, change
  passwords or delete the account. The signing board member can also be left blank.
- **Developer panel** (`/dev`): approve/disable clubs and see how many documents each club
  generated. Petition contents are never stored, only anonymous usage counts.
- Mobile-first UI with the IEEE Ege mascot **Icarus** and friends; works from a shared link
  on any phone.
- Nothing is remembered in the browser: every new tab starts with an empty form and asks
  for the password again (login also expires after 2 hours).

## Security & KVKK (GDPR-like Turkish law) by design

Participants' Turkish ID numbers (TC Kimlik No) and phone numbers are processed, so:

- **No persistence:** uploads and form data are handled in memory per request; the
  document is streamed back and never stored. Only the PDF conversion uses a private temp directory
  that is always deleted (`try/finally`).
- **No leaks:** a logging filter/formatter masks TC and phone numbers (also in
  tracebacks); validation errors never echo input; unexpected errors return a generic
  message. Advisor and board phone numbers are only sent to a logged-in member, for the
  document preview (they appear on the downloaded document anyway).
- **Hardening:** password protection (env var), CSRF tokens + origin check, rate limiting,
  `Cache-Control: no-store`, CSP / `X-Frame-Options` / `nosniff` / `Referrer-Policy` /
  HSTS, forced HTTPS, request and CSV size/row limits, CSV-injection cleanup, whitelisted
  static files, no XML parsing of user input.
- **Repository hygiene:** real config, `.env`, CSVs and outputs are git-ignored; a
  pre-commit hook blocks TC/phone patterns and names from the local config; tests and
  examples use generated fake data only.

See [SECURITY.md](SECURITY.md) for the threat model.

## Quick start (local)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp config/yk.example.yaml config/yk.yaml   # then fill in your club's data
APP_ENV=development APP_PASSWORD=local-dev-pass uvicorn app.main:get_app --factory --reload
```

Open <http://localhost:8000>. Without `config/yk.yaml` the app starts with the **fake
example config** and shows a warning.

### Docker

```bash
cp .env.example .env               # set SECRET_KEY and APP_PASSWORD
docker compose up --build
```

The image contains only the fake example config; the real `config/yk.yaml` is mounted
read-only. Build without LibreOffice (smaller image, no PDFs):
`docker build --build-arg WITH_PDF=0 .`

## Configuration

### `config/yk.yaml` (never committed)

```yaml
topluluk_adi: "EXAMPLE STUDENT CLUB"          # used in every form title
topluluk_adi_metin: "Example Student Club"     # optional, used in the purpose sentence
danisman:
  unvan_ad: "DR. AYŞE ÖRNEK"
  telefon: "+90 500 000 00 01"
yonetim_kurulu:
  - { ad: "ALİ ÖRNEK", gorev: "YÖNETİM KURULU BAŞKANI", telefon: "+90 500 000 00 02" }
```

The config is validated at start-up (missing fields, phone format) and duplicate phone
numbers produce a warning.

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `production` | `production` requires `SECRET_KEY` (≥32 chars) and `APP_PASSWORD` (≥10 chars) and disables API docs |
| `SECRET_KEY` | — | Signs the session cookie |
| `APP_PASSWORD` | — | Shared password for the UI |
| `FORCE_HTTPS` | `1` in production | Redirect HTTP → HTTPS, send HSTS |
| `TRUST_PROXY` | `0` | Trust `X-Forwarded-*` (set `1` behind Render/Railway) |
| `YK_CONFIG_PATH` | `config/yk.yaml` | Path to the club config |
| `YK_CONFIG_YAML` | — | Alternatively, the whole YAML as a variable |
| `ENABLE_PDF` | `1` | Add PDFs when LibreOffice is installed |
| `DATABASE_URL` | — | PostgreSQL URL (e.g. free Neon). Without it an in-memory DB is used and data is lost on restart |
| `ADMIN_PASSWORD` | — | Admin-panel password for the club imported from `yk.yaml` on first start |
| `DEV_PASSWORD` | — | Enables the developer panel at `/dev` |
| `OPERATOR_CONTACT` | — | Contact address shown in the KVKK notice (`/kvkk`) |

## Deploying for free


**Render** (Docker, free web service):

1. Push the repo to GitHub → *New → Web Service* → select the repo (Render detects the
   `Dockerfile`).
2. Environment: `SECRET_KEY`, `APP_PASSWORD`, `TRUST_PROXY=1`.
3. *Secret Files*: add `yk.yaml` with your real config and set
   `YK_CONFIG_PATH=/etc/secrets/yk.yaml`.
4. Health check path: `/healthz`. Render terminates TLS; the app redirects plain HTTP.

**Railway**: *New project → Deploy from GitHub*, add the same variables and put the config
into `YK_CONFIG_YAML` (multi-line value). Railway provides `PORT`, which the image honours.

Free instances sleep when idle and keep only one process, which matches the in-memory
rate limiter.

The production instance is kept awake during the day by a scheduled GitHub Action
(`.github/workflows/keep-awake.yml`) that pings `/healthz` every 10 minutes between 07:00
and 01:00 Turkey time. Pinging around the clock would use 744 of the 750 free instance
hours a month and leave nothing for the demo; the daytime window uses about 560 hours. At
night the first visitor still waits about a minute. The demo is not pinged.

## Development

```bash
pytest                      # unit, API and security tests (PDF tests skip without LibreOffice)
ruff check .
bandit -r app -c pyproject.toml
pip-audit --skip-editable
pre-commit install          # PII guard + ruff before every commit
```

Project layout:

```
app/            FastAPI app, form fillers, CSV import, security, static UI
templates/      original .docx templates
config/         yk.example.yaml (fake) — yk.yaml is git-ignored
examples/       fake participant CSV
scripts/        check_pii.py pre-commit guard, make_mascots.py (mascot assets)
tests/          pytest suite (fake data via Faker tr_TR)
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Never commit real personal data.

## License

[MIT](LICENSE)
