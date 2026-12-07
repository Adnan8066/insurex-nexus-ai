# Deploying for free

| Part | Service | Free plan notes |
| --- | --- | --- |
| Frontend (React) | [Vercel](https://vercel.com) | Always on |
| API (Django) | [Render](https://render.com) | Sleeps after 15 minutes idle; the next request takes 30–60 s |
| Database (PostgreSQL) | [Neon](https://neon.tech) | 0.5 GB, does not expire (Render's free Postgres is deleted after 30 days) |

The Django API cannot run on Vercel: its machine-learning libraries exceed Vercel's function size limit, and Vercel has no persistent database.

## 1. Push the code to GitHub

```powershell
git pull
git add -A
git commit -m "Prepare free deployment"
git push
```

## 2. Create the database (Neon)

1. Sign up at neon.tech and create a project (any name, region closest to your users).
2. On the project dashboard, copy the **connection string**. It looks like
   `postgresql://user:password@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`.

## 3. Deploy the API (Render)

1. Sign up at render.com with your GitHub account.
2. Choose **New → Blueprint** and select this repository. Render reads `render.yaml`.
3. Fill in the values it asks for:
   - `DATABASE_URL`: the Neon connection string.
   - `DJANGO_SUPERUSER_EMAIL`: the email you will log in with as admin.
   - `DJANGO_SUPERUSER_PASSWORD`: a strong password for that admin.
4. Click **Apply**. The build installs packages, runs migrations, and creates the admin account (`manage.py ensure_admin`). The first build takes about 10 minutes.
5. When the service shows **Live**, open `https://<your-service>.onrender.com/api/health/`. It should return `{"status":"ok"}`.

`render.yaml` allows requests from `https://frontend-omega-murex-45.vercel.app`. If your Vercel address is different, change `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, and `FRONTEND_URL` under the service's **Environment** tab and redeploy.

## 4. Deploy the frontend (Vercel)

1. Sign up at vercel.com with your GitHub account and choose **Add New → Project**, then import this repository.
2. Set **Root Directory** to `frontend`. Vercel detects Vite automatically.
3. Under **Environment Variables**, add `VITE_API_BASE_URL` = `https://<your-service>.onrender.com/api/v1`.
4. Click **Deploy**. Vite reads this variable at build time, so redeploy whenever you change it.

## 5. First login and test data

1. Open the Vercel site and log in with the admin email and password from step 3.
2. In **User menu → Administration → User management**, create at least one **employee**. Policy requests and new claims are assigned automatically to employees.
3. Register a customer on the sign-up page, add a vehicle, request a policy, and check that it appears for the employee.

Optional demo data: run the import from your own computer against the Neon database.

```powershell
cd backend/django_backend
$env:DATABASE_URL = "postgresql://...neon connection string..."
python manage.py import_project_datasets
Remove-Item Env:DATABASE_URL   # back to the local SQLite database
```

## 6. Jenkins staged CI/CD

Jenkins builds a versioned release ZIP and SHA-256 sidecar from committed source plus this run's frontend output and trained models. The manifest records the commit, Jenkins build, Python and Node versions, lockfiles, and hashes of packaged files. Jenkins builds one Linux container from that ZIP, pushes it to GHCR, and deploys the same image digest to staging and production. The Vercel Build Output API files are also packaged and promoted without rebuilding.

The `main` sequence is:

1. Run frontend, backend, RL, data, and model quality gates.
2. Package and fingerprint the release; build and push its immutable GHCR image.
3. Deploy the image to Render staging and deploy the packaged frontend as a Vercel preview.
4. Check API/database readiness, OpenAPI, frontend response, CORS, smoke-account login, and a read-only claims request.
5. Pause at **Approve Production Release**.
6. Deploy the same image digest to the Render production successor and create a staged Vercel production deployment from the packaged static output. Validate it, then promote it.
7. Run production smoke checks and a five-minute stability window. If production checks fail, Jenkins rolls Render back to the previous live deploy and Vercel back to the previous production deployment.
8. Archive the release ZIP, image digest, Render deployment IDs, and a JSON deployment record with commit, migration and deployment result.

### One-time platform setup

The existing Render service `insurex-nexus-api` uses Render's native Python runtime. Render does not convert that service to a prebuilt image in place, so `render.yaml` adds `insurex-nexus-api-staging` and `insurex-nexus-api-v2`. The old service stays available during the migration. The new production service uses the existing production database and must use the same `SECRET_KEY` and `FIELD_ENCRYPTION_KEY` values as the old service; otherwise existing sessions and encrypted fields may stop working. The staging service must use a separate staging database and separate keys.

1. Add the `ghcr-push-token`, `staging-api-base-url`, `production-api-base-url`, and `vercel-production-host` Jenkins credentials. Run the job once with **BOOTSTRAP_ONLY** enabled; it builds and pushes the `bootstrap` image without attempting deployment.
2. In Render Workspace settings, add a GHCR read credential named `insurex-ghcr-read`. Sync `render.yaml` to create the staging and production successor services. Point staging to a separate database. Copy the current production `SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `DATABASE_URL`, and required email values into `insurex-nexus-api-v2`.
3. Add the Render service IDs shown by the dashboard to Jenkins credentials as `render-staging-service-id` and `render-production-service-id`. Keep `autoDeploy` disabled for all three Render services.
4. In Vercel, configure the preview protection bypass secret and disable Git-based automatic production deployments so Jenkins approval controls production. Add `render-api-token`, `vercel-token`, and `vercel-bypass-secret` Jenkins credentials. The Vercel project's production domain is currently `frontend-omega-murex-45.vercel.app`.
5. Ensure the Vercel deployment's `frontend-` preview host pattern matches the staging API's `CORS_ALLOWED_ORIGIN_REGEXES` in `render.yaml`. The post-deploy smoke check verifies the CORS response. Set staging and production `CSRF_TRUSTED_ORIGINS` to the appropriate frontend origins.
6. Create dedicated employee smoke accounts in the staging and production databases and save them as `staging-smoke-account` and `production-smoke-account` credentials in Jenkins. Do not use customer accounts for smoke checks.
7. Run a normal `main` build. It will deploy to staging and stop for approval before production. Keep the old native service until the new API and frontend are verified. If you change service names or domains, update the API/host Jenkins credentials below.

### Jenkins credentials and agent requirements

| Credential ID | Jenkins type | Purpose |
| --- | --- | --- |
| `ghcr-push-token` | Username/password | GHCR username and token with package write access |
| `render-api-token` | Secret text | Render API key with service deploy and rollback access |
| `render-staging-service-id` | Secret text | Render ID for `insurex-nexus-api-staging` |
| `render-production-service-id` | Secret text | Render ID for `insurex-nexus-api-v2` |
| `vercel-token` | Secret text | Vercel token for the existing project |
| `vercel-bypass-secret` | Secret text | Vercel deployment protection bypass for preview smoke checks |
| `staging-api-base-url` | Secret text | `https://insurex-nexus-api-staging.onrender.com/api/v1` |
| `production-api-base-url` | Secret text | `https://insurex-nexus-api-v2.onrender.com/api/v1` |
| `vercel-production-host` | Secret text | `frontend-omega-murex-45.vercel.app` |
| `staging-smoke-account` | Username/password | Dedicated staging employee email/password |
| `production-smoke-account` | Username/password | Dedicated production employee email/password |

The Windows Jenkins agent needs Python 3.12, Node/npm, Docker with Buildx and Linux `linux/amd64` build support, outbound access to GHCR/Render/Vercel, and the Credentials Binding plugin. `BOOTSTRAP_ONLY` is a Jenkins boolean build parameter used only for initial GHCR/Render setup.

### Migrations and rollback

The container runs `manage.py migrate --noinput` before starting Gunicorn; Render's readiness check then verifies database connectivity. Every schema change must remain compatible with the previous application image before the production gate. Use expand-and-contract migrations: add nullable/new fields first, deploy compatible code, backfill separately, and remove old fields only in a later release after rollback is no longer needed. Database changes are not rolled back with application images.

Render retains previous deploys according to its plan, and GHCR must retain every image digest that may be used for rollback. Vercel Hobby can roll back to the immediately previous production deployment. The deployment record is archived with each Jenkins build for release history and investigation.

GitHub Actions (`.github/workflows/ci-cd.yml`) continues to run frontend and backend CI on pushes and pull requests. Production deployment is owned by Jenkins to avoid duplicate deployments.

## Free-plan limitations

- **Cold starts:** open the site a minute before a demo so the API wakes up.
- **Uploaded files are temporary:** Render's free filesystem is wiped on every restart or deploy, so claim photos and documents disappear. Use persistent storage (for example a paid Render disk or S3-compatible storage) before relying on uploads.
- **RL routing advice is off:** the PPO model files are not in the repository. New claims are assigned to the least-busy employee instead.
