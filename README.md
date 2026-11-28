# Qwen Image Studio

使用本地 `Qwen-Image-2.1` 权重的生图和多图参考网页应用。支持文生图、1–10 张参考图、透明背景、比例与分辨率、步数、随机种子、负面提示词和引导强度。参考图按页面从左到右的顺序传给模型，可在提示词中使用“图1”“图2”等称呼。

## 单独下载模型权重

GitHub 仓库只包含应用代码，**不包含模型权重**。本应用只需要完整的 [`Qwen/Qwen-Image-2.1`](https://huggingface.co/Qwen/Qwen-Image-2.1) 模型；无需另下同系列的提示词改写模型或旧版 Qwen-Image。模型文件约 33 GB，请先确认目标磁盘有至少 40 GB 空间。已经下载完整模型的用户可以跳过本节。

以下步骤在 Windows PowerShell 中执行。下载目录以 `E:\install build\Qwen-Image-2.1` 为例；**路径中有空格，命令里的引号不要删**。

1. [安装 uv](https://docs.astral.sh/uv/getting-started/installation/)，然后重新打开 PowerShell，运行 `uv --version`，确认命令可用。启动应用时也会用到 uv。
2. 使用 ModelScope 下载整个模型仓库到应用默认读取的位置：

   ```powershell
   uvx --from modelscope-hub modelscope download Qwen/Qwen-Image-2.1 --local-dir "E:\install build\Qwen-Image-2.1"
   ```

   首次执行时，`uvx` 会自动准备下载工具。下载的是模型文件，不是在线生图服务；大文件传输需要一些时间。若中断，可再次运行同一命令。也可以改用 Hugging Face 下载，**两条下载命令任选一条即可**：

   ```powershell
   uvx hf download Qwen/Qwen-Image-2.1 --local-dir "E:\install build\Qwen-Image-2.1"
   ```

   [ModelScope 模型页面](https://modelscope.cn/models/Qwen/Qwen-Image-2.1) · [Hugging Face 下载命令说明](https://huggingface.co/docs/huggingface_hub/guides/cli#download-to-a-local-folder)。
3. 下载结束后检查目录：

   ```powershell
   Test-Path -LiteralPath "E:\install build\Qwen-Image-2.1\model_index.json"
   Get-ChildItem -LiteralPath "E:\install build\Qwen-Image-2.1" -Directory
   ```

   第一条命令应输出 `True`；第二条应能看到 `text_encoder`、`transformer`、`vae`、`scheduler` 和 `processor` 等子目录。缺少文件时重新执行第 2 步。
4. 如果模型保存在别处，在启动应用的**同一个 PowerShell 窗口**设置路径，再运行启动脚本：

   ```powershell
   $env:QWEN_IMAGE_MODEL_DIR = "D:\AI\Qwen-Image-2.1"
   powershell -ExecutionPolicy Bypass -File .\start.ps1
   ```

   请把示例目录换成自己的实际目录，并确保该目录下直接包含 `model_index.json`。

## 启动（Windows / NVIDIA）

1. 按上节下载模型；若模型已在 `E:\install build\Qwen-Image-2.1`，直接继续。
2. 双击 `启动应用.cmd`，或在 PowerShell 中运行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\start.ps1
   ```

   若运行环境尚未安装，脚本会用 `uv` 创建独立 Python 环境并安装 PyTorch、Diffusers 等依赖。Diffusers 使用其官方仓库的固定源码归档，PyTorch 从官方 CUDA 12.8 索引安装。首次安装需要联网。
3. 浏览器访问 `http://127.0.0.1:7860`。首次生成需要加载模型，可能耗时较久。

默认在加载时将视觉模型和文本编码器量化为 4 位，以适配 16 GB 显存和 32 GB 内存。已在 RTX 5080 上验证 **两张参考图、1K 输出、512 参考图细节、10 步**可完成生成。4 位量化可能影响画质；2K、更多参考图或更高参考图细节仍可能显存不足。显存报错时先降低分辨率、降低参考图细节或减少参考图。生成文件和参数保存在 `generated/`。

如需换模型目录，启动前设置环境变量 `QWEN_IMAGE_MODEL_DIR`。如需改变端口，设置 `PORT`。服务只监听本机 `127.0.0.1`。

## 说明

- 负面提示词只有在引导强度大于 1 时生效，模型默认引导强度为 1。
- 透明背景会在提示词前加入模型推荐的 RGBA 指令，输出始终为 PNG。
- 页面中的多张图是模型的条件输入，结果取决于提示词；可明确写出每张图承担的角色。
- 此项目使用模型文件时应遵守其目录中的 `LICENSE`。
