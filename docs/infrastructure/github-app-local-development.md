# GitHub App setup for local development

## Register the App

Create a GitHub App named **Ownlayer** in GitHub Developer Settings.

- Set the homepage to `http://localhost:3000` for local work.
- Set the Setup URL and OAuth callback URL to `http://localhost:8000/api/v1/source-control/github/complete`.
- Leave OAuth during installation disabled. Ownlayer performs user authorization after the App installation callback.
- Enable user authorization token expiration and PKCE support if shown in the App settings.
- Set webhook delivery to the existing Ownlayer GitHub webhook endpoint only if webhook features are used.
- Grant only repository permissions needed by enabled features (Contents, Metadata, Pull requests, Actions, and Environments where applicable). Repository creation requires GitHub's repository-creation or administration permission; source import requires Contents write. Keep these permissions limited to the intended customer accounts.

Provide these values through Doppler for the API runtime:

- `BACKEND_GITHUB_APP_SLUG`
- `BACKEND_GITHUB_APP_ID`
- `BACKEND_GITHUB_APP_PRIVATE_KEY`
- `BACKEND_GITHUB_CLIENT_ID`
- `BACKEND_GITHUB_CLIENT_SECRET`
- `BACKEND_GITHUB_CALLBACK_URL=http://localhost:8000/api/v1/source-control/github/complete`
- `API_FRONTEND_ORIGIN=http://localhost:3000`
- `API_COOKIE_SECURE=false`
- `API_ENVIRONMENT=local`

The API and worker need the App ID and private key to mint installation tokens. Only the API needs the OAuth client secret and callback settings. Localhost HTTP is permitted only for local/test; production callback and frontend origins must use HTTPS and production browser cookies must be secure.

## Exercise the flow

1. Start the API and frontend using the repository's Doppler and Compose workflow.
2. Accept an Ownlayer organization invitation, register, and log in.
3. Create or select an organization and project, then open the project as its administrator.
4. Choose **Connect GitHub**. GitHub opens the App installation page; select an account and repositories.
5. GitHub returns to Ownlayer, which verifies the installation with the App JWT and starts GitHub user authorization using PKCE.
6. Approve access. Ownlayer verifies the user and that the selected installation is available to that user, then returns to the project.
7. List available repositories, connect one or more, and disconnect the connector to verify repository access is revoked. Ownlayer checks the authorizing GitHub user’s permission on each repository and only offers or connects repositories where that user has write, maintain, or administrator access. The installation token alone does not grant the user authority to associate every installed repository.

The browser session must remain active in the same browser throughout the redirects. State is single-use, expires after ten minutes, and is bound to the project, Ownlayer user, and browser session.
