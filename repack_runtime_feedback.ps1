param(
    [Parameter(Mandatory)] [string] $Source,
    [Parameter(Mandatory)] [string] $Destination,
    [string] $SpecPath = (Join-Path $PSScriptRoot 'runtime_feedback.json')
)
$ErrorActionPreference = 'Stop'
$workspace = Split-Path (Split-Path $PSScriptRoot)
Add-Type -Path (Join-Path $workspace 'Tools/BepInEx/BepInEx.Core/bin/Release/netstandard2.0/Mono.Cecil.dll')
. (Join-Path $PSScriptRoot 'repack_managed_aliases.ps1')
$spec = Get-Content -LiteralPath $SpecPath -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
$helperType = 'TitanOutpost.Localization.DisplayNames'
$lookupName = "System.String ${helperType}::LogMessage(System.String)"
$logField = 'System.String LogEntry::logText'
$logReaders = [ordered]@{}
if ($spec.logs.Count) { $logReaders = [ordered]@{'LogPanel::ShowLog' = 2; 'LogPanel::Update' = 2} }
$orbitReaders = @()
if ($spec.orbit_names.Count) { $orbitReaders = @('MapOrbitList::Start', 'MapOrbitList::Refresh') }

function Get-Method($module, [string]$name) {
    $type, $methodName = $name -split '::', 2
    $methods = @($module.GetType($type).Methods | Where-Object {
        $_.Name -ceq $methodName -or $_.FullName.EndsWith(" $name", [StringComparison]::Ordinal)
    })
    if ($methods.Count -ne 1 -or -not $methods[0].HasBody) { throw "Unexpected method: $name" }
    return $methods[0]
}

function Expand-ShortBranches($method) {
    foreach ($instruction in $method.Body.Instructions) {
        if ($instruction.OpCode.OperandType -eq [Mono.Cecil.Cil.OperandType]::ShortInlineBrTarget) {
            $longName = $instruction.OpCode.Code.ToString() -replace '_S$', ''
            $instruction.OpCode = [Mono.Cecil.Cil.OpCodes].GetField($longName).GetValue($null)
        }
    }
}

function Get-LogReads($method) {
    $method.Body.Instructions | Where-Object { $_.OpCode.Name -ceq 'ldfld' -and $_.Operand.FullName -ceq $logField }
}

function Get-OrbitConcat($method) {
    $method.Body.Instructions | Where-Object {
        $_.OpCode.Name -ceq 'call' -and
        $_.Operand.FullName -ceq 'System.String System.String::Concat(System.String,System.String,System.String)' -and
        $_.Previous.OpCode.Name -ceq 'ldstr' -and $_.Previous.Operand -ceq "`n"
    }
}

function Add-OrbitPrefix($module, $lookup, [string]$source, [string]$target) {
    $string = $module.TypeSystem.String
    $startsWith = [Mono.Cecil.MethodReference]::new('StartsWith', $module.TypeSystem.Boolean, $string)
    $startsWith.HasThis = $true
    $startsWith.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($string))
    $substring = [Mono.Cecil.MethodReference]::new('Substring', $string, $string)
    $substring.HasThis = $true
    $substring.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($module.TypeSystem.Int32))
    $concat = [Mono.Cecil.MethodReference]::new('Concat', $string, $string)
    $concat.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($string))
    $concat.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($string))
    $il = $lookup.Body.GetILProcessor()
    $fallback = $lookup.Body.Instructions[$lookup.Body.Instructions.Count - 2]
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Brfalse_S, $fallback))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldstr, $source))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Callvirt, $startsWith))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Brfalse_S, $fallback))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldstr, $target))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ldc_I4, $source.Length))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Callvirt, $substring))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $concat))
    $il.InsertBefore($fallback, $il.Create([Mono.Cecil.Cil.OpCodes]::Ret))
}

