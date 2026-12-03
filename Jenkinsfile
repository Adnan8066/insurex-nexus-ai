pipeline {
    agent any

    environment {
        PYTHONHASHSEED = '42'
        // Settings fail closed (DEBUG off by default); CI runs tests with development settings.
        DEBUG = 'True'
        OMP_NUM_THREADS = '1'
        MKL_NUM_THREADS = '1'
        OPENBLAS_NUM_THREADS = '1'
    }

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timestamps()
        timeout(time: 120, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '10'))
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
                            checkout scm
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
 
        stage('Backend Checks') {
            steps {
                dir('backend\\django_backend') {
                    // The Jenkins Windows agent must expose Python 3.12 as `python` on PATH;
                    // the Python Launcher (`py`) is not installed on every agent.
                    bat 'python -c "import sys; print(sys.version); sys.exit(sys.version_info[:2] != (3, 12))"'
                    bat 'python -m venv .venv'
                    bat '.venv\\Scripts\\python.exe -m pip install --upgrade pip'
                    bat '.venv\\Scripts\\python.exe -m pip install -r requirements.txt'
                    bat '.venv\\Scripts\\python.exe -m pip install pip-audit'
                    bat '.venv\\Scripts\\python.exe -m pip freeze > ..\\ml\\models\\python_environment.txt'
                    bat '.venv\\Scripts\\python.exe -m ruff check apps common config'
                    bat '.venv\\Scripts\\pip-audit.exe -r requirements.txt'
                    bat '.venv\\Scripts\\python.exe manage.py check'
                    bat '.venv\\Scripts\\python.exe manage.py spectacular --validate --file "%TEMP%\\insurex-openapi-schema.yml"'
                    withEnv(['DJANGO_SETTINGS_MODULE=config.settings']) {
                        bat '.venv\\Scripts\\coverage.exe run --source=apps -m pytest --junitxml=TEST-django.xml'
                    }
                    bat '.venv\\Scripts\\coverage.exe report -m --fail-under=0'
                    bat '.venv\\Scripts\\coverage.exe xml -o coverage.xml'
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
                    bat 'django_backend\\.venv\\Scripts\\python.exe -m pytest rl\\tests -q -p no:cacheprovider'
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
                    bat 'python -m venv .venv'
                    bat '.venv\\Scripts\\python.exe -m pip install --upgrade pip'
                    bat '.venv\\Scripts\\python.exe -m pip install -r requirements.txt'
                    bat '.venv\\Scripts\\python.exe -m motorsynth.generate config.yaml --terms 300000 --out sample'
                    bat '.venv\\Scripts\\python.exe checks.py sample'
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
                    bat '.venv\\Scripts\\python.exe manage.py mlops_ci_check --phase data'
                }
            }
        }

        stage('Bundled Data Shift Diagnostic') {
            steps {
                dir('backend\\django_backend') {
                    bat '.venv\\Scripts\\python.exe manage.py mlops_ci_check --phase drift'
                }
            }
        }

        stage('Train ML Models') {
            steps {
                dir('backend\\django_backend') {
                    // Interim: trains on the original US-dollar files in backend/data/ until the
                    // models move to Lumora features (docs/US_MIGRATION_PLAN.md, Phase 3).
                    bat '.venv\\Scripts\\python.exe manage.py train_project_models'
                    bat '.venv\\Scripts\\python.exe manage.py mlops_ci_check --phase explainability'
                }
            }
        }

        stage('Train US Models') {
            steps {
                dir('backend') {
                    // The fraud and repair-cost models the app uses for claims filed in it, trained on the
                    // Lumora book generated above and installed for the quality gates (--promote).
                    bat 'django_backend\\.venv\\Scripts\\python.exe ml\\lumora\\train_fraud_model.py --data data\\us\\sample --out ml\\lumora\\runs\\ci_fraud --promote'
                    bat 'django_backend\\.venv\\Scripts\\python.exe ml\\lumora\\train_repair_cost_model.py --data data\\us\\sample --out ml\\lumora\\runs\\ci_repair_cost --promote'
                }
            }
        }

        stage('Model Quality Gates and Manifest') {
            steps {
                dir('backend\\django_backend') {
                    bat '.venv\\Scripts\\python.exe manage.py mlops_ci_check --phase quality'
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
                bat 'backend\\django_backend\\.venv\\Scripts\\python.exe scripts\\package_release.py'
            }
            post {
                success {
                    archiveArtifacts artifacts: 'release-artifacts/*.zip', fingerprint: true
                }
            }
        }
    }
}
