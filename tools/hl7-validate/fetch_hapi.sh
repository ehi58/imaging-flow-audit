#!/usr/bin/env bash
# Fetch the pinned HAPI HL7v2 jars (ca.uhn.hapi 2.6.0, MPL/GPL dual licence) and
# the slf4j jars they log through, into downloads/hapi/, and verify every
# SHA-256 against SHA256SUMS beside this script. Then compile the validator.
#
# The check is never skipped. Each file's size and kind are printed, so that a
# failed download can be told from a changed file: an error page is small text,
# a jar is a zip archive. When a checksum differs, the files that differ are
# fetched once more after 30 seconds. A second mismatch stops the job.
#
# For the script's own test only: HAPI_DIR, HAPI_SUMS, HAPI_WAIT_S and
# HAPI_NO_COMPILE move the folder, the list, the wait and leave out javac.
# None of them leaves out the check.
set -euo pipefail
cd "$(dirname "$0")/../.."
DIR="${HAPI_DIR:-downloads/hapi}"
SUMS="$(cd "$(dirname "${HAPI_SUMS:-tools/hl7-validate/SHA256SUMS}")" && pwd)/$(basename "${HAPI_SUMS:-tools/hl7-validate/SHA256SUMS}")"
WAIT_S="${HAPI_WAIT_S:-30}"
mkdir -p "$DIR"
V=2.6.0; S=1.7.36

url_of() {
  case "$1" in
    hapi-*) a="${1%-$V.jar}"; echo "https://repo1.maven.org/maven2/ca/uhn/hapi/$a/$V/$1" ;;
    slf4j-*) a="${1%-$S.jar}"; echo "https://repo1.maven.org/maven2/org/slf4j/$a/$S/$1" ;;
  esac
}

kind_of() {
  # A jar is a zip archive: it starts with the two letters PK.
  if [ ! -s "$1" ]; then echo "empty"; return; fi
  if [ "$(head -c 2 "$1")" = "PK" ]; then echo "zip archive (a jar)"; return; fi
  if command -v file >/dev/null 2>&1; then file -b "$1" | cut -c1-60; else echo "not a zip archive"; fi
}

show() {
  for f in $FILES; do
    if [ -f "$DIR/$f" ]; then
      printf '  %-34s %10s bytes  %s\n' "$f" "$(wc -c < "$DIR/$f" | tr -d ' ')" "$(kind_of "$DIR/$f")"
    else
      printf '  %-34s %10s        %s\n' "$f" "-" "not there"
    fi
  done
}

fetch() {
  for f in $FILES; do
    [ -f "$DIR/$f" ] || curl -sS -L -o "$DIR/$f" "$(url_of "$f")" || echo "  $f: the download itself failed"
  done
}

check() {
  (cd "$DIR" && sha256sum -c "$SUMS")
}

FILES=""
for a in hapi-base hapi-structures-v28 hapi-structures-v281 hapi-structures-v251; do FILES="$FILES $a-$V.jar"; done
for a in slf4j-api slf4j-simple; do FILES="$FILES $a-$S.jar"; done

fetch
echo "What was fetched:"
show
if ! check; then
  echo "A checksum differs. Trying once more in $WAIT_S seconds."
  sleep "$WAIT_S"
  for f in $FILES; do
    if [ ! -f "$DIR/$f" ] || ! (cd "$DIR" && grep " [ *]\{0,1\}$f\$" "$SUMS" | sha256sum -c - >/dev/null 2>&1); then
      rm -f "$DIR/$f"
    fi
  done
  fetch
  echo "What was fetched the second time:"
  show
  if ! check; then
    echo "A second mismatch. The job stops here. The check is never skipped." >&2
    exit 1
  fi
fi
if [ -z "${HAPI_NO_COMPILE:-}" ]; then
  mkdir -p tools/hl7-validate/out
  javac -cp "downloads/hapi/*" -d tools/hl7-validate/out tools/hl7-validate/Validate.java
fi
echo "HAPI validator ready"
