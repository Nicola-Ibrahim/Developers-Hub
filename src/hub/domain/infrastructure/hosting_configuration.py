"""Renderer for the reviewed FastAPI on customer VPS blueprint, version 1.0.0."""

import json
from dataclasses import dataclass
from uuid import UUID

from hub.domain.errors import DomainError
from hub.domain.infrastructure.blueprint import (
    FASTAPI_VPS_POSTGRESQL,
    HostingBlueprintParameters,
)
from hub.domain.services.service import Service


@dataclass(frozen=True, slots=True)
class GeneratedConfigurationFile:
    path: str
    content: str


def render_fastapi_vps_postgresql(
    *, service: Service, parameters: HostingBlueprintParameters
) -> tuple[GeneratedConfigurationFile, ...]:
    """Render safe, reproducible configuration without embedding secret values."""
    if service.id != parameters.service_id:
        raise DomainError("Blueprint service does not match the selected service identity.")

    specification = service.specification
    reserved_environment_names = {
        "DATABASE_URL",
        "PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
    }
    if reserved_environment_names.intersection(
        variable.name for variable in specification.environment
    ):
        raise DomainError("Service environment variables conflict with blueprint-owned settings.")
    compose_build_context = (
        ".." if specification.build_context == "." else f"../{specification.build_context}"
    )
    compose_build_context = compose_build_context.replace("$", "$$")
    compose_dockerfile = (
        specification.dockerfile
        if specification.build_context == "."
        else specification.dockerfile[len(specification.build_context) + 1 :]
    )
    compose_dockerfile = compose_dockerfile.replace("$", "$$")
    common = {
        "build": {
            "context": compose_build_context,
            "dockerfile": compose_dockerfile,
        },
        "image": f"${{IMAGE_REFERENCE:-{specification.service_name}:local}}",
        "environment": {
            "DATABASE_URL": "${DATABASE_URL:?Set DATABASE_URL in the protected environment file}",
            "PORT": str(specification.port),
            **{
                item.name: item.public_value.replace("$", "$$")
                if item.public_value is not None
                else f"${{{item.name}:?Set {item.name} in the protected environment file}}"
                for item in specification.environment
            },
        },
        "expose": [specification.port],
        "healthcheck": {
            "test": [
                "CMD",
                "python",
                "-c",
                "import urllib.request; urllib.request.urlopen('http://127.0.0.1:' "
                "+ __import__('os').environ['PORT'] + "
                f"{json.dumps(specification.health_check.path)}).read()",
            ],
            "interval": "30s",
            "timeout": f"{specification.health_check.timeout_seconds}s",
            "retries": 3,
            "start_period": "30s",
        },
        "restart": "unless-stopped",
    }
    database_version = next(
        (
            dependency.version
            for dependency in specification.dependencies
            if dependency.kind == "postgres"
        ),
        "16",
    )
    common["depends_on"] = {"database": {"condition": "service_healthy"}}
    compose = {
        "services": {
            "application": common,
            "database": {
                "image": f"postgres:{database_version}",
                "environment": {
                    "POSTGRES_DB": "${POSTGRES_DB:?Set "
                    "POSTGRES_DB in the protected environment file}",
                    "POSTGRES_USER": "${POSTGRES_USER:?Set "
                    "POSTGRES_USER in the protected environment file}",
                    "POSTGRES_PASSWORD": "${POSTGRES_PASSWORD:?Set "
                    "POSTGRES_PASSWORD in the protected environment file}",
                },
                "volumes": ["postgres-data:/var/lib/postgresql/data"],
                "healthcheck": {
                    "test": [
                        "CMD-SHELL",
                        'pg_isready -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"',
                    ],
                    "interval": "10s",
                    "timeout": "5s",
                    "retries": 5,
                },
                "restart": "unless-stopped",
            },
        },
        "volumes": {"postgres-data": {}},
    }
    development_overlay = _https_overlay("Caddyfile.development")
    production_overlay = _https_overlay("Caddyfile.production")
    app_config = {
        "format_version": "1",
        "blueprint": {"id": FASTAPI_VPS_POSTGRESQL.id, "version": FASTAPI_VPS_POSTGRESQL.version},
        "service": {
            "id": str(service.id),
            "name": specification.service_name,
            "configuration_revision": service.configuration_revision,
            "source_repository_id": str(service.source_repository_id),
            "build": {
                "context": specification.build_context,
                "dockerfile": specification.dockerfile,
            },
            "port": specification.port,
            "health_check": {
                "path": specification.health_check.path,
                "timeout_seconds": specification.health_check.timeout_seconds,
            },
            "runtime_variables": [item.name for item in specification.environment],
        },
        "environments": {
            "development": {
                "id": str(parameters.development_environment_id),
                "server_id": str(parameters.development_server_id),
                "domain": parameters.development_domain,
                "ssh_host_key_fingerprint": parameters.development_host_key_fingerprint,
                "persistent": True,
            },
            "production": {
                "id": str(parameters.production_environment_id),
                "server_id": str(parameters.production_server_id),
                "domain": parameters.production_domain,
                "ssh_host_key_fingerprint": parameters.production_host_key_fingerprint,
                "persistent": True,
            },
        },
    }
    # json.dumps output is valid YAML for the scalar and object subset used here.
    compose_text = json.dumps(compose, indent=2, sort_keys=True) + "\n"
    config_text = json.dumps(app_config, indent=2, sort_keys=True) + "\n"
    return (
        GeneratedConfigurationFile(
            ".github/workflows/developers-hub-build.yml",
            _github_build_workflow(service),
        ),
        GeneratedConfigurationFile(
            ".github/workflows/developers-hub-deploy.yml",
            _github_deployment_workflow(service),
        ),
        GeneratedConfigurationFile("deployment/compose.yaml", compose_text),
        GeneratedConfigurationFile("deployment/compose.development.yaml", development_overlay),
        GeneratedConfigurationFile("deployment/compose.production.yaml", production_overlay),
        GeneratedConfigurationFile(
            "deployment/Caddyfile.development",
            _caddyfile(parameters.development_domain, specification.port),
        ),
        GeneratedConfigurationFile(
            "deployment/Caddyfile.production",
            _caddyfile(parameters.production_domain, specification.port),
        ),
        GeneratedConfigurationFile("hub.yaml", config_text),
        GeneratedConfigurationFile(
            "deployment/.env.example",
            "# Copy to a protected .env file on the target server. Never commit real values.\n"
            f"PORT={specification.port}\n"
            "POSTGRES_DB=app\n"
            "POSTGRES_USER=app\n"
            "POSTGRES_PASSWORD=replace-with-a-random-secret\n"
            "DATABASE_URL=postgresql://app:replace-with-a-random-secret@database:5432/app\n"
            + "".join(
                f"# Set {item.name} in the protected environment file.\n"
                for item in specification.environment
                if item.secret_reference is not None
            ),
        ),
        GeneratedConfigurationFile("deployment/scripts/backup-postgres.sh", _backup_script()),
        GeneratedConfigurationFile("deployment/scripts/restore-postgres.sh", _restore_script()),
        *_backup_systemd_files(service.id),
        GeneratedConfigurationFile("deployment/OPERATIONS.md", _operations_guide(service.id)),
        GeneratedConfigurationFile("deployment/.gitignore", "/backups/\n*.dump\n"),
    )


