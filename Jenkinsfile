pipeline {
    agent any
    options {
        skipDefaultCheckout()
        disableConcurrentBuilds()
    }
    environment { GREENSPEC_AGENT_WARMUP = 'false' }
    stages {
        stage('Checkout') {
            steps {
                deleteDir()
                checkout scm
            }
        }
        stage('Install dependencies') {
            steps { sh 'uv sync --frozen --python 3.13' }
        }
        stage('Python tests') {
            steps {
                sh 'uv run --no-sync pytest --ignore=tests/test_prepare.py --ignore=tests/test_release.py'
            }
        }
        stage('Prepare and verify data') {
            steps {
                sh 'uv run --no-sync python greenspec/data/prepare.py'
                sh 'uv run --no-sync pytest tests/test_prepare.py tests/test_release.py tests/test_engine.py'
            }
        }
        stage('Carbon budget') {
            steps { sh 'uv run --no-sync python -m greenspec check examples/spec.yaml --out reports/' }
            post {
                always { archiveArtifacts artifacts: 'reports/*', allowEmptyArchive: true }
            }
        }
        stage('Frontend build') {
            steps {
                dir('frontend') {
                    sh 'npm ci --no-audit --no-fund'
                    sh 'npm run build'
                }
            }
        }
        stage('Container builds') {
            steps { sh 'GREENSPEC_IMAGE_TAG="ci-$(git rev-parse --short=12 HEAD)" docker compose build api frontend' }
        }
    }
}
