#requires -Version 7
<#
.SYNOPSIS
  Drive / inspect the vendor USART HMI editor window from a script.

.DESCRIPTION
  The editor is a WinForms + DotNetBar application.  Its toolbar buttons are
  NOT separate HWNDs and are invisible to UI Automation, so the only way to
  press "编译" (Build) or "下载" (Download) programmatically is a synthetic
  click at a coordinate.  This helper supplies the surrounding plumbing that is
  genuinely awkward to retype:

    list     enumerate the process's top-level windows (main window + dialogs)
    capture  PrintWindow a window to a PNG -- works even when it is covered by
             another window, unlike CopyFromScreen
    click    bring a window to the foreground and click a screen coordinate
    build    click 编译 and wait for a fresh .tft to land in the work directory

  Coordinates are install-specific.  On the editor build used here the main
  toolbar row sits at y=68 and the order is
  `打开 新建 保存 | 编译 调试 下载`, i.e. 编译 ≈ (207, 68) and 下载 ≈ (312, 68).
  Always `capture` first and read the image before trusting a coordinate.

.NOTES
  Foreground is not guaranteed on a busy desktop: SetForegroundWindow can be
  overridden by another window between the call and the click, and the click
  then lands in the wrong application.  `click` activates and clicks in one
  process, which narrows the race but does not remove it -- verify afterwards
  with `capture`.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('list', 'capture', 'click', 'build')][string]$Action,
    [string]$ProcessName = 'USART HMI',
    [string]$TitleMatch,
    [string]$Out,
    [int]$X,
    [int]$Y,
    [int]$CompileX = 207,
    [int]$CompileY = 68,
    [int]$WaitSeconds = 90,
    [string]$Name
)

$ErrorActionPreference = 'Stop'

Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public class TjcWin {
    public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, int e);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }

    public const uint LEFTDOWN = 0x0002, LEFTUP = 0x0004;

    public static string Title(IntPtr h) {
        var sb = new StringBuilder(512); GetWindowText(h, sb, 512); return sb.ToString();
    }
    public static string ClassName(IntPtr h) {
        var sb = new StringBuilder(512); GetClassName(h, sb, 512); return sb.ToString();
    }
    public static List<IntPtr> Windows(uint pid) {
        var found = new List<IntPtr>();
        EnumWindows((h, l) => {
            uint p; GetWindowThreadProcessId(h, out p);
            if (p == pid) found.Add(h);
            return true;
        }, IntPtr.Zero);
        return found;
    }
    public static void Click(int x, int y) {
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(200);
        mouse_event(LEFTDOWN, 0, 0, 0, 0);
        System.Threading.Thread.Sleep(80);
        mouse_event(LEFTUP, 0, 0, 0, 0);
    }
}
"@

function Get-TargetProcess {
    $p = Get-Process -Name $ProcessName -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $p) { throw "进程 '$ProcessName' 没在运行" }
    return $p
}

function Get-TargetWindow {
    param($Process)
    if ($TitleMatch) {
        foreach ($h in [TjcWin]::Windows([uint32]$Process.Id)) {
            if ([TjcWin]::Title($h) -like "*$TitleMatch*") { return $h }
        }
        throw "在 '$ProcessName' 里找不到标题含 '$TitleMatch' 的窗口"
    }
    if ($Process.MainWindowHandle -ne [IntPtr]::Zero) { return $Process.MainWindowHandle }
    throw "进程 '$ProcessName' 没有主窗口"
}

function Save-WindowImage {
    param([IntPtr]$Handle, [string]$Path)
    $r = New-Object TjcWin+RECT
    [void][TjcWin]::GetWindowRect($Handle, [ref]$r)
    $w = $r.Right - $r.Left; $h = $r.Bottom - $r.Top
    if ($w -le 0 -or $h -le 0) { throw "窗口尺寸非法: ${w}x${h}" }
    $bmp = [System.Drawing.Bitmap]::new($w, $h)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $hdc = $g.GetHdc()
    try { [void][TjcWin]::PrintWindow($Handle, $hdc, 2) } finally { $g.ReleaseHdc($hdc); $g.Dispose() }
    $bmp.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    return @{ width = $w; height = $h; path = $Path }
}

