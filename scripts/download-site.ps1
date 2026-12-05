# One entry point for the standalone React download site. Never starts the local desktop API.
$ErrorActionPreference = 'Stop'
$SiteRoot = Join-Path (Split-Path -Parent $PSScriptRoot) 'website'
Push-Location $SiteRoot
try {
    if (-not (Test-Path -LiteralPath (Join-Path $SiteRoot 'node_modules'))) {
        npm ci
        if ($LASTEXITCODE -ne 0) { throw 'Website dependency installation failed.' }
    }
    npm run dev
    if ($LASTEXITCODE -ne 0) { throw 'Website development server failed.' }
} finally { Pop-Location }
