FROM python:3.13-slim-trixie

ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH=/opt/browsers HOME=/tmp

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends tini tzdata libatomic1 libgles2 libegl1 \
        fonts-noto-core fonts-noto-color-emoji fonts-droid-fallback \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc /usr/share/man

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc /usr/share/man

COPY recap recap
RUN printf '#!/bin/sh\nexec python -m recap "$@"\n' > /usr/local/bin/recap && chmod +x /usr/local/bin/recap \
    && useradd --uid 1000 --no-create-home recap && mkdir /data && chown recap /data
USER recap
VOLUME /data

HEALTHCHECK --interval=5m --timeout=20s --start-period=30s CMD ["recap", "health"]
ENTRYPOINT ["tini", "--", "recap"]
CMD ["serve"]
