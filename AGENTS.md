# Repository Instructions

## Architecture

- Preserve the modular monolith architecture and bounded context boundaries.
- Follow existing DDD and Clean Architecture conventions.
- Maintain explicit transaction ownership.
- Keep domain logic independent of infrastructure and framework dependencies.
- Avoid unnecessary abstractions and architectural complexity.

## Development

- Inspect the relevant implementation before making changes.
- Reuse existing components and established conventions.
- Keep changes focused on the requested scope.
- Do not introduce dependencies without justification.
- Preserve security, type safety, and testability.

## Execution

- Prefer direct execution by the primary agent.
- Use subagents only for independent tasks where delegation provides a meaningful benefit.
- Avoid duplicated investigation and nested delegation.
- Activate skills only when relevant to the task.
- Read only the documentation and source files necessary for the task.

## Verification

- Run relevant tests and quality checks.
- Review affected code for regressions and security issues.
- Report changes, validation results, and remaining concerns concisely.

## Docker and Compose policy

- Keep `compose.yaml` as the single authoritative stack for local and OCI use. Keep source build targets there so developers can use standard `docker compose up --build`; OCI consumers use the published image digests with `--no-build`.
- Keep required application values explicit in Pydantic settings and read them from system environment. Optional integration settings may default to `None` so missing credentials leave integrations disabled. Doppler or GitHub Actions supplies runtime values; Compose forwards names only and does not define application defaults.
- Keep the ignored local `.env` complete for Doppler upload and never commit it. The application does not load dotenv files. Do not add custom configuration readers, parsers, environment generators, secret mounts, or mounted secret directories.
- Keep confidential values out of the committed Compose file and published OCI artifact. Never resolve Doppler values into an artifact during publish.
- Route developer CLI Compose operations through `doppler run -- docker compose`. Require a Doppler login before interactive Docker or database operations, starting `doppler login` when needed and giving noninteractive users the login command.
- Keep PostgreSQL initialization settings on the database service and forward `DATABASE_URL` to application services as a runtime value; never serialize a credential-bearing URL into OCI metadata.
- Test the candidate OCI artifact from an independent directory, then promote that same artifact without re-resolving a separate final Compose configuration.
- Pin and align the Compose version used in documentation, CI, and release validation.
