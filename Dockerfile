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

# Picture half of SigLIP 2, tells what is on a photo. Not in a new folder, some builders apply the chmod to that as well
ADD --chmod=644 --checksum=sha256:fee10c729875dd203d94f396ac3d664e301d39c977ef6d92e7f467a2a716f0b0 \
    https://huggingface.co/immich-app/ViT-B-16-SigLIP2__webli/resolve/5f3fc29104ebcf51e9d893af57604badd51a3ea6/visual/model.onnx /opt/siglip2.onnx

COPY recap recap
RUN printf '#!/bin/sh\nexec python -m recap "$@"\n' > /usr/local/bin/recap && chmod +x /usr/local/bin/recap \
    && useradd --uid 1000 --no-create-home recap && mkdir /data && chown recap /data
USER recap
VOLUME /data

HEALTHCHECK --interval=5m --timeout=20s --start-period=30s CMD ["recap", "health"]
ENTRYPOINT ["tini", "--", "recap"]
CMD ["serve"]
