# Sandbox enterprise image: legacy services, OIDC, eMDR gateway mock and the Workbench.
# Build from the umbrella root (compose.yaml does this), because the core packages are
# workspace members there.
FROM docker.io/library/python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1

RUN pip install --no-cache-dir uv==0.13.9

WORKDIR /app
COPY . /app
RUN uv sync --frozen --no-dev --no-editable --package v2e-enterprise-sandbox \
    && useradd --create-home --uid 10001 sandbox \
    && mkdir -p /runtime/drop \
    && chown -R sandbox /runtime

USER sandbox
ENV PATH=/app/.venv/bin:$PATH
WORKDIR /app/enterprise-sandbox
EXPOSE 8080 8090 8091 8092 8093
CMD ["sandbox", "serve", "--host", "0.0.0.0", "--public-host", "localhost", "--runtime", "/runtime"]
