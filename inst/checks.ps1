# فحوصات المظهر والواجهة على ويندوز: لقطة شاشة ومتوسط الإضاءة، ومربع الوضع النهاري عبر UIA.
param([string]$Root, [string]$Mode = 'dark')

Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
}
"@

function Get-AppWindow {
  $p = Get-Process python* -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
  if (-not $p) { return $null }
  return $p.MainWindowHandle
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

function Find-CheckBox([string]$name) {
  $root = [System.Windows.Automation.AutomationElement]::RootElement
  $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, $name)
  return $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond)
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

# الانتقال إلى تبويب الإعدادات عبر UIA قبل البحث عن المربع
$auto = [System.Windows.Automation.AutomationElement]::RootElement
$tabCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'الإعدادات')
$tab = $auto.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $tabCond)
"settings tab found: $([bool]$tab) type=$(if ($tab) { $tab.Current.ControlType.ProgrammaticName } else { '-' })"
if ($tab) {
  try {
    $sel = $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $sel.Select()
    "tab selected via UIA"
  } catch {
    "tab select failed: $($_.Exception.Message)"
    try {
      $inv = $tab.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
      $inv.Invoke()
      "tab invoked via UIA"
    } catch { "tab invoke failed: $($_.Exception.Message)" }
  }
  Start-Sleep -Seconds 3
}

$all = [System.Windows.Automation.AutomationElement]::RootElement.FindAll(
  [System.Windows.Automation.TreeScope]::Descendants,
  (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty,
     [System.Windows.Automation.ControlType]::CheckBox)))
"checkbox count: $($all.Count)"
foreach ($c in $all) { "  cb: " + $c.Current.Name }

$box = Find-CheckBox 'الوضع النهاري'
if (-not $box) { throw 'checkbox الوضع النهاري not found via UIA' }
"checkbox found: name=$($box.Current.Name) controltype=$($box.Current.ControlType.ProgrammaticName)"
$pat = $box.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
$state = $pat.Current.ToggleState
"toggle state: $state"
if ($Mode -eq 'dark' -and $state -ne 'Off') { throw "checkbox should be Off in dark mode, got $state" }
if ($Mode -eq 'light' -and $state -ne 'On') { throw "checkbox should be On in light mode, got $state" }

# ملف الإعدادات: المفتاح theme
$settings = Join-Path $env:LOCALAPPDATA 'الفريد\settings.json'
if (Test-Path $settings) {
  $j = Get-Content $settings -Raw -Encoding UTF8 | ConvertFrom-Json
  "settings.theme=$($j.theme)"
} else {
  "settings.json absent (defaults in use)"
}
"OK $Mode"
