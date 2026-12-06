#!/bin/sh
set -eu

release_tag=${1:?Usage: sh scripts/deploy.sh IMAGE_TAG}
export GREENSPEC_API_IMAGE="greenspec-api:$release_tag"
export GREENSPEC_FRONTEND_IMAGE="greenspec-frontend:$release_tag"

previous_api=$(docker compose ps -q api)
previous_frontend=$(docker compose ps -q frontend)
if { [ -n "$previous_api" ] && [ -z "$previous_frontend" ]; } ||
   { [ -z "$previous_api" ] && [ -n "$previous_frontend" ]; }; then
    echo "Cannot identify a complete previous GreenSpec deployment." >&2
    exit 1
fi

if [ -n "$previous_api" ]; then
    previous_api=$(docker inspect --format '{{.Config.Image}}' "$previous_api")
    previous_frontend=$(docker inspect --format '{{.Config.Image}}' "$previous_frontend")
    if [ "$previous_api" = "$GREENSPEC_API_IMAGE" ] || [ "$previous_frontend" = "$GREENSPEC_FRONTEND_IMAGE" ]; then
        echo "The release tag is already in use. Choose a new tag to preserve rollback images." >&2
        exit 1
    fi
fi

# The Gemini key is a Docker secret read from this file. If it is missing, Docker would
# create a directory in its place: create an empty file instead (chat then reports the key
# as not set; everything else works).
mkdir -p greenspec/secrets
[ -f greenspec/secrets/google_api_key ] || : > greenspec/secrets/google_api_key

docker compose build api frontend
docker compose run --rm --no-deps -T api python -m greenspec check examples/spec.yaml
if docker compose up -d --no-build --wait --wait-timeout 90 && sh scripts/smoke-test.sh; then
    exit 0
fi

echo "GreenSpec deployment failed." >&2
if [ -n "$previous_api" ]; then
    echo "Restoring the previous API and frontend images." >&2
    export GREENSPEC_API_IMAGE="$previous_api"
    export GREENSPEC_FRONTEND_IMAGE="$previous_frontend"
    docker compose up -d --no-build --wait --wait-timeout 90
    sh scripts/smoke-test.sh
else
    echo "Stopping the failed first release." >&2
    docker compose stop frontend api
fi
exit 1
