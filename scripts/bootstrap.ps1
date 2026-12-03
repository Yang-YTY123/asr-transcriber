#Requires -Version 5.1
<#
.SYNOPSIS
    ASR Transcriber 一键启动脚本：在裸机上准备全部运行环境，然后打开界面。

.DESCRIPTION
    设计目标：出厂 Windows 11（没有 Python、没有 uv、没有 ffmpeg）双击 start.bat 即可，
    用户只需要等待下载。脚本依次完成：

      1. 定位/下载 uv（官方独立二进制，GitHub 直连失败时走 ghproxy 镜像）
      2. 用 uv 准备 Python 3.12 虚拟环境（系统 py 启动器只作为加速路径）
      3. 预置 PyTorch（下载官方 cu128 wheel 后直接解压，绕开 uv 解压超大 wheel 卡死的问题）
      4. uv sync 安装其余依赖
      5. 下载便携 ffmpeg 到 .tools\ffmpeg 并注入当前进程 PATH
      6. 预检 PySide6 / torch / ffmpeg，然后启动 GUI

    所有下载都带断点续传与镜像回退；失败时给出可执行的下一步并写日志。
    日志：.tools\logs\bootstrap.log
#>
[CmdletBinding()]
param(
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ToolsDir = Join-Path $ProjectRoot ".tools"
$VenvDir = Join-Path $ProjectRoot ".venv"
$LogDir = Join-Path $ToolsDir "logs"
$BootstrapLog = Join-Path $LogDir "bootstrap.log"
$UvExe = Join-Path $ToolsDir "uv.exe"
$WheelCache = Join-Path $ToolsDir "wheels"
$FfmpegHome = Join-Path $ToolsDir "ffmpeg"
$Script:Steps = New-Object System.Collections.ArrayList
$Script:StepStart = Get-Date

New-Item -ItemType Directory -Force -Path $ToolsDir, $LogDir, $WheelCache | Out-Null

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $line = "[{0}] [{1}] {2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Level, $Message
    Add-Content -Path $BootstrapLog -Value $line -Encoding UTF8
    switch ($Level) {
        "ERROR" { Write-Host $Message -ForegroundColor Red }
        "WARN"  { Write-Host $Message -ForegroundColor Yellow }
        "OK"    { Write-Host $Message -ForegroundColor Green }
        default { Write-Host $Message }
    }
}

function Fail {
    param([string]$Message, [string]$Hint)
    Write-Log $Message "ERROR"
    if ($Hint) { Write-Log $Hint "WARN" }
    Write-Log "完整日志：$BootstrapLog" "WARN"
    exit 1
}

function Step {
    param([string]$Name, [scriptblock]$Action)
    $start = Get-Date
    Write-Log "==> $Name"
    & $Action
    $elapsed = ((Get-Date) - $start).TotalSeconds
    [void]$Script:Steps.Add([pscustomobject]@{ Step = $Name; Seconds = [math]::Round($elapsed, 1) })
    Write-Log ("    完成，用时 {0:N1}s" -f $elapsed) "OK"
}

