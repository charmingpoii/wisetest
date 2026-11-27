param([string]$BaseUrl = 'http://localhost:8080')
$ErrorActionPreference = 'Stop'
$postmanCommand = Get-Command postman -ErrorAction SilentlyContinue
if ($postmanCommand) {
    $postmanExecutable = $postmanCommand.Source
} else {
    $postmanExecutable = Join-Path $env:APPDATA 'npm/postman.cmd'
    if (-not (Test-Path -LiteralPath $postmanExecutable)) {
        throw 'Postman CLI is missing. Install with npm install -g postman-cli.'
    }
}
$collection = Join-Path $PSScriptRoot '../postman/collections/platform-smoke.postman_collection.json'
& $postmanExecutable collection run $collection --env-var "base_url=$BaseUrl" --timeout 30000 --timeout-request 5000 --color off
exit $LASTEXITCODE
