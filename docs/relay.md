# GitHub 授权与社区投稿

> 在工坊创造，在社区分享，在星语相遇。

Beta 用 GitHub 账号提交公开的社区 PR。工坊不要求注册独立账号，不需要自建收件服务器、投稿码或数据库。离线保存和导出随时可用。当前以模拟 GitHub 接口验证，实际账号授权和远端投稿仍待联调。

## 配置一次，创作者无需自行注册应用

维护者在 [GitHub 开发者设置](https://github.com/settings/developers) 创建工坊专用 OAuth App，启用 **Device Flow**。工坊使用[设备授权](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps#device-flow)，只需要公开的 **Client ID**。不要在程序、工程、脚本或环境变量里配置 Client Secret、个人令牌或开发者 Git 凭证。

在 PowerShell 的当前窗口试用未内置 ID 的程序。关掉此窗口不会影响其他进程。

```powershell
$env:STUDIO_GITHUB_CLIENT_ID = '替换为工坊专用公开ClientID'
.\NovaSkinStudio-beta.exe
```

正式构建时可以在开发者终端设置 MSBuild 属性。沿用[构建流程](development.md)，程序集中的配置优先于运行时环境变量。

```powershell
$env:StudioGitHubClientId = '替换为工坊专用公开ClientID'
pwsh -NoProfile -File windows/update-local.ps1
```

未配置时显示「GitHub 未配置」。授权范围为 [public_repo](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps)，可读写该账号有权限操作的公开仓库，范围超出单个工坊仓库。客户端限定写入目标为工坊社区投稿分支和社区 PR。创作者端不会向官方市场仓库推送。

## 创作者操作

1. 打开「快速投稿」，确认公开文件、署名、许可和投稿范围。社区默认选中，官方代投需主动申请。只有素材的主题可以参加社区投稿。
2. 点击「授权并投稿」。首次授权时点击「使用 GitHub 授权」，仅在 GitHub 官方设备授权页输入工坊本次显示的设备码。设备码只用于 GitHub 登录。拒绝、取消或超时后可重新发起。
3. 登录成功后确认 GitHub 账号、公开范围和投稿去向。至此还未创建仓库或上传作品。点击确认后，工坊会创建或复用该账号下的公开工坊 Fork，提交新的独立分支，向工坊的 `gallery` 分支发起 PR。仓库所有者直接在工坊仓库创建投稿分支。
4. 使用「查看 PR」或「我的投稿」在浏览器核对审核进度。浏览器需登录对应 GitHub 账号。相同内容重试会查询原 PR。关闭的 PR 请按审核意见修订后重新提交。

**确认公开前请仔细检查。** 工程在审核前即可从公开 Fork 或分支获取。仅上传社区工程、公开素材和投稿声明。申请官方代投时还会公开各案例的插件 ID、版本、复建摘要、最低版本及自定义 README。插件文件、参考原图、编辑草稿和凭据不进入 Gallery。删除分支无法撤回已经公开的内容。

授权保存在当前 Windows 用户的本地应用数据目录，使用 Windows DPAPI 加密。点击「清除此电脑的授权」清除本机缓存。要彻底撤销，请在 [GitHub 应用授权设置](https://github.com/settings/applications) 中撤销授权。授权失效后工坊会重新发起登录。

## 维护者审核

- 仅合并目标为 `gallery`、差异限定在一个 `skins/<主题 ID>/` 的社区 PR。核对 GitHub 实际 PR 发起人数字 ID 与 `theme.json` 中的 `submission.githubUserId`，更新时再和原主题比对。前端检查可被绕过，禁止根据署名或提交者自填字段自动批准。
- 核对素材、来源、作者及授权。二创的 `doc.parent` 记录直接父本 ID 和原始设计的 SHA-256。确认父本许可允许改编。父本不授予覆盖权限。历史未绑定主题由维护者单独复核。保留原工程及其本地标识可延续主题 ID。
- 在线上传限 500 个公开文件、128 MiB 压缩包、256 MiB 解压内容及 512 KiB 投稿清单。GitHub 请求限额或同名仓库冲突可能导致中断。修复后可重试，工坊不会强制覆盖分支。
- 合并后等待 [图库维护流程](development.md#维护社区目录) 完成，再同步本地 Gallery。审核结论、修改意见和排队状态使用 GitHub PR 记录。不要运行投稿分支提供的程序或脚本。

## 官方市场统一代投

一个维护者串行处理。使用受信任的 beta 工具、Windows 工坊构建和官方仓库克隆。默认命令只进行本地校验，在临时目录复建并核对完整插件摘要，运行官方收录脚本和索引检查，完成后清理。没有明确代投授权或内容发生变化时停止。

```powershell
$gallery = (Resolve-Path ../Nova-skin-studio-gallery).Path
$upstream = (Resolve-Path out/official-pr-base).Path
$builder = (Resolve-Path ./NovaSkinStudio-beta.exe).Path
python -B tools/relay.py $gallery <主题ID> <插件ID> $upstream $builder
```

上游脚本树变更须复核后更新 `tools/prepare_official.py` 的 `SCRIPTS` 和离线基线 `BASE`。已有官方 ID 默认拒绝覆盖。维护者确认作者更新权后可追加 `--update-from <现有官方插件SHA256>`。

**公开操作**　仅在维护者身份取得授权、统一 Fork 已建立并且已确认真实发布时，才追加 `--publish <已合并的社区PR编号>`。工具用维护者的 Git 和 GitHub CLI 核对社区 PR 发起人、分支、文件、索引及官方最新基线，检查统一 Fork 的上游和在审 PR，然后推送至 `Violet-Ever86/nova-plugins` 并向 `nova-ime/nova-plugins` 发起独立 PR。上游审核期间在 GitHub 查看进度。若推送后中断，请先检查分支与 PR，避免重复送审。合并或关闭后由维护者清理相应分支。只在官方市场索引确认版本后提供市场入口。

## 无需 GitHub 账号的本地验证

在已归集原生库的 Windows 工作树运行以下命令。准备本地测试主题和固定官方仓库克隆。测试使用独立临时目录与模拟 HTTP 响应，不会发起真实登录、推送或 PR。

```powershell
dotnet build tests/windows -c Release
$env:STUDIO_TEST_THEME = '本地测试工程已保存的插件绝对路径'
$env:STUDIO_TEST_BUILDER = (Resolve-Path ./NovaSkinStudio-beta.exe).Path
$env:STUDIO_NOVAPLUGIN = (Resolve-Path out/official-pr-base/scripts/novaplugin.py).Path
python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
```