def _github_build_workflow(service: Service) -> str:
    """Render a pinned, customer-owned GHCR build with a correlated provider record."""
    specification = service.specification
    source_commit_expression = "${{ inputs.source_commit_sha }}"
    return f"""name: Developers-Hub build
run-name: Developers-Hub build ${{{{ inputs.operation_id }}}} ${{{{ inputs.build_id }}}}

on:
  workflow_dispatch:
    inputs:
      operation_id:
        description: Durable Developers-Hub operation UUID
        required: true
        type: string
      build_id:
        description: Accepted Developers-Hub build UUID
        required: true
        type: string
      source_commit_sha:
        description: Immutable source commit to build
        required: true
        type: string
      configuration_digest:
        description: Accepted build configuration SHA-256
        required: true
        type: string
      architecture:
        description: Target image architecture
        required: true
        type: choice
        options:
          - linux_amd64
          - linux_arm64

permissions:
  contents: read
  packages: write
  deployments: write

concurrency:
  group: developers-hub-build-${{{{ inputs.build_id }}}}
  cancel-in-progress: false

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - name: Validate operation identity and immutable source
        env:
          OPERATION_ID: ${{{{ inputs.operation_id }}}}
          BUILD_ID: ${{{{ inputs.build_id }}}}
          SOURCE_COMMIT_SHA: ${{{{ inputs.source_commit_sha }}}}
          CONFIGURATION_DIGEST: ${{{{ inputs.configuration_digest }}}}
        shell: bash
        run: |
          set -euo pipefail
          [[ "$OPERATION_ID" =~ ^[0-9a-fA-F-]{{36}}$ ]]
          [[ "$BUILD_ID" =~ ^[0-9a-fA-F-]{{36}}$ ]]
          [[ "$SOURCE_COMMIT_SHA" =~ ^([0-9a-f]{{40}}|[0-9a-f]{{64}})$ ]]
          [[ "$CONFIGURATION_DIGEST" =~ ^[0-9a-f]{{64}}$ ]]

      - name: Check out accepted immutable source
        uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683
        with:
          ref: ${{{{ inputs.source_commit_sha }}}}
          persist-credentials: false

      - name: Select image platform
        id: platform
        env:
          ARCHITECTURE: ${{{{ inputs.architecture }}}}
        shell: bash
        run: |
          set -euo pipefail
          case "$ARCHITECTURE" in
            linux_amd64) echo "value=linux/amd64" >> "$GITHUB_OUTPUT" ;;
            linux_arm64) echo "value=linux/arm64" >> "$GITHUB_OUTPUT" ;;
            *) exit 2 ;;
          esac

      - name: Set up Buildx
        uses: docker/setup-buildx-action@e468171a9de216ec08956ac3ada2f0791b6bd435

      - name: Set the canonical customer image name
        id: image_name
        shell: bash
        run: |
          set -euo pipefail
          owner="${{GITHUB_REPOSITORY%%/*}}"
          owner="${{owner,,}}"
          echo "value=ghcr.io/$owner/{specification.service_name}" >> "$GITHUB_OUTPUT"

      - name: Authenticate to the customer GitHub Container Registry
        uses: docker/login-action@184bdaa0721073962dff0199f1fb9940f07167d1
        with:
          registry: ghcr.io
          username: ${{{{ github.actor }}}}
          password: ${{{{ github.token }}}}

      - name: Build and publish the immutable image
        id: image
        uses: docker/build-push-action@263435318d21b8e681c14492fe198d362a7d2c83
        with:
          context: {json.dumps(specification.build_context)}
          file: {json.dumps(specification.dockerfile)}
          platforms: ${{{{ steps.platform.outputs.value }}}}
          push: true
          tags: >-
            ${{{{ steps.image_name.outputs.value }}}}:sha-{source_commit_expression}
          labels: |
            org.opencontainers.image.source=https://github.com/${{{{ github.repository }}}}
            org.opencontainers.image.revision=${{{{ inputs.source_commit_sha }}}}
          provenance: true

      - name: Show immutable artifact reference
        if: steps.image.outputs.digest != ''
        env:
          IMAGE_DIGEST: ${{{{ steps.image.outputs.digest }}}}
          SOURCE_COMMIT_SHA: ${{{{ inputs.source_commit_sha }}}}
        shell: bash
        run: |
          set -euo pipefail
          [[ "$IMAGE_DIGEST" =~ ^sha256:[0-9a-f]{{64}}$ ]]
          owner="${{GITHUB_REPOSITORY%%/*}}"
          owner="${{owner,,}}"
          printf '## Immutable image\\n\\n`ghcr.io/%s/%s@%s`\\n\\nSource commit: `%s`\\n' \\
            "$owner" "{specification.service_name}" \\
            "$IMAGE_DIGEST" "$SOURCE_COMMIT_SHA" >> "$GITHUB_STEP_SUMMARY"

      - name: Publish the build outcome to GitHub Deployments
        if: always()
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          OPERATION_ID: ${{{{ inputs.operation_id }}}}
          BUILD_ID: ${{{{ inputs.build_id }}}}
          SOURCE_COMMIT_SHA: ${{{{ inputs.source_commit_sha }}}}
          CONFIGURATION_DIGEST: ${{{{ inputs.configuration_digest }}}}
          IMAGE_DIGEST: ${{{{ steps.image.outputs.digest }}}}
          WORKFLOW_RUN_ID: ${{{{ github.run_id }}}}
        shell: bash
        run: |
          set -euo pipefail
          state=failure
          if [[ "${{{{ job.status }}}}" == success ]] \\
            && [[ "$IMAGE_DIGEST" =~ ^sha256:[0-9a-f]{{64}}$ ]]; then
            state=success
          else
            IMAGE_DIGEST=""
          fi
          reference=$(jq -cn \\
            --arg operation_id "$OPERATION_ID" \\
            --arg build_id "$BUILD_ID" \\
            --arg workflow_run_id "$WORKFLOW_RUN_ID" \\
            --arg source_commit_sha "$SOURCE_COMMIT_SHA" \\
            --arg configuration_digest "$CONFIGURATION_DIGEST" \\
            --arg image_digest "$IMAGE_DIGEST" \\
            '{{"operation_id":$operation_id,
              "build_id":$build_id,
              "workflow_run_id":$workflow_run_id,
              "source_commit_sha":$source_commit_sha,
              "configuration_digest":$configuration_digest}} +
              (if $image_digest == "" then {{}} else {{"image_digest":$image_digest}} end)')
          payload=$(jq -cn --argjson reference "$reference" '{{"developers_hub":$reference}}')
          deployment=$(jq -cn \\
            --arg ref "$SOURCE_COMMIT_SHA" \\
            --argjson payload "$payload" \\
            '{{"ref":$ref,"environment":"developers-hub-build","auto_merge":false,"required_contexts":[],"payload":$payload}}')
          deployment_id=$(gh api --method POST "repos/$GITHUB_REPOSITORY/deployments" \\
            --input - <<<"$deployment" | jq -er '.id')
          gh api --method POST "repos/$GITHUB_REPOSITORY/deployments/$deployment_id/statuses" \\
            -f state="$state" \\
            -f log_url="https://github.com/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" \\
            -f environment_url="https://github.com/$GITHUB_REPOSITORY/pkgs/container/{specification.service_name}"
"""


