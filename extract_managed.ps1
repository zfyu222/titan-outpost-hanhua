$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$workspace = Split-Path (Split-Path $project)
$cecil = Join-Path $workspace 'Tools/BepInEx/BepInEx.Core/bin/Release/netstandard2.0/Mono.Cecil.dll'
Add-Type -Path $cecil
$managed = Join-Path $project 'Game/TitanOutpost_Data/Managed'
$letters = '[A-Za-z]'

function Get-DisplayArguments([Mono.Cecil.Cil.Instruction] $call) {
    $signature = $call.Operand.FullName
    $argument = $call.Previous
    $count = 1
    switch -Regex ($signature) {
        '^System.Void UnityEngine\.(?:UI\.Text|TextMesh|UI\.InputField)::set_text\(System.String\)$' {
            if ($null -ne $argument -and $argument.OpCode.Name -eq 'call' -and
                $argument.Operand.FullName -cmatch '^System.String System.String::Concat\(System.String(?:,System.String){1,3}\)$') {
                $count = $argument.Operand.Parameters.Count
                $argument = $argument.Previous
            }
            break
        }
        '^System.Void (?:AlertSystem::Show(?:System|TimeLapse)Alert|AlertPanel::Show(?:Research)?Alert|StatsPanel::ShowAlert|PixelCrushers\.DialogueSystem\.DialogueManager::ShowAlert)\(System.String\)$' { break }
        '^System.Void PixelCrushers\.DialogueSystem\.QuestLog::SetQuest(?:Entry|Description)\(System.String,[^,]+,System.String\)$' { break }
        '^System.Void GenericAlertPanel::Show(?:OK|Confirmation)Alert\(System.String,System.String\)$' {
            $count = 2
            break
        }
        '^System.Void GenericAlertPanel::ShowOKAlert(?:Block)?\(System.String,System.String,System.Boolean\)$' {
            if ($null -eq $argument -or $argument.OpCode.Name -notin @('ldc.i4.0', 'ldc.i4.1')) { return }
            $argument = $argument.Previous
            $count = 2
            break
        }
        default { return }
    }
    for ($index = 0; $index -lt $count; $index++) {
        if ($null -eq $argument -or $argument.OpCode.Code -ne [Mono.Cecil.Cil.Code]::Ldstr) { break }
        if ([string]$argument.Operand -cmatch $letters) { $argument }
        $argument = $argument.Previous
    }
}

function Read-DisplayLiterals([Mono.Cecil.TypeDefinition] $type, [string] $assemblyName) {
    foreach ($method in $type.Methods) {
        if (-not $method.HasBody) { continue }
        foreach ($call in $method.Body.Instructions) {
            if ($call.OpCode.Name -notin @('call', 'callvirt')) { continue }
            foreach ($inst in (Get-DisplayArguments $call)) {
                [ordered]@{
                    resource = '{0}#{1:X8}/IL_{2:X4}' -f $assemblyName, $method.MetadataToken.ToInt32(), $inst.Offset
                    source = [string]$inst.Operand
                    group = '托管代码界面'
                    scene = $type.FullName
                    text_type = $call.Operand.Name
                    note = $method.FullName
                }
            }
        }
    }
    foreach ($nested in $type.NestedTypes) {
        Read-DisplayLiterals $nested $assemblyName
    }
}

$rows = @(foreach ($assemblyName in @('Assembly-CSharp.dll', 'Assembly-UnityScript.dll')) {
    $assembly = [Mono.Cecil.AssemblyDefinition]::ReadAssembly((Join-Path $managed $assemblyName))
    try {
        foreach ($type in $assembly.MainModule.Types) {
            if ($type.Namespace -eq '') {
                Read-DisplayLiterals $type $assemblyName
            }
        }
    } finally {
        $assembly.Dispose()
    }
})
ConvertTo-Json -InputObject $rows -Depth 4 | Set-Content -Encoding utf8 (Join-Path $project 'Work/display-literals.json')
Write-Output "$($rows.Count) verified display literals"
