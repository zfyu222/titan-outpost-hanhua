param(
    [Parameter(Mandatory)]
    [string] $Staging
)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$workspace = Split-Path (Split-Path $project)
$cecil = Join-Path $workspace 'Tools/BepInEx/BepInEx.Core/bin/Release/netstandard2.0/Mono.Cecil.dll'
Add-Type -Path $cecil
. (Join-Path $project 'repack_managed_aliases.ps1')
$sourceDirectory = Join-Path $project 'Game/TitanOutpost_Data/Managed'
$stagingRoot = (Resolve-Path -LiteralPath $Staging).Path
$workRoot = (Resolve-Path -LiteralPath (Join-Path $project 'Work')).Path
if (-not $stagingRoot.StartsWith($workRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Stage the assembly below the project Work directory'
}
$rows = @(Get-Content -LiteralPath (Join-Path $stagingRoot 'managed-plan.json') -Raw -Encoding utf8 | ConvertFrom-Json)
$aliases = Get-Content -LiteralPath (Join-Path $stagingRoot 'display-aliases.json') -Raw -Encoding utf8 | ConvertFrom-Json
$groups = @{}
foreach ($row in $rows) {
    if ($row.resource -cnotmatch '^(Assembly-CSharp\.dll|Assembly-UnityScript\.dll)#([0-9A-F]{8})/IL_([0-9A-F]{4,8})$') {
        throw "Invalid managed locator: $($row.resource)"
    }
    $assemblyName = $Matches[1]
    if (-not $groups.ContainsKey($assemblyName)) {
        $groups[$assemblyName] = [System.Collections.Generic.List[object]]::new()
    }
    $groups[$assemblyName].Add([pscustomobject]@{
        token = [Convert]::ToInt32($Matches[2], 16)
        offset = [Convert]::ToInt32($Matches[3], 16)
        source = [string]$row.source
        target = [string]$row.target
    })
}

$patched = @{}
$aliasCounts = @{}
$resolver = [Mono.Cecil.DefaultAssemblyResolver]::new()
$resolver.AddSearchDirectory($sourceDirectory)
$reader = [Mono.Cecil.ReaderParameters]::new()
$reader.AssemblyResolver = $resolver
$outputDirectory = Join-Path $stagingRoot 'TitanOutpost_Data/Managed'
$fingerprints = @{}
try {
    foreach ($assemblyName in ($groups.Keys | Sort-Object)) {
        $source = Join-Path $sourceDirectory $assemblyName
        $originalHash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant()
        $expected = [System.Collections.Generic.List[object]]::new()
        $assembly = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($source, $reader)
        try {
            $seen = [System.Collections.Generic.HashSet[string]]::new()
            foreach ($row in $groups[$assemblyName]) {
                if (-not $seen.Add("$($row.token)/$($row.offset)") -or [string]::IsNullOrWhiteSpace($row.target)) {
                    throw "Duplicate locator or blank translation in $assemblyName"
                }
                $method = $assembly.MainModule.LookupToken($row.token)
                if ($null -eq $method -or -not $method.HasBody) { throw 'Missing method in assembly' }
                $instructions = $method.Body.Instructions
                $index = 0
                while ($index -lt $instructions.Count -and $instructions[$index].Offset -ne $row.offset) { $index++ }
                if ($index -eq $instructions.Count -or
                    $instructions[$index].OpCode.Code -ne [Mono.Cecil.Cil.Code]::Ldstr -or
                    $instructions[$index].Operand -cne $row.source) {
                    throw "Source mismatch in $assemblyName at $($row.token)/$($row.offset)"
                }
                $instructions[$index].Operand = $row.target
                $expected.Add([pscustomobject]@{
                    token = $row.token; instructions = $instructions; instruction = $instructions[$index]
                    index = $index; value = $row.target
                })
            }
            if ($assemblyName -ceq 'Assembly-CSharp.dll') {
                $aliasCounts = Add-DisplayNames $assembly.MainModule $aliases
                foreach ($entry in $expected) {
                    $entry.index = $entry.instructions.IndexOf($entry.instruction)
                }
            }
            [IO.Directory]::CreateDirectory($outputDirectory) | Out-Null
            $target = Join-Path $outputDirectory $assemblyName
            if (Test-Path -LiteralPath $target) { throw "Staged file already exists: $target" }
            $assembly.Write($target)
        } finally {
            $assembly.Dispose()
        }
        $reopened = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($target, $reader)
        try {
            foreach ($entry in $expected) {
                $inst = $reopened.MainModule.LookupToken($entry.token).Body.Instructions[$entry.index]
                if ($inst.OpCode.Code -ne [Mono.Cecil.Cil.Code]::Ldstr -or $inst.Operand -cne $entry.value) {
                    throw "Staged value differs in $assemblyName at method $($entry.token)"
                }
            }
        } finally {
            $reopened.Dispose()
        }
        $patched[$assemblyName] = $expected.Count
        if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant() -ne $originalHash) {
            throw "Installed assembly changed while building: $assemblyName"
        }
        $fingerprints[$assemblyName] = @{ original = $originalHash; staged = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() }
    }
} finally {
    $resolver.Dispose()
}
$report = @{ assemblies = $patched; fingerprints = $fingerprints; displayNameHooks = $aliasCounts }
$report | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $stagingRoot 'managed-text-report.json') -Encoding utf8
$report | ConvertTo-Json
