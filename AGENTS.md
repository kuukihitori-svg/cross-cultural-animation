# 项目协作约定

## GitHub 上传

- 用户已取消后台定时同步。不要创建或重新启用计划任务、轮询、文件监控或定时上传。
- 当前对话的约定：每轮工作完成后，在最终回复前上传一次项目文件；用户明确说“上传”时也执行一次。
- 使用现有的一次性脚本：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\sync-github.ps1`。
- 目标为私有仓库 `https://github.com/kuukihitori-svg/cross-cultural-animation.git`，分支为 `main`，遵守 `.gitignore`。
- 没有文件变化时不创建空提交；已有待上传的本地提交仍需推送。
- 上传失败时保留本地修改和提交，在回复中说明失败原因；不要强制推送、重置或丢弃修改。
- 这里记录的是协作约定，不是关闭对话时执行的程序钩子。对话外不会自行上传。
