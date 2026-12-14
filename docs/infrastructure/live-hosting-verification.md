# Live hosting verification

Use this runbook to validate the supported FastAPI/PostgreSQL customer-hosting path against a
dedicated GitHub repository and disposable, non-production VPS instances. It exercises external
GitHub, SSH, Ansible, GitHub Actions, GHCR, DNS, TLS, and HTTPS behavior that provider fakes cannot
verify. Do not use production repositories, servers, credentials, data, or domains.

## Test boundary and prerequisites

- Use a staging Ownlayer installation with the same application and worker image digests intended
  for release. Keep customer AWS Terraform disabled; this procedure tests existing VPS targets.
- Create a private GitHub repository dedicated to this test. Enable GitHub Actions, grant the
  connected GitHub App or token the repository permissions required for contents, pull requests,
  Actions, and deployment environments, and confirm the repository can publish and pull GHCR
  images.
- Use two separate disposable VPS instances running a supported Debian or Ubuntu release. Do not
  reuse hosts that contain customer data or workloads. Provide separate development and production
  test DNS names that resolve to the respective hosts and can serve public HTTPS.
- Use two GitHub users: one to configure and dispatch deployments, and another selected as the
  required production reviewer. The reviewer must be able to approve deployments but must not be
  the deployment initiator.
- Record both SSH host-key fingerprints through a trusted provider console or other independent
  channel. Do not use `ssh-keyscan` output as the trusted fingerprint source.
- Prepare disposable application settings and database credentials. Supply them through the
  customer's VPS environment files and the staging secret store only; never commit them or paste
  them into this runbook, tickets, logs, or test evidence.

If the GitHub repository cannot persist required reviewers and prevention of self-review on its
production environment, stop. The onboarding delivery configuration must fail with a conflict
before it uploads deployment credentials. Do not remove reviewers or self-review protection to
make the test proceed.

## Acceptance sequence

1. Create a test organization and project in staging. Connect the dedicated GitHub account and
   connect the test repository. Register the application service and persistent development and
   production environments.
2. Register each disposable VPS with its independently obtained host-key fingerprint. Verify
   both servers through the infrastructure worker and confirm they have separate organization-
   owned server IDs.
3. Select the current FastAPI/PostgreSQL VPS blueprint. Request source preparation for the intended
   immutable branch or commit. Poll the returned preparation ID until it reaches a terminal state;
   confirm the resolved commit SHA and source-inspection summary are persisted and readable after
   starting a new browser session.
4. Review the proposed configuration and generated files. Confirm existing customer files are
   preserved, generated files contain no credentials, and the proposed changes are published only
   to a dedicated branch and pull request. Confirm the pull request records an exact head commit.
5. Review the pull request in GitHub, approve its current head, and merge it. Accept the proposal in
   Ownlayer. Verify acceptance records the merged head SHA and rejects a stale or unapproved head.
6. Configure the runtime on both VPS instances. Inspect each durable operation until successful;
   verify the reported server identity and that the deployment account uses the isolated rootless
   Docker daemon. Do not enable the VPS's rootful Docker socket for application workloads.
7. Configure delivery environments using the separate reviewer account. In GitHub, inspect the
   production environment and confirm the selected required reviewer and prevention of self-review
   are present. Confirm development does not gain production approval requirements. If protection
   cannot be verified through GitHub's API readback, verify that Ownlayer returns a conflict and
   does not upload deployment secrets.
8. Configure distinct development and production DNS names and customer-owned environment files on
   the corresponding VPS instances. Verify that database credentials differ and remain outside the
   repository. Confirm backup and restore scripts are present and review their documented local
   storage and retention limitations.
9. Request a build for the prepared immutable source revision. Follow the durable operation through
   outbox delivery, worker claim, GitHub Actions execution, and provider reconciliation. Confirm the
   successful build records the requested source SHA, accepted configuration revision, workflow
   run identity, and immutable GHCR digest. A dispatched workflow alone is not a successful build.
10. Request development deployment. Confirm the workflow deploys the exact build digest, verifies
    the pinned SSH host key, waits for HTTPS health, and records the correlated deployment only
    after the health check succeeds. Check the development endpoint and database connectivity.
11. Promote that successful build to production. Confirm the deployment refers to the same image
    digest as development. Verify the initiating user cannot approve their own production
    deployment; have the separate reviewer approve it in GitHub. Confirm production becomes active
    only after workflow completion and health verification.
12. Reload the staging UI or start a new session and verify onboarding progress, source preparation,
    pull-request status, server configuration, build, deployment history, and active releases can be
    retrieved from their use-case APIs. Confirm failed or interrupted operations remain visible and
    can be retried or reconciled without duplicate external resources.

## Evidence and cleanup

Keep only non-secret evidence: staging version and image digests, test project and repository IDs,
operation IDs, GitHub workflow URLs, source and configuration SHAs, image digest, environment
protection settings, health-check outcomes, and sanitized failure codes. Do not capture access
tokens, private keys, environment files, cookies, authorization headers, or database URLs.

After the test, disconnect Ownlayer delivery and server management to remove Hub-managed copies of
credentials. Verify that customer GitHub secrets and the server's authorized keys are removed or
replaced before revoking the corresponding access. Delete test GitHub resources, DNS records, and
VPS instances only after confirming they belong exclusively to this test and retaining any evidence
needed for release review. This runbook does not automate or authorize destructive cleanup.

Record which external steps passed, failed, or could not be completed, along with sanitized error
codes and provider request identifiers. Do not describe the hosting integration as live-verified
until the complete sequence has passed on this dedicated test boundary.
