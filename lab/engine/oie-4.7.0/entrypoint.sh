#!/bin/sh
# Lab entrypoint for the engine image. Written for this lab.
# It copies settings from the environment into conf/mirth.properties, then starts the server.
# The names match the ones the project's own image uses, so one compose file fits every engine.
# It prints no value.
set -eu
PROPS=/opt/engine/conf/mirth.properties

set_prop() {
    key="$1"; value="$2"
    pattern=$(printf '%s' "$key" | sed 's/[.]/\\./g')
    safe=$(printf '%s' "$value" | sed 's/[\\&|]/\\&/g')
    if grep -q "^${pattern} *=" "$PROPS"; then
        sed -i "s|^${pattern} *=.*|${key} = ${safe}|" "$PROPS"
    else
        printf '%s = %s\n' "$key" "$value" >> "$PROPS"
    fi
}

from_env() {
    name="$1"; key="$2"
    eval "is_set=\${${name}+yes}"
    if [ "${is_set:-}" = "yes" ]; then
        eval "value=\${${name}}"
        set_prop "$key" "$value"
    fi
}

from_env DATABASE database
from_env DATABASE_URL database.url
from_env DATABASE_USERNAME database.username
from_env DATABASE_PASSWORD database.password
from_env DATABASE_MAX_RETRY database.connection.maxretry
from_env DATABASE_RETRY_WAIT database.connection.retrywaitinmilliseconds
from_env KEYSTORE_STOREPASS keystore.storepass
from_env KEYSTORE_KEYPASS keystore.keypass
# 4.7.0: a new database no longer starts with a well-known admin password. This sets the first one.
from_env INITIAL_ADMIN_PASSWORD server.initialadminpassword

if [ -n "${VMOPTIONS:-}" ]; then
    for option in $VMOPTIONS; do
        printf '%s\n' "$option" >> /opt/engine/conf/custom.vmoptions
    done
fi

exec /opt/engine/oieserver
