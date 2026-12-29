# 星语皮肤工坊 · Linux x86_64

在 Linux 上制作和编辑 Nova 输入法的主题与图片皮肤。支持 PNG 取样建框、九宫格切片、装饰图层、主题配色、字体排版、九种候选场景和 .novaplugin 导入导出。编辑器离线运行，无需启动输入法。

这是 [Violet-Ever86/Nova-skin-studio](https://github.com/Violet-Ever86/Nova-skin-studio) 的 Linux 移植分支。工坊对应 1.0.6.3-beta.14.1，目标客户端为 Nova 1.0.6.3-beta.14。

> [GPL-3.0-only](LICENSE) 仅适用于本 Fork 新增的 Linux 移植部分。上游代码及素材的授权范围见 [NOTICE](NOTICE)。

## 构建与运行

需要 Python 3.10+、PySide6、CMake 3.25+、Make、C++17 编译器以及 libzip、libpng、zlib 的开发包。首次构建会下载并校验固定版本的依赖。

~~~bash
git clone --branch linux https://github.com/Hikari16665/Nova-skin-studio-linux.git
cd Nova-skin-studio-linux
./build-linux.sh
./nova-skin-studio
~~~

可用以下命令直接打开已有作品。

~~~bash
./nova-skin-studio "/path/我的主题.novaplugin"
~~~

[使用与安装指南](README-Linux.md) · [Linux 验证记录](docs/linux-validation.md) · [上游插件格式](docs/project.md)

## 分支与目录

| 分支 | 内容 |
| --- | --- |
| [linux](https://github.com/Hikari16665/Nova-skin-studio-linux/tree/linux) | 默认分支。Linux Qt 界面和原生接口位于 linux/，图形与安装测试位于 tests/linux/ |
| [main](https://github.com/Hikari16665/Nova-skin-studio-linux/tree/main) | 创建 Fork 时的上游主分支 |
| [beta](https://github.com/Hikari16665/Nova-skin-studio-linux/tree/beta) | 创建 Fork 时的上游实验分支，Linux 移植的基础 |
| [gallery](https://github.com/Hikari16665/Nova-skin-studio-linux/tree/gallery) | 上游社区作品，使用前请核对每个作品的署名、许可与改编条件 |

上游核心位于 `src/`，Windows 前端位于 `windows/`，测试位于 `tests/`。

## 社区作品与投稿

可从[上游社区作品库](https://github.com/Violet-Ever86/Nova-skin-studio/tree/gallery)获取案例，也可在 [Nova 官方插件市场](https://github.com/nova-ime/nova-plugins)查找已上架的插件。使用素材前请核对署名与许可。

Linux 版支持离线编辑。解压社区作品后，用「本地作品库」打开 `theme.json` 浏览案例，或直接打开单个案例的 `design.json`。保存改编作品时会生成独立副本并保留来源。

上游 Windows 实验版 Beta.14.1 支持通过 GitHub 投稿，也可离线保存投稿包。**在线提交的工程在审核前就会公开。** 详见[上游投稿说明](https://github.com/Violet-Ever86/Nova-skin-studio/blob/v1.0.6.3-beta.14.1/docs/relay.md)。

### 上游 Windows 版本

| 工坊 | 对应 Nova | 功能 |
| --- | --- | --- |
| [正式版 EXE](https://github.com/Violet-Ever86/Nova-skin-studio/releases/download/v1.0.6.2/NovaSkinStudio-1.0.6.2.exe) | 1.0.6.2 | 基础配色、字体和排版 |
| [实验版 EXE · Beta.14.1](https://github.com/Violet-Ever86/Nova-skin-studio/releases/download/v1.0.6.3-beta.14.1/NovaSkinStudio-1.0.6.3-beta.14.1.exe) | 1.0.6.3-beta.14 | 静态图片、屏幕取色、GitHub 社区投稿 |

## 许可

本 Fork 新增的 Linux 移植代码采用 [GNU GPL 第 3 版](LICENSE)（GPL-3.0-only）。[许可范围](NOTICE)列明了适用文件。上游工坊未声明仓库级许可，原有代码、图标和社区素材保留各自权利。分发包含这些内容的构建产物前，请另行核实授权。
