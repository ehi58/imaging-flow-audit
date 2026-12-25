"""Write the lab certificate authority and its certificates. Run once by lab\\setup.ps1.

    ca.crt                      the lab CA (its key is not kept: nothing new can be signed later)
    server.crt, server.key      the monitor listener and the gateway
    client-a.crt, client-a.key  client A: the engine's TLS sidecar and the connection tests
    client-b.crt, client-b.key  client B: the second synthetic client's sender

The listener tells clients apart by the certificate's common name
(monitor/config/clients.yaml).

For the lab only. The names are container names and localhost.
"""
from __future__ import annotations

import ipaddress
import sys
from datetime import timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from monitor import clock


def name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Synthetic imaging lab")])


def pem_key(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    if (out / "ca.crt").exists():
        print("lab certificates already exist; delete lab/certs to make new ones")
        return
    now = clock.SystemClock().real_now()  # host time, not lab time: a certificate's validity is real
    days = timedelta(days=365)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = (x509.CertificateBuilder().subject_name(name("imaging-lab CA")).issuer_name(name("imaging-lab CA")).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + days)
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
          .sign(ca_key, hashes.SHA256()))
    (out / "ca.crt").write_bytes(ca.public_bytes(serialization.Encoding.PEM))

    def leaf(stem: str, cn: str, usage, sans: list) -> None:
        key = ec.generate_private_key(ec.SECP256R1())
        b = (x509.CertificateBuilder().subject_name(name(cn)).issuer_name(ca.subject).public_key(key.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + days)
             .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
             .add_extension(x509.ExtendedKeyUsage([usage]), critical=False))
        if sans:
            b = b.add_extension(x509.SubjectAlternativeName(sans), critical=False)
        (out / f"{stem}.crt").write_bytes(b.sign(ca_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM))
        (out / f"{stem}.key").write_bytes(pem_key(key))

    leaf("server", "monitor-listener", ExtendedKeyUsageOID.SERVER_AUTH,
         [x509.DNSName("monitor-listener"), x509.DNSName("gateway"), x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1")), x509.IPAddress(ipaddress.ip_address("172.30.77.10"))])
    leaf("client-a", "lab-client-a", ExtendedKeyUsageOID.CLIENT_AUTH, [])
    leaf("client-b", "lab-client-b", ExtendedKeyUsageOID.CLIENT_AUTH, [])
    print(f"wrote ca.crt, server.crt, server.key, client-a.crt, client-a.key, client-b.crt, client-b.key to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
