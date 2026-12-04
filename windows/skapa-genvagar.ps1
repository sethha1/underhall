# Skapar genvägar till Underhåll på skrivbordet och i Startmenyn.
param([string]$Root)
$pythonw = Join-Path $Root "venv\Scripts\pythonw.exe"
$script  = Join-Path $Root "Underhall.pyw"
$icon    = Join-Path $Root "windows\underhall.ico"
$shell = New-Object -ComObject WScript.Shell
$targets = @(
  (Join-Path ([Environment]::GetFolderPath("Desktop")) "Underhåll.lnk"),
  (Join-Path ([Environment]::GetFolderPath("Programs")) "Underhåll.lnk")
)
foreach ($t in $targets) {
  $lnk = $shell.CreateShortcut($t)
  $lnk.TargetPath = $pythonw
  $lnk.Arguments = "`"$script`""
  $lnk.WorkingDirectory = $Root
  $lnk.IconLocation = "$icon,0"
  $lnk.Description = "Underhåll – underhållssystem för huset"
  $lnk.Save()
  Write-Host "Genväg skapad: $t"
}
