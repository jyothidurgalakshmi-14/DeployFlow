#!/bin/sh
# Controlled local Docker deployment. Only containers with the project ownership label
# are managed. A dedicated trusted Linux Jenkins agent is required.
set -eu
mode="${1:-}"
build="${2:-}"
port="${3:-8081}"
case "$build" in ''|*[!0-9]*) echo "Invalid build number"; exit 2;; esac
case "$port" in ''|*[!0-9]*) echo "Invalid port"; exit 2;; esac
[ "$port" -ge 1024 ] && [ "$port" -le 65535 ] || { echo "Port outside allowed range"; exit 2; }
app="deployflow-sample"
candidate="deployflow-candidate-$build"
backup="deployflow-previous-$build"
image="deployflow-sample:$build"
volume="deployflow-sample-data"

exists() { docker container inspect "$1" >/dev/null 2>&1; }
managed() { [ "$(docker inspect -f '{{index .Config.Labels "com.deployflow.managed"}}' "$1" 2>/dev/null)" = "true" ]; }
is_build() { managed "$1" && [ "$(docker inspect -f '{{index .Config.Labels "com.deployflow.build"}}' "$1")" = "$build" ]; }
health() {
    # Verify actual HTTP and expected release version inside the target container.
    i=0
    while [ "$i" -lt 20 ]; do
        if docker exec "$1" python -c "import json,urllib.request; d=json.load(urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3)); assert d.get('status')=='ok' and d.get('database')=='ok' and d.get('version')=='$build'; print(d)" 2>/dev/null; then return 0; fi
        i=$((i+1)); sleep 2
    done
    docker logs --tail 30 "$1" 2>/dev/null || true
    return 1
}
rollback() {
    echo "Restoring previous managed container if available."
    if exists "$app" && is_build "$app"; then docker rm -f "$app" >/dev/null || true; fi
    if exists "$backup" && managed "$backup" && ! exists "$app"; then
        docker rename "$backup" "$app" && docker start "$app" || echo "Manual rollback required; inspect $backup."
    fi
}
case "$mode" in
deploy)
    if exists "$candidate" || exists "$backup"; then echo "Build-specific container already exists. Inspect Docker before retrying.";exit 1;fi
    if exists "$app" && ! managed "$app"; then echo "Existing unmanaged container name conflict; no changes made.";exit 1;fi
    if exists "$app" && is_build "$app"; then echo "Build already deployed; refusing duplicate promotion.";exit 1;fi
    promoted=0
    cleanup() {
        rc=$?
        trap - EXIT INT TERM
        if exists "$candidate" && is_build "$candidate";then docker rm -f "$candidate" >/dev/null || true;fi
        if [ "$rc" -ne 0 ] && [ "$promoted" -eq 0 ];then rollback;fi
        exit "$rc"
    }
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    echo "Starting isolated candidate with fresh ephemeral data."
    docker run -d --name "$candidate" --label com.deployflow.managed=true --label "com.deployflow.build=$build" \
      --cap-drop ALL --security-opt no-new-privileges -e "APP_VERSION=$build" "$image"
    health "$candidate"
    echo "Candidate healthy. Promoting verified image."
    docker rm -f "$candidate" >/dev/null
    docker volume create "$volume" >/dev/null
    if exists "$app";then
        docker stop -t 12 "$app" >/dev/null
        if ! docker rename "$app" "$backup";then docker start "$app" >/dev/null || true;exit 1;fi
    fi
    docker run -d --name "$app" --label com.deployflow.managed=true --label "com.deployflow.build=$build" \
      --restart unless-stopped --cap-drop ALL --security-opt no-new-privileges \
      --publish "127.0.0.1:$port:8000" --mount "type=volume,source=$volume,target=/data" \
      -e "APP_VERSION=$build" "$image"
    health "$app"
    promoted=1
    echo "Container promoted. Previous managed container retained until final verification."
    ;;
verify)
    if ! exists "$app" || ! is_build "$app";then echo "Expected new container unavailable";rollback;exit 1;fi
    if health "$app";then
        docker inspect -f 'Container={{.Name}} Image={{.Config.Image}} State={{.State.Status}}' "$app"
        docker port "$app" 8000/tcp
        if exists "$backup" && managed "$backup";then docker rm "$backup" >/dev/null;fi
        echo "Final HTTP health check passed for build $build."
    else
        rollback
        exit 1
    fi
    ;;
*) echo 'Usage: deploy.sh deploy|verify BUILD_NUMBER PORT'; exit 2;;
esac
