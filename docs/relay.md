# 邀请制投稿与统一代投

> 在工坊创造，在社区分享，在星语相遇。

这是 Beta 开发版的本地试用流程。公开部署、实际 Fork 权限和官方 CI 仍待验证。创作者无需 GitHub 账号。维护者负责作者身份、作品归属、授权与发布审核。

| 位置 | 内容 |
| --- | --- |
| 作者电脑 | 可编辑工程、离线 ZIP 和可选的本地候选插件 |
| 私有收件服务 | 社区 ZIP、范围、摘要、官方 README 和回执，投稿码只保存摘要 |
| 工坊 Gallery | 公开工程、素材、署名与索引。不得提交候选目录、私有回执或插件 |
| 维护端临时目录 | 从审核快照复建的候选插件和官方仓库工作副本，任务结束后清理 |
| 统一 Fork | 每个案例一条公开送审分支。审核期间文件可见，工坊不提供其安装入口 |
| 星语官方市场 | 官方审核和分发。工坊依据官方索引显示市场入口 |

## 在本机试用

用 Python 3.10+，从 beta 工作树运行。将数据库放在仅维护者可读写的私有目录，避开仓库和云同步目录。试用服务为单机串行收件进程，只监听回环地址。使用专用低权限账户，不向它配置任何 GitHub 凭证。

```powershell
$db = Join-Path $env:LOCALAPPDATA 'NovaStudio-relay.sqlite'
python -B tools/intake.py $db serve
```

在另一窗口设置同一个 `$db`。核对作者身份和所申请的主题 ID 后，以维护者身份签发该主题专用的投稿码。首次使用限 24 小时，成功后只能重试同一份请求和查询该回执。请私下交给作者，避免记录到日志。

```powershell
$db = Join-Path $env:LOCALAPPDATA 'NovaStudio-relay.sqlite'
python -B tools/intake.py $db invite sample
$env:STUDIO_SUBMISSION_URL = 'http://127.0.0.1:8765/v1/submissions'
.\NovaSkinStudio-beta.exe
```

在「快速投稿」确认收件地址、公开文件和授权范围。填写投稿码提交。查询进度时使用原码，无需重复勾选授权。仅社区投稿不会建立官方任务。材料包只可投稿社区。勾选官方时包含全部案例及插件 README，插件本身不会上传。更改范围或内容后重新领码。关闭环境变量后重启工坊即恢复离线模式。

HTTP 仅限本机试用。对外提供服务前需部署受控 HTTPS 入口，限制请求频率、大小、超时和存储配额，关闭授权头日志。制定收件数据留存与删除周期，备份数据库并限制访问权限。试用服务不包含账号注册、申诉系统或公开托管部署。

## 维护者审核

```powershell
python -B tools/relay.py $db list
$receipt = '替换为回执编号'
$review = Join-Path $env:TEMP $receipt
python -B tools/relay.py $db stage $receipt $review
```

1. 在新目录复核公开文件，另行检查命令输出中的官方 README 和代投范围。私有记录不要粘贴到 Gallery。核对原作者、授权、图片、署名和既有 ID 的更新权。发现问题可运行 `reject <回执>` 退回待审投稿。退回会清除该社区压缩包，保留回执状态。
2. 只把审核通过的主题目录放入独立 Gallery 的 `skins/`。更新已有主题时逐项核对差异，避免混入旧文件。按[社区维护流程](development.md#维护社区目录)校验并提交，核对索引。演练用临时的本地 gallery 分支，避免修改真实图库。
3. 确认社区收录后运行下列命令。系统逐文件比对该分支提交与收件工程的规范化内容，记录完整提交号。内容不一致时需重新投稿。相同插件 ID 的活动任务不会被覆盖。

```powershell
$gallery = (Resolve-Path ../Nova-skin-studio-gallery).Path
python -B tools/relay.py $db accept $receipt $gallery
python -B tools/relay.py $db list
```

## 复建与送审

维护端使用作者预检时相同版本的 Windows 工坊，以及可信的官方 nova-ime/nova-plugins 本地克隆。按任务选择一个插件 ID。以下命令默认只在本地检查，不推送、不创建 PR。

```powershell
$upstream = (Resolve-Path out/official-pr-base).Path
$builder = (Resolve-Path ./NovaSkinStudio-beta.exe).Path
$pidToSend = '替换为插件 ID'
python -B tools/relay.py $db build $receipt $pidToSend $gallery $upstream $builder
```

- 工坊在临时目录从设计复建插件。版本、署名、许可、插件 ID 和完整文件 SHA-256 须与投稿记录一致。构建器或依赖版本差异导致摘要不符时停止。不要手改凭据或摘要。
- 官方工具目录固定到经过复核的 Git 树。只更新上游内容时可随新主线重建索引。脚本变动须先复核并更新 `tools/prepare_official.py` 中的 `SCRIPTS` 和离线基线 `BASE`。
- 已有插件默认阻止覆盖。核实原作者授权并检查市场记录后，可用 `--update-from <当前官方包的 SHA-256>` 指定更新对象。版本仍须通过官方脚本。未发送的任务可用 `cancel <回执> <插件 ID>` 取消。
- **公开操作**　仅在代投身份已获授权、统一 Fork 已存在、官方主线及社区已同步时，才为上述 build 命令追加 `--publish`。维护端通过 Git 和 GitHub CLI 使用已配置的维护者凭证。它会向 `Violet-Ever86/nova-plugins` 推送独立分支，向 `nova-ime/nova-plugins` 发起真实 PR。不会自动合并。
- **同步**　用 `sync <回执> <插件 ID> <官方本地克隆>` 查询 PR。中途失败时先同步，分支已推送但 PR 缺失时需核查分支并手动补开。合并后拉取最新官方主线，再同步以核对市场索引与包摘要。审核中仅允许一条在途 PR。若其他投稿已改变索引，先关闭旧 PR，更新基线后重新送审。
- **清理**　已关闭或合并的 PR 可运行 `cleanup <回执> <插件 ID>` 删除对应远端分支。分支头改变时拒绝删除。清理分支无法撤回已经公开的内容。

## 验证

```powershell
python -B tests/test_relay.py
dotnet build tests/windows -c Release
$env:STUDIO_TEST_THEME = '本地测试工程中已保存的插件绝对路径'
$env:STUDIO_TEST_BUILDER = (Resolve-Path ./NovaSkinStudio-beta.exe).Path
$env:STUDIO_NOVAPLUGIN = (Resolve-Path out/official-pr-base/scripts/novaplugin.py).Path
python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
```

集成测试仅连接临时本机端口，使用独立数据库和临时 Git 仓库。它会执行真实编辑器预检、重复上传、回执查询、工程复建和官方脚本校验。远端推送、PR 与上架状态使用模拟响应。