$resolver = [Mono.Cecil.DefaultAssemblyResolver]::new()
$resolver.AddSearchDirectory((Split-Path -Parent $Source))
$reader = [Mono.Cecil.ReaderParameters]::new()
$reader.AssemblyResolver = $resolver
$assembly = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($Source, $reader)
$readback = [ordered]@{}
$displayReadback = [ordered]@{}
$messages = @()
$changed = 0
try {
    $module = $assembly.MainModule
    foreach ($section in @('managed_text', 'logs')) {
        foreach ($name in $spec[$section].Keys) {
            $method = Get-Method $module $name
            $literals = @($method.Body.Instructions | Where-Object { $_.OpCode.Name -ceq 'ldstr' })
            foreach ($sourceText in $spec[$section][$name].Keys) {
                $value = $spec[$section][$name][$sourceText]
                $matches = @($literals | Where-Object Operand -CEQ $sourceText)
                if ($value -is [System.Collections.IDictionary]) {
                    $targetText = $value.target
                    $offsets = @($value.offsets | ForEach-Object { [Convert]::ToInt32($_, 16) })
                    $expected = $offsets.Count
                    $matches = @($matches | Where-Object Offset -In $offsets)
                } else {
                    $targetText, $expected = if ($value -is [string]) { $value, 1 } else { $value }
                }
                if ($matches.Count -ne $expected) { throw "Expected $expected occurrences of '$sourceText' in $name, found $($matches.Count)" }
                foreach ($instruction in $matches) { $instruction.Operand = [string]$targetText }
                if ($section -ceq 'logs') { $messages += @{ source = $sourceText; target = $targetText } }
                $changed += $expected
            }
            $readback[$name] = @($literals | ForEach-Object Operand)
        }
    }
    $type = $module.GetType($helperType)
    if ($null -eq $type) { throw 'Unexpected localization helpers' }
    if ($logReaders.Count) {
        if ($type.Methods.Name -ccontains 'LogMessage') { throw 'Log localization is already installed' }
        $lookup = New-DisplayNameLookup $module $type 'LogMessage' $messages
    }
    foreach ($name in $logReaders.Keys) {
        $method = Get-Method $module $name
        $reads = @(Get-LogReads $method)
        if ($reads.Count -ne $logReaders[$name]) { throw "Log display readers changed in $name" }
        $il = $method.Body.GetILProcessor()
        foreach ($read in $reads) {
            if ($read.Next.Operand.FullName -cne 'System.String System.String::Concat(System.String,System.String,System.String,System.String)') {
                throw "Unexpected log concatenation in $name"
            }
            $il.InsertAfter($read, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $lookup))
        }
        Expand-ShortBranches $method
    }
    if ($orbitReaders.Count) {
        if ($type.Methods.Name -ccontains 'Orbit') { throw 'Orbit localization is already installed' }
        $orbitNames = @(foreach ($entry in $spec.orbit_names.GetEnumerator()) { @{source = $entry.Key; target = $entry.Value} })
        $orbitLookup = New-DisplayNameLookup $module $type 'Orbit' $orbitNames
        if ($spec.orbit_prefix.Count) {
            $prefix = $spec.orbit_prefix
            Add-OrbitPrefix $module $orbitLookup $prefix.source $prefix.target
            $orbitNames += @{source = $prefix.source; target = $prefix.target}
        }
        foreach ($name in $orbitReaders) {
            $method = Get-Method $module $name
            $concat = @(Get-OrbitConcat $method)
            if ($concat.Count -ne 1 -or $concat[0].Previous.Previous.OpCode.Name -cnotmatch '^ldloc\.') {
                throw "Unexpected orbit label concatenation in $name"
            }
            $il = $method.Body.GetILProcessor()
            $il.InsertBefore($concat[0].Previous, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $orbitLookup))
            Expand-ShortBranches $method
        }
    }
    foreach ($name in $spec.display_lookups.Keys) {
        $method = Get-Method $module $name
        $il = $method.Body.GetILProcessor()
        $sites = @{}
        foreach ($row in $spec.display_lookups[$name]) {
            $offset = [Convert]::ToInt32($row.offset, 16)
            $inst = @($method.Body.Instructions | Where-Object Offset -EQ $offset)
            $target = @($type.Methods | Where-Object Name -CEQ $row.lookup)
            if ($inst.Count -ne 1 -or $target.Count -ne 1 -or $inst[0].OpCode.Name -cne $row.opcode -or
                $inst[0].Operand.FullName -cne $row.operand -or $sites.ContainsKey($inst[0])) {
                throw "Unexpected display input $name at IL_$($row.offset)"
            }
            $call = $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $target[0])
            $il.InsertAfter($inst[0], $call)
            $sites[$inst[0]] = $call
        }
        Expand-ShortBranches $method
        $displayReadback[$name] = @(foreach ($site in $sites.GetEnumerator()) {
            @{ index = $method.Body.Instructions.IndexOf($site.Key); target = $site.Value.Operand.FullName }
        })
    }
    $assembly.Write($Destination)
} finally {
    $assembly.Dispose()
    $resolver.Dispose()
}

$assembly = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($Destination)
try {
    $module = $assembly.MainModule
    foreach ($name in $readback.Keys) {
        $actual = @((Get-Method $module $name).Body.Instructions | Where-Object { $_.OpCode.Name -ceq 'ldstr' } | ForEach-Object Operand)
        if ($actual.Count -ne $readback[$name].Count -or ($actual -join "`0") -cne ($readback[$name] -join "`0")) {
            throw "Written literals differ in $name"
        }
    }
    foreach ($name in $logReaders.Keys) {
        $reads = @(Get-LogReads (Get-Method $module $name))
        if ($reads.Count -ne $logReaders[$name] -or @($reads | Where-Object { $_.Next.Operand.FullName -cne $lookupName }).Count) {
            throw "Written log display lookup differs in $name"
        }
    }
    foreach ($name in $orbitReaders) {
        $concat = @(Get-OrbitConcat (Get-Method $module $name))
        if ($concat.Count -ne 1 -or $concat[0].Previous.Previous.Operand.FullName -cne "System.String ${helperType}::Orbit(System.String)") {
            throw "Written orbit lookup differs in $name"
        }
    }
    foreach ($name in $displayReadback.Keys) {
        $instructions = (Get-Method $module $name).Body.Instructions
        foreach ($site in $displayReadback[$name]) {
            $actual = $instructions[$site.index].Next
            if ($actual.OpCode.Name -cne 'call' -or $actual.Operand.FullName -cne $site.target) {
                throw "Written display lookup differs in $name"
            }
        }
    }
    $checks = [ordered]@{LogMessage = $messages; Orbit = $orbitNames}
    foreach ($name in $checks.Keys) {
        if (!$checks[$name].Count) { continue }
        $lookup = Get-Method $module "$helperType`::$name"
        $pairs = @($lookup.Body.Instructions | Where-Object { $_.OpCode.Name -ceq 'ldstr' } | ForEach-Object Operand)
        $actual = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
        for ($i = 0; $i -lt $pairs.Count; $i += 2) { $actual.Add($pairs[$i], $pairs[$i + 1]) }
        foreach ($row in $checks[$name]) {
            if ($actual[$row.source] -cne $row.target) { throw "Written lookup differs: $($row.source)" }
        }
    }
} finally { $assembly.Dispose() }
$displayCount = ($displayReadback.Values | ForEach-Object Count | Measure-Object -Sum).Sum + $orbitReaders.Count
Write-Output "Verified $changed string instructions in $($readback.Count) methods, $displayCount display lookups and $($messages.Count) legacy log messages"
