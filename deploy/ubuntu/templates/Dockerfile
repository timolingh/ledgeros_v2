ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml manage.py ./
COPY apps ./apps
COPY config ./config
ARG GUNICORN_VERSION=27.0.1
RUN python -c 'import tomllib; from pathlib import Path; print("\n".join(tomllib.loads(Path("pyproject.toml").read_text())["project"]["dependencies"]))' > /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt "gunicorn==$GUNICORN_VERSION" \
    && useradd --uid 10001 --create-home ledgeros \
    && mkdir /staticfiles \
    && chown ledgeros:ledgeros /staticfiles
USER ledgeros
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "60", "--error-logfile", "-"]
