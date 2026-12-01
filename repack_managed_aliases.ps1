function New-DisplayNameLookup($module, $type, [string] $name, $rows) {
    $labels = [System.Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    foreach ($row in $rows) {
        if ($row.source -ceq $row.target) { continue }
        if ($labels.ContainsKey($row.source) -and $labels[$row.source] -cne $row.target) {
            throw "Different $name display names for '$($row.source)'"
        }
        $labels[$row.source] = $row.target
    }
    if ($labels.Count -eq 0) { return }

    $stringType = $module.TypeSystem.String
    $equal = [Mono.Cecil.MethodReference]::new('op_Equality', $module.TypeSystem.Boolean, $stringType)
    $equal.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($stringType))
    $equal.Parameters.Add([Mono.Cecil.ParameterDefinition]::new($stringType))

    $flags = [Mono.Cecil.MethodAttributes]::Assembly -bor [Mono.Cecil.MethodAttributes]::Static
    $method = [Mono.Cecil.MethodDefinition]::new($name, $flags, $stringType)
    $method.Parameters.Add([Mono.Cecil.ParameterDefinition]::new('source', [Mono.Cecil.ParameterAttributes]::None, $stringType))
    $type.Methods.Add($method)
    $il = $method.Body.GetILProcessor()
    foreach ($source in ($labels.Keys | Sort-Object)) {
        $next = $il.Create([Mono.Cecil.Cil.OpCodes]::Nop)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_0)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldstr, $source)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Call, $equal)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Brfalse_S, $next)
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldstr, $labels[$source])
        $il.Emit([Mono.Cecil.Cil.OpCodes]::Ret)
        $il.Append($next)
    }
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ldarg_0)
    $il.Emit([Mono.Cecil.Cil.OpCodes]::Ret)
    return $method
}

function Add-DisplayNames($module, $names) {
    $flags = [Mono.Cecil.TypeAttributes]::NotPublic -bor [Mono.Cecil.TypeAttributes]::Abstract -bor [Mono.Cecil.TypeAttributes]::Sealed
    $type = [Mono.Cecil.TypeDefinition]::new('TitanOutpost.Localization', 'DisplayNames', $flags, $module.TypeSystem.Object)
    $itemLookup = New-DisplayNameLookup $module $type 'Item' $names.items
    $locationLookup = New-DisplayNameLookup $module $type 'Location' $names.locations
    if ($null -eq $itemLookup -and $null -eq $locationLookup) { return @{} }
    if ($null -ne $module.GetType($type.FullName)) { throw 'Display-name helper already exists' }
    $module.Types.Add($type)

    $itemComponents = @('InventoryPanel', 'UsableItemsPanel')
    $locationFields = @(
        'UnityEngine.UI.Text EnterLocation::alertPaneText',
        'UnityEngine.UI.Text MoreInformationBox::titleBox',
        'UnityEngine.UI.Text MoreInformationBoxRover::titleBox',
        'UnityEngine.UI.Text HoverPanelInfoBox::infoHeader',
        'UnityEngine.UI.Text HoverPanelInfoBoxRover::headerText'
    )
    $counts = @{ items = 0; locations = 0 }
    foreach ($component in $module.Types) {
        if ($component.Name -notin ($itemComponents + @(
            'EnterLocation','MoreInformationBox','MoreInformationBoxRover','HoverPanelInfoBox','HoverPanelInfoBoxRover'
        ))) { continue }
        foreach ($method in $component.Methods) {
            if (-not $method.HasBody) { continue }
            $patched = $false
            foreach ($setter in @($method.Body.Instructions)) {
                if ($setter.OpCode.Name -notin @('call', 'callvirt') -or
                    $setter.Operand.FullName -cne 'System.Void UnityEngine.UI.Text::set_text(System.String)') { continue }
                $value = $setter.Previous
                $lookup = $null
                if ($null -ne $itemLookup -and $component.Name -in $itemComponents -and
                    $value.OpCode.Name -in @('call','callvirt') -and
                    $value.Operand.FullName -ceq 'System.String UnityEngine.Object::get_name()') {
                    $lookup = $itemLookup
                    $counts.items++
                }
                if ($null -ne $locationLookup -and $null -ne $value.Previous -and $value.Previous.OpCode.Name -eq 'ldfld' -and
                    $value.Previous.Operand.FullName -cin $locationFields -and $value.OpCode.Name -match '^ldloc(?:\.|$)') {
                    $lookup = $locationLookup
                    $counts.locations++
                }
                if ($null -ne $locationLookup -and $value.OpCode.Name -eq 'ldfld' -and
                    $value.Operand.FullName -ceq 'System.String EnterLocation::locationName') {
                    $lookup = $locationLookup
                    $counts.locations++
                }
                if ($null -ne $lookup) {
                    $il = $method.Body.GetILProcessor()
                    $il.InsertBefore($setter, $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $lookup))
                    $patched = $true
                }
            }
            if ($patched) {
                # Keep the original branch targets and leave room for inserted instructions.
                foreach ($inst in $method.Body.Instructions) {
                    if ($inst.OpCode.OperandType -eq [Mono.Cecil.Cil.OperandType]::ShortInlineBrTarget) {
                        $longName = $inst.OpCode.Code.ToString() -replace '_S$', ''
                        $inst.OpCode = [Mono.Cecil.Cil.OpCodes].GetField($longName).GetValue($null)
                    }
                }
            }
        }
    }
    if (($null -ne $itemLookup -and $counts.items -eq 0) -or
        ($null -ne $locationLookup -and $counts.locations -eq 0)) {
        throw 'A display-name lookup had no matching game display locations'
    }
    return $counts
}