def _github_deployment_workflow(service: Service) -> str:
    """Render customer-owned SSH deployment using the exact built image digest."""
    specification = service.specification
    repository_path = f"/var/lib/developers-hub/services/{service.id}"
    deployment_user_home = "/var/lib/developers-hub/deploy-home"
    return f"""name: Developers-Hub deploy
run-name: Developers-Hub deploy ${{{{ inputs.operation_id }}}} ${{{{ inputs.deployment_id }}}}

on:
  workflow_dispatch:
    inputs:
      operation_id:
        description: Durable Developers-Hub operation UUID
        required: true
        type: string
      deployment_id:
        description: Accepted Developers-Hub deployment UUID
        required: true
        type: string
      build_id:
        description: Successful immutable image build UUID
        required: true
        type: string
      source_commit_sha:
        description: Source commit represented by the immutable image
        required: true
        type: string
      configuration_commit_sha:
        description: Accepted commit containing the approved deployment configuration
        required: true
        type: string
      configuration_digest:
        description: Accepted build configuration SHA-256
        required: true
        type: string
      environment:
        description: Persistent customer environment
        required: true
        type: choice
        options:
          - development
          - production
      image_digest:
        description: Immutable GHCR image digest
        required: true
        type: string
      environment_id:
        description: Persisted project environment UUID
        required: true
        type: string

permissions:
  contents: read
  packages: read
  deployments: write

concurrency:
  group: developers-hub-deploy-${{{{ inputs.environment }}}}
  cancel-in-progress: false

jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: ${{{{ inputs.environment }}}}
    steps:
      - name: Validate operation, artifact and destination inputs
        env:
          OPERATION_ID: ${{{{ inputs.operation_id }}}}
          DEPLOYMENT_ID: ${{{{ inputs.deployment_id }}}}
          BUILD_ID: ${{{{ inputs.build_id }}}}
          SOURCE_COMMIT_SHA: ${{{{ inputs.source_commit_sha }}}}
          CONFIGURATION_COMMIT_SHA: ${{{{ inputs.configuration_commit_sha }}}}
          CONFIGURATION_DIGEST: ${{{{ inputs.configuration_digest }}}}
          IMAGE_DIGEST: ${{{{ inputs.image_digest }}}}
          ENVIRONMENT_ID: ${{{{ inputs.environment_id }}}}
          ENDPOINT_URL: ${{{{ secrets.DEPLOYMENT_ENDPOINT_URL }}}}
        shell: bash
        run: |
          set -euo pipefail
          [[ "$OPERATION_ID" =~ ^[0-9a-fA-F-]{{36}}$ ]]
          [[ "$DEPLOYMENT_ID" =~ ^[0-9a-fA-F-]{{36}}$ ]]
          [[ "$BUILD_ID" =~ ^[0-9a-fA-F-]{{36}}$ ]]
          [[ "$SOURCE_COMMIT_SHA" =~ ^([0-9a-f]{{40}}|[0-9a-f]{{64}})$ ]]
          [[ "$CONFIGURATION_COMMIT_SHA" =~ ^([0-9a-f]{{40}}|[0-9a-f]{{64}})$ ]]
          [[ "$CONFIGURATION_DIGEST" =~ ^[0-9a-f]{{64}}$ ]]
          [[ "$ENVIRONMENT_ID" =~ ^[0-9a-fA-F-]{{36}}$ ]]
          [[ "$IMAGE_DIGEST" =~ ^sha256:[0-9a-f]{{64}}$ ]]
          [[ "$ENDPOINT_URL" =~ ^https://[a-z0-9.-]+$ ]]
          case "${{{{ inputs.environment }}}}" in development|production) ;; *) exit 2 ;; esac

      - name: Check out approved customer deployment configuration
        uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683
        with:
          ref: ${{{{ inputs.configuration_commit_sha }}}}
          persist-credentials: false

      - name: Verify the customer VPS SSH host key
        env:
          SSH_HOST: ${{{{ secrets.DEPLOY_SSH_HOST }}}}
          SSH_PORT: ${{{{ secrets.DEPLOY_SSH_PORT }}}}
          EXPECTED_FINGERPRINT: ${{{{ secrets.DEPLOY_SSH_HOST_KEY_FINGERPRINT }}}}
          DEPLOY_SSH_PRIVATE_KEY: ${{{{ secrets.DEPLOY_SSH_PRIVATE_KEY }}}}
        shell: bash
        run: |
          set -euo pipefail
          [[ "$SSH_PORT" =~ ^[0-9]{{1,5}}$ ]] && (( SSH_PORT >= 1 && SSH_PORT <= 65535 ))
          mkdir -p "$HOME/.ssh"
          chmod 700 "$HOME/.ssh"
          ssh-keyscan -p "$SSH_PORT" -H "$SSH_HOST" > "$HOME/.ssh/known_hosts.raw"
          ssh-keygen -lf "$HOME/.ssh/known_hosts.raw" -E sha256 \\
            | awk '{{print $2}}' | grep -Fxq "$EXPECTED_FINGERPRINT"
          mv "$HOME/.ssh/known_hosts.raw" "$HOME/.ssh/known_hosts"
          chmod 600 "$HOME/.ssh/known_hosts"
          printf '%s\\n' "$DEPLOY_SSH_PRIVATE_KEY" > "$HOME/.ssh/deploy_key"
          chmod 600 "$HOME/.ssh/deploy_key"
      - name: Copy customer-owned Compose configuration
        env:
          SSH_HOST: ${{{{ secrets.DEPLOY_SSH_HOST }}}}
          SSH_PORT: ${{{{ secrets.DEPLOY_SSH_PORT }}}}
          SSH_USER: ${{{{ secrets.DEPLOY_SSH_USER }}}}
        shell: bash
        run: |
          set -euo pipefail
          case "${{{{ inputs.environment }}}}" in
            development) overlay=compose.development.yaml ;;
            production) overlay=compose.production.yaml ;;
          esac
          destination="{repository_path}/${{{{ inputs.environment }}}}"
          unit_name="developers-hub-backup-{service.id}-${{{{ inputs.environment }}}}"
          ssh -i "$HOME/.ssh/deploy_key" -p "$SSH_PORT" "$SSH_USER@$SSH_HOST" \\
            "mkdir -p '$destination/deployment/scripts' " \\
            "'{deployment_user_home}/.config/systemd/user'"
          scp -i "$HOME/.ssh/deploy_key" -P "$SSH_PORT" \\
            deployment/compose.yaml "deployment/$overlay" \\
            "deployment/Caddyfile.${{{{ inputs.environment }}}}" \\
            deployment/.env.example \\
            "$SSH_USER@$SSH_HOST:$destination/"
          scp -i "$HOME/.ssh/deploy_key" -P "$SSH_PORT" \\
            deployment/scripts/backup-postgres.sh \\
            deployment/scripts/restore-postgres.sh \\
            "$SSH_USER@$SSH_HOST:$destination/deployment/scripts/"
          scp -i "$HOME/.ssh/deploy_key" -P "$SSH_PORT" \\
            "deployment/systemd/$unit_name.service" \\
            "deployment/systemd/$unit_name.timer" \\
            "$SSH_USER@$SSH_HOST:{deployment_user_home}/.config/systemd/user/"
          ssh -i "$HOME/.ssh/deploy_key" -p "$SSH_PORT" "$SSH_USER@$SSH_HOST" \\
            "set -eu; export XDG_RUNTIME_DIR=/run/user/\\$(id -u); \\
             export DBUS_SESSION_BUS_ADDRESS=unix:path=\\$XDG_RUNTIME_DIR/bus; \\
             systemctl --user daemon-reload; \\
             systemctl --user enable --now \\
             '$unit_name.timer'"

      - name: Pull and activate the immutable image on the VPS
        id: deploy
        env:
          SSH_HOST: ${{{{ secrets.DEPLOY_SSH_HOST }}}}
          SSH_PORT: ${{{{ secrets.DEPLOY_SSH_PORT }}}}
          SSH_USER: ${{{{ secrets.DEPLOY_SSH_USER }}}}
          GH_TOKEN: ${{{{ github.token }}}}
          GH_OWNER: ${{{{ github.repository_owner }}}}
          IMAGE_DIGEST: ${{{{ inputs.image_digest }}}}
        shell: bash
        run: |
          set -euo pipefail
          destination="{repository_path}/${{{{ inputs.environment }}}}"
          image="ghcr.io/${{GH_OWNER,,}}/{specification.service_name}@$IMAGE_DIGEST"
          previous_image=$(ssh -i "$HOME/.ssh/deploy_key" -p "$SSH_PORT" \\
            "$SSH_USER@$SSH_HOST" \\
            "export DOCKER_HOST=unix:///run/user/\\$(id -u)/docker.sock; \\
             cd '$destination'; container=\\$(docker compose \\
              -f compose.yaml -f compose.${{{{ inputs.environment }}}}.yaml \\
              ps -q application); if [ -n \"\\$container\" ]; then \\
              docker inspect --format '{{{{.Config.Image}}}}' \"\\$container\"; fi")
          if [[ -n "$previous_image" \\
            && ! "$previous_image" =~ ^ghcr\\.io/[a-zA-Z0-9._/-]+@sha256:[0-9a-f]{{64}}$ ]]; then
            exit 2
          fi
          printf 'previous_image=%s\\n' "$previous_image" >> "$GITHUB_OUTPUT"
          printf '%s' "$GH_TOKEN" | ssh -i "$HOME/.ssh/deploy_key" -p "$SSH_PORT" \\
            "$SSH_USER@$SSH_HOST" \\
            "set -eu; export DOCKER_HOST=unix:///run/user/\\$(id -u)/docker.sock; \\
             cd '$destination'; test -f .env; config=\\$(mktemp -d); \\
             trap 'rm -rf \"\\$config\"' EXIT; \\
             DOCKER_CONFIG=\"\\$config\" docker login ghcr.io -u '$GH_OWNER' --password-stdin; \\
             DOCKER_CONFIG=\"\\$config\" IMAGE_REFERENCE='$image' \\
             docker compose -f compose.yaml -f compose.${{{{ inputs.environment }}}}.yaml \\
             pull application; \\
             DOCKER_CONFIG=\"\\$config\" IMAGE_REFERENCE='$image' \\
             docker compose -f compose.yaml -f compose.${{{{ inputs.environment }}}}.yaml \\
             up -d --no-build --wait --wait-timeout 180"

      - name: Verify the approved public application health endpoint
        env:
          ENDPOINT_URL: ${{{{ secrets.DEPLOYMENT_ENDPOINT_URL }}}}
        shell: bash
        run: |
          set -euo pipefail
          health_check_url="${{ENDPOINT_URL}}{specification.health_check.path}"
          curl --fail --silent --show-error --retry 8 --retry-connrefused \\
            --retry-delay 5 --retry-all-errors --max-time 15 "$health_check_url"

      - name: Restore the previous release if the candidate is unhealthy
        if: failure() && steps.deploy.outputs.previous_image != ''
        env:
          SSH_HOST: ${{{{ secrets.DEPLOY_SSH_HOST }}}}
          SSH_PORT: ${{{{ secrets.DEPLOY_SSH_PORT }}}}
          SSH_USER: ${{{{ secrets.DEPLOY_SSH_USER }}}}
          GH_TOKEN: ${{{{ github.token }}}}
          GH_OWNER: ${{{{ github.repository_owner }}}}
          PREVIOUS_IMAGE: ${{{{ steps.deploy.outputs.previous_image }}}}
        shell: bash
        run: |
          set -euo pipefail
          destination="{repository_path}/${{{{ inputs.environment }}}}"
          [[ "$PREVIOUS_IMAGE" =~ ^ghcr\\.io/[a-zA-Z0-9._/-]+@sha256:[0-9a-f]{{64}}$ ]]
          printf '%s' "$GH_TOKEN" | ssh -i "$HOME/.ssh/deploy_key" -p "$SSH_PORT" \\
            "$SSH_USER@$SSH_HOST" \\
            "set -eu; export DOCKER_HOST=unix:///run/user/\\$(id -u)/docker.sock; \\
             cd '$destination'; config=\\$(mktemp -d); \\
             trap 'rm -rf \"\\$config\"' EXIT; \\
             DOCKER_CONFIG=\"\\$config\" docker login ghcr.io -u '$GH_OWNER' --password-stdin; \\
             DOCKER_CONFIG=\"\\$config\" IMAGE_REFERENCE='$PREVIOUS_IMAGE' \\
             docker compose -f compose.yaml -f compose.${{{{ inputs.environment }}}}.yaml \\
             up -d --no-build --wait --wait-timeout 180"

      - name: Publish the deployment outcome to GitHub Deployments
        if: always()
        env:
          GH_TOKEN: ${{{{ github.token }}}}
          OPERATION_ID: ${{{{ inputs.operation_id }}}}
          DEPLOYMENT_ID: ${{{{ inputs.deployment_id }}}}
          BUILD_ID: ${{{{ inputs.build_id }}}}
          IMAGE_DIGEST: ${{{{ inputs.image_digest }}}}
          ENVIRONMENT_ID: ${{{{ inputs.environment_id }}}}
          SOURCE_COMMIT_SHA: ${{{{ inputs.source_commit_sha }}}}
          CONFIGURATION_DIGEST: ${{{{ inputs.configuration_digest }}}}
          CONFIGURATION_COMMIT_SHA: ${{{{ inputs.configuration_commit_sha }}}}
          ENDPOINT_URL: ${{{{ secrets.DEPLOYMENT_ENDPOINT_URL }}}}
          WORKFLOW_RUN_ID: ${{{{ github.run_id }}}}
        shell: bash
        run: |
          set -euo pipefail
          state=failure
          if [[ "${{{{ job.status }}}}" == success ]]; then state=success; fi
          reference=$(jq -cn \\
            --arg operation_id "$OPERATION_ID" --arg deployment_id "$DEPLOYMENT_ID" \\
            --arg build_id "$BUILD_ID" --arg workflow_run_id "$WORKFLOW_RUN_ID" \\
            --arg environment_id "$ENVIRONMENT_ID" --arg image_digest "$IMAGE_DIGEST" \\
            --arg source_commit_sha "$SOURCE_COMMIT_SHA" \\
            --arg configuration_digest "$CONFIGURATION_DIGEST" \\
            --arg configuration_commit_sha "$CONFIGURATION_COMMIT_SHA" \\
            --arg endpoint_url "$ENDPOINT_URL" \\
            '{{"operation_id":$operation_id,"deployment_id":$deployment_id,\\
              "build_id":$build_id,"workflow_run_id":$workflow_run_id,\\
              "environment_id":$environment_id,"image_digest":$image_digest,\\
              "source_commit_sha":$source_commit_sha,\\
              "configuration_digest":$configuration_digest,\\
              "configuration_commit_sha":$configuration_commit_sha,\\
              "endpoint_url":$endpoint_url}}')
          payload=$(jq -cn --argjson reference "$reference" '{{"developers_hub":$reference}}')
          body=$(jq -cn --arg ref "$SOURCE_COMMIT_SHA" --argjson payload "$payload" \\
            '{{"ref":$ref,"environment":"developers-hub-deployment",\\
              "auto_merge":false,"required_contexts":[],"payload":$payload}}')
          deployment_id=$(gh api --method POST "repos/$GITHUB_REPOSITORY/deployments" \\
            --input - <<<"$body" | jq -er '.id')
          gh api --method POST \\
            "repos/$GITHUB_REPOSITORY/deployments/$deployment_id/statuses" \\
            -f state="$state" \\
            -f log_url="https://github.com/$GITHUB_REPOSITORY/actions/runs/$WORKFLOW_RUN_ID" \\
            -f environment_url="$ENDPOINT_URL"
"""


