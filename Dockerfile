FROM debian:bookworm-slim

# Default to the certified OpenCode v2 release; CI overrides this build arg
# with v1.19.6 and the latest v2 release for the compatibility matrix.
ARG OPENCODE_VERSION=2.5.1
# Frozen SHA-256 for OpenCode v1.19.6 (upstream publishes no SHA256SUMS asset).
ARG OPENCODE_V1_TARBALL_SHA256=47734e08968b30cc22a0bffb6d9feeed76ad4aa743213a12122040392d09a057

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
        libstdc++6 \
        python3 \
        tar \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    case "$OPENCODE_VERSION" in \
        1.19.6) archive_checksum="$OPENCODE_V1_TARBALL_SHA256" ;; \
        1.*) echo "Only pinned OpenCode v1.19.6 is supported for 1.x builds (got $OPENCODE_VERSION)" >&2; exit 1 ;; \
        2.*) archive_checksum="" ;; \
        *) echo "OPENCODE_VERSION must target OpenCode 1.19.6 or 2.x (got $OPENCODE_VERSION)" >&2; exit 1 ;; \
    esac; \
    release_base="https://github.com/anomalyco/opencode/releases/download/v${OPENCODE_VERSION}"; \
    curl -fsSL -o /tmp/opencode-linux-x64.tar.gz "${release_base}/opencode-linux-x64.tar.gz"; \
    if [ -n "$archive_checksum" ]; then \
        actual="$(sha256sum /tmp/opencode-linux-x64.tar.gz | awk '{print $1}')"; \
        if [ "$actual" != "$archive_checksum" ]; then \
            echo "OpenCode v${OPENCODE_VERSION} tarball checksum mismatch: expected $archive_checksum, got $actual" >&2; \
            exit 1; \
        fi; \
        echo "OpenCode v${OPENCODE_VERSION} opencode-linux-x64.tar.gz sha256 (pinned): $actual"; \
    else \
        curl -fsSL -o /tmp/SHA256SUMS "${release_base}/SHA256SUMS"; \
        (cd /tmp && grep '  opencode-linux-x64.tar.gz$' SHA256SUMS > opencode-x64.sha256 && sha256sum -c opencode-x64.sha256); \
        digest="$(sha256sum /tmp/opencode-linux-x64.tar.gz | awk '{print $1}')"; \
        echo "OpenCode v${OPENCODE_VERSION} opencode-linux-x64.tar.gz sha256: $digest"; \
    fi; \
    mkdir -p /tmp/opencode-extract; \
    tar -xzf /tmp/opencode-linux-x64.tar.gz -C /tmp/opencode-extract; \
    if [ -f /tmp/opencode-extract/opencode ]; then \
        binary=/tmp/opencode-extract/opencode; \
    elif [ -f /tmp/opencode-extract/package/bin/opencode ]; then \
        binary=/tmp/opencode-extract/package/bin/opencode; \
    else \
        echo "OpenCode tarball has neither opencode nor package/bin/opencode" >&2; \
        exit 1; \
    fi; \
    install -m 0755 "$binary" /usr/local/bin/opencode; \
    rm -rf /tmp/opencode-linux-x64.tar.gz /tmp/SHA256SUMS /tmp/opencode-x64.sha256 /tmp/opencode-extract; \
    opencode --version

COPY . /opt/vibe-toolkit
RUN chmod +x /opt/vibe-toolkit/vibe /opt/vibe-toolkit/*.sh /opt/vibe-toolkit/*.py /opt/vibe-toolkit/scripts/*.sh /opt/vibe-toolkit/.github/scripts/*.sh

ENV PATH="/opt/vibe-toolkit:${PATH}"
WORKDIR /workspace
