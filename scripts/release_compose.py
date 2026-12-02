#!/usr/bin/env python3
"""Convert the canonical Compose model on stdin to a portable stack on stdout."""

import argparse
import json
import re
import sys

POSTGRES_ENV = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
API_ENV = (
    "PLATFORM_DATABASE_URL",
    "PLATFORM_TOKEN_PEPPER",
    "PLATFORM_INSTALLATION_ID",
    "PLATFORM_RESOURCE_KEY",
    "PLATFORM_RESOURCE_KEY_ID",
    "PLATFORM_METRICS_TOKEN",
    "PLATFORM_ENVIRONMENT",
    "PLATFORM_OPA_URL",
    "PLATFORM_LOCAL_PROVIDER_ENABLED",
    "PLATFORM_COOKIE_SECURE",
    "PLATFORM_ADVERTISED_HOST",
    "PLATFORM_APPROVED_LOCAL_IMAGES",
    "PLATFORM_DOCKER_URL",
    "PLATFORM_BROWSER_ALLOWED_ORIGINS",
)
SERVICE_IMAGES = {
    "postgres": "postgres",
    "opa": "opa",
    "api": "api",
    "migrate": "api",
    "resource-worker": "api",
    "application-worker": "api",
}
SERVICE_KEYS = {
    "image", "build", "pull_policy", "env_file", "command", "entrypoint",
    "restart", "networks", "depends_on", "healthcheck", "ports", "volumes", "profiles",
}


def portable(model, images):
    if set(model) != {"name", "services", "networks", "volumes"}:
        raise ValueError("Unexpected top-level Compose configuration")
    if set(model["services"]) != SERVICE_IMAGES.keys():
        raise ValueError("Unexpected Compose services")
    if set(model["networks"]) != {"control"} or set(model["volumes"]) != {"control_plane_data"}:
        raise ValueError("Unexpected Compose networks or volumes")
    for name, service in model["services"].items():
        if service.keys() - SERVICE_KEYS:
            raise ValueError(f"Unexpected Compose configuration for {name}")
        for volume in service.get("volumes", []):
            if name != "postgres" or volume.get("type") != "volume" or (
                volume.get("source") != "control_plane_data"
            ):
                raise ValueError(f"Unexpected volume for {name}")
        service.pop("build", None)
        service.pop("env_file", None)
        role = SERVICE_IMAGES[name]
        service["image"] = images[role]
        service["pull_policy"] = "missing"
        if role != "opa":
            keys = POSTGRES_ENV if role == "postgres" else API_ENV
            service["environment"] = {key: "${" + key + "-}" for key in keys}
    # Compose config inserts resolved names. Let the consumer's project derive them.
    model["networks"] = {"control": {"driver": "bridge"}}
    model["volumes"] = {"control_plane_data": {}}
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Allow local tags for smoke tests")
    parser.add_argument("api")
    parser.add_argument("opa")
    parser.add_argument("postgres")
    args = parser.parse_args()
    images = {key: getattr(args, key) for key in ("api", "opa", "postgres")}
    if not args.local and not all(
        re.fullmatch(r"[a-z0-9][a-z0-9./:_-]*@sha256:[a-f0-9]{64}", ref)
        for ref in images.values()
    ):
        parser.error("All release images must use immutable SHA-256 digests")
    json.dump(portable(json.load(sys.stdin), images), sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
