# 星语皮肤工坊 · Linux x86_64

Linux 版基于 [Nova-skin-studio](https://github.com/Violet-Ever86/Nova-skin-studio/tree/eef88ca69ce99d106dba4948558dffc807ad1eb0) 的 beta 分支，工坊版本 1.0.6.3-beta.14.1。Qt 6 界面使用原有 C++ 核心和 [Nova 1.0.6.3-beta.14 排版与皮肤引擎](https://github.com/nova-ime/nova-macos/tree/d808dbcbd71684c85a46ab9ffbe53f52abd691b1/nova-ui)。运行时离线工作，不切换输入法，不安装插件，不登录或向 GitHub 投稿。

## 启动

本地构建完成的源码目录及解压后的成品目录均可直接启动。路径含空格时请用引号。

~~~bash
./nova-skin-studio
./nova-skin-studio "/path/我的主题.novaplugin"
./nova-skin-studio --version
~~~

运行需要 Linux x86_64、Python 3.10+、PySide6（Qt Widgets、Svg）、libzip、libpng、zlib 和与构建环境相容的 C++ 运行库。建议安装 Noto Sans CJK SC。当前本地包在 Arch 系发行版构建，使用系统动态库，在较老发行版上请从源码重新构建。缺失原作所用的 Windows 字体时，预览回退到本机字体，插件仍保留字体名称。

需要让客户端在 PATH 中查找命令时，可手动执行下列安装命令。默认前缀为 ~/.local，命令放入 bin，应用放入 lib/nova-skin-studio，同时提供桌面入口及图标。安装脚本不改 PATH 或默认文件关联。可追加 --prefix 指定其他前缀，卸载时使用相同前缀。

~~~bash
./install.sh
./install.sh --uninstall
~~~

## 操作

- 通过「作品信息」填写名称、作者、许可、来源、版本、简介和自定义 README。新建主题可直接编辑配色与排版。颜色输入支持 #RRGGBB 和 #RRGGBBAA。点击色块可使用 Qt 取色器，屏幕取色能力取决于桌面权限。
- 「取样建框」接受静态 PNG。选一角镜像建框，或选一条边设置圆角、重复或拉伸。整图九宫格模式拖选中央可伸缩区域，四个切片按左、上、右、下排列。在框体属性里设置包围范围、最小尺寸和内容留白。
- 「添加装饰」和拖入多张 PNG 均可创建图层。拖动装饰，点击上方手柄镜像，拖动右上角旋转或右下角缩放。方向键微调，Shift 加速或按 15° 旋转。框体与装饰的前后关系由「层级」控制，同层级用 ↑ ↓ 排序。上沿和下沿支持重复、等距分布及拉伸。
- 滚轮缩放，中键平移，Ctrl+0 适应窗口，F6 隐藏辅助线。「模拟」轮播九种候选场景。「保存」旁的下拉菜单可输出当前场景的透明 PNG。
- Ctrl+S 保存。纯色作品生成基础插件，带框作品生成静态 v1 插件。只有装饰时先存 .novaskin 工程，建框后按 Ctrl+Shift+S 另存插件。Ctrl+Z 撤销，Ctrl+Shift+Z 重做。Ctrl+E 导出按显示尺寸优化的插件副本。静态图片在客户端需要对应的静态皮肤渲染支持。
- 对已有插件原位保存保留同类型插件 ID 和版本。另存新插件分配独立 ID。若磁盘内容变动，原位保存会停止。最低版本至少为 1.0.6.3，输入文件要求更高时沿用较高值。
- 原位保存或另存插件时，旁边的 .nova/ 保存原件和未合并的编辑参数。移动作品时请一并复制。仅重开成品时能编辑九宫格和图层，旋转、镜像及透明度已合并到 PNG。单独保存的 .novaskin 包含原件，适合作为本地工程，和 Windows 的私有编辑缓存不互通。发布时只需要 .novaplugin。
- 「本地作品库」可选择含插件、工程或上游 gallery 案例的文件夹。打开 theme.json 浏览一组案例，打开 examples/案例名/design.json 创建带来源的副本。案例版权各自独立，请核对 theme.json 的 license、allowRemix 及原始来源。成品包不附带社区图片。

## 从源代码构建及测试

需要 Bash、CMake 3.25+、Make、支持 C++17 浮点 to_chars 的编译器、libzip/libpng/zlib 开发包以及上述运行环境。第一次构建下载文件清单 linux/deps.sha256 中固定的头文件、许可和 Nova 引擎源码，逐个检查 SHA-256 后放在 build/deps，可复用缓存离线构建。

~~~bash
./build-linux.sh
tests/linux/isolated.sh python3 tests/linux/exercise.py
~~~

构建执行 CTest，并将成品放到 dist/nova-skin-studio-linux-x86_64 和同名 .tar.gz。隔离图形测试还需要 dbus-run-session、xvfb-run、xauth 和 xwininfo。完整验证可指定官方 nova-plugins 仓库、本地 gallery 的 skins 子目录以及截图目录。

~~~bash
tests/linux/isolated.sh python3 tests/linux/exercise.py \
  --market /path/to/nova-plugins --gallery /path/to/gallery/skins \
  --screenshots build/screenshots
~~~

## 来源与许可

本 Fork 新增的 Linux 移植代码采用 GNU GPL 第 3 版（GPL-3.0-only）。适用范围见源码根目录的 NOTICE，全文见 LICENSE。构建产物的 licenses 目录包含同一份许可说明与全文。

上游工坊的 main、beta 及 v1.0.6.3-beta.14.1 未声明仓库级许可。原有代码、图标、社区作品和第三方依赖保留各自权利，分发组合产物前请核实相应授权。Nova UI 采用 GPL-3.0，nlohmann-json 和 PicoSHA2 采用 MIT。系统 Qt、libzip、libpng 和 zlib 使用各自许可。关于资源限制及编辑快照，见源码中的 docs/project.md。
