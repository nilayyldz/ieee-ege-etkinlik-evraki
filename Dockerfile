# syntax=docker/dockerfile:1
FROM python:3.12-slim

# WITH_PDF=0 ile LibreOffice'siz (çok daha küçük) bir imaj üretilebilir.
ARG WITH_PDF=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    HOME=/tmp

# LibreOffice (PDF) + şablon fontlarının metrik uyumlu karşılıkları:
#   Times New Roman -> Liberation Serif, Tahoma -> Wine Tahoma
RUN if [ "$WITH_PDF" = "1" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends \
           libreoffice-writer-nogui fonts-liberation fonts-wine fonts-dejavu-core \
      && rm -rf /var/lib/apt/lists/*; \
    fi

WORKDIR /app
# Yalnızca bağımlılıklar kurulur; uygulama /app altındaki kaynaktan çalışır
# (şablon ve yapılandırma yolları depo düzenine göredir).
COPY pyproject.toml LICENSE ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > /tmp/req.txt     && pip install --no-cache-dir -r /tmp/req.txt && rm /tmp/req.txt

COPY app ./app

COPY templates ./templates
# Yalnızca SAHTE örnek yapılandırma imaja girer; gerçek yk.yaml çalışma anında
# (Secret File, volume veya YK_CONFIG_YAML ortam değişkeni) verilir.
COPY config/yk.example.yaml ./config/yk.example.yaml
# Demo modundaki "örnek listeyle dene" düğmesi için SAHTE katılımcı listesi
COPY examples/katilimcilar.example.csv ./examples/katilimcilar.example.csv

RUN useradd --system --uid 10001 --no-create-home appuser
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/healthz', timeout=4)"

CMD ["sh", "-c", "exec uvicorn app.main:get_app --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log --no-server-header"]
