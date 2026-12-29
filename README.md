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

保留上游的 src/ 核心、windows/ 前端和 tests/ 测试目录。Linux 版使用 Qt 6 和 C++ 原生核心，读取上游社区案例时生成独立副本。在线投稿请参考[上游说明](https://github.com/Violet-Ever86/Nova-skin-studio/blob/beta/docs/relay.md)。

## 许可

本 Fork 新增的 Linux 移植代码采用 [GNU GPL 第 3 版](LICENSE)（GPL-3.0-only）。[许可范围](NOTICE)列明了适用文件。上游工坊未声明仓库级许可，原有代码、图标和社区素材保留各自权利。分发包含这些内容的构建产物前，请另行核实授权。
