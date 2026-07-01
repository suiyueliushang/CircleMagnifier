# 🔍 CircleMagnifier

> Windows 平台圆形放大镜工具，支持鼠标聚焦高亮效果

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)
![Platform](https://img.shields.io/badge/Platform-Windows-informational?logo=windows)
![License](https://img.shields.io/badge/License-MIT-green)

---

## ✨ 功能特性

### 🔎 圆形放大镜
- 圆形放大镜跟随鼠标实时显示
- **临时模式**：按住 `Alt` 激活，松开即关闭
- **持续模式**：双击 `Alt` 锁定，点击鼠标或按任意键退出
- 可调节放大倍数（1.5x ~ 10.0x）
- 可调节显示半径（50 ~ 400px）
- 可选十字准线与参数信息叠加显示
- 支持两种显示位置：**鼠标旁边**（默认）/ **鼠标正中央**
- 纯 Win32 分层窗口实现，无边框、鼠标穿透、置顶显示

### 🔦 鼠标聚焦（Spotlight）
- 类似 PowerToys「鼠标查找」效果
- 双击 `Ctrl` 开启/关闭：鼠标周围保留亮圆，圆外覆盖半透明暗色遮罩
- 聚焦圆大小实时可调（60 ~ 500px，默认 200px）
- 外部区域暗度可调（20% ~ 94%，默认 50%）
- 聚焦区域亮度可调（50% ~ 200%，默认原色）
- 全屏遮罩零拷贝渲染，120fps 流畅跟随

### 🖥️ 系统托盘
- 常驻系统托盘，右键菜单一级直达所有设置
- 动态显示聚焦模式开启状态
- 支持独立重置放大镜 / 聚焦参数

---

## 📸 预览

