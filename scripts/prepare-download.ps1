param(
    [Parameter(Mandatory=$true)][string]$Installer,
    [Parameter(Mandatory=$true)][string]$ExpectedPublisher
)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Version = (Get-Content -LiteralPath (Join-Path $ProjectRoot 'package.json') -Raw | ConvertFrom-Json).version
if ($Version -notmatch '^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?$') { throw 'Invalid application version.' }
$FileName = "Mavo_${Version}_x64-setup.exe"
$Artifact = Get-Item -LiteralPath $Installer
if ($Artifact.PSIsContainer -or $Artifact.Name -cne $FileName) { throw "Expected the x64 installer named $FileName." }
$Signature = Get-AuthenticodeSignature -LiteralPath $Artifact.FullName
if ($Signature.Status -ne 'Valid' -or -not $Signature.SignerCertificate -or -not $Signature.TimeStamperCertificate) {
    throw 'A valid, timestamped Windows signature is required. Nothing was published or enabled.'
}
if ([string]::IsNullOrWhiteSpace($ExpectedPublisher) -or $Signature.SignerCertificate.Subject -cne $ExpectedPublisher) { throw 'Installer publisher does not exactly match the expected certificate subject.' }
$Digest = (Get-FileHash -LiteralPath $Artifact.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
$Tag = "v$Version"
$Url = "https://github.com/himanshu2005-tech/mavo/releases/download/$Tag/$FileName"
# Only public GitHub metadata; no account token, signing key, or runtime secret enters the website.
$Release = Invoke-RestMethod -Uri "https://api.github.com/repos/himanshu2005-tech/mavo/releases/tags/$Tag" -Headers @{ Accept='application/vnd.github+json'; 'X-GitHub-Api-Version'='2022-11-28' }
if ($Release.draft -or $Release.tag_name -cne $Tag) { throw 'Publish the reviewed GitHub release first.' }
$Assets = @($Release.assets | Where-Object { $_.name -ceq $FileName -and $_.browser_download_url -ceq $Url })
if ($Assets.Count -ne 1 -or $Assets[0].size -ne $Artifact.Length -or $Assets[0].digest -cne "sha256:$Digest") {
    throw 'Published GitHub bytes do not match the signed local installer, or its SHA-256 metadata is unavailable.'
}
$Manifest = @{ version=$Version; asset=@{ tag=$Tag; fileName=$FileName; url=$Url; sha256=$Digest; sizeBytes=$Artifact.Length; signatureStatus='Valid'; publisher=$Signature.SignerCertificate.Subject } }
$Target = Join-Path $ProjectRoot 'website\src\release.json'
$Temp = "$Target.tmp"
[IO.File]::WriteAllText($Temp, ($Manifest | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding($false)))
Move-Item -LiteralPath $Temp -Destination $Target -Force
Write-Host 'Verified the published installer and wrote public release metadata only. Rebuild and deploy the website.'
