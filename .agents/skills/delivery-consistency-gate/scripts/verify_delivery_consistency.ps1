param(
    [string]$ProjectRoot = '.',
    [Alias('AppUrl')]
    [string[]]$FrontendUrl = @('http://localhost:8080'),
    [string]$DesignUrl = 'http://localhost:60152',
    [string]$BackendUrl = 'http://localhost:18000',
    [Alias('FrontendContainer')]
    [string]$ContainerName = 'rag_frontend'
)

$ErrorActionPreference = 'Stop'

function Get-BodyHash([string]$Body) {
    $bytes = [Text.Encoding]::UTF8.GetBytes($Body)
    $stream = [IO.MemoryStream]::new($bytes)
    try { return (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash }
    finally { $stream.Dispose() }
}

function Get-HttpSnapshot([string]$Url) {
    $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 20
    [pscustomobject]@{
        Url = $Url
        Status = [int]$response.StatusCode
        Hash = Get-BodyHash $response.Content
        Bytes = [Text.Encoding]::UTF8.GetByteCount($response.Content)
    }
}

function Get-AssetEntrypoint([string]$Body) {
    $match = [regex]::Match($Body, '/assets/index-[^"'']+\.js')
    if ($match.Success) { return $match.Value }
    return $null
}

$resolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$previousErrorActionPreference = $ErrorActionPreference
try {
    # Native Git warnings are expected when the sandbox cannot read user-level excludes.
    $ErrorActionPreference = 'SilentlyContinue'
    $revisionOutput = @(& git -C $resolvedProjectRoot -c 'core.excludesFile=' rev-parse HEAD 2>$null)
    $revisionExitCode = $LASTEXITCODE
    $revision = (($revisionOutput | Select-Object -First 1) -as [string]).Trim()
    if ($revisionExitCode -ne 0 -or -not $revision) { throw 'Unable to resolve the Git revision.' }
    $dirty = @(& git -C $resolvedProjectRoot -c 'core.excludesFile=' status --short 2>$null)
    $statusExitCode = $LASTEXITCODE
    if ($statusExitCode -ne 0) { throw 'Unable to inspect the Git worktree.' }
} finally {
    $ErrorActionPreference = $previousErrorActionPreference
}
$snapshots = @($FrontendUrl | ForEach-Object { Get-HttpSnapshot $_ })
$backend = Get-HttpSnapshot "$BackendUrl/health"
$proxySnapshots = @($FrontendUrl | ForEach-Object { Get-HttpSnapshot "$($_.TrimEnd('/'))/api/health" })
$entrypoints = @($FrontendUrl | ForEach-Object {
    $response = Invoke-WebRequest -UseBasicParsing -Uri $_ -TimeoutSec 20
    Get-AssetEntrypoint $response.Content
})
$design = if ($DesignUrl) { Get-HttpSnapshot $DesignUrl } else { $null }

if (($snapshots | Where-Object Status -ne 200).Count -gt 0) {
    throw 'One or more frontend URLs did not return HTTP 200.'
}
if (($snapshots | Select-Object -ExpandProperty Hash -Unique).Count -ne 1) {
    throw 'Equivalent frontend URLs serve different response bodies.'
}
if ($backend.Status -ne 200) {
    throw "Backend health check returned HTTP $($backend.Status)."
}
if (($proxySnapshots | Where-Object Status -ne 200).Count -gt 0) {
    throw 'One or more frontend API proxies did not return HTTP 200.'
}
if (($proxySnapshots | Select-Object -ExpandProperty Hash -Unique).Count -ne 1 -or $proxySnapshots[0].Hash -ne $backend.Hash) {
    throw 'A frontend API proxy does not reach the checked backend.'
}
if ($entrypoints.Count -eq 0 -or ($entrypoints | Where-Object { -not $_ }).Count -gt 0) {
    throw 'One or more frontend URLs do not expose a built JavaScript entrypoint.'
}
if (($entrypoints | Select-Object -Unique).Count -ne 1) {
    throw 'Equivalent frontend URLs reference different JavaScript entrypoints.'
}
if ($design -and $design.Status -ne 200) {
    throw "Design preview returned HTTP $($design.Status)."
}

$container = $null
$containerInspectionError = $null
if (Get-Command docker -ErrorAction SilentlyContinue) {
    $previousErrorActionPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $containerImage = ((& docker inspect $ContainerName --format '{{.Image}}' 2>$null) -as [string]).Trim()
        $inspectExitCode = $LASTEXITCODE
        $containerCreated = ((& docker inspect $ContainerName --format '{{.Created}}' 2>$null) -as [string]).Trim()
        $inspectExitCode = [Math]::Max($inspectExitCode, $LASTEXITCODE)
        if ($inspectExitCode -eq 0 -and $containerImage -and $containerCreated) {
            $container = [pscustomobject]@{
                Name = "/$ContainerName"
                Image = $containerImage
                Created = $containerCreated
            }
        } else {
            $containerInspectionError = "exit=$inspectExitCode image='$containerImage' created='$containerCreated'"
        }
    } catch {
        $container = $null
        $containerInspectionError = $_.Exception.Message
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
}
if ((Get-Command docker -ErrorAction SilentlyContinue) -and -not $container) {
    throw "Unable to inspect frontend container '$ContainerName': $containerInspectionError"
}

[pscustomobject]@{
    GitRevision = $revision
    DirtyPathCount = $dirty.Count
    FrontendUrls = ($snapshots | ForEach-Object { "$($_.Url) [$($_.Status), $($_.Bytes) bytes, $($_.Hash)]" }) -join '; '
    AssetEntrypoint = $entrypoints[0]
    BackendHealth = "$($backend.Status) [$($backend.Hash)]"
    FrontendApiProxy = ($proxySnapshots | ForEach-Object { "$($_.Url) [$($_.Status), $($_.Hash)]" }) -join '; '
    DesignPreview = if ($design) { "$($design.Url) [$($design.Status), $($design.Bytes) bytes, $($design.Hash)]" } else { 'not configured' }
    Container = if ($container) { "$($container.Name) image=$($container.Image) created=$($container.Created)" } else { 'not inspected' }
    Result = 'PASS'
} | Format-List
