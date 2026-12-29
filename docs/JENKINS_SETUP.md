# Full CI/CD setup — GitHub, Jenkins and Docker

## Architecture

```mermaid
flowchart LR
    D[Developer] --> G[GitHub repository]
    G -->|Webhook or SCM poll| J[Jenkins Pipeline]
    P[Flask portal] -->|Authenticated build API| J
    J --> C[Checkout and dependencies]
    C --> B[Compile Python]
    B --> T[pytest quality gate]
    T -->|Pass| I[Build Docker production image]
    T -->|Fail| F[Stop deployment and record failures]
    I --> H[Candidate health check]
    H --> R[Promote container and verify]
    R --> A[ReleaseBoard on localhost:8081]
    J -->|Queue, build, logs and reports| P
    P --> M[(MySQL: users, sessions, runs, stages, audit)]
```

## A. Create a trusted GitHub repository

1. Install Git and create an empty GitHub repository under your account. Keep the repo private if appropriate. Review all included project files. Keep `.env`, DB files, virtualenv, and session keys out of Git (already in `.gitignore`).
2. In the extracted project directory, use Git Bash or a terminal:

```sh
git init
git add .
git commit -m "Initial DeployFlow application and pipeline"
git branch -M main
git remote add origin https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git
git push -u origin main
```

If Git requires identity or authentication, configure your name/email and authenticate with Git Credential Manager; do not paste a token into a source file. Git commands are examples, not executed automatically.

## B. Start Jenkins and Docker

1. Install and start Docker Desktop in **Linux containers** mode. Check `docker version` and `docker compose version`.
2. Run `START_JENKINS.bat` or `docker compose up --build -d`. Optional local stack intentionally runs Jenkins as root with the host Docker socket; this gives Jenkins root-equivalent host access. **Do this only on your own dedicated academic demo machine with trusted repository and authenticated users.** Never expose this controller to the public internet or execute untrusted PRs. For a pre-existing Jenkins installation, use a dedicated trusted Linux agent with Docker permissions, Git, shell and the plugins in `jenkins/plugins.txt`.
3. Open http://localhost:8080. Read unlock password:

```sh
docker exec deployflow-jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

4. Unlock, finish setup, create a Jenkins administrator, and confirm the required plugins are installed. Restart Jenkins if needed.
5. Click **New Item** → name `deployflow` → **Pipeline** → OK. In Pipeline definition choose **Pipeline script from SCM**, SCM **Git**, repository URL for your actual trusted GitHub repo, branches `*/main`, script path `Jenkinsfile`. Configure Jenkins Credentials for a private repository (never embed a password in the URL). Save.
6. Select **Build Now** for the first initialization. This runs the pipeline and registers its parameters/triggers. Inspect Console Output or Stage View. The first successful run will create a local container. Subsequent **Build with Parameters** can set `DEMO_FAILURE=true`.

## C. Connect the Flask portal to Jenkins

1. In the Jenkins user account configuration/security page, generate an API token for the trusted integration account. It needs Overall/Read, Job/Read and Job/Build for the configured job. Keep it private.
2. Edit local `.env`:

```ini
JENKINS_URL=http://localhost:8080
JENKINS_JOB=deployflow
JENKINS_USER=YOUR_JENKINS_USERNAME
JENKINS_TOKEN=YOUR_API_TOKEN
ALLOW_USER_JENKINS=false
DEPLOYED_URL=http://localhost:8081
```

The supplied Jenkins job should be dedicated to this project. Use a valid base URL reachable from the portal; if your project uses a folder, set `JENKINS_JOB=folder/deployflow`. Restart the Flask portal. Sign in as **admin**, open Jenkins settings, and select **Check connection**. Then open **Start pipeline → Jenkins deployment**, enter a title, and start. The portal records actual queue ID, build number, result, commit hash when provided, live console output and pytest counts. Stage View REST API is optional; if unavailable, stages are reported as unknown rather than invented.

## D. GitHub automatic triggering

The Jenkinsfile includes `githubPush()` and `pollSCM('H/5 * * * *')`. GitHub cannot send a webhook to `localhost`. For the supplied private local controller, SCM polling is the practical fallback: Jenkins checks the trusted repo roughly every five minutes after initialization. Make a safe change to sample content, commit and push; observe the new build in Jenkins. Admin's **Jenkins builds** tab lists actual recent builds including those initiated outside the portal. Portal-submitted builds additionally have detailed persistent tracking in MySQL.

If you already have an approved, securely reachable Jenkins endpoint, configure the GitHub repository **Settings → Webhooks → Add webhook** with `https://YOUR_APPROVED_JENKINS_HOST/github-webhook/`, `application/json`, Push events, and a suitable shared secret configured in Jenkins. Keep the Jenkins controller and credentials secure. A public insecure tunnel for the root-equivalent local stack is not recommended. GitHub webhook delivery and hosted environment must be configured and tested by the operator.

