# GitHub 按需同步

本项目对应私有仓库：<https://github.com/kuukihitori-svg/cross-cultural-animation>，分支 `main`。

本项目已改为一次性按需上传，没有后台定时任务。你说“上传”时，Codex 会同步一次；在当前对话中，每轮工作结束前也会同步一次。没有文件修改时不会产生空提交，已有待上传提交仍会重试上传。关闭对话、关闭 Codex 或仅在其他应用保存文件，都不会自行触发上传。

文件必须先保存到磁盘；应用中尚未保存的内容不会上传。PPTX、DOCX、PDF 等项目文件会按 Git 跟踪规则上传，`.gitignore` 仍排除常见凭据、私钥、Office 临时文件、缓存和 `.github-sync/` 日志。删除本地文件也会从 GitHub 最新版本中删除，旧版本仍留在 Git 历史中。需要忽略的其他文件请加入 `.gitignore`；已经被 Git 跟踪的文件不会因加入忽略规则而自动停止跟踪。

## 手动上传一次

前提：本文件夹已经初始化为 Git 仓库，`origin` 指向上述地址，当前分支为 `main`，并已完成 GitHub 登录。脚本不保存密码或令牌，也不会弹出登录窗口。

在本项目目录打开 PowerShell，执行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\sync-github.ps1
```

脚本支持 `-GitPath` 指定 Git 程序位置；默认位置不存在时会尝试从系统 PATH 查找 Git。

日志位于 `.github-sync\日期.log`。`Upload completed` 表示上传成功；`ERROR` 后面说明失败原因。

## 大批素材分两次传送

GitHub 对单次推送设置 [2 GiB 上限](https://docs.github.com/en/get-started/using-git/troubleshooting-the-2-gb-push-limit)。全部 PNG 可以保留，通过分批提交并依次推送来控制每次传送量；不要先创建两个提交，再一次性推送两个提交。

脚本新增可选 `-Paths`，只暂存指定的项目内文件或目录。路径按字面名称处理，不使用通配符；不接受项目外路径、`.git`、符号链接或目录联接。`.gitignore` 对缓存、凭据和日志的排除仍生效，所有分支、远端、冲突、锁和单文件大小检查仍执行。如果暂存区已有范围外的修改，脚本停止并保留暂存内容。

这次丽兹素材待全部生成和复核完成后，先传人物透明序列 `LZ001`–`LZ022`。在项目目录的 PowerShell 中执行以下第一条命令；`-Command` 让路径数组在子 PowerShell 内绑定：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '$batchPaths = @(1..22 | ForEach-Object { "丽兹素材库\人物透明序列\LZ{0:D3}" -f $_ }); & ".\tools\sync-github.ps1" -Paths $batchPaths; exit $LASTEXITCODE'
```

确认第一批日志出现 `Upload completed`，再运行第二条命令，补上传其余文件和完整索引：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\sync-github.ps1
```

第一批失败时，继续使用第一条命令重试，不要先运行第二条。`-Paths` 限制本次暂存范围，已有未上传的本地提交仍会推送。两条命令组成这轮素材上传，不会创建定时任务、监控或后台轮询。后续普通修改仍使用默认的单次上传命令。

## 上传失败时

- **断网或连接失败**：本地提交保留，下次按需运行会重试上传；没有新文件变化时也会重试。
- **登录失效**：在交互式终端重新完成 GitHub 登录及推送，再执行单次上传。
- **GitHub 上有其他修改**：推送可能被拒绝。本地提交保留；获取远端修改并解决分支差异后再上传。脚本不会自动拉取、重置、丢弃本地修改或强制推送。
- **普通文件超过 100 MiB**：日志会列出文件并停止提交、上传，暂存区保留。选择用 Git LFS 管理该文件，或将其排除并从 Git 暂存区/历史中正确移除后再上传。仅添加忽略规则不能移除已有的暂存或提交内容；Git LFS 本体仍受账户配额约束。
- **origin、分支变更或正在合并/变基**：脚本停止，手动处理完成后再上传。

在其他电脑或 GitHub 网页修改过仓库后，应先合并远端修改，再上传本文件夹的修改。
