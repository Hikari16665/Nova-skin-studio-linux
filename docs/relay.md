# GitHub 授权与社区投稿

> 在工坊创造，在社区分享，在星语相遇。

Beta 用 GitHub 账号提交公开的社区 PR。工坊不要求注册独立账号，不需要自建收件服务器、投稿码或数据库。离线保存和导出随时可用。社区收录、工坊 Fork 待审和官方 PR 是三个独立阶段。

## 配置一次，创作者无需自行注册应用

当前 Beta 已内置 [Nova Skin Studio · 星语皮肤工坊](https://github.com/settings/applications/4150481) 的公开 Client ID，普通创作者无需配置。工坊使用 GitHub [设备授权](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps#device-flow)。不要在程序、工程、脚本或环境变量里配置 Client Secret、个人令牌或开发者 Git 凭证。

维护者在开发者终端运行[常规构建](development.md)即可。独立发行的衍生项目请注册并使用自己的 OAuth App，在构建前设置 MSBuild 属性 `StudioGitHubClientId` 覆盖默认值，并为应用启用 Device Flow。需要不带内置 ID 的测试构建时，清除该属性并设置 `StudioOffline=true`。仅在没有内置 ID 时才读取运行时环境变量 `STUDIO_GITHUB_CLIENT_ID`。

未配置时显示「GitHub 未配置」。授权范围为 [public_repo](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps)，可读写该账号有权限操作的公开仓库，范围超出单个工坊仓库。客户端限定写入目标为工坊社区投稿分支和社区 PR。创作者端不会向官方市场仓库推送。

## 创作者操作

1. 打开「快速投稿」，确认公开文件、署名、许可和投稿范围。社区默认收录整个主题，只有素材的主题也可以参加。勾选官方代投后，多案例主题默认选中所有案例。可先清空选择，再勾选要送审的案例并确认各自版本。更改范围后需重新确认授权。
2. 点击「授权并投稿」。首次授权时点击「使用 GitHub 授权」，仅在 GitHub 官方设备授权页输入工坊本次显示的设备码。设备码只用于 GitHub 登录。拒绝、取消或超时后可重新发起。
3. 登录成功后确认 GitHub 账号、公开范围和投稿去向。至此还未创建仓库或上传作品。点击确认后，工坊会创建或复用该账号下的公开工坊 Fork，提交新的独立分支，向工坊的 `gallery` 分支发起 PR。仓库所有者直接在工坊仓库创建投稿分支。
4. 使用「查看 PR」或「我的投稿」在浏览器核对审核进度。浏览器需登录对应 GitHub 账号。相同内容重试会查询原 PR。关闭的 PR 请按审核意见修订后重新提交。

**确认公开前请仔细检查。** 工程在审核前即可从公开 Fork 或分支获取。仅上传社区工程、公开素材和投稿声明。申请官方代投时还会公开所选案例的插件 ID、版本、复建摘要、最低版本及自定义 README。插件文件、参考原图、编辑草稿和凭据不进入 Gallery。删除分支无法撤回已经公开的内容。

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

**维护已收录的主题**　需要补充授权时，原作者可用单独的社区 PR 更新该主题的 `submission`，保留已校验的文件清单。只列出明确授权的案例。核对投稿前的公开工程 ZIP 摘要、原作者账号、原作与复建包内容。已发表的单款可在配方中提供独立的 `description` 和 `preserveResolution: true`，用保存模式保留原始图层分辨率。旧配方继续使用主题简介和普通导出模式。必须用支持对应配方的工坊构建复验摘要。

**入队**　维护者核对授权并合并社区 PR，等索引更新后同步本地 Gallery 和受信的官方仓库。在上述命令后追加 `--stage <社区PR编号>`。工具核对 PR 发起人、范围、原始文件、索引、官方基线和 Fork 归属，只推送到 [工坊 Fork](https://github.com/Violet-Ever86/nova-plugins/branches) 的 `studio/<社区PR编号>/<插件ID>/<官方基线前12位>` 分支。相同命令重复执行会比对远端提交的父提交和完整 Git 树，保留已入队的分支。入队后尚未向官方提交。

**送审**　目前由维护者按排期逐项办理，没有自动定时任务。确认应当送审后，将 `--stage` 改为 `--publish`，沿用同一社区 PR 编号。工具再次复建，确认待审分支与当前结果一致、统一 Fork 没有其他在审官方 PR 且本分支未曾送审，才会向 `nova-ime/nova-plugins` 开 PR。若上游基线变化，先按新基线重新入队并复核差异。合并或关闭后由维护者清理相关分支。仅在官方市场索引确认版本后提供市场入口。

## 无需 GitHub 账号的本地验证

在已归集原生库的 Windows 工作树运行以下命令。准备本地测试主题和固定官方仓库克隆。测试使用独立临时目录与模拟 HTTP 响应，不会发起真实登录、推送或 PR。

```powershell
dotnet build tests/windows -c Release
$env:STUDIO_TEST_THEME = '本地测试工程已保存的插件绝对路径'
$env:STUDIO_TEST_BUILDER = (Resolve-Path ./NovaSkinStudio-beta.exe).Path
$env:STUDIO_NOVAPLUGIN = (Resolve-Path out/official-pr-base/scripts/novaplugin.py).Path
python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
```
