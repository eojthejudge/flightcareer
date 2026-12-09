param(
    [Parameter(Mandatory = $true)]
    [string]$SdkPath,

    [Parameter(Mandatory = $true)]
    [string]$OutputPath
)

$ErrorActionPreference = 'Stop'

$sdkRoot = (Resolve-Path -LiteralPath $SdkPath).Path
$managedDll = Join-Path $sdkRoot 'SimConnect SDK\lib\managed\Microsoft.FlightSimulator.SimConnect.dll'
$nativeDll = Join-Path $sdkRoot 'SimConnect SDK\lib\SimConnect.dll'
$versionFile = Join-Path $sdkRoot 'version.txt'
foreach ($file in @($managedDll, $nativeDll, $versionFile)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        throw "Required MSFS SDK file not found: $file"
    }
}

if (-not [System.IO.Path]::IsPathRooted($OutputPath)) {
    $OutputPath = Join-Path (Get-Location).Path $OutputPath
}
$destination = [System.IO.Path]::GetFullPath($OutputPath)
if ([System.IO.Path]::GetExtension($destination) -ne '.zip') {
    throw 'OutputPath must be a .zip file.'
}
$outputDirectory = [System.IO.Path]::GetDirectoryName($destination)
if (-not (Test-Path -LiteralPath $outputDirectory -PathType Container)) {
    throw 'The output directory must already exist.'
}

$scratch = Join-Path ([System.IO.Path]::GetTempPath()) ("FlightCareer-package-" + [guid]::NewGuid())
$sourceDir = Join-Path $scratch 'source'
$buildDir = Join-Path $scratch 'build'
$packageDir = Join-Path $scratch 'package'
try {
    New-Item -ItemType Directory -Path $sourceDir, $buildDir, $packageDir | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'client') -Force |
        Where-Object { $_.Name -notin @('bin', 'obj') } |
        Copy-Item -Destination $sourceDir -Recurse
    $project = Join-Path $sourceDir 'FlightCareer.TelemetryPoc.csproj'
    & dotnet build $project --configuration Release --output $buildDir "-p:MSFS_SDK_PATH=$sdkRoot"
    if ($LASTEXITCODE -ne 0) {
        throw "Client build failed with exit code $LASTEXITCODE."
    }

    $executable = Join-Path $buildDir 'FlightCareer.TelemetryPoc.exe'
    $clientVersion = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($executable).ProductVersion
    if ($clientVersion -notmatch '^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$') {
        throw "Invalid client version in executable: $clientVersion"
    }
    $name = [System.IO.Path]::GetFileNameWithoutExtension($destination)
    $destination = Join-Path $outputDirectory "$name-$clientVersion.zip"
    if (Test-Path -LiteralPath $destination) {
        throw "Output already exists: $destination"
    }
    $releaseNotes = Join-Path $PSScriptRoot 'CHANGELOG.md'
    $releaseHeading = '(?m)^## ' + [regex]::Escape($clientVersion) + '\s*$'
    if ((Get-Content -LiteralPath $releaseNotes -Raw) -notmatch $releaseHeading) {
        throw "Release notes do not contain a heading for client version $clientVersion."
    }

    foreach ($name in @('FlightCareer.TelemetryPoc.exe', 'FlightCareer.TelemetryPoc.exe.config')) {
        Copy-Item -LiteralPath (Join-Path $buildDir $name) -Destination $packageDir
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'client-release-readme.txt') -Destination (Join-Path $packageDir 'README.txt')
    Copy-Item -LiteralPath $releaseNotes -Destination $packageDir
    $version = (Get-Content -LiteralPath $versionFile -Raw).Trim()
    if ([string]::IsNullOrWhiteSpace($version)) {
        throw "SDK version file is empty: $versionFile"
    }
    Set-Content -LiteralPath (Join-Path $packageDir 'SDK-VERSION.txt') -Value $version -Encoding ASCII
    $files = Get-ChildItem -LiteralPath $packageDir -File | ForEach-Object { $_.FullName }
    Compress-Archive -LiteralPath $files -DestinationPath $destination
    Write-Output "Created $destination"
}
finally {
    if (Test-Path -LiteralPath $scratch) {
        Remove-Item -LiteralPath $scratch -Recurse -Force
    }
}
