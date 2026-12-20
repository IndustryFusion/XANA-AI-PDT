#!/bin/bash
#
# Copyright (c) 2026 IndustryFusion Foundation
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# The platform's context broker for the real-broker tests (#102): the image the Process Data Twin
# deploys, with Postgres and Kafka on one Docker network, without Kubernetes and without Keycloak.
#
#   platform_broker.sh up <port> <keydir>    start it; prints the broker's answer without a token (401)
#   platform_broker.sh token <keydir>         a token the broker accepts, signed with the key in <keydir>
#   platform_broker.sh down                   remove it
#
# Unlike the upstream image the platform's broker always checks a token, and its sign-in is fixed
# when the image is built. Keycloak is replaced by a key pair in <keydir> (key.pem, pub.b64), made
# when missing: the broker trusts tokens signed with it. Its Postgres connection uses SSL, so
# Postgres serves its image's snakeoil certificate; Kafka must be there when it starts. The recipe
# is the one of the Process Data Twin's own chain test (test/opcua-chain/broker.sh).
set -euo pipefail
# The image the platform builds from its Scorpio fork, as published: the nightly of the
# Process Data Twin's main, at its SCORPIO_COMMIT. The release's tag replaces it once there is one.
IMAGE=${PLATFORM_BROKER_IMAGE:-ibn40/scorpio-all-in-one-runner:nightly-2026-12-20}
N=${PLATFORM_BROKER_NAME:-xana-platform-broker}
P=$N-pg; K=$N-kafka; C=$N-scorpio

b64url() { base64 -w0 | tr '+/' '-_' | tr -d '='; }

case "${1:?usage: platform_broker.sh up|token|down ...}" in
  down)
    docker rm -f "$C" "$K" "$P" > /dev/null 2>&1 || true
    docker network rm "$N" > /dev/null 2>&1 || true
    ;;
  token)
    keydir=${2:?keydir}
    now=$(date +%s)
    header=$(printf '{"alg":"RS256","typ":"JWT"}' | b64url)
    # the roles a XANA operator's token carries, and those the tests need to write
    claims=$(printf '{"sub":"xana-test","preferred_username":"xana-test","iat":%d,"exp":%d,"azp":"scorpio","aud":["account","scorpio"],"realm_access":{"roles":["Factory-Admin","Factory-Writer","Factory-Reader"]},"resource_access":{"scorpio":{"roles":["Factory-Admin","Factory-Reader","Subscriber"]}}}' \
      "$now" $((now + 7200)) | b64url)
    sig=$(printf '%s.%s' "$header" "$claims" | openssl dgst -sha256 -sign "$keydir/key.pem" | b64url)
    printf '%s.%s.%s\n' "$header" "$claims" "$sig"
    ;;
  up)
    port=${2:?port}; keydir=${3:?keydir}
    mkdir -p "$keydir"
    if [ ! -f "$keydir/key.pem" ]; then
      openssl genrsa -out "$keydir/key.pem" 2048 2> /dev/null
      openssl rsa -in "$keydir/key.pem" -pubout -outform DER 2> /dev/null | base64 -w0 > "$keydir/pub.b64"
    fi
    docker network create "$N" > /dev/null
    docker run -d --name "$K" --network "$N" \
      -e KAFKA_NODE_ID=1 -e KAFKA_PROCESS_ROLES=broker,controller \
      -e KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093 -e KAFKA_ADVERTISED_LISTENERS="PLAINTEXT://$K:9092" \
      -e KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER -e KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT \
      -e KAFKA_CONTROLLER_QUORUM_VOTERS="1@$K:9093" -e KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 \
      -e KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1 -e KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1 \
      apache/kafka-native:3.9.0 > /dev/null
    docker run -d --name "$P" --network "$N" -e POSTGRES_USER=ngb -e POSTGRES_PASSWORD=ngb -e POSTGRES_DB=ngb \
      postgis/postgis:14-3.4 -c ssl=on -c ssl_cert_file=/etc/ssl/certs/ssl-cert-snakeoil.pem \
      -c ssl_key_file=/etc/ssl/private/ssl-cert-snakeoil.key > /dev/null
    for _ in $(seq 1 60); do docker exec "$P" pg_isready -U ngb -d ngb -q && break; sleep 1; done
    # pg_isready is true during the image's init restart, so give it a moment
    sleep 4
    docker run -d --name "$C" --network "$N" -p "127.0.0.1:$port:9090" \
      -e POSTGRES_SERVICE="$P" -e POSTGRES_PORT=5432 -e POSTGRES_DBNAME=ngb -e POSTGRES_USERNAME=ngb \
      -e POSTGRES_USER=ngb -e POSTGRES_PASSWORD=ngb \
      -e KAFKA_BOOTSTRAP="$K" -e KAFKA_BROKERS="$K" -e KAFKA_PORT=9092 \
      -e REALM=iff -e CLIENT_ID=scorpio -e SSL_REQUIRED=none \
      -e QUARKUS_OIDC_PUBLIC_KEY="$(cat "$keydir/pub.b64")" -e QUARKUS_OIDC_TOKEN_ISSUER=any \
      "$IMAGE" > /dev/null
    code=000
    for _ in $(seq 1 90); do
      code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' "http://127.0.0.1:$port/ngsi-ld/v1/types" || true)
      [ "$code" != 000 ] && break
      sleep 2
    done
    echo "$code"
    [ "$code" = 401 ]
    ;;
  *)
    echo "usage: platform_broker.sh up <port> <keydir> | token <keydir> | down" >&2
    exit 2
    ;;
esac