## E. Verify success and failure

- Successful path: `Checkout` → `Install dependencies` → `Build application` → `Automated tests` → `Docker image` → `Deploy container` → `Verify deployment`. A test image is built before testing; production image packaging and rollout occur only after pytest passes. JUnit report is archived even if tests fail. A real candidate starts and its HTTP health/version are verified before promotion to `deployflow-sample`.
- Open http://localhost:8081 and create a sample task. Health check:

```sh
docker ps
docker logs --tail 30 deployflow-sample
curl http://localhost:8081/health
```

  PowerShell equivalent: `Invoke-RestMethod http://localhost:8081/health`. Check status/database `ok` and version matching Jenkins build number. The deployed app is a sample task board; do not enter real sensitive data.
- In portal or Jenkins Build with Parameters, select `DEMO_FAILURE=true`. One extra pytest case intentionally fails. Check that `Automated tests` fails, later release stages are skipped, and an earlier healthy container remains untouched. The extra failure does not modify the source files; normal pytest collection excludes it.
- Promotion reuses `deployflow-sample-data` named volume, retaining tasks. Previous managed container is kept until final health verification; if the new container fails promotion/final health check, script attempts restoration. This is a short-downtime classroom rollout, not a guaranteed zero-downtime or database migration rollback. Back up data before changes.

## F. Troubleshooting and cleanup

- **Docker socket permission denied**: use a trusted Linux Docker agent with proper permissions, or the supplied local-only Compose stack. Do not make the socket universally writable.
- **404 job or buildWithParameters / 403**: verify job name, first initialize job using Build Now, check API token and Build/Read permissions. Never retry blindly after an accepted but unconfirmed build.
- **Stages unavailable**: install `pipeline-rest-api` and Pipeline Stage View; Jenkins itself is the canonical source. Check network/firewall, token, and Console Output.
- **Port 8081 already in use**: choose a free port in Jenkinsfile `DEPLOY_PORT` and portal `.env` `DEPLOYED_URL`; use same host port.
- **No new build after push**: verify `main` branch and repository credentials, first run completed, polling enabled or webhook delivered. Local-only Jenkins cannot receive a direct public GitHub webhook.
- **Connection refused on 8080**: inspect `docker compose logs --tail 100 jenkins` and `docker compose ps`.
- **Portal restarted while running**: known remote queue/build IDs are resumed without retriggering; local work is marked interrupted. A remote build may continue after the portal's monitoring timeout. Always inspect Jenkins before restarting a deployment. Portal logs retain up to 180,000 characters per run; see Jenkins console for complete logs.
- **Stop local controller**: `docker compose down` (preserves Jenkins data). The sample container is separate. If no longer needed, inspect its ownership labels first, then `docker stop deployflow-sample` and `docker rm deployflow-sample`. Preserve the named data volume unless you explicitly want permanent deletion. Do not wipe all Docker images or volumes.

Actual live Jenkins/Docker/GitHub verification is not available in the build environment; these steps are intended for your local machine.