def _https_overlay(caddyfile: str) -> str:
    overlay = {
        "services": {
            "https": {
                "image": "caddy:2",
                "ports": ["80:80", "443:443"],
                "volumes": [
                    f"./{caddyfile}:/etc/caddy/Caddyfile:ro",
                    "caddy-data:/data",
                    "caddy-config:/config",
                ],
                "depends_on": {"application": {"condition": "service_healthy"}},
                "restart": "unless-stopped",
            }
        },
        "volumes": {"caddy-data": {}, "caddy-config": {}},
    }
    return json.dumps(overlay, indent=2, sort_keys=True) + "\n"


def _caddyfile(domain: str, port: int) -> str:
    return f"{domain} {{\n    reverse_proxy application:{port}\n}}\n"


def _backup_systemd_files(service_id: UUID) -> tuple[GeneratedConfigurationFile, ...]:
    service_name = f"developers-hub-backup-{service_id}"
    service_root = "/var/lib/developers-hub/services/" + str(service_id)
    files: list[GeneratedConfigurationFile] = []
    for environment, hour in (("development", "03"), ("production", "02")):
        unit = f"{service_name}-{environment}"
        directory = f"{service_root}/{environment}/deployment"
        files.extend(
            (
                GeneratedConfigurationFile(
                    f"deployment/systemd/{unit}.service",
                    "\n".join(
                        (
                            "[Unit]",
                            f"Description=PostgreSQL backup for {environment}",
                            "[Service]",
                            "Type=oneshot",
                            "UMask=0077",
                            f"ExecStart=/usr/bin/bash {directory}/scripts/backup-postgres.sh "
                            f"{directory}/backups",
                            "",
                        )
                    ),
                ),
                GeneratedConfigurationFile(
                    f"deployment/systemd/{unit}.timer",
                    "\n".join(
                        (
                            "[Unit]",
                            f"Description=Daily PostgreSQL backup for {environment}",
                            "[Timer]",
                            f"OnCalendar=*-*-* {hour}:00:00",
                            "Persistent=true",
                            "RandomizedDelaySec=15m",
                            f"Unit={unit}.service",
                            "[Install]",
                            "WantedBy=timers.target",
                            "",
                        )
                    ),
                ),
            )
        )
    return tuple(files)


