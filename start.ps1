$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $project
$env:UV_CACHE_DIR = Join-Path $project '.uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $project '.uv-python'
if (-not $env:PORT) { $env:PORT = '7860' }
$expectedModelPath = if ($env:QWEN_IMAGE_MODEL_DIR) { $env:QWEN_IMAGE_MODEL_DIR } else { 'E:\install build\Qwen-Image-2.1' }
$running = $null
try {
    $running = Invoke-RestMethod -Uri "http://127.0.0.1:$env:PORT/api/status" -TimeoutSec 2
} catch { }
if ($running.max_references -eq 10 -and $running.model_path -eq $expectedModelPath) {
    Write-Host "应用已运行：http://127.0.0.1:$env:PORT"
    exit 0
}
if ($running.max_references -eq 10 -and $running.model_path) {
    throw "端口 $env:PORT 上运行的是使用旧模型目录的应用：$($running.model_path)。请先关闭旧应用，或设置其他 PORT。"
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw '未找到 uv。请先安装 uv（https://docs.astral.sh/uv/getting-started/installation/）。'
}
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    $bundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if (Test-Path -LiteralPath $bundledPython) {
        uv venv --python $bundledPython .venv
    } else {
        uv venv --python 3.11 --managed-python .venv
    }
    if ($LASTEXITCODE -ne 0) { throw '创建 Python 环境失败。' }
}

$python = Join-Path $project '.venv\Scripts\python.exe'
& $python -c 'import torch, torchvision, bitsandbytes, diffusers, transformers, fastapi, uvicorn, multipart, PIL, accelerate; from diffusers import QwenImage21Pipeline'
if ($LASTEXITCODE -ne 0) {
    uv pip install --python $python --index-url https://download.pytorch.org/whl/cu128 'torch>=2.7' 'torchvision>=0.20'
    if ($LASTEXITCODE -ne 0) { throw '安装 PyTorch 失败。' }
    uv pip install --python $python -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw '安装应用依赖失败。' }
    New-Item -ItemType Directory -Path (Join-Path $project '.uv-cache') -Force | Out-Null
    $archive = Join-Path $project '.uv-cache\diffusers-e0abab83.zip'
    if (-not (Test-Path -LiteralPath $archive)) {
        Invoke-WebRequest -Uri 'https://codeload.github.com/huggingface/diffusers/zip/e0abab83b5df05de9e7abd788643c1a7c1e42e28' -OutFile $archive
    }
    uv pip install --python $python $archive
    if ($LASTEXITCODE -ne 0) { throw '安装 Diffusers 失败。' }
}

& $python -m uvicorn app:app --host 127.0.0.1 --port $env:PORT

