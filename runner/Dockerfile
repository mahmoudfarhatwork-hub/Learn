FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 learner \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin learner

ENV HOME=/tmp
ENV TMPDIR=/tmp
WORKDIR /workspace
USER 10001:10001