def _backup_script() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail
export DOCKER_HOST="${DOCKER_HOST:-unix:///run/user/$(id -u)/docker.sock}"

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
environment="$(basename -- "$(dirname -- "$(dirname -- "$script_dir")")")"
case "$environment" in
    development|production) ;;
    *) echo "Cannot determine deployment environment from script path." >&2; exit 2 ;;
esac
compose_overlay="compose.$environment.yaml"
cd "$script_dir/../.."
backup_directory="${1:-./deployment/backups}"
mkdir -p -- "$backup_directory"
chmod 700 "$backup_directory"

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_file="$(mktemp "$backup_directory/postgres-$timestamp.XXXXXX.dump")"
checksum_file="${backup_file}.sha256"
remove_incomplete_backup() {
    rm -f "$backup_file" "$checksum_file"
}
trap remove_incomplete_backup ERR
trap 'remove_incomplete_backup; exit 130' INT
trap 'remove_incomplete_backup; exit 143' TERM

docker compose -f compose.yaml -f "$compose_overlay" exec -T database \\
    sh -ec 'pg_dump --username="$POSTGRES_USER" --format=custom --no-owner --no-acl \\
        --dbname="$POSTGRES_DB"' \\
    > "$backup_file"
test -s "$backup_file"
docker compose -f compose.yaml -f "$compose_overlay" exec -T database \\
    pg_restore --list < "$backup_file" > /dev/null
