<#
.SYNOPSIS
  Puts one Desktop shortcut per prepared device: a double-click boots it, as scripts/06-run.sh does.

.DESCRIPTION
  Run it in Windows PowerShell (not in WSL), after the devices are prepared:

    powershell -ExecutionPolicy Bypass -File make-shortcuts.ps1

  Each shortcut runs `wsl -d <Distro> --cd ~ -- bash <Clone>/scripts/06-run.sh <device>` in a minimized console. The
  console holds QEMU's log; closing the iPhone window ends both. The icons are drawn here (a phone with its model on
  the screen) and kept in %LOCALAPPDATA%\old-ios-emulator, outside WSL, so Explorer shows them without starting it.
  Run it again to redo the shortcuts; it replaces its own.
#>
param(
    [string]$Distro = "Ubuntu",
    [string]$Clone = "old-ios-emulator",        # the repo's clone in WSL, relative to the WSL home
    [string]$Desktop = [Environment]::GetFolderPath("Desktop")
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$devices = @(
    @{ Id = "n88ap-7E18"; Name = "iPhone 3GS (iOS 3.1.3)"; Label = "3GS"; Steel = $false },
    @{ Id = "n90ap-8C148"; Name = "iPhone 4 (iOS 4.2.1)"; Label = "4"; Steel = $true }
)

function New-RoundedRect([float]$X, [float]$Y, [float]$W, [float]$H, [float]$R) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = 2 * $R
    $p.AddArc($X, $Y, $d, $d, 180, 90)
    $p.AddArc($X + $W - $d, $Y, $d, $d, 270, 90)
    $p.AddArc($X + $W - $d, $Y + $H - $d, $d, $d, 0, 90)
    $p.AddArc($X, $Y + $H - $d, $d, $d, 90, 90)
    $p.CloseFigure()
    return $p
}

# One square PNG of the phone, drawn on a 256-unit grid and scaled to $Size pixels.
function New-PhonePng([int]$Size, [string]$Label, [bool]$Steel) {
    $bmp = New-Object System.Drawing.Bitmap $Size, $Size, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $g.Clear([System.Drawing.Color]::Transparent)
    $g.ScaleTransform($Size / 256.0, $Size / 256.0)

    $body = New-RoundedRect 62 10 132 236 30
    if ($Steel) {
        # the iPhone 4's steel band around a flat black front
        $g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 176, 180, 186))), $body)
        $g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 18, 18, 20))), (New-RoundedRect 68 16 120 224 25))
    } else {
        # the 3GS's rounded black shell with a thin chrome rim
        $g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 30, 30, 34))), $body)
        $g.DrawPath((New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 150, 154, 160)), 4), $body)
    }

    $screen = New-Object System.Drawing.RectangleF 78, 50, 100, 150
    $sky = New-Object System.Drawing.Drawing2D.LinearGradientBrush $screen,
        ([System.Drawing.Color]::FromArgb(255, 74, 160, 230)), ([System.Drawing.Color]::FromArgb(255, 20, 60, 140)), 90.0
    $g.FillRectangle($sky, $screen)

    # speaker slot and Home button
    $g.FillPath((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 70, 70, 76))), (New-RoundedRect 110 30 36 6 3))
    $g.DrawEllipse((New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 120, 120, 128)), 4), 114, 208, 28, 28)

    $font = New-Object System.Drawing.Font "Segoe UI", ($(if ($Label.Length -gt 1) { 34 } else { 72 })), ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
    $center = New-Object System.Drawing.StringFormat
    $center.Alignment = [System.Drawing.StringAlignment]::Center
    $center.LineAlignment = [System.Drawing.StringAlignment]::Center
    $g.DrawString($Label, $font, [System.Drawing.Brushes]::White, $screen, $center)

    $g.Dispose()
    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    return , $ms.ToArray()
}

# An .ico of PNG images (Windows Vista and later read those), one per size.
function Write-PhoneIcon([string]$Path, [string]$Label, [bool]$Steel) {
    $sizes = 256, 48, 32, 16
    $pngs = foreach ($s in $sizes) { , (New-PhonePng $s $Label $Steel) }
    $fs = [System.IO.File]::Create($Path)
    $w = New-Object System.IO.BinaryWriter $fs
    $w.Write([UInt16]0); $w.Write([UInt16]1); $w.Write([UInt16]$sizes.Count)
    $offset = 6 + 16 * $sizes.Count
    for ($i = 0; $i -lt $sizes.Count; $i++) {
        $px = [Byte]($sizes[$i] % 256)                 # 0 means 256
        $w.Write($px); $w.Write($px); $w.Write([Byte]0); $w.Write([Byte]0)
        $w.Write([UInt16]1); $w.Write([UInt16]32)
        $w.Write([UInt32]$pngs[$i].Length); $w.Write([UInt32]$offset)
        $offset += $pngs[$i].Length
    }
    foreach ($p in $pngs) { $w.Write([byte[]]$p) }
    $w.Close()
}

$iconDir = Join-Path $env:LOCALAPPDATA "old-ios-emulator"
New-Item -ItemType Directory -Force $iconDir | Out-Null
$wsl = Join-Path $env:WINDIR "System32\wsl.exe"
$shell = New-Object -ComObject WScript.Shell

foreach ($d in $devices) {
    $icon = Join-Path $iconDir "$($d.Id).ico"
    Write-PhoneIcon $icon $d.Label $d.Steel
    $lnkPath = Join-Path $Desktop "$($d.Name).lnk"
    $lnk = $shell.CreateShortcut($lnkPath)
    $lnk.TargetPath = $wsl
    $lnk.Arguments = "-d $Distro --cd ~ -- bash $Clone/scripts/06-run.sh $($d.Id)"
    $lnk.WorkingDirectory = $env:USERPROFILE
    $lnk.IconLocation = "$icon,0"
    $lnk.WindowStyle = 7                                # minimized: the console only holds the log
    $lnk.Description = "Boot the emulated $($d.Name) ($($d.Id))"
    $lnk.Save()
    Write-Output "shortcut: $lnkPath"
}