function Get-RemoteFile {
    param([string]$Url, [string]$Destination)
    # 用 .NET HttpClient 流式下载：curl 在本机对 download.pytorch.org 的 HTTP/2 全量请求会挂起，
    # 而 HttpClient 走 HTTP/1.1 稳定；断点续传用 Range，避免失败重下 2.7GB。
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Add-Type -AssemblyName System.Net.Http
    $existing = 0
    if (Test-Path $Destination) { $existing = (Get-Item $Destination).Length }
    $client = New-Object System.Net.Http.HttpClient
    $client.Timeout = [TimeSpan]::FromMinutes(90)
    $request = New-Object System.Net.Http.HttpRequestMessage([System.Net.Http.HttpMethod]::Get, $Url)
    $request.Headers.UserAgent.ParseAdd("ASR-Transcriber-Bootstrap/0.1")
    if ($existing -gt 0) {
        $request.Headers.Range = New-Object System.Net.Http.Headers.RangeHeaderValue($existing, $null)
    }
    $response = $client.SendAsync($request, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
    $code = [int]$response.StatusCode
    if ($code -eq 200 -and $existing -gt 0) { $existing = 0 }
    if ($code -ne 200 -and $code -ne 206) { throw "HTTP $code：$Url" }
    $stream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
    $mode = if ($existing -gt 0) { [System.IO.FileMode]::Append } else { [System.IO.FileMode]::Create }
    $file = [System.IO.File]::Open($Destination, $mode, [System.IO.FileAccess]::Write)
    try {
        $buffer = New-Object byte[] (1048576)
        $total = 0
        $reported = 0
        while (($read = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $file.Write($buffer, 0, $read)
            $total += $read
            if ($total - $reported -ge 268435456) {
                $reported = $total
                Write-Log ("      本次已下载 {0:N0} MB（文件 {1:N0} MB）" -f ($total / 1MB), ($file.Length / 1MB))
            }
        }
    } finally {
        $file.Close()
        $stream.Close()
        $client.Dispose()
    }
    if (-not (Test-Path $Destination) -or (Get-Item $Destination).Length -eq 0) { throw "下载失败：$Url" }
}

function Get-FirstAvailable {
    param([string[]]$Urls, [string]$Destination, [string]$Label)
    foreach ($url in $Urls) {
        try {
            Write-Log "    下载 $Label：$url"
            Get-RemoteFile -Url $url -Destination $Destination
            Write-Log ("    已下载 {0:N1} MB" -f ((Get-Item $Destination).Length / 1MB))
            return
        } catch {
            Write-Log "    镜像失败，尝试下一个：$($_.Exception.Message)" "WARN"
        }
    }
    throw "$Label 下载失败（已尝试所有镜像）"
}

function Expand-ZipTo {
    param([string]$Zip, [string]$Destination)
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    $tar = Join-Path $env:SystemRoot "system32\tar.exe"
    if (Test-Path $tar) {
        & $tar -xf $Zip -C $Destination
        if ($LASTEXITCODE -ne 0) { throw "解压失败：$Zip" }
        return
    }
    Expand-Archive -LiteralPath $Zip -DestinationPath $Destination -Force
}

function Find-FileRecursive {
    param([string]$Directory, [string]$FileName)
    return Get-ChildItem -Path $Directory -Recurse -File -Filter $FileName -ErrorAction SilentlyContinue | Select-Object -First 1
}

# ---------------------------------------------------------------------------
# 0. 日志与镜像配置
# ---------------------------------------------------------------------------
Write-Log ("ASR Transcriber 启动准备：" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Write-Log "项目目录：$ProjectRoot"

# uv 下载独立 Python 的镜像（GitHub 直连不通时使用）；已有环境变量时尊重用户设置
if (-not $env:UV_PYTHON_INSTALL_MIRROR) {
    $env:UV_PYTHON_INSTALL_MIRROR = "https://ghproxy.net/https://github.com/astral-sh/python-build-standalone/releases/download"
}
if (-not $env:UV_PYTHON_INSTALL_DIR) {
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $ToolsDir "pythons"
}

# ---------------------------------------------------------------------------
# 1. 探测可用的 Python 3.12（只作为加速路径，不要求系统一定存在）
# ---------------------------------------------------------------------------
$BasePython = $null
if (-not $env:ASR_BOOTSTRAP_IGNORE_SYSTEM_PYTHON -and (Get-Command py -ErrorAction SilentlyContinue)) {
    try {
        $candidate = & py -3.12 -c "import sys;print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $candidate -and (Test-Path $candidate.Trim())) {
            $BasePython = $candidate.Trim()
            Write-Log "使用系统 Python 3.12：$BasePython"
        }
    } catch {
        $BasePython = $null
    }
}
if (-not $BasePython) {
    Write-Log "未发现系统 Python 3.12，将由 uv 下载独立 Python。" "WARN"
}

# ---------------------------------------------------------------------------
# 2. 自举 uv（官方独立二进制，不依赖任何 Python）
# ---------------------------------------------------------------------------
function Install-Uv {
    $tempZip = Join-Path $ToolsDir "uv.zip"
    $extractDir = Join-Path $ToolsDir "uv-extract"
    if (Test-Path $extractDir) { Remove-Item -Recurse -Force $extractDir }
    Get-FirstAvailable -Label "uv" -Destination $tempZip -Urls @(
        "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip",
        "https://ghproxy.net/https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip",
        "https://ghfast.top/https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip"
    )
    Expand-ZipTo -Zip $tempZip -Destination $extractDir
    $found = Find-FileRecursive -Directory $extractDir -FileName "uv.exe"
    if (-not $found) { throw "uv 压缩包中找不到 uv.exe" }
    Copy-Item -LiteralPath $found.FullName -Destination $UvExe -Force
    Remove-Item -Recurse -Force $extractDir
    Remove-Item -Force $tempZip
}

$Uv = $null
if (Test-Path $UvExe) {
    $Uv = $UvExe
} else {
    $onPath = Get-Command uv -ErrorAction SilentlyContinue
    if ($onPath) {
        $Uv = $onPath.Source
        Write-Log "使用 PATH 中的 uv：$Uv"
    } else {
        Step "下载 uv（官方独立二进制）" { Install-Uv }
        $Uv = $UvExe
    }
}
Write-Log "uv 版本：$(& $Uv --version)"

# ---------------------------------------------------------------------------
# 3. 创建虚拟环境（uv 负责下载 Python 3.12）
# ---------------------------------------------------------------------------
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$NeedVenv = -not (Test-Path $VenvPython)
if ($NeedVenv) {
    Step "创建虚拟环境（Python 3.12）" {
        if (Test-Path $VenvDir) { Remove-Item -Recurse -Force $VenvDir }
        if ($BasePython) {
            & $Uv venv --python $BasePython $VenvDir
        } else {
            & $Uv venv --python 3.12 $VenvDir
        }
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
            throw "创建虚拟环境失败（可能是 Python 下载失败，请检查网络后重试）"
        }
    }
} else {
    Write-Log "复用已有虚拟环境：$VenvDir"
}

$SitePackages = Join-Path $VenvDir "Lib\site-packages"

# ---------------------------------------------------------------------------
# 4. 预置 PyTorch（直接解压官方 wheel，绕开 uv 解压大 wheel 卡死）
# ---------------------------------------------------------------------------
function Get-LockVersion {
    param([string]$Package)
    $lockPath = Join-Path $ProjectRoot "uv.lock"
    if (-not (Test-Path $lockPath)) { return $null }
    $text = Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8
    $pattern = 'name = "' + [regex]::Escape($Package) + '"\s*\r?\nversion = "([^"]+)"'
    $versions = @([regex]::Matches($text, $pattern) | ForEach-Object { $_.Groups[1].Value })
    if ($versions.Count -eq 0) { return $null }
    $windows = @($versions | Where-Object { $_ -like "*+cu*" })
    if ($windows.Count -gt 0) { return $windows[0] }
    return $versions[0]
}

function Get-TorchIndex {
    $pyproject = Join-Path $ProjectRoot "pyproject.toml"
    $text = Get-Content -LiteralPath $pyproject -Raw -Encoding UTF8
    $match = [regex]::Match($text, "download\.pytorch\.org/whl/([a-zA-Z0-9]+)")
    if ($match.Success) { return $match.Groups[1].Value }
    return "cu128"
}

function Install-TorchWheels {
    New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null
    $index = Get-TorchIndex
    $torchVersion = Get-LockVersion "torch"
    $audioVersion = Get-LockVersion "torchaudio"
    if (-not $torchVersion) { throw "无法从 uv.lock 读取 torch 版本" }
    $packages = @(
        @{ Name = "torch"; Version = $torchVersion },
        @{ Name = "torchaudio"; Version = $audioVersion }
    )
    foreach ($pkg in $packages) {
        if (-not $pkg.Version) { continue }
        $fileName = "{0}-{1}-cp312-cp312-win_amd64.whl" -f $pkg.Name, $pkg.Version
        $urlFileName = $fileName -replace '\+', '%2B'
        $destination = Join-Path $WheelCache $fileName
        $url = "https://download.pytorch.org/whl/$index/$urlFileName"
        if (-not (Test-Path $destination) -or (Get-Item $destination).Length -lt 1MB) {
            # 官方 CDN 偶尔会挂起不再传输；国内镜像作为回退（速度约 0.7~1 MB/s，仅慢但可用）。
            $mirrors = @(
                $url,
                "https://mirror.sjtu.edu.cn/pytorch-wheels/$index/$urlFileName",
                "https://mirrors.aliyun.com/pytorch-wheels/$index/$urlFileName"
            )
            Get-FirstAvailable -Label $fileName -Destination $destination -Urls $mirrors
        } else {
            Write-Log ("    使用已缓存 wheel：{0}（{1:N0} MB）" -f $fileName, ((Get-Item $destination).Length / 1MB))
        }
        & (Join-Path $env:SystemRoot "system32\tar.exe") -xf $destination -C $SitePackages
        if ($LASTEXITCODE -ne 0) { throw "解压 $fileName 失败" }
    }
    if (-not (Test-Path (Join-Path $SitePackages "torch\__init__.py"))) {
        throw "PyTorch 解压后仍不完整，请删除 .tools\wheels 后重试"
    }
}

$TorchInstalled = Test-Path (Join-Path $SitePackages "torch\__init__.py")
if (-not $TorchInstalled) {
    Step "预置 PyTorch CUDA 运行时（约 2.7 GB）" { Install-TorchWheels }
} else {
    Write-Log "PyTorch 已存在，跳过预置。"
}

# ---------------------------------------------------------------------------
# 5. uv sync 安装其余依赖
# ---------------------------------------------------------------------------
$syncArgs = @("sync", "--extra", "qwen", "--extra", "whisper", "--extra", "vad")
Step "安装 Python 依赖（uv sync）" {
    $stdout = Join-Path $LogDir "uv-sync.out.log"
    $stderr = Join-Path $LogDir "uv-sync.err.log"
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Uv
    $psi.Arguments = ($syncArgs -join " ")
    $psi.WorkingDirectory = $ProjectRoot
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $syncProcess = New-Object System.Diagnostics.Process
    $syncProcess.StartInfo = $psi
    [void]$syncProcess.Start()
    $stdoutTask = $syncProcess.StandardOutput.ReadToEndAsync()
    $stderrTask = $syncProcess.StandardError.ReadToEndAsync()
    $finished = $syncProcess.WaitForExit(2400000)
    if (-not $finished) {
        try { $syncProcess.Kill() } catch { }
        throw "依赖安装超过 40 分钟仍未完成，已终止。请重试，或查看 $stderr"
    }
    $stdoutText = $stdoutTask.Result
    $stderrText = $stderrTask.Result
    Set-Content -LiteralPath $stdout -Value $stdoutText -Encoding UTF8
    Set-Content -LiteralPath $stderr -Value $stderrText -Encoding UTF8
    if ($syncProcess.ExitCode -ne 0) {
        $stderrText -split "`r?`n" | Select-Object -Last 25 | ForEach-Object { if ($_) { Write-Log $_ "WARN" } }
        throw "依赖安装失败（uv sync 退出码 $($syncProcess.ExitCode)），详情见 $stderr"
    }
}

# ---------------------------------------------------------------------------
# 6. 便携 ffmpeg（不弹 UAC、不需要重启）
# ---------------------------------------------------------------------------
function Install-FfmpegFromWheel {
    # PyPI 的 imageio-ffmpeg 轮子里自带 Windows ffmpeg 可执行文件（约 39 MB 轮子 / 100 MB exe），
    # 国内 PyPI 镜像速度远快于 GitHub/gyan 的整包下载，也不需要 UAC。
    $wheel = Join-Path $ToolsDir "imageio_ffmpeg.whl"
    $pypiBase = if ($env:ASR_PYPI_MIRROR) { $env:ASR_PYPI_MIRROR.TrimEnd("/") } else { "https://pypi.tuna.tsinghua.edu.cn" }
    $indexUrl = "$pypiBase/simple/imageio-ffmpeg/"
    Write-Log "    查询 PyPI 镜像：$indexUrl"
    $page = Invoke-WebRequest -Uri $indexUrl -UseBasicParsing -TimeoutSec 60
    $pattern = 'href="([^"]*imageio_ffmpeg-([0-9]+\.[0-9]+\.[0-9]+)-py3-none-win_amd64\.whl[^"]*)"'
    $candidates = [regex]::Matches($page.Content, $pattern)
    if ($candidates.Count -eq 0) { throw "PyPI 镜像上没有 Windows 轮子" }
    $latest = $candidates | Sort-Object { [version]$_.Groups[2].Value } | Select-Object -Last 1
    $href = ($latest.Groups[1].Value -replace '#.*$', '')
    $fileUrl = [System.Uri]::new([System.Uri]$indexUrl, $href).AbsoluteUri
    Write-Log "    下载 ffmpeg 便携包：$($latest.Groups[2].Value)（$fileUrl）"
    Get-RemoteFile -Url $fileUrl -Destination $wheel
    $extract = Join-Path $ToolsDir "ffmpeg-wheel"
    if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
    Expand-ZipTo -Zip $wheel -Destination $extract
    $exe = Find-FileRecursive -Directory $extract -FileName "ffmpeg*.exe"
    if (-not $exe) { throw "wheel 中找不到 ffmpeg 可执行文件" }
    if (Test-Path $FfmpegHome) { Remove-Item -Recurse -Force $FfmpegHome }
    $bin = Join-Path $FfmpegHome "bin"
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    Copy-Item -Path $exe.FullName -Destination (Join-Path $bin "ffmpeg.exe") -Force
    Remove-Item -Recurse -Force $extract
    Remove-Item -Force $wheel
}

function Install-PortableFfmpeg {
    try {
        Install-FfmpegFromWheel
        return
    } catch {
        Write-Log "    PyPI 便携包方式失败，回退到压缩包：$($_.Exception.Message)" "WARN"
    }
    $tempZip = Join-Path $ToolsDir "ffmpeg.zip"
    $extractDir = Join-Path $ToolsDir "ffmpeg-extract"
    if (Test-Path $extractDir) { Remove-Item -Recurse -Force $extractDir }
    Get-FirstAvailable -Label "ffmpeg（便携版）" -Destination $tempZip -Urls @(
        "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
        "https://ghproxy.net/https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
        "https://ghfast.top/https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
    )
    Expand-ZipTo -Zip $tempZip -Destination $extractDir
    $exe = Find-FileRecursive -Directory $extractDir -FileName "ffmpeg.exe"
    if (-not $exe) { throw "ffmpeg 压缩包中找不到 ffmpeg.exe" }
    if (Test-Path $FfmpegHome) { Remove-Item -Recurse -Force $FfmpegHome }
    New-Item -ItemType Directory -Force -Path $FfmpegHome | Out-Null
    Copy-Item -Path (Join-Path $exe.Directory.FullName "*") -Destination $FfmpegHome -Recurse -Force
    Remove-Item -Recurse -Force $extractDir
    Remove-Item -Force $tempZip
}

$FfmpegBin = Join-Path $FfmpegHome "bin"
$PortableFfmpeg = Test-Path (Join-Path $FfmpegBin "ffmpeg.exe")
$SystemFfmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $PortableFfmpeg -and (-not $SystemFfmpeg -or $env:ASR_FORCE_FFMPEG_PORTABLE)) {
    Step "准备便携 ffmpeg（约 100 MB，无需管理员权限）" { Install-PortableFfmpeg }
    $PortableFfmpeg = Test-Path (Join-Path $FfmpegBin "ffmpeg.exe")
}
if ($PortableFfmpeg) {
    $env:PATH = "$FfmpegBin;$env:PATH"
    Write-Log "使用便携 ffmpeg：$FfmpegBin"
} elseif ($SystemFfmpeg) {
    Write-Log "使用系统 PATH 中的 ffmpeg：$($SystemFfmpeg.Source)"
} else {
    Fail "找不到可用 ffmpeg。" "请重试（脚本会自动下载便携版）；若反复失败，可从 https://www.gyan.dev/ffmpeg/builds/ 下载并解压，把 bin 目录加入 PATH。"
}

