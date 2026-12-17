FROM debian:bookworm-slim

# Default to the certified OpenCode v2 release; CI overrides this build arg
# with v1.19.6 and the latest v2 release for the compatibility matrix.
ARG OPENCODE_VERSION=2.5.1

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
        1.*) installer="https://opencode.ai/install" ;; \
        2.*) installer="https://opencode.ai/v2/install" ;; \
        *) echo "OPENCODE_VERSION must target OpenCode 1.x or 2.x (got $OPENCODE_VERSION)" >&2; exit 1 ;; \
    esac; \
    curl -fsSL "$installer" | bash -s -- --version "$OPENCODE_VERSION" --no-modify-path; \
    cp "$HOME/.opencode/bin/opencode" /usr/local/bin/opencode; \
    chmod 755 /usr/local/bin/opencode; \
    rm -rf "$HOME/.opencode"; \
    opencode --version

COPY . /opt/vibe-toolkit
RUN chmod +x /opt/vibe-toolkit/*.sh /opt/vibe-toolkit/*.py /opt/vibe-toolkit/scripts/*.sh /opt/vibe-toolkit/.github/scripts/*.sh

ENV PATH="/opt/vibe-toolkit:${PATH}"
WORKDIR /workspace
