pipeline {
    agent any

    environment {
        PYTHONHASHSEED = '42'
        // Settings fail closed (DEBUG off by default); CI runs tests with development settings.
        DEBUG = 'True'
        OMP_NUM_THREADS = '1'
        MKL_NUM_THREADS = '1'
        OPENBLAS_NUM_THREADS = '1'
        GHCR_IMAGE = 'ghcr.io/adnan8066/insurex-nexus-ai-api'
        VERCEL_ORG_ID = 'team_tsdmPCGWG0dMP1ITEcvbXQPX'
        VERCEL_PROJECT_ID = 'prj_EZftvB16EzXtm3QVD4P1i4x7TMJs'
        VERCEL_CLI = '68.2.0'
        // Python environments are cached outside the workspace and reused while the requirement
        // files are unchanged (scripts/ci_venv.py), so builds do not reinstall torch every time.
        BACKEND_VENV = 'C:\\insurex-ci-cache\\backend-venv'
        DATA_VENV = 'C:\\insurex-ci-cache\\data-venv'
    }

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timestamps()
        timeout(time: 180, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    parameters {
        booleanParam(name: 'DEPLOY', defaultValue: false, description: 'Also build the container and deploy to Render and Vercel. Needs Docker running and the Render, Vercel and smoke-test credentials in Jenkins.')
        booleanParam(name: 'BOOTSTRAP_ONLY', defaultValue: false, description: 'Build and push the first GHCR image without deploying; use once while creating the Render image-backed services.')
    }

    // Jenkins runs on a local machine that GitHub webhooks cannot reach, so check GitHub for
    // new commits every 5 minutes instead and build when there are any. Jenkins picks this up
    // after the first build that reads this Jenkinsfile.
    triggers {
        pollSCM('H/5 * * * *')
    }
 

    stages {
        stage('Checkout') {
            steps {
                retry(3) {
                    script {
                        try {
                            deleteDir()
                            // With skipDefaultCheckout, Jenkins does not set GIT_BRANCH by itself, so
                            // the deploy stages' main-branch check would always be false.
                            def scmVars = checkout scm
                            env.GIT_BRANCH = scmVars.GIT_BRANCH
                        } catch (err) {
                            sleep time: 5, unit: 'SECONDS'
                            throw err
                        }
                    }
                }
            }
        }
 

        stage('Frontend Checks') {
            steps {
                withCredentials([
                    string(credentialsId: 'staging-api-base-url', variable: 'VITE_STAGING_API_BASE_URL'),
                    string(credentialsId: 'production-api-base-url', variable: 'VITE_PRODUCTION_API_BASE_URL'),
                    string(credentialsId: 'vercel-production-host', variable: 'VITE_PRODUCTION_FRONTEND_HOST')
                ]) {
                    dir('frontend') {
                        retry(3) {
                            script {
                                try {
                                    bat 'npm ci'
                                } catch (err) {
                                    sleep time: 5, unit: 'SECONDS'
                                    throw err
                                }
                            }
                        }
                        bat 'npm run lint'
                        bat 'npm test'
                        bat 'npm run build'
                        // Some Jenkins agents return a non-zero npm audit status even when
                        // the report contains only findings below the configured threshold.
                        // Check the report itself so this gate consistently fails only on
                        // high or critical vulnerabilities, while still failing on audit errors.
                        bat '''
                            call npm audit --json > npm-audit-report.json
                            node -e "const fs = require('fs'); let report; try { report = JSON.parse(fs.readFileSync('npm-audit-report.json', 'utf8')); } catch (error) { console.error('npm audit did not return valid JSON:', error.message); process.exit(2); } const counts = report.metadata && report.metadata.vulnerabilities; if (report.error || !counts) { console.error('npm audit failed:', JSON.stringify(report.error || report)); process.exit(2); } console.log('npm audit vulnerabilities:', JSON.stringify(counts)); if ((counts.high || 0) + (counts.critical || 0) > 0) process.exit(1); fs.unlinkSync('npm-audit-report.json');"
                        '''
                    }
                }
            }
        }
 
        stage('Backend Checks') {
            steps {
                dir('backend\\django_backend') {
                    // The Jenkins Windows agent must expose Python 3.12 as `python` on PATH;
                    // the Python Launcher (`py`) is not installed on every agent.
                    bat 'python -c "import sys; print(sys.version); sys.exit(sys.version_info[:2] != (3, 12))"'
                    bat 'python ..\\..\\scripts\\ci_venv.py "%BACKEND_VENV%" requirements.txt --extra pip-audit'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" -m pip freeze > ..\\ml\\models\\python_environment.txt'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" -m ruff check apps common config'
                    bat '"%BACKEND_VENV%\\Scripts\\pip-audit.exe" -r requirements.txt'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py check'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py makemigrations --check --dry-run'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py spectacular --validate --file "%TEMP%\\insurex-openapi-schema.yml"'
                    withEnv(['DJANGO_SETTINGS_MODULE=config.settings']) {
                        bat '"%BACKEND_VENV%\\Scripts\\coverage.exe" run --source=apps -m pytest --junitxml=TEST-django.xml'
                    }
                    bat '"%BACKEND_VENV%\\Scripts\\coverage.exe" report -m --fail-under=0'
                    bat '"%BACKEND_VENV%\\Scripts\\coverage.exe" xml -o coverage.xml'
                }
            }
            post {
                always {
                    script {
                        if (fileExists('backend/django_backend/TEST-django.xml')) {
                            junit testResults: 'backend/django_backend/TEST-django.xml'
                        }
                    }
                    archiveArtifacts artifacts: 'backend/django_backend/coverage.xml', allowEmptyArchive: true
                }
            }
        }

        stage('RL Routing Tests') {
            steps {
                dir('backend') {
                    // Reuses the backend venv (gymnasium, stable-baselines3, torch, pytest).
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" -m pytest rl\\tests -q -p no:cacheprovider'
                }
            }
        }

        stage('Generate US Sample Data') {
            steps {
                dir('backend\\data\\us') {
                    // Lumora synthetic US book (300K policy terms, about 44K claims, ~90 s), regenerated from
                    // the fixed seed in config.yaml so every build gets identical data. 50K terms (~7K claims)
                    // is too small: the repair-cost model then fails its gate against the median baseline.
                    // Generated files are not committed.
                    bat 'python -c "import sys; print(sys.version); sys.exit(sys.version_info[:2] != (3, 12))"'
                    bat 'python ..\\..\\..\\scripts\\ci_venv.py "%DATA_VENV%" requirements.txt'
                    bat '"%DATA_VENV%\\Scripts\\python.exe" -m motorsynth.generate config.yaml --terms 300000 --out sample'
                    bat '"%DATA_VENV%\\Scripts\\python.exe" checks.py sample'
                }
            }
            post {
                success {
                    archiveArtifacts artifacts: 'backend/data/us/sample/VALIDATION.md,backend/data/us/sample/STORY.md', fingerprint: true
                }
            }
        }

        stage('Validate Training Data') {
            steps {
                dir('backend\\django_backend') {
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py mlops_ci_check --phase data'
                }
            }
        }

        stage('Bundled Data Shift Diagnostic') {
            steps {
                dir('backend\\django_backend') {
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py mlops_ci_check --phase drift'
                }
            }
        }

        stage('Train ML Models') {
            steps {
                dir('backend\\django_backend') {
                    // Interim: trains on the original US-dollar files in backend/data/ until the
                    // models move to Lumora features (docs/US_MIGRATION_PLAN.md, Phase 3).
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py train_project_models'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py mlops_ci_check --phase explainability'
                }
            }
        }

        stage('Train US Models') {
            steps {
                dir('backend') {
                    // The fraud and repair-cost models the app uses for claims filed in it, trained on the
                    // Lumora book generated above and installed for the quality gates (--promote).
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" ml\\lumora\\train_fraud_model.py --data data\\us\\sample --out ml\\lumora\\runs\\ci_fraud --promote'
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" ml\\lumora\\train_repair_cost_model.py --data data\\us\\sample --out ml\\lumora\\runs\\ci_repair_cost --promote'
                }
            }
        }

        stage('Model Quality Gates and Manifest') {
            steps {
                dir('backend\\django_backend') {
                    bat '"%BACKEND_VENV%\\Scripts\\python.exe" manage.py mlops_ci_check --phase quality'
                }
            }
            post {
                always {
                    archiveArtifacts artifacts: 'backend/ml/models/*.joblib,backend/ml/models/*.json,backend/ml/models/*.txt,backend/ml/models/fraud_oracle_evaluation.png', allowEmptyArchive: true, fingerprint: true
                }
            }
        }

        stage('Package Versioned Release') {
            steps {
                // The packager exports committed backend files and explicitly adds this build's
                // frontend output, trained models, dependency records, and release manifest.
                bat '"%BACKEND_VENV%\\Scripts\\python.exe" scripts\\package_release.py'
            }
            post {
                success {
                    archiveArtifacts artifacts: 'release-artifacts/*.zip,release-artifacts/*.sha256', fingerprint: true
                }
            }
        }

        stage('Build Immutable Container') {
            when {
                expression { params.DEPLOY && (env.BRANCH_NAME == 'main' || env.GIT_BRANCH == 'origin/main') }
            }
            steps {
                script {
                    env.RELEASE_BUNDLE = bat(returnStdout: true, script: '@powershell.exe -NoProfile -NonInteractive -Command "(Get-ChildItem release-artifacts\\*.zip | Select-Object -First 1 -ExpandProperty FullName)"').trim()
                }
                withCredentials([usernamePassword(credentialsId: 'ghcr-push-token', usernameVariable: 'GHCR_USERNAME', passwordVariable: 'GHCR_TOKEN')]) {
                    bat 'python scripts\\cd_pipeline.py build-image --bundle "%RELEASE_BUNDLE%" --image "%GHCR_IMAGE%" --output release-image.txt'
                }
                script {
                    env.RELEASE_IMAGE = readFile('release-image.txt').trim()
                }
                archiveArtifacts artifacts: 'release-image.txt', fingerprint: true
            }
        }

        stage('Deploy to Staging') {
            when {
                expression { params.DEPLOY && (env.BRANCH_NAME == 'main' || env.GIT_BRANCH == 'origin/main') && !params.BOOTSTRAP_ONLY }
            }
            steps {
                withCredentials([
                    string(credentialsId: 'render-api-token', variable: 'RENDER_API_TOKEN'),
                    string(credentialsId: 'render-staging-service-id', variable: 'RENDER_STAGING_SERVICE_ID'),
                    string(credentialsId: 'staging-api-base-url', variable: 'VITE_STAGING_API_BASE_URL'),
                    usernamePassword(credentialsId: 'staging-smoke-account', usernameVariable: 'SMOKE_EMAIL', passwordVariable: 'SMOKE_PASSWORD'),
                    string(credentialsId: 'vercel-token', variable: 'VERCEL_TOKEN'),
                    string(credentialsId: 'vercel-bypass-secret', variable: 'VERCEL_BYPASS_SECRET')
                ]) {
                    script {
                        if (!env.RENDER_STAGING_SERVICE_ID) error('Jenkins credential render-staging-service-id is empty.')
                    }
                    bat 'python scripts\\cd_pipeline.py deploy-render --name staging --service-id "%RENDER_STAGING_SERVICE_ID%" --image-url "%RELEASE_IMAGE%" --state release-deployment-state.json'
                    script { env.STAGING_MIGRATION_STATUS = 'container migrations and database readiness passed' }
                    script {
                        bat 'powershell.exe -NoProfile -NonInteractive -Command "$a=Get-ChildItem release-artifacts\\*.zip | Select-Object -First 1; Expand-Archive -LiteralPath $a.FullName -DestinationPath release-package -Force"'
                        dir('release-package\\frontend') {
                            bat 'npx --yes vercel@%VERCEL_CLI% link --yes --project=%VERCEL_PROJECT_ID% --scope=%VERCEL_ORG_ID% --token=%VERCEL_TOKEN%'
                            def output = bat(returnStdout: true, script: '@npx --yes vercel@%VERCEL_CLI% deploy --prebuilt --token=%VERCEL_TOKEN%')
                            def matcher = output =~ /https:\/\/[A-Za-z0-9.-]+\.vercel\.app/
                            if (!matcher.find()) error('Vercel did not return a staging deployment URL.')
                            env.VERCEL_PREVIEW_URL = matcher.group(0)
                        }
                    }
                    bat 'python scripts\\post_deploy_smoke.py "%VITE_STAGING_API_BASE_URL%" "%VERCEL_PREVIEW_URL%"'
                }
            }
        }

        stage('Approve Production Release') {
            when {
                expression { params.DEPLOY && (env.BRANCH_NAME == 'main' || env.GIT_BRANCH == 'origin/main') && !params.BOOTSTRAP_ONLY }
            }
            steps {
                input message: "Staging passed for ${env.GIT_COMMIT?.take(12)}. Promote this exact release to production?", ok: 'Deploy production'
            }
        }

        stage('Deploy and Verify Production') {
            when {
                expression { params.DEPLOY && (env.BRANCH_NAME == 'main' || env.GIT_BRANCH == 'origin/main') && !params.BOOTSTRAP_ONLY }
            }
            steps {
                withCredentials([
                    string(credentialsId: 'render-api-token', variable: 'RENDER_API_TOKEN'),
                    string(credentialsId: 'render-production-service-id', variable: 'RENDER_PRODUCTION_SERVICE_ID'),
                    string(credentialsId: 'production-api-base-url', variable: 'VITE_PRODUCTION_API_BASE_URL'),
                    string(credentialsId: 'vercel-production-host', variable: 'VITE_PRODUCTION_FRONTEND_HOST'),
                    usernamePassword(credentialsId: 'production-smoke-account', usernameVariable: 'SMOKE_EMAIL', passwordVariable: 'SMOKE_PASSWORD'),
                    string(credentialsId: 'vercel-token', variable: 'VERCEL_TOKEN'),
                    string(credentialsId: 'vercel-bypass-secret', variable: 'VERCEL_BYPASS_SECRET')
                ]) {
                    script {
                        if (!env.RENDER_PRODUCTION_SERVICE_ID) error('Jenkins credential render-production-service-id is empty.')
                    }
                    script {
                        try {
                            bat 'python scripts\\cd_pipeline.py deploy-render --name production --service-id "%RENDER_PRODUCTION_SERVICE_ID%" --image-url "%RELEASE_IMAGE%" --state release-deployment-state.json'
                            env.PRODUCTION_MIGRATION_STATUS = 'container migrations and database readiness passed'
                            dir('release-package\\frontend') {
                                def output = bat(returnStdout: true, script: '@npx --yes vercel@%VERCEL_CLI% deploy --prebuilt --prod --skip-domain --token=%VERCEL_TOKEN%')
                                def matcher = output =~ /https:\/\/[A-Za-z0-9.-]+\.vercel\.app/
                                if (!matcher.find()) error('Vercel did not return a staged production deployment URL.')
                                env.VERCEL_PRODUCTION_STAGED_URL = matcher.group(0)
                                withEnv(["SMOKE_ORIGIN=https://${env.VITE_PRODUCTION_FRONTEND_HOST}"]) {
                                    bat "python ..\\..\\scripts\\post_deploy_smoke.py \"%VITE_PRODUCTION_API_BASE_URL%\" \"${env.VERCEL_PRODUCTION_STAGED_URL}\""
                                }
                                writeFile file: 'production-vercel-promoted.txt', text: env.VERCEL_PRODUCTION_STAGED_URL
                                bat "npx --yes vercel@%VERCEL_CLI% promote \"${env.VERCEL_PRODUCTION_STAGED_URL}\" --yes --token=%VERCEL_TOKEN%"
                            }
                            bat 'python scripts\\post_deploy_smoke.py "%VITE_PRODUCTION_API_BASE_URL%" "https://%VITE_PRODUCTION_FRONTEND_HOST%"'
                            bat 'python scripts\\monitor_release.py "%VITE_PRODUCTION_API_BASE_URL%" "https://%VITE_PRODUCTION_FRONTEND_HOST%"'
                        } catch (err) {
                            echo "Production verification failed; rolling back the previous Render and Vercel releases."
                            try {
                                bat 'python scripts\\cd_pipeline.py rollback-render --name production --state release-deployment-state.json'
                            } catch (rollbackErr) {
                                echo "Render rollback request failed: ${rollbackErr}"
                            }
                            if (fileExists('release-package/frontend/production-vercel-promoted.txt')) {
                                dir('release-package\\frontend') {
                                    try {
                                        bat 'npx --yes vercel@%VERCEL_CLI% rollback --token=%VERCEL_TOKEN%'
                                    } catch (rollbackErr) {
                                        echo "Vercel rollback request failed: ${rollbackErr}"
                                    }
                                }
                            }
                            throw err
                        }
                    }
                }
            }
        }
    }

    post {
        always {
            script {
                def renderState = fileExists('release-deployment-state.json') ? new groovy.json.JsonSlurperClassic().parseText(readFile('release-deployment-state.json')) : [:]
                def record = [
                    release: env.RELEASE_BUNDLE,
                    git_commit: env.GIT_COMMIT,
                    build_number: env.BUILD_NUMBER,
                    image_digest: env.RELEASE_IMAGE,
                    staging_frontend_url: env.VERCEL_PREVIEW_URL,
                    production_frontend_url: env.VERCEL_PRODUCTION_STAGED_URL,
                    staging_migration_status: env.STAGING_MIGRATION_STATUS ?: 'not deployed',
                    production_migration_status: env.PRODUCTION_MIGRATION_STATUS ?: 'not deployed',
                    render_deployments: renderState,
                    deployment_result: currentBuild.currentResult,
                    build_url: env.BUILD_URL
                ]
                writeFile file: 'release-deployment-record.json', text: groovy.json.JsonOutput.prettyPrint(groovy.json.JsonOutput.toJson(record))
                archiveArtifacts artifacts: 'release-artifacts/*.zip,release-artifacts/*.sha256,release-image.txt,release-deployment-state.json,release-deployment-record.json', allowEmptyArchive: true, fingerprint: true
            }
        }
    }
}