(
    cd -- "$(dirname -- "$backup_file")"
    sha256sum -- "$(basename -- "$backup_file")" > "$(basename -- "$checksum_file")"
)
chmod 600 "$backup_file" "$checksum_file"
trap - ERR INT TERM
printf 'Created PostgreSQL backup: %s\\nChecksum: %s\\n' \\
    "$backup_file" "$checksum_file"
"""


def _restore_script() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail
export DOCKER_HOST="${DOCKER_HOST:-unix:///run/user/$(id -u)/docker.sock}"

if [[ $# -ne 1 || ! -f "$1" || ! -s "$1" ]]; then
    echo "Usage: $0 <non-empty PostgreSQL custom-format backup>" >&2
    exit 2
fi
backup_file="$(cd -- "$(dirname -- "$1")" && pwd)/$(basename -- "$1")"
if [[ -f "${backup_file}.sha256" ]]; then
    (
        cd -- "$(dirname -- "$backup_file")"
        sha256sum --check "$(basename -- "${backup_file}.sha256")"
    )
fi
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
environment="$(basename -- "$(dirname -- "$(dirname -- "$script_dir")")")"
case "$environment" in
    development) environment_label="DEVELOPMENT" ;;
    production) environment_label="PRODUCTION" ;;
    *) echo "Cannot determine deployment environment from script path." >&2; exit 2 ;;
esac
compose_overlay="compose.$environment.yaml"
cd "$script_dir/../.."
docker compose -f compose.yaml -f "$compose_overlay" exec -T database \\
    pg_restore --list < "$backup_file" > /dev/null
printf 'This replaces data in the %s PostgreSQL database.\\n' "$environment_label"
confirmation_phrase="RESTORE $environment_label DATABASE"
printf 'Type %s to continue: ' "$confirmation_phrase"
IFS= read -r confirmation
if [[ "$confirmation" != "$confirmation_phrase" ]]; then
    echo "Restore cancelled." >&2
    exit 1
fi

docker compose -f compose.yaml -f "$compose_overlay" stop application https
docker compose -f compose.yaml -f "$compose_overlay" exec -T database \\
    sh -ec 'pg_restore --username="$POSTGRES_USER" --clean --if-exists \\
        --no-owner --no-acl --single-transaction \\
        --dbname="$POSTGRES_DB"' < "$backup_file"
docker compose -f compose.yaml -f "$compose_overlay" up -d application https
printf 'Restore completed. Verify application and database health before reopening traffic.\\n'
"""


