# One small image for the lab's own Python services: RIS, facility inbox, monitor listener.
# Build context is the repo root; .dockerignore lets in lab/services, lab/requirements.txt and monitor/ only.
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY lab/requirements.txt /app/lab/requirements.txt
RUN pip install --no-cache-dir -r /app/lab/requirements.txt
COPY lab/services /app/lab/services
COPY monitor /app/monitor
# The RIS writes worklist files here. A new volume mounted at /worklists takes this owner.
RUN useradd --system --uid 10001 lab && mkdir /worklists && chown 10001 /worklists
USER lab
