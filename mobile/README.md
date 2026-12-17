# 摩尔质量计算器手机版

安卓用户可以直接[下载 APK](https://github.com/Supercluster732/Auto-Origin/releases/download/mobile-v1.1/MolarCalculator.apk)，支持 Android 8.0 及以上，需使用较新的 Android System WebView。安装包内置计算器和周期表，无需联网。iPhone 使用下方的网页 App 方式，可从[发布页](https://github.com/Supercluster732/Auto-Origin/releases/tag/mobile-v1.1)下载站点包。

点“元素周期表”可搜索 118 种元素，支持中文名、符号和原子序数。点“全表缩览”可看完整布局。选中 H 至 Bi 范围内的元素后，点“插入”即可替换化学式选区或在光标位置插入。部分手机字体可能缺少超重元素的汉字，可按符号或序号查找。

构建安卓包时将 JAVA_HOME 指向 JDK 21、ANDROID_HOME 指向包含 platforms/android-35 和 build-tools/35.0.0 的 SDK，在 Windows 项目根目录执行 `python -m mobile.apk`。首次构建生成的专用签名密钥和密码保存在已忽略的 `.molar-signing` 目录。请加密备份并保密，后续覆盖安装需沿用同一密钥并递增 AndroidManifest.xml 中的 versionCode。

使用项目 Python 环境在仓库根目录运行 `python -m mobile.build`。构建时直接读取桌面程序的 83 种原子量，修改原子量表后需重新构建。安装 Node.js 后可运行 `python -m mobile.verify` 重新构建并比对两个模式的结果。

- `dist/molar-mobile.html` 是独立文件，可用支持本地 JavaScript 的浏览器打开。文件预览器可能无法运行计算器。
- `dist/molar-mobile.zip` 是完整的静态站点包。将解压后的 6 个文件放在同一个 HTTPS 站点目录，保留文件名，确保 sw.js 按 JavaScript 提供。只发布这个目录即可。
- 安卓用 Chrome 打开站点，从菜单选择安装或添加到主屏幕。iPhone 用 Safari 打开站点，在分享菜单中选择添加到主屏幕。首次从主屏幕打开时保持联网，等到页面底部显示“可离线使用”再断网。清除网站数据后需要重新联网加载。

输入化学式后自动计算。默认示例为 1 g 水。切换到反推时，输入框里的数字按已选元素的质量解释。英文句点用于小数，结晶水用 * 或 ·。全部计算在本机完成，无需 Origin。
