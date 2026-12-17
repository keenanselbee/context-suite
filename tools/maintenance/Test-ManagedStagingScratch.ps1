[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repository = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$testRoot = Join-Path $repository ('.codex-temp\managed-staging-guard-' + [guid]::NewGuid().ToString('N'))

function dotnet {
    $buildRoot = $args[-1].Split('=', 2)[1]
    $nested = Join-Path $buildRoot 'obj\ContextSuite.Application'
    New-Item -ItemType Directory -Path $nested | Out-Null
    Set-Content -LiteralPath (Join-Path $nested 'intermediate.txt') -Value 'compiler intermediate'
    foreach ($project in 'ContextSuite.Application', 'ContextSuite.Worker') {
        $binary = Join-Path $buildRoot "bin\$project\Debug\net10.0-windows"
        New-Item -ItemType Directory -Path $binary | Out-Null
        Set-Content -LiteralPath (Join-Path $binary "$project.dll") -Value 'mock assembly'
        Set-Content -LiteralPath (Join-Path $binary "$project.deps.json") -Value '{"libraries":{}}'
    }
    if ($global:ManagedStagingMockScenario -eq 'linked') {
        New-Item -ItemType Junction -Path (Join-Path $nested 'linked') -Target $global:ManagedStagingMockShared | Out-Null
    }
    $global:LASTEXITCODE = if ($global:ManagedStagingMockScenario -eq 'build-failure') { 1 } else { 0 }
}

function Get-Command {
    param([string] $Name, [string] $CommandType)
    if ($Name -ne 'dotnet' -or $CommandType -ne 'Application') { throw 'Unexpected command lookup in staging fixture.' }
    [pscustomobject]@{ Source = (Join-Path $global:ManagedStagingMockRoot 'dotnet.exe') }
}

function Assert-Check {
    param([bool] $Condition, [string] $Name)
    if (-not $Condition) { throw "FAILED: $Name" }
    Write-Output "PASS: $Name"
}

try {
    foreach ($scenario in 'success', 'build-failure', 'receipt-failure', 'linked', 'development') {
        $root = Join-Path $testRoot $scenario
        $tools = Join-Path $root 'tools'
        $shared = Join-Path $root 'artifacts\managed'
        $global:ManagedStagingMockScenario = $scenario
        $global:ManagedStagingMockRoot = $root
        $global:ManagedStagingMockShared = $shared
        New-Item -ItemType Directory -Path $tools, $shared, (Join-Path $root 'assets') | Out-Null
        $sentinel = Join-Path $shared 'keep.txt'
        Set-Content -LiteralPath $sentinel -Value 'shared development data'
        foreach ($name in 'LICENSE.txt', 'ThirdPartyNotices.txt', 'LICENSE.md', 'assets\THIRD-PARTY-NOTICES.txt') {
            Set-Content -LiteralPath (Join-Path $root $name) -Value 'mock notice'
        }
        Copy-Item -LiteralPath (Join-Path $repository 'tools\Build-Production.ps1') -Destination $tools
        foreach ($scriptPath in 'curated-engine\Test-ProductionEngine.ps1', 'dds-engine\Test-DdsEngine.ps1',
            'png-engine\Test-PngEngine.ps1', 'palette-engine\Test-PaletteEngine.ps1', 'release\Write-NoticeIndex.ps1',
            'curated-engine\Test-ProductionPayload.ps1') {
            $destination = Join-Path $tools $scriptPath
            New-Item -ItemType Directory -Path (Split-Path $destination -Parent) -Force | Out-Null
            Set-Content -LiteralPath $destination -Value ''
        }
        @'
param([string] $Payload)
if ($Payload -and $global:ManagedStagingMockScenario -eq 'receipt-failure') {
    $mockReceipt = Join-Path (Split-Path $PSScriptRoot -Parent) 'artifacts\production-version-receipts\1.0.0.json'
    Remove-Item -LiteralPath $mockReceipt
    New-Item -ItemType Directory -Path $mockReceipt | Out-Null
}
'1.0.0'
'@ | Set-Content -LiteralPath (Join-Path $tools 'Test-ProductVersion.ps1')

        $id = if ($scenario -eq 'development') { [guid]::Empty } else { [guid]::NewGuid() }
        $receipt = Join-Path $root 'artifacts\production-version-receipts\1.0.0.json'
        $obj = if ($scenario -eq 'development') { Join-Path $shared 'obj' }
            else { Join-Path $root ('.codex-temp\managed-staging-' + $id.ToString('N') + '\obj') }
        $failed = $false
        $warnings = @()
        try { & (Join-Path $tools 'Build-Production.ps1') -SkipShell -StagingId $id -WarningVariable warnings | Out-Null }
        catch {
            if ($scenario -notin 'build-failure', 'receipt-failure') { throw }
            $failed = $true
        }
        Assert-Check ((Get-Content -LiteralPath $sentinel) -eq 'shared development data') "$scenario keeps shared development data"
        if ($scenario -in 'build-failure', 'receipt-failure') {
            Assert-Check ($failed -and (Test-Path -LiteralPath $obj)) "$scenario retains compiler intermediates"
            if ($scenario -eq 'build-failure') {
                $reserved = Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json
                Assert-Check ($reserved.state -eq 'reserved') 'compiler failure retains the version reservation'
            }
        } elseif ($scenario -eq 'development') {
            Assert-Check ((Test-Path -LiteralPath $obj) -and -not (Test-Path -LiteralPath $receipt)) 'development keeps its incremental cache'
        } else {
            $verified = Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json
            $inventory = Join-Path $verified.payload 'payload-inventory.json'
            Assert-Check ($verified.state -eq 'verified' -and
                $verified.inventorySha256 -eq (Get-FileHash -LiteralPath $inventory).Hash) "$scenario preserves the verified payload and inventory receipt"
            Assert-Check (Test-Path -LiteralPath (Join-Path (Split-Path $obj -Parent) 'bin')) "$scenario preserves candidate binaries"
            if ($scenario -eq 'linked') {
                $link = Join-Path $obj 'ContextSuite.Application\linked'
                Assert-Check ((Test-Path -LiteralPath $link) -and "$warnings" -match 'Refusing linked staging intermediate') 'linked obj tree is retained and reported'
                (Get-Item -LiteralPath $link -Force).Delete()
            } else {
                Assert-Check (-not (Test-Path -LiteralPath $obj)) 'verified staging removes its compiler intermediates'
            }
        }
    }
    if ([IO.Path]::GetDirectoryName($testRoot) -ne (Join-Path $repository '.codex-temp') -or
        [IO.Path]::GetFileName($testRoot) -notmatch '^managed-staging-guard-[0-9a-f]{32}$') {
        throw "Refusing guard fixture cleanup: $testRoot"
    }
    Remove-Item -LiteralPath $testRoot -Recurse -Force -ErrorAction Stop
} catch {
    Write-Warning "Managed staging guard fixtures retained at $testRoot"
    throw
} finally {
    $global:ManagedStagingMockScenario = $null
    $global:ManagedStagingMockRoot = $null
    $global:ManagedStagingMockShared = $null
}
