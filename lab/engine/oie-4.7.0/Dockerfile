# Open Integration Engine 4.7.0 for the lab. Synthetic lab. Not a client system.
# The project publishes no 4.7.0 image, so the lab builds one from the project's own release file.
# The release file is pinned by its tag (v4.7.0) and by the SHA-256 from the release's sha256sums file.
# The base is the Docker official Java 17 runtime image. Java 17 is the version the project tests on.
FROM eclipse-temurin:17.0.21.1_2-jre-alpine-3.24@sha256:2b4113ae80e31f103b284dd3bc3e008add670cf8555417b5b289fa1128f2f0a3 AS unpack
ADD --checksum=sha256:ab08558873dc6be1e474afaacc46efe94d29c945cd3381c10d0ae548ecb429de \
    https://github.com/OpenIntegrationEngine/engine/releases/download/v4.7.0/oie_unix_4_7_0.tar.gz /tmp/oie.tar.gz
RUN mkdir /unpack && tar -xzf /tmp/oie.tar.gz -C /unpack && mv /unpack/oie /unpack/engine \
    && rm -rf /unpack/engine/docs/javadocs /unpack/engine/public_api_html

FROM eclipse-temurin:17.0.21.1_2-jre-alpine-3.24@sha256:2b4113ae80e31f103b284dd3bc3e008add670cf8555417b5b289fa1128f2f0a3
RUN adduser -S -u 10002 -h /opt/engine engine
COPY --from=unpack --chown=10002 /unpack/engine /opt/engine
COPY --chown=10002 --chmod=0555 entrypoint.sh /opt/engine/lab-entrypoint.sh
RUN mkdir -p /opt/engine/appdata && chown 10002 /opt/engine/appdata
USER engine
WORKDIR /opt/engine
EXPOSE 8443
ENTRYPOINT ["/opt/engine/lab-entrypoint.sh"]
