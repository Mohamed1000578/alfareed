# فحوصات المظهر: لقطة شاشة ومتوسط الإضاءة، وشجرة عناصر البرنامج من سجل البرنامج نفسه.
param([string]$Root, [string]$Mode = 'dark')

Add-Type -AssemblyName System.Drawing

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
}
"@

function Get-AppWindow {
  $cand = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle }
  $hit = $cand | Where-Object { $_.MainWindowTitle -like '*الفريد*' } | Select-Object -First 1
  if (-not $hit) { $hit = $cand | Where-Object { $_.ProcessName -like 'python*' } | Select-Object -First 1 }
  if (-not $hit) { return $null }
  "window: process=$($hit.ProcessName) title=$($hit.MainWindowTitle)"
  return $hit.MainWindowHandle
}

function Shot-Brightness([IntPtr]$hwnd) {
  $r = New-Object W+RECT
  [void][W]::GetWindowRect($hwnd, [ref]$r)
  $w = $r.Right - $r.Left
  $h = $r.Bottom - $r.Top
  if ($w -lt 50 -or $h -lt 50) { throw "window too small: $w x $h" }
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
  $bmp.Save("$env:RUNNER_TEMP\shot-$Mode.png", [System.Drawing.Imaging.ImageFormat]::Png)
  $sum = 0.0
  $n = 0
  for ($x = 6; $x -lt ($w - 6); $x += 29) {
    for ($y = 6; $y -lt ($h - 6); $y += 29) {
      $c = $bmp.GetPixel($x, $y)
      $sum += ($c.R + $c.G + $c.B) / 3.0
      $n++
    }
  }
  $g.Dispose()
  $bmp.Dispose()
  if ($n -eq 0) { throw 'no samples' }
  return [math]::Round($sum / $n, 1)
}

$hwnd = $null
for ($i = 0; $i -lt 40; $i++) {
  $hwnd = Get-AppWindow
  if ($hwnd) { break }
  Start-Sleep -Seconds 2
}
if (-not $hwnd) { throw 'app window did not appear' }
Start-Sleep -Seconds 3

$bright = Shot-Brightness $hwnd
"brightness=$bright mode=$Mode"
if ($Mode -eq 'dark' -and $bright -gt 110) { throw "dark mode not applied, brightness $bright" }
if ($Mode -eq 'light' -and $bright -lt 140) { throw "light mode not applied, brightness $bright" }

# شجرة عناصر تبويب الإعدادات كما يسجلها البرنامج نفسه في alfareed.log
$log = Join-Path $env:LOCALAPPDATA 'الفريد\alfareed.log'
if (-not (Test-Path $log)) { throw 'app log not found' }
$lines = Get-Content $log -Encoding UTF8
$day = $lines | Where-Object { $_ -match 'تشخيص التاب: (\d+) \| الاسم=(.*?) \| الصنف=(\S+)' }
if (-not $day) { throw 'settings tab tree not logged by the app' }
$items = @{}
foreach ($l in $day) {
  if ($l -match 'تشخيص التاب: (\d+) \| الاسم=(.*?) \| الصنف=(\S+)') {
    $items[[int]$matches[1]] = @{ name = $matches[2]; kind = $matches[3] }
  }
}
"logged items: $($items.Count)"
$idx = $null
foreach ($k in $items.Keys) {
  if ($items[$k].name -eq 'الوضع النهاري') { $idx = $k }
}
if (-not $idx) { throw 'checkbox الوضع النهاري not found in the app control tree' }
"checkbox index=$idx name=$($items[$idx].name) kind=$($items[$idx].kind)"
if ($items[$idx].kind -ne 'CheckBox') { throw "expected CheckBox, got $($items[$idx].kind)" }
$before = $items[$idx - 1]
$after = $items[$idx + 1]
"previous item: $($before.name) | next item: $($after.name)"
if ($before.name -notmatch 'التحقق من التحديثات') { throw "unexpected item before the checkbox: $($before.name)" }
if ($after.name -notmatch 'اللغة') { throw "unexpected item after the checkbox: $($after.name)" }

# ملف الإعدادات: مفتاح theme
$settings = Join-Path $env:LOCALAPPDATA 'الفريد\settings.json'
if (Test-Path $settings) {
  $j = Get-Content $settings -Raw -Encoding UTF8 | ConvertFrom-Json
  "settings.theme=$($j.theme)"
} else {
  "settings.json absent (defaults in use: dark)"
}
"OK $Mode"
