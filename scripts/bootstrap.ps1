# 一键启动 / 自动建环境脚本（PowerShell）
# 用户双击 start.bat 即可，全程无需安装任何东西（首次会自动准备 Python 环境）。
param(
    [switch]$Console,
    [switch]$ForceSync,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$VenvPythonW = Join-Path $Root ".venv\Scripts\pythonw.exe"
$UvPath = Join-Path $Root ".tools\uv.exe"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Write-Ok([string]$Text) {
    Write-Host "    OK  $Text" -ForegroundColor Green
}

function Write-Warn2([string]$Text) {
    Write-Host "    !!  $Text" -ForegroundColor Yellow
}

function Fail([string]$Text, [string]$Hint = "") {
    Write-Host ""
    Write-Host "[启动失败] $Text" -ForegroundColor Red
    if ($Hint) { Write-Host $Hint -ForegroundColor Yellow }
    Write-Host ""
    Read-Host "按回车键退出"
    exit 1
}

function Start-App {
    if ($NoLaunch) {
        Write-Host ""
        Write-Host "环境已就绪（-NoLaunch：不启动界面）。" -ForegroundColor Green
        return
    }
    if ($Console) {
        Write-Host ""
        Write-Host "以控制台模式启动（关闭窗口即退出）…" -ForegroundColor Cyan
        & $VenvPython -m asr_transcriber
    } else {
        Write-Host ""
        Write-Host "启动 ASR Transcriber…" -ForegroundColor Green
        $pythonW = $VenvPythonW
        if (-not (Test-Path $pythonW)) { $pythonW = $VenvPython }
        Start-Process -FilePath $pythonW -ArgumentList "-m", "asr_transcriber" -WorkingDirectory $Root
        Write-Host "已启动（窗口可能延迟几秒出现）。本窗口将在 3 秒后自动关闭。" -ForegroundColor DarkGray
        Start-Sleep -Seconds 3
    }
}

Write-Host "ASR Transcriber · 一键启动" -ForegroundColor Magenta
Write-Host "项目目录：$Root"

# ---------------------------------------------------------------------------
# 1. 环境已就绪则直接启动
# ---------------------------------------------------------------------------
if ((Test-Path $VenvPython) -and (-not $ForceSync)) {
    $probe = & $VenvPython -c "import PySide6, asr_transcriber" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "已检测到可用虚拟环境，直接启动"
        Start-App
        exit 0
    }
    Write-Warn2 "现有环境不完整，尝试自动修复"
}

# ---------------------------------------------------------------------------
# 2. 寻找可用的 Python 3.12
# ---------------------------------------------------------------------------
Write-Step "检查 Python 3.12"
$BasePython = $null
$pyLauncher = Get-Command "py" -ErrorAction SilentlyContinue
if ($pyLauncher) {
    $candidate = & py -3.12 -c "import sys;print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $candidate) {
        $BasePython = $candidate.Trim()
        Write-Ok "找到 Python 3.12：$BasePython"
    }
}
if (-not $BasePython) {
    Write-Warn2 "未找到 Python 3.12，将尝试由 uv 自动下载独立 Python"
}

# ---------------------------------------------------------------------------
# 3. 准备 uv
# ---------------------------------------------------------------------------
Write-Step "检查 uv"
$uv = $null
if (Test-Path $UvPath) {
    $uv = $UvPath
} else {
    $onPath = Get-Command "uv" -ErrorAction SilentlyContinue
    if ($onPath) { $uv = $onPath.Source }
}
if (-not $uv -and $BasePython) {
    Write-Host "    未找到 uv，使用 pip 安装到当前 Python…"
    & $BasePython -m pip install --disable-pip-version-check -i https://pypi.tuna.tsinghua.edu.cn/simple uv 2>&1 | Out-Null
    $scripts = & $BasePython -c "import sysconfig;print(sysconfig.get_paths()['scripts'])" 2>$null
    if ($scripts) {
        $candidate = Join-Path $scripts.Trim() "uv.exe"
        if (Test-Path $candidate) {
            New-Item -ItemType Directory -Force -Path (Join-Path $Root ".tools") | Out-Null
            Copy-Item $candidate $UvPath -Force
            $uv = $UvPath
        }
    }
}
if ($uv) {
    Write-Ok "uv：$uv"
} else {
    Fail "找不到 uv，也无法自动安装。" "请检查网络后重试，或手动安装 uv（pip install uv）。"
}

# ---------------------------------------------------------------------------
# 4. 创建 / 同步环境
# ---------------------------------------------------------------------------
if (-not (Test-Path $VenvPython)) {
    Write-Step "创建虚拟环境（首次启动需要几分钟）"
    if ($BasePython) {
        & $uv venv --python $BasePython .venv
    } else {
        & $uv venv --python 3.12 .venv
    }
    if ($LASTEXITCODE -ne 0) { Fail "创建虚拟环境失败。" }
}

Write-Step "安装 / 校验依赖（torch 较大，首次约 2-3 GB）"
$syncArgs = @("sync", "--extra", "qwen", "--extra", "whisper", "--extra", "vad")
if ($ForceSync) { $syncArgs += @("--reinstall-package", "asr-transcriber") }
& $uv @syncArgs
if ($LASTEXITCODE -ne 0) {
    Fail "依赖安装失败。" "请确认网络可访问 https://download.pytorch.org 与清华 PyPI 镜像后重试。"
}
if (-not (Test-Path $VenvPython)) { Fail "虚拟环境创建失败：找不到 $VenvPython" }

$preflight = & $VenvPython -c "import PySide6, qfluentwidgets, asr_transcriber; print('ok')" 2>&1
if ($LASTEXITCODE -ne 0) {
    Fail "环境自检失败：$preflight" "请把以上信息反馈给开发者，或删除 .venv 后重新启动。"
}
Write-Ok "环境就绪"

Start-App
exit 0
