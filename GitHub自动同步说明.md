# GitHub 自动同步

本项目对应私有仓库：<https://github.com/kuukihitori-svg/cross-cultural-animation>，分支 `main`。

设置完成后，Windows 在当前用户登录期间每分钟检查一次本文件夹；保存、增加或删除的文件会自动形成 Git 提交并上传。登录时也会触发一次。通常保存后约一分钟内上传，耗时还取决于文件大小和网络。电脑关机、休眠或用户退出登录时不会运行，恢复后会继续。文件必须先保存到磁盘；应用中尚未保存的内容不会上传。

正式 PPTX、DOCX、PDF 等文件会上传；`.gitignore` 排除了常见凭据、私钥、Office 临时文件、缓存和 `.github-sync/` 日志。删除本地文件也会从 GitHub 的最新版本中删除，旧版本仍留在 Git 历史中。需要忽略的其他文件请加入 `.gitignore`；已经被 Git 跟踪的文件不会因加入忽略规则而自动停止跟踪。

## 设置与手动运行

前提：本文件夹已经初始化为 Git 仓库，`origin` 指向上面的地址，当前分支为 `main`，并且已通过 Git Credential Manager 完成 GitHub 登录和一次推送。脚本不保存密码或令牌，后台不会弹出登录窗口。

在本项目目录打开 PowerShell，可手动同步一次：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\sync-github.ps1
```

注册当前用户每分钟同步任务（不需要管理员）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\register-github-sync.ps1
```

预览任务设置但不注册，可在注册命令末尾加 `-WhatIf`。任务名会打印出来，前缀是 `GitHubSync-cross-cultural-animation-`，后缀根据本项目的路径生成。重新运行注册脚本会更新同一个任务。同步脚本和注册脚本都支持 `-GitPath` 覆盖 Git 程序位置；如果默认位置不存在，会尝试从系统 PATH 查找 Git。

## 查看、暂停和恢复

日志位于 `.github-sync\日期.log`。`Upload completed` 表示上传成功；`ERROR` 后面说明失败原因。

本项目已启用的任务名是 `GitHubSync-cross-cultural-animation-da9a49cc`。以下命令可直接用于当前文件夹：

```powershell
Get-ScheduledTask -TaskName 'GitHubSync-cross-cultural-animation-da9a49cc' |
    Select-Object TaskName, State, Actions
```

暂停、恢复和查看运行结果：

```powershell
Disable-ScheduledTask -TaskName 'GitHubSync-cross-cultural-animation-da9a49cc' # 暂停后续运行
Enable-ScheduledTask -TaskName 'GitHubSync-cross-cultural-animation-da9a49cc'  # 恢复
Start-ScheduledTask -TaskName 'GitHubSync-cross-cultural-animation-da9a49cc'   # 立即运行一次
Get-ScheduledTaskInfo -TaskName 'GitHubSync-cross-cultural-animation-da9a49cc' # 上次运行时间与结果
Unregister-ScheduledTask -TaskName 'GitHubSync-cross-cultural-animation-da9a49cc' -Confirm:$false # 取消自动同步
```

## 上传失败时

- **断网或暂时连接失败**：本地提交保留，下次运行会重试上传；没有新文件变化时也会重试。
- **登录失效**：暂停任务，在交互式终端重新完成 GitHub 登录及推送，再恢复任务。
- **GitHub 上有其他修改**：推送可能被拒绝。本地提交保留；暂停任务，手动获取远端修改并解决分支差异，再恢复任务。脚本不会自动拉取、重置、丢弃本地修改或强制推送。
- **普通文件超过 100 MiB**：日志会列出文件并停止自动提交、上传，暂存区保留。先暂停任务，再选择用 Git LFS 管理该文件或将其排除并从 Git 暂存区/历史中正确移除，然后恢复。仅添加忽略规则不能移除已有的暂存或提交内容。Git LFS 指针文件很小，可通过该检查；LFS 本体仍受账户配额约束。
- **origin、分支变更或正在合并/变基**：脚本停止，待手动处理后恢复。

请在其他电脑或 GitHub 网页修改前暂停本电脑任务并规划合并；这套设置负责从本文件夹自动上传，适合以这台电脑为主要编辑位置。

计划任务参数参考：[Microsoft 触发器文档](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtasktrigger)、[任务设置文档](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtasksettingsset)、[当前用户运行方式](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtaskprincipal)。
