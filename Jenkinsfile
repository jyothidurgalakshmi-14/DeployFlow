pipeline {
    agent any
    options {
        skipDefaultCheckout()
        disableConcurrentBuilds()
        timeout(time: 30, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }
    parameters {
        booleanParam(name: 'DEMO_FAILURE', defaultValue: false, description: 'Intentionally fail one test; verify deployment is blocked.')
    }
    triggers {
        githubPush()
        pollSCM('H/5 * * * *')
    }
    environment {
        CI_IMAGE = "deployflow-ci:${env.BUILD_NUMBER}"
        APP_IMAGE = "deployflow-sample:${env.BUILD_NUMBER}"
        DEPLOY_PORT = '8081'
    }
    stages {
        stage('Checkout') {
            steps {
                deleteDir()
                checkout scm
                sh 'git rev-parse HEAD'
            }
        }
        stage('Install dependencies') {
            steps {
                sh '''
                    set -eu
                    docker version
                    docker build --target test -t "$CI_IMAGE" .
                '''
            }
        }
        stage('Build application') {
            steps {
                sh 'docker run --rm "$CI_IMAGE" python -m compileall -q sample_app'
            }
        }
        stage('Automated tests') {
            steps {
                sh '''
                    set -eu
                    mkdir -p reports
                    NAME="deployflow-test-$BUILD_NUMBER"
                    # Explicitly selected demo file is not part of default pytest collection.
                    set +e
                    if [ "$DEMO_FAILURE" = "true" ]; then
                        docker run --name "$NAME" "$CI_IMAGE" python -m pytest -q tests/test_sample.py ci/demo_failure_test.py --junitxml=/tmp/junit.xml
                    else
                        docker run --name "$NAME" "$CI_IMAGE" python -m pytest -q tests/test_sample.py --junitxml=/tmp/junit.xml
                    fi
                    rc=$?
                    docker cp "$NAME:/tmp/junit.xml" reports/junit.xml
                    copy_rc=$?
                    docker rm -f "$NAME" >/dev/null 2>&1
                    set -e
                    if [ "$rc" -ne 0 ]; then
                        echo "FAILED: pytest blocked Docker packaging and deployment."
                        exit "$rc"
                    fi
                    if [ "$copy_rc" -ne 0 ]; then
                        echo "FAILED: JUnit report missing. Deployment blocked."
                        exit 1
                    fi
                '''
            }
            post {
                always {
                    junit testResults: 'reports/junit.xml', allowEmptyResults: true
                    archiveArtifacts artifacts: 'reports/junit.xml', allowEmptyArchive: true
                }
            }
        }
        stage('Docker image') {
            steps {
                sh 'docker build --target production -t "$APP_IMAGE" .'
            }
        }
        stage('Deploy container') {
            steps {
                sh 'sh ci/deploy.sh deploy "$BUILD_NUMBER" "$DEPLOY_PORT"'
            }
        }
        stage('Verify deployment') {
            steps {
                sh 'sh ci/deploy.sh verify "$BUILD_NUMBER" "$DEPLOY_PORT"'
                sh 'echo "Verified sample application: http://localhost:$DEPLOY_PORT/"'
            }
        }
    }
    post {
        success {
            echo 'All tests passed, container deployed, and HTTP health check verified.'
        }
        failure {
            echo 'Pipeline failed. Review the failed stage and logs. Test failure prevents Docker packaging/deployment.'
        }
        always {
            sh 'docker image rm "$CI_IMAGE" >/dev/null 2>&1 || true'
        }
    }
}
