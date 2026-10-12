# 1008 全片下载

请先登录有本私有仓库访问权限的 GitHub 账号。这里提供 2026-10-12 全片迁移基线，原内容和音轨保留。

- **1008-full-preview.mp4**：约 222 MB，手机和 Windows 可下载播放。
- **1008-full-project.zip**：约 1.33 GB，完整 Kdenlive 工程与 89 份原媒体。

点击对应文件，再点击 **Download raw file / 下载原始文件**。文件经 Git LFS 保存；不要从页面复制 LFS 指针文字，也不要用仓库“Download ZIP”代替完整工程包。

Windows：完整解压工程包，安装 `fonts/1008-SourceHanSansCN.ttf`，重启 Kdenlive 24.12.3 或更新版本，再打开解压目录中的 `1008_全片可编辑.kdenlive`。所有文件夹需要一起保留。

手机用于下载与观看 MP4；编辑 `.kdenlive` 工程需要桌面版 Kdenlive。剪映不能直接打开此 Kdenlive 工程。

迁移差异与后续编辑方法见 [migration-notes.md](migration-notes.md)。`checksums.json` 给出包与预览的 SHA-256。全部 12,703 帧已完整解码核验，原 AAC 音轨与原片一致；工程通过保存、重开及移目录打开检查。
