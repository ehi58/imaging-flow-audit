# Lab images

Every image is pinned by version and by digest in `lab/compose.yaml` and `lab/Dockerfile`. None uses `latest`.
Sizes and digests were read on 11 December 2026. "Download" is the compressed size for linux/amd64 from the registry. "On disk" is what `docker images` shows after the pull.

| Stands in for | Image and version | Digest (sha256) | Download | On disk | Publisher |
|---|---|---|---:|---:|---|
| PACS | `orthancteam/orthanc:26.11.1` (Orthanc 1.13.1, worklists plugin 1.0.0) | `25738bcd515926ac8d33cacf09729a410a32c0a65d6cb8e61bd86fce81a4cd30` | 409 MB | 1.57 GB | The Orthanc team |
| Facility EHR (FHIR R4) | `hapiproject/hapi:v8.12.0-2` | `0ff86aac4c7bd13a1ee226444a70263bb46ed1c28ef543c30a44f865b80ca04e` | 446 MB | 1.06 GB | The HAPI FHIR project |
| Interface engine | `openintegrationengine/engine:4.5.2-alpine-jre` | `1981539a81253861a965aeadd3bbf37ae3980088e7351abb6cf7d3f9971dfb78` | 280 MB | 715 MB | The Open Integration Engine project |
| RIS and monitor database | `postgres:17.12-alpine3.24` | `df4939fd88f9ee26401fafed5288c170bd5898da6bf640aa904192aed8f18c1c` | 123 MB | 448 MB | Docker official image |
| Read-only gateway, TLS sidecar | `nginx:1.30.9-alpine3.24` | `f4d899d80aace5e118306956588eb256be0a1bcac97058d98e4788cd1c9082d5` | 29 MB | 102 MB | Docker official image |
| Base of the lab's own Python services | `python:3.12.16-slim-bookworm` | `44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` | 45 MB | 228 MB with the lab's packages | Docker official image |

Total download: about 1.33 GB. Total on disk: about 4.1 GB.

The lab's own image, `imaging-lab-py:paste1`, is built on this PC from `lab/Dockerfile`. It adds two pinned packages from PyPI: `psycopg[binary]==3.3.10` and `cryptography==51.0.1`.

## Notes

- **The engine image is the newest official one, and it is old.** The project has released engine versions 4.6.0 and 4.7.0, but its Docker Hub repository stops at 4.5.2 (built July 2025, pushed August 2025). The lab uses 4.5.2 because it is the project's own image.
- **HAPI FHIR 9.0.0-1** came out on 26 November 2026. The lab stays on 8.12.0-2 until 9.x has had more time.
- **Orthanc and HAPI are not Docker "official images".** Each comes from the project that makes the software. Postgres, nginx and Python are Docker official images.
- To check a digest: `docker images --digests`.
