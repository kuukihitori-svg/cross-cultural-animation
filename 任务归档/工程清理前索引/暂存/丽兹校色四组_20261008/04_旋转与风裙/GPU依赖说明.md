# 可选GPU环境

不复制宿主Python虚拟环境，包内含官方SAM源ZIP与SAM2.1tiny模型及provenance SHA。先 `python tools/prepare_colour_task_runtime.py --extract-sam-source`校验并解压。再独立创建`.sam2venv`，安装Torch2.7.1+cu128、torchvision0.22.1（官方PyTorch CUDA12.8 index）、Pillow/NumPy、hydra-core1.3.2、iopath0.1.10、tqdm等官方SAM依赖，`SAM2_BUILD_CUDA=0`、`SAM2_BUILD_ALLOW_ERRORS=1`关闭可选扩展编译，然后从已解压SAM目录以 `pip install --no-build-isolation -e <源目录>`安装。以官方setup.py列出的依赖为准。先核对torch.cuda.is_available和实际设备，不声称包复制就保证CUDA可用。

脚本 `tools/propose_sam2_image_seeds.py` / `propose_sam2_tracks.py`只产生候选。所有mask_path历史绝对路径需另建runtime提示；保存旧/新prompt SHA，模型源/模型SHA也需校验。推理后原Source每帧实际看，精确覆盖人工提示帧，再与原RGB实看校正。未安装GPU也可按真实原像素手工建立JSON几何。
