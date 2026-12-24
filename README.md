# LH Vto3DGS Studio

在 Windows 本地把一段环绕视频训练成静态 3D Gaussian Splatting 模型。中文网页负责参数、日志和项目管理，交互式查看使用独立的 Brush 窗口。

**Video → sampled PNGs → COLMAP camera poses → optional BiRefNet masks → Brush → Gaussian PLY**

## 快速开始

准备 Windows x64、支持 CUDA 的 NVIDIA 显卡、近期驱动和完整的 64 位 Python 3.11–3.13。建议先用 720p 测试，确认能解算相机后再增加分辨率。需要足够的本地空间来保存原图、抠图和多个模型。

下载源码并解压，在项目目录的 PowerShell 中执行：

```powershell
.\setup.ps1
.\start.cmd
```

安装脚本创建独立的 `.venv`，使用 pip 安装 OpenCV 和 NumPy，下载官方 Windows 版 Brush v0.3.0 与 COLMAP 4.2.1 CUDA，并在解压前核对 SHA-256。使用 `.\setup.ps1 -Python 'D:\Python313\python.exe'` 可指定解释器。已有同名可执行文件会被复用，请仅使用可信的工具目录。

若本地策略不允许运行脚本，可手动执行 `python -m venv .venv`、`.\.venv\Scripts\python.exe -m pip install -r requirements.txt`，然后分别解压 [Brush](https://github.com/ArthurBrussee/brush/releases/tag/v0.3.0) 和 [COLMAP](https://github.com/colmap/colmap/releases/tag/4.2.1) 至以下路径：

```text
tools/
  brush/brush_app.exe
  colmap/bin/colmap.exe
```

双击 `start.cmd`，在自动打开的浏览器中选择本地视频。服务仅监听 127.0.0.1 的随机端口。保留终端，使用完毕后先停止任务，再在终端按 Ctrl+C 退出。一次只启动一个工作台，避免重复占用 GPU。请勿将端口转发到公网。

## 训练

1. 选择 MP4、MKV、MOV 等 OpenCV 可解码的文件。输入应为固定姿势、固定焦距、光照稳定的环绕视频。音频不参与训练。
2. 选择预设，按需修改长边、抽帧数、步数、高斯点上限与焦距系数。较低分辨率不会被放大。均匀按帧号抽样，变速、停顿、插帧或重复帧会影响视角分布。
3. 相机求解使用原图。默认固定针孔相机焦距为长边的 2.5 倍，适用于部分远摄人物素材。广角、裁切或焦距变化的视频可能需要修改系数或预处理。24 张以内全配对匹配，更多视角使用连续匹配。选择注册最多的子模型，少于 80% 时停止。注册率高也可能得到错误轨迹，请检查多个视角。
4. 可选人物抠图。开始训练后查看日志，进度按最近导出的 PLY 更新。停止将结束该任务的子进程树，已有完整导出会保留。中断时正在写入的文件可能不完整。
5. 选择“查看模型”打开最新 PLY。可从项目目录的 `models` 中选取其他阶段。高斯 PLY 需要专用查看器，普通点云软件可能无法正确显示颜色和透明度。

| 预设 | 长边上限 | 帧数 | 步数 | 高斯点上限 |
|---|---:|---:|---:|---:|
| 快速预览 | 1280 | 48 | 3000 | 150000 |
| 标准 | 1920 | 96 | 11600 | 300000 |
| 高清 | 2560 | 120 | 30000 | 500000 |
| 精细 | 3840 | 160 | 50000 | 500000 |

高斯点上限不保证达到对应数量。4K 可能需要大量显存和系统内存。比较清晰度时建议固定视角数、步数和增密参数。单圈素材在俯仰角度较大时容易露出空洞。当前版本不含光流校正、骨骼驱动或网格转换。

## 可选人物抠图

默认安装可保留背景完成训练。人物抠图需要另行准备可信的 [BiRefNet_lite](https://huggingface.co/ZhengPeng7/BiRefNet_lite) 本地代码和权重，以及装有 CUDA 版 PyTorch、torchvision、transformers、timm、safetensors 和相应模型依赖的 Python。核对上游版本与许可证。程序将导入指定目录中的 Python 代码，仅使用你已审核的来源。

复制 `local.example.cmd` 为 `local.cmd`，按需设置变量。该配置是本机可执行脚本，请勿提交。

- `LH_PYTHON` 指向具备全部依赖的 python.exe。
- `LH_BIREF` 指向包含 `BiRefNet_lite/birefnet.py`、`BiRefNet_lite/BiRefNet_config.py` 和 `BiRefNet_lite/model.safetensors` 的父目录。模型须支持 `BiRefNet(bb_pretrained=False)`。抠图输入缩放至 1024×1024，再将蒙版还原到训练尺寸。
- `LH_TOOLS` 指定包含 brush 和 colmap 的目录。
- `LH_PROJECTS` 指定输出根目录，默认 `projects`。
- `LH_LIBRARY` 用分号分隔已有项目目录，每个目录含 `models/export_数字.ply`。可选 `config.json` 中的 resolution 和 steps 用于展示进度。

## 命令行与测试

将以下示例保存为 UTF-8 的 `job.json`，替换视频路径。命令行运行时需自行设置环境变量。

```json
{"video":"D:/video/orbit.mp4","frames":96,"resolution":1920,"steps":11600,"limit":300000,"mask":false,"focal":2.5}
```

```powershell
.\.venv\Scripts\python.exe -X utf8 pipeline.py --config job.json --job projects/demo
.\.venv\Scripts\python.exe -X utf8 test_studio.py
```

每次使用新的输出子目录，避免覆盖。测试使用临时合成视频和本地 HTTP 服务，无需显卡。网页启动的任务在输出根目录保留同名 JSON 与日志，其中可能包含本机路径。不要公开这些文件。提交前检查 `git status`。默认仅跟踪源码清单，增加新源文件时请同步调整 `.gitignore`。

## 开源范围

本仓库的工作台代码采用 [MIT](LICENSE)。[Brush](https://github.com/ArthurBrussee/brush)、[COLMAP](https://github.com/colmap/colmap)、BiRefNet 及其权重、依赖和用户素材各自适用上游条款。仓库不包含第三方二进制包、模型权重、视频或训练结果。
