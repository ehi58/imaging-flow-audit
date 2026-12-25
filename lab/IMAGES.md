# Lab images

Every image is pinned by version and by digest in `lab/compose.yaml`, the two engine override files, `lab/Dockerfile` and `lab/engine/oie-4.7.0/Dockerfile`. None uses `latest`.
Sizes and digests were read on 11 December 2026. "Download" is the compressed size for linux/amd64 from the registry. "On disk" is what `docker images` shows after the pull.

| Stands in for | Image and version | Digest (sha256) | Download | On disk | Publisher |
|---|---|---|---:|---:|---|
| PACS | `orthancteam/orthanc:26.11.1` (Orthanc 1.13.1, worklists plugin 1.0.0) | `25738bcd515926ac8d33cacf09729a410a32c0a65d6cb8e61bd86fce81a4cd30` | 409 MB | 1.57 GB | The Orthanc team |
| Facility EHR (FHIR R4) | `hapiproject/hapi:v8.12.0-2` | `0ff86aac4c7bd13a1ee226444a70263bb46ed1c28ef543c30a44f865b80ca04e` | 446 MB | 1.06 GB | The HAPI FHIR project |
| Base of the lab's engine image (Java 17) | `eclipse-temurin:17.0.21.1_2-jre-alpine-3.24` | `2b4113ae80e31f103b284dd3bc3e008add670cf8555417b5b289fa1128f2f0a3` | 71 MB | 266 MB | Docker official image |
| jcmd for the engine diagnosis (`lab\engine-diagnosis.ps1`) and, from 19 December 2026, for the soak's two forced collections (`lab\soak.ps1`). Not part of the lab. | `eclipse-temurin:17.0.21.1_2-jdk-alpine-3.24` | `c4ca466f9ff25bdb4d28ff87199655c027d37b00226469e61d53f5fa11aae873` | not measured | 521 MB | Docker official image |
| Engine, version test only | `openintegrationengine/engine:4.5.2-alpine-jre` | `1981539a81253861a965aeadd3bbf37ae3980088e7351abb6cf7d3f9971dfb78` | 280 MB | 715 MB | The Open Integration Engine project |
| Engine, version test only | `nextgenhealthcare/connect:3.12.0` | `90e18e453c476203323f01e1d358201569e3b3b09c8d9da3a69e5420be7495e4` | 600 MB | 1.5 GB | NextGen Healthcare |
| RIS and monitor database | `postgres:17.12-alpine3.24` | `df4939fd88f9ee26401fafed5288c170bd5898da6bf640aa904192aed8f18c1c` | 123 MB | 448 MB | Docker official image |
| Read-only gateway, TLS sidecar | `nginx:1.30.9-alpine3.24` | `f4d899d80aace5e118306956588eb256be0a1bcac97058d98e4788cd1c9082d5` | 29 MB | 102 MB | Docker official image |
| Base of the lab's own Python services | `python:3.12.16-slim-bookworm` | `44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` | 45 MB | 228 MB with the lab's packages | Docker official image |

Total download: about 2.0 GB. Total on disk: about 5.9 GB. The engine release file below adds 243 MB of download.

## Images built on this PC

| Image | Built from | What goes in | On disk |
|---|---|---|---:|
| `imaging-lab-oie:4.7.0`, the lab's engine | `lab/engine/oie-4.7.0/Dockerfile` | The project's own release file `oie_unix_4_7_0.tar.gz`, from the v4.7.0 release on GitHub (243 MB), on the Temurin Java 17 image above. The build stops unless the file's SHA-256 is `ab08558873dc6be1e474afaacc46efe94d29c945cd3381c10d0ae548ecb429de`. | 778 MB |
| `imaging-lab-py:alerts1`, the lab's own Python services | `lab/Dockerfile` | Four pinned packages from PyPI: `psycopg[binary]==3.3.10`, `cryptography==51.0.1`, `PyYAML==6.0.3`, `pydicom==3.0.2`. The tag changed on 25 December 2026 because the listener's code changed. No new package and no new download. | 252 MB |

The x-ray unit script runs on the host, not in a container. It needs `pynetdicom==3.0.4` (`lab/requirements-host.txt`).

## Notes

- **The lab's engine is Open Integration Engine 4.7.0.** The project publishes no 4.7.0 image on Docker Hub. Its repository stops at 4.5.2. So the lab builds its own image from the project's official release file, pinned by tag and checksum.
- **The two older engines are version-test targets only.** Open Integration Engine 4.5.2 and Mirth Connect 3.12.0 have known security flaws that later releases fixed. Run them only through `lab\test-versions.ps1` and `lab\upgrade-rehearsal.ps1`, only on 127.0.0.1, and only with synthetic data. Never point them at anything real.
- **Mirth Connect 3.12.0** is the last version line NextGen published under an open-source licence before the product went commercial. Its image is from 2021 and its base system is old.
- **HAPI FHIR 9.0.0-1** came out on 26 November 2026. The lab stays on 8.12.0-2 until 9.x has had more time.
- **Orthanc, HAPI and the two test engines are not Docker "official images".** Each comes from the project or company that makes the software. Postgres, nginx, Python and Temurin are Docker official images.
- **The JDK image is the engine's Java with the tools added.** It is the JDK build of the same Temurin release as the engine's base image: Java 17.0.21.1+2 on Alpine 3.24.4, checked inside both on 13 December 2026. It runs for a few seconds at a time, with no network, as the engine's user, to ask the engine's Java process for its native memory tracking. Pulled on 13 December 2026 by digest.
- To check a digest: `docker images --digests`.