def _operations_guide(service_id: UUID) -> str:
    production_backup_unit = f"developers-hub-backup-{service_id}-production"
    development_backup_unit = f"developers-hub-backup-{service_id}-development"
    guide = """# Production operations

## First deployment

Before the first release, create each environment directory on its customer VPS and prepare
`/var/lib/developers-hub/services/<service-id>/development/.env` and
`/var/lib/developers-hub/services/<service-id>/production/.env` from the generated
`.env.example`. Set
separate database credentials and all required runtime values for each environment, then set
the files to mode `0600`. Never commit these files. The generated GitHub Actions workflow
copies the example for reference but deliberately does not overwrite customer-managed `.env`
files. It uses GitHub environment secrets only for the verified SSH connection. Production
dispatch waits for the configured GitHub environment reviewers.

Hub's `GET /api/v1/projects/{project_id}/services` response lists the last health-verified active
deployment for each environment. Use the project/repository managed-deployment list and detail
endpoints for the deployment history, failure state, and public endpoint. A failed candidate does
not replace the active-release record.

Each release deploys the immutable GHCR digest. If Compose or the public HTTPS health check
fails, the workflow attempts to restore the previous digest and records the candidate as failed.
The service may be briefly unavailable during the replacement and rollback.

## Database migrations and rollback

The generated release workflow rolls back the application image only. It does not reverse an
Alembic migration or restore a database backup. Run schema changes from the candidate image
before starting the application, and stop the release if migration fails. For example, when the
image provides an Alembic CLI and the production Compose service is named `application`, run this
over the verified SSH connection before `docker compose up`:

```sh
docker compose -f compose.yaml -f compose.production.yaml run --rm application alembic upgrade head
```

Keep every schema change compatible with both the currently active and candidate image until the
candidate passes its health check.
Take and verify a backup before destructive schema changes. Database restoration is a separate,
explicitly confirmed operation; do not treat image rollback as database rollback.

## Continue without Developers-Hub

Both GitHub Actions workflows are customer-owned and do not call Hub. Before disconnecting Hub,
retain the accepted service configuration, configuration commit and digest, environment IDs,
and the current image digest. Replace the authorized key for the `developers-hub-deploy`
account with a customer-owned SSH public key; do not leave the Hub public key installed. Put
the matching unencrypted private key in each GitHub environment as `DEPLOY_SSH_PRIVATE_KEY`;
the workflow cannot unlock passphrase-protected keys. For example, generate a dedicated key
with `ssh-keygen -t ed25519 -N '' -f ./customer-deploy-key`, install its `.pub` file for the
deployment account, and store the private file only in GitHub's protected environment secrets.
Set the other `DEPLOY_SSH_*` and `DEPLOYMENT_ENDPOINT_URL` secrets
to the customer VPS values, confirm repository access to its GHCR package, and keep production
environment reviewers enabled. Then disconnect Hub delivery to remove Hub-managed copies of
the secrets and disconnect server management to erase Hub's encrypted SSH credentials. Neither
action stops or deletes the service.

To release independently, run **Developers-Hub build** from GitHub Actions with the desired
source commit, retained build configuration digest, and target architecture. Enter fresh UUIDs
for `operation_id` and `build_id`; after handover they are correlation values used only in GitHub
Deployment records. Copy the immutable image digest from the GitHub Actions run summary. Then run
**Developers-Hub deploy** with fresh `operation_id` and `deployment_id` UUIDs, the same `build_id`,
source commit, image digest, accepted configuration commit and digest, and environment ID/name.
The workflow deploys that digest, checks HTTPS health, and attempts to restore the previous image
if the candidate is unhealthy.

## PostgreSQL backups

Run the selected environment's backup script from any directory on the VPS (replace
`<service-id>` with the generated service ID and `production` with `development` when needed):

```bash
service_root=/var/lib/developers-hub/services/<service-id>/production
bash "$service_root/deployment/scripts/backup-postgres.sh"
```

The script selects the Compose overlay from its environment directory and writes a PostgreSQL
custom-format dump under that environment's `deployment/backups/` directory (or to the directory
passed as its first argument). It creates the directory with mode `0700` and the
backup file and SHA-256 checksum sidecar with mode `0600`. The script validates the custom-format
archive before reporting success. Keep both files together outside the application repository,
encrypt and copy them to customer-controlled off-site storage, and define retention there.

## Scheduled backups

The deployment workflow installs a persistent systemd user timer for the selected environment.
Production runs daily near 02:00 and development near 03:00 local server time, with up to 15
minutes of randomized delay. Missed runs are started after the deployment user's systemd manager
returns. The timer runs under the rootless deployment account and writes dumps and checksums to
that environment's `deployment/backups` directory. Inspect timers and recent results with:

```bash
systemctl --user list-timers 'developers-hub-backup-*'
journalctl --user -u {{PRODUCTION_BACKUP_UNIT}}.service
journalctl --user -u {{DEVELOPMENT_BACKUP_UNIT}}.service
```

The blueprint does not encrypt, transfer, expire, or alert on local backups. They accumulate on
the VPS until the customer configures storage and retention. Copy both each dump and its checksum
to customer-controlled off-site storage, encrypt them there, define retention, and alert on
failed or missing backups. Test restoration periodically on a separate database before relying
on the backups.

## Restore

Take and verify a fresh backup before restoring. If a matching `.sha256` sidecar is present, the
restore script checks it, then validates the PostgreSQL archive before stopping application
traffic. Restore requires the exact confirmation text shown by the script:

```bash
service_root=/var/lib/developers-hub/services/<service-id>/production
bash "$service_root/deployment/scripts/restore-postgres.sh" \\
  /secure/path/postgres-backup.dump
```

The script selects the Compose overlay from its environment directory and requires the matching
`RESTORE PRODUCTION DATABASE` or `RESTORE DEVELOPMENT DATABASE` confirmation. It stops the
application and HTTPS proxy before restoring in a single PostgreSQL transaction. It starts them
again only after `pg_restore` succeeds; on failure, leave traffic
closed and investigate the database before restarting the services. Restore is destructive
and should first be rehearsed against a separate, disposable database. Verify application and
database health after the restore. Developers-Hub does not automatically restore customer data.
"""
    return (
        guide.replace("{{PRODUCTION_BACKUP_UNIT}}", production_backup_unit)
        .replace("{{DEVELOPMENT_BACKUP_UNIT}}", development_backup_unit)
        .replace("<service-id>", str(service_id))
    )
