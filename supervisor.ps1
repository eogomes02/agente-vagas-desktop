param([switch]$Simular,[switch]$Painel)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
function Get-AgentAction([bool]$Running,[bool]$Stopped,[bool]$BrowserOpen) {
 if($Stopped){return 'stop'}
 if(!$Running){return 'start'}
 if(!$BrowserOpen){return 'browser'}
 return 'wait'
}
if($Simular){
 $actions=@((Get-AgentAction $false $false $false),(Get-AgentAction $true $false $false),(Get-AgentAction $true $false $true),(Get-AgentAction $false $true $true))
 if(($actions -join ',') -ne 'start,browser,wait,stop'){throw 'Falha no supervisor'}
 Write-Output ($actions -join ',')
 exit 0
}
$first=$true
$stop=Join-Path $PSScriptRoot 'dados\parado.flag'
while($true){
 $stopped=(!$first -and (Test-Path -LiteralPath $stop) -and (Get-Content -LiteralPath $stop -Raw) -eq '1')
 if($stopped){break}
 $mode=if($first -and $Painel){'start'}else{'silent'}
 $first=$false
 & '.\.venv\Scripts\pythonw.exe' -X utf8 central.py $mode
 if($LASTEXITCODE -eq 0){
    if((Test-Path -LiteralPath $stop) -and (Get-Content -LiteralPath $stop -Raw) -eq '1'){break}
    try { $health=Invoke-RestMethod -Uri 'http://127.0.0.1:8766/status' -UseBasicParsing -TimeoutSec 5; if($health.versao -eq 6){break} }
    catch { Write-Warning 'Central indisponível' }
 }
 & '.\.venv\Scripts\python.exe' -c "from pathlib import Path;import operacao;operacao.registro(Path('dados'),'queda',etapa='supervisor')"
 Write-Warning 'Central interrompida. Nova tentativa em 30 segundos.'
 Start-Sleep -Seconds 30
}

