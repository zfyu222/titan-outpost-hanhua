param(
    [Parameter(Mandatory)] [string] $Source,
    [Parameter(Mandatory)] [string] $Destination
)
$ErrorActionPreference = 'Stop'
$workspace = Split-Path (Split-Path $PSScriptRoot)
Add-Type -Path (Join-Path $workspace 'Tools/BepInEx/BepInEx.Core/bin/Release/netstandard2.0/Mono.Cecil.dll')
. (Join-Path $PSScriptRoot 'repack_managed_aliases.ps1')
$labels = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'feedback_ui.json') -Raw -Encoding utf8 | ConvertFrom-Json).avatar_labels
$rows = @($labels.PSObject.Properties | ForEach-Object { @{source = $_.Name; target = [string]$_.Value} })
$targets = [ordered]@{ FaceClick = 8; BodyClick = 3; HairClick = 2; SkinClick = 1; AddLabel = 1 }
$textSetter = 'System.Void UnityEngine.UI.Text::set_text(System.String)'

function Get-AvatarMethod($module, [string]$name) {
    $type = if ($name -ceq 'AddLabel') { 'DNAHandler' } else { 'SampleCode' }
    $methods = @($module.GetType('UMA.CharacterSystem.Examples.' + $type).Methods | Where-Object Name -CEQ $name)
    if ($methods.Count -ne 1 -or -not $methods[0].HasBody) { throw "Avatar method changed: $name" }
    return $methods[0]
}

function Get-TextSetters($method) {
    return $method.Body.Instructions | Where-Object {
        $_.OpCode.Name -in @('call', 'callvirt') -and $_.Operand.FullName -ceq $textSetter
    }
}

$resolver = [Mono.Cecil.DefaultAssemblyResolver]::new()
$resolver.AddSearchDirectory((Split-Path -Parent $Source))
$reader = [Mono.Cecil.ReaderParameters]::new()
$reader.AssemblyResolver = $resolver
$assembly = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($Source, $reader)
try {
    $module = $assembly.MainModule
    $type = $module.GetType('TitanOutpost.Localization.DisplayNames')
    if ($null -eq $type -or $type.Methods.Name -ccontains 'Avatar') { throw 'Expected the v1.0 localization assembly' }
    $lookup = New-DisplayNameLookup $module $type 'Avatar' $rows
    foreach ($name in $targets.Keys) {
        $method = Get-AvatarMethod $module $name
        $setters = @(Get-TextSetters $method)
        if ($setters.Count -ne $targets[$name]) { throw "Avatar display setters changed: $name" }
        $il = $method.Body.GetILProcessor()
        foreach ($setter in $setters) {
            if ($method.Body.Instructions.Operand -contains $setter) { throw "Unexpected external branch to setter: $name" }
            $il.InsertBefore($setter, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $lookup))
        }
        foreach ($inst in $method.Body.Instructions) {
            if ($inst.OpCode.OperandType -eq [Mono.Cecil.Cil.OperandType]::ShortInlineBrTarget) {
                $longName = $inst.OpCode.Code.ToString() -replace '_S$', ''
                $inst.OpCode = [Mono.Cecil.Cil.OpCodes].GetField($longName).GetValue($null)
            }
        }
    }
    $assembly.Write($Destination)
} finally { $assembly.Dispose(); $resolver.Dispose() }

$checked = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($Destination)
try {
    $module = $checked.MainModule
    foreach ($name in $targets.Keys) {
        $setters = @(Get-TextSetters (Get-AvatarMethod $module $name))
        if ($setters.Count -ne $targets[$name] -or @($setters | Where-Object {
            $_.Previous.Operand.FullName -cne 'System.String TitanOutpost.Localization.DisplayNames::Avatar(System.String)'
        }).Count) { throw "Written avatar setter failed readback: $name" }
    }
    $lookup = $module.GetType('TitanOutpost.Localization.DisplayNames').Methods | Where-Object Name -CEQ 'Avatar'
    $literals = @($lookup.Body.Instructions | Where-Object { $_.OpCode.Name -eq 'ldstr' } | ForEach-Object Operand)
    if ($literals.Count -ne $rows.Count * 2) { throw 'Written avatar lookup has a different number of strings' }
    $actual = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    for ($i = 0; $i -lt $literals.Count; $i += 2) { $actual.Add($literals[$i], $literals[$i + 1]) }
    foreach ($row in $rows) {
        if ($actual[$row.source] -cne $row.target) { throw "Written avatar label differs: $($row.source)" }
    }
} finally { $checked.Dispose() }
Write-Output "Verified $($rows.Count) avatar labels and $($targets.Values | Measure-Object -Sum | Select-Object -ExpandProperty Sum) display setters"
