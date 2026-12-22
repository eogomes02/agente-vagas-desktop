param([string]$Motivo,[string]$Site)
$mensagens=@{vaga_com_pdf='Nova vaga com link e currículo em PDF no painel';autenticacao='Confira o login';verificacao='Verificação humana pendente';pergunta='Há perguntas para revisar';meta='Novo ciclo de 30 vagas';falhas='Falhas repetidas, site em pausa';extensao='Confira a extensão do Waterfox';'403'='Acesso negado';'429'='Limite da plataforma'}
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$tray=New-Object System.Windows.Forms.NotifyIcon
try {
 $tray.Icon=[System.Drawing.Icon]::Information
 $tray.Visible=$true
 $tray.ShowBalloonTip(8000,"Agente de Vagas · $Site",$mensagens[$Motivo],[System.Windows.Forms.ToolTipIcon]::Info)
 Start-Sleep -Seconds 9
} finally {$tray.Dispose()}