# ---------------------------------------------------------------------------
# 7. 预检：Python 包、torch/CUDA、ffmpeg
# ---------------------------------------------------------------------------
Step "预检运行环境" {
    & $VenvPython -c "import PySide6, qfluentwidgets, asr_transcriber" 2>&1 | ForEach-Object { Write-Log $_ "WARN" }
    if ($LASTEXITCODE -ne 0) {
        throw "Python 依赖不完整。请删除 .venv 后重新运行 start.bat；若仍失败请查看 $BootstrapLog"
    }
    $torchCheck = & $VenvPython -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())" 2>&1
    if ($LASTEXITCODE -ne 0) {
        $torchCheck | ForEach-Object { Write-Log $_ "WARN" }
        throw "PyTorch 不可用。请删除 .venv 与 .tools\wheels 后重试；显卡驱动问题请先运行 nvidia-smi 确认。"
    }
    Write-Log ($torchCheck | Select-Object -Last 1)
    $ffmpegExe = if ($PortableFfmpeg) { Join-Path $FfmpegBin "ffmpeg.exe" } else { "ffmpeg" }
    $ffmpegOutput = & $ffmpegExe -version 2>&1
    $ffmpegCode = $LASTEXITCODE
    if ($ffmpegCode -ne 0) { throw "ffmpeg 无法执行：$ffmpegExe" }
    Write-Log ($ffmpegOutput | Select-Object -First 1)
}

# ---------------------------------------------------------------------------
# 8. 汇总耗时并启动
# ---------------------------------------------------------------------------
$total = ((Get-Date) - $Script:StepStart).TotalSeconds
Write-Log "---- 本次准备耗时 ----"
foreach ($row in $Script:Steps) { Write-Log ("  {0,-32} {1,8:N1}s" -f $row.Step, $row.Seconds) }
Write-Log ("  合计                             {0,8:N1}s" -f $total)
Write-Log "环境已就绪。"

if ($NoLaunch) {
    Write-Host "环境已就绪（-NoLaunch：不启动界面）。"
    exit 0
}

$pythonw = Join-Path $VenvDir "Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $VenvPython }
Write-Log "启动界面：$pythonw -m asr_transcriber"
Start-Process -FilePath $pythonw -ArgumentList "-m", "asr_transcriber" -WorkingDirectory $ProjectRoot