Add-Type -AssemblyName System.Drawing

switch ($Action) {
    'list' {
        $p = Get-TargetProcess
        "进程 $($p.ProcessName) pid=$($p.Id)"
        foreach ($h in [TjcWin]::Windows([uint32]$p.Id)) {
            $r = New-Object TjcWin+RECT
            [void][TjcWin]::GetWindowRect($h, [ref]$r)
            $w = $r.Right - $r.Left; $ht = $r.Bottom - $r.Top
            $t = [TjcWin]::Title($h)
            $c = [TjcWin]::ClassName($h)
            if ($w -le 0 -or ($t -eq '' -and $w -lt 300 -and $ht -lt 100)) { continue }
            "  h={0} vis={1} cls='{2}' title='{3}' rect={4},{5} {6}x{7}" -f `
                $h, [TjcWin]::IsWindowVisible($h), $c, $t, $r.Left, $r.Top, $w, $ht
        }
    }
    'capture' {
        $p = Get-TargetProcess
        $h = Get-TargetWindow -Process $p
        if (-not $Out) { $Out = Join-Path $env:TEMP ("tjc_editor_{0:HHmmss}.png" -f (Get-Date)) }
        $info = Save-WindowImage -Handle $h -Path $Out
        "窗口 '$([TjcWin]::Title($h))' -> $($info.path)  ($($info.width)x$($info.height))"
    }
    'click' {
        if (-not $PSBoundParameters.ContainsKey('X')) { throw 'click 需要 -X 与 -Y' }
        $p = Get-TargetProcess
        $h = Get-TargetWindow -Process $p
        [void][TjcWin]::ShowWindow($h, 9)
        [void][TjcWin]::SetForegroundWindow($h)
        Start-Sleep -Milliseconds 500
        $fg = [TjcWin]::Title([TjcWin]::GetForegroundWindow())
        if ($fg -ne [TjcWin]::Title($h)) { Write-Warning "前台窗口是 '$fg'，不是目标窗口 —— 点击可能落错地方" }
        [TjcWin]::Click($X, $Y)
        "已点击 ($X,$Y)"
    }
    'build' {
        $p = Get-TargetProcess
        $h = Get-TargetWindow -Process $p
        [void][TjcWin]::ShowWindow($h, 9)
        [void][TjcWin]::SetForegroundWindow($h)
        Start-Sleep -Milliseconds 500
        [TjcWin]::Click($CompileX, $CompileY)
        "已点击「编译」($CompileX,$CompileY)，等待新 .tft ..."

        $root = Join-Path $env:APPDATA 'USART HMI\work'
        $before = @{}
        Get-ChildItem $root -Recurse -Filter *.tft -ErrorAction SilentlyContinue |
            ForEach-Object { $before[$_.FullName] = $_.LastWriteTime }
        $deadline = (Get-Date).AddSeconds($WaitSeconds)
        while ((Get-Date) -lt $deadline) {
            Start-Sleep -Seconds 2
            $fresh = Get-ChildItem $root -Recurse -Filter *.tft -ErrorAction SilentlyContinue |
                Where-Object { -not $before.ContainsKey($_.FullName) -or $before[$_.FullName] -ne $_.LastWriteTime } |
                Sort-Object LastWriteTime -Descending | Select-Object -First 1
            if ($fresh -and (-not $Name -or $fresh.Name -like "*$Name*")) {
                "新产物: $($fresh.FullName)  ($($fresh.Length) B, $($fresh.LastWriteTime))"
                return
            }
        }
        throw "等待 $WaitSeconds 秒仍未见新 .tft —— 编译可能失败，用 capture 看编辑器输出面板"
    }
}
