param([string]$Json, [string]$Wav, [string]$Screen = 'secondary')
# Full-screen flashing alarm for bms_alert.py (Windows Forms, no extra installs).
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$d = Get-Content -Raw -Encoding UTF8 $Json | ConvertFrom-Json
Remove-Item $Json -ErrorAction SilentlyContinue

# Pick the monitor: 'primary', 'secondary', or a number like '2'
$all = [System.Windows.Forms.Screen]::AllScreens
$target = $null
if ($Screen -eq 'secondary') {
    $target = $all | Where-Object { -not $_.Primary } | Select-Object -First 1
} elseif ($Screen -match '^\d+$') {
    $idx = [int]$Screen - 1
    if ($idx -ge 0 -and $idx -lt $all.Count) { $target = $all[$idx] }
}
if (-not $target) { $target = [System.Windows.Forms.Screen]::PrimaryScreen }
$scr = $target.Bounds
$red = [System.Drawing.Color]::FromArgb(217, 4, 41)
$yellow = [System.Drawing.Color]::FromArgb(255, 214, 10)

$f = New-Object System.Windows.Forms.Form
$f.Text = 'BookMyShow alert'
$f.FormBorderStyle = 'None'
$f.StartPosition = 'Manual'
$f.Bounds = $scr
$f.TopMost = $true
$f.KeyPreview = $true
$f.BackColor = $red

$t = New-Object System.Windows.Forms.Label
$t.Text = $d.title
$t.Font = New-Object System.Drawing.Font('Segoe UI', 48, [System.Drawing.FontStyle]::Bold)
$t.ForeColor = 'White'
$t.BackColor = 'Transparent'
$t.TextAlign = 'MiddleCenter'
$t.SetBounds(40, 70, $scr.Width - 80, 220)

$b = New-Object System.Windows.Forms.Label
$b.Text = $d.body
$b.Font = New-Object System.Drawing.Font('Segoe UI', 28)
$b.ForeColor = 'White'
$b.BackColor = 'Transparent'
$b.TextAlign = 'TopCenter'
$b.SetBounds(80, 310, $scr.Width - 160, $scr.Height - 580)

$open = New-Object System.Windows.Forms.Button
$open.Text = 'OPEN BOOKMYSHOW'
$open.Font = New-Object System.Drawing.Font('Segoe UI', 24, [System.Drawing.FontStyle]::Bold)
$open.BackColor = 'Black'
$open.ForeColor = 'White'
$open.FlatStyle = 'Flat'
$open.SetBounds([int]($scr.Width / 2) - 470, $scr.Height - 230, 540, 100)

$dis = New-Object System.Windows.Forms.Button
$dis.Text = 'Dismiss (Esc)'
$dis.Font = New-Object System.Drawing.Font('Segoe UI', 20)
$dis.BackColor = 'White'
$dis.ForeColor = 'Black'
$dis.FlatStyle = 'Flat'
$dis.SetBounds([int]($scr.Width / 2) + 100, $scr.Height - 230, 370, 100)

$f.Controls.AddRange(@($t, $b, $open, $dis))

$script:player = $null
if ($Wav -and (Test-Path $Wav)) {
    $script:player = New-Object System.Media.SoundPlayer $Wav
    $script:player.PlayLooping()
}
$script:start = Get-Date
$script:i = 0

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 450
$timer.Add_Tick({
    $script:i++
    if ($script:i % 2) {
        $f.BackColor = $yellow; $t.ForeColor = 'Black'; $b.ForeColor = 'Black'
    } else {
        $f.BackColor = $red; $t.ForeColor = 'White'; $b.ForeColor = 'White'
    }
    $f.TopMost = $true
    if ($script:player -and ((Get-Date) - $script:start).TotalMinutes -ge 5) {
        $script:player.Stop(); $script:player = $null
    }
})

$script:closeAll = {
    $timer.Stop()
    if ($script:player) { $script:player.Stop() }
    $f.Close()
}
$open.Add_Click({ if ($d.link) { Start-Process $d.link }; & $script:closeAll })
$dis.Add_Click({ & $script:closeAll })
$f.Add_KeyDown({ if ($_.KeyCode -eq 'Escape') { & $script:closeAll } })
$f.Add_Shown({ $f.Activate() })

$timer.Start()
[void]$f.ShowDialog()
