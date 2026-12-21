pipeline {
    agent { label 'windows-minikube' }

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.IMAGE_TAG = powershell(returnStdout: true, script: '(git rev-parse HEAD).Trim()').trim()
                }
            }
        }
        stage('Build') {
            steps {
                powershell './jenkins/ci.ps1 -Phase Build'
            }
        }
        stage('Test') {
            steps {
                powershell './jenkins/ci.ps1 -Phase Test'
            }
            post {
                always {
                    junit testResults: '**/target/surefire-reports/*.xml,jenkins/pytest-results.xml', allowEmptyResults: true
                }
            }
        }
        stage('Docker Build') {
            steps {
                powershell './jenkins/ci.ps1 -Phase Docker'
            }
        }
        stage('Deploy to Minikube') {
            when { anyOf { branch 'develop'; branch 'main' } }
            steps {
                withCredentials([file(credentialsId: 'vulnexus-env', variable: 'VULNEXUS_ENV_FILE')]) {
                    powershell '''
                        $target = if ($env:BRANCH_NAME -eq 'main') { 'stable' } else { 'dev' }
                        ./jenkins/ci.ps1 -Phase Deploy -Environment $target
                    '''
                }
            }
        }
        stage('Verify') {
            when { anyOf { branch 'develop'; branch 'main' } }
            steps {
                powershell '''
                    $target = if ($env:BRANCH_NAME -eq 'main') { 'stable' } else { 'dev' }
                    ./jenkins/ci.ps1 -Phase Verify -Environment $target
                '''
            }
        }
    }
}
