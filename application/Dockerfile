# syntax=docker/dockerfile:1.7
# AgentCore Runtime image: linux/arm64, :8080, /invocations + /ping.
#
# No QEMU needed: wheels for the TARGET platform are downloaded by a build stage that runs natively on the
# build host ($BUILDPLATFORM, e.g. amd64) using pip --platform/--only-binary. The final stage only COPYs
# files (no RUN), so building linux/arm64 on an x86 laptop doesn't execute any arm64 code.
ARG PYTHON_VERSION=3.13

FROM --platform=$BUILDPLATFORM python:${PYTHON_VERSION}-slim AS deps
ARG TARGETARCH
ARG PYTHON_VERSION
WORKDIR /build
COPY application/requirements-runtime.txt .
RUN set -eux; \
    case "$TARGETARCH" in arm64) PLAT=manylinux2014_aarch64 ;; amd64) PLAT=manylinux2014_x86_64 ;; *) exit 1 ;; esac; \
    pip install --no-cache-dir --upgrade pip; \
    pip install --no-cache-dir --target /deps --only-binary=:all: \
        --platform "$PLAT" --platform "manylinux_2_28_${PLAT#manylinux2014_}" \
        --implementation cp --python-version "$PYTHON_VERSION" -r requirements-runtime.txt

FROM python:${PYTHON_VERSION}-slim
ENV PYTHONPATH=/deps:/app \
    PATH=/deps/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp
WORKDIR /app
COPY --from=deps /deps /deps
COPY application/__init__.py application/__init__.py
COPY application/agent application/agent
COPY application/rag/__init__.py application/rag/config.py application/rag/corpus.py \
     application/rag/retrieval.py application/rag/kb.py application/rag/generation.py application/rag/
COPY application/models application/models
COPY application/services application/services
COPY application/tools application/tools
COPY data/metadata/vehicles.yaml data/metadata/vehicles.yaml
COPY data/metadata/schedules data/metadata/schedules
# Non-root without RUN useradd (keeps the arm64 stage RUN-free): numeric UID, files are world-readable.
USER 10001:10001
EXPOSE 8080
# ADOT auto-instrumentation (AgentCore sets the OTEL_* variables). Entry script executed via python explicitly.
CMD ["python", "/deps/bin/opentelemetry-instrument", "python", "-m", "application.agent.runtime"]
