# ============================================================
# 系统托盘模块
# ============================================================
import threading
import ctypes

try:
    import pystray
    from pystray import MenuItem, Menu
    from PIL import Image, ImageDraw
    HAS_PYSTRAY = True
except ImportError:
    HAS_PYSTRAY = False
    print("[Tray] pystray 未安装，托盘功能不可用")


def create_tray_icon() -> "Image.Image":
    size = 64
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([8, 8, 44, 44], outline=(255, 255, 255), width=5)
    draw.line([38, 38, 56, 56], fill=(255, 255, 255), width=5)
    draw.line([20, 26, 32, 26], fill=(100, 200, 255), width=2)
    draw.line([26, 20, 26, 32], fill=(100, 200, 255), width=2)
    return img


def show_message_box(title: str, message: str, style: int = 0x40):
    ctypes.windll.user32.MessageBoxW(None, message, title, style)


# ── 档位表 ────────────────────────────────────────────────────
SPOTLIGHT_RADIUS_LEVELS = [
    ("极小  ( 60px)",  60),
    ("小    ( 80px)",  80),
    ("中小  (100px)", 100),
    ("中    (120px)", 120),
    ("中大  (150px)", 150),
    ("大    (200px)", 200),   # ← 默认
    ("大  (250px)", 250),
    ("极大  (300px)", 300),
    ("超大  (350px)", 350),
    ("超大  (400px)", 400),
    ("超大  (450px)", 450),
    ("超大  (500px)", 500),
    ("超大  (550px)", 550),
    ("超大  (600px)", 600),
]

SPOTLIGHT_DARKNESS_LEVELS = [
    ("微暗  (20%)",     51),
    ("较暗  (35%)",     89),
    ("中等  (50%)",    128),
    ("较深  (63%)",    160),
    ("深    (75%)",    191),
    ("极深  (87%)",    222),
    ("接近全黑 (94%)", 240),
]

SPOTLIGHT_BRIGHTNESS_LEVELS = [
    ("压暗  (50%)",  0.5),
    ("偏暗  (70%)",  0.7),
    ("原色  (100%)", 1.0),
    ("微亮  (120%)", 1.2),
    ("较亮  (140%)", 1.4),
    ("明亮  (160%)", 1.6),
    ("极亮  (200%)", 2.0),
]


class TrayManager:

    def __init__(self,
                 on_exit,
                 on_reset,
                 on_toggle_crosshair,
                 on_toggle_info,
                 on_set_mode_center,
                 on_set_mode_beside,
                 get_config,
                 get_spotlight):
        self.on_exit             = on_exit
        self.on_reset            = on_reset
        self.on_toggle_crosshair = on_toggle_crosshair
        self.on_toggle_info      = on_toggle_info
        self.on_set_mode_center  = on_set_mode_center
        self.on_set_mode_beside  = on_set_mode_beside
        self.get_config          = get_config
        self.get_spotlight       = get_spotlight
        self.icon                = None
        self._thread             = None

    def start(self):
        if not HAS_PYSTRAY:
            print("[Tray] 跳过托盘初始化")
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _refresh(self):
        if self.icon:
            self.icon.update_menu()

    def _run(self):
        from config import DisplayMode

        # ── 放大镜：显示位置 ──────────────────────────────────
        display_mode_menu = Menu(
            MenuItem(
                "显示在鼠标旁边",
                self._set_mode_beside,
                checked=lambda item: (
                    self.get_config().display_mode == DisplayMode.BESIDE),
                radio=True,
            ),
            MenuItem(
                "显示在鼠标中央",
                self._set_mode_center,
                checked=lambda item: (
                    self.get_config().display_mode == DisplayMode.CENTER),
                radio=True,
            ),
        )

        # ── 聚焦：圆形大小 ────────────────────────────────────
        def make_radius_item(label, value):
            def _set(icon, item):
                self.get_spotlight().set_radius(value)
                self._refresh()
            return MenuItem(
                label, _set,
                checked=lambda item, v=value: (
                    self.get_spotlight().cfg.radius == v),
                radio=True,
            )

        spotlight_radius_menu = Menu(
            *[make_radius_item(lbl, val)
              for lbl, val in SPOTLIGHT_RADIUS_LEVELS]
        )

        # ── 聚焦：外部区域暗度 ────────────────────────────────
        def make_darkness_item(label, value):
            def _set(icon, item):
                self.get_spotlight().set_overlay_alpha(value)
                self._refresh()
            return MenuItem(
                label, _set,
                checked=lambda item, v=value: (
                    self.get_spotlight().cfg.overlay_alpha == v),
                radio=True,
            )

        spotlight_darkness_menu = Menu(
            *[make_darkness_item(lbl, val)
              for lbl, val in SPOTLIGHT_DARKNESS_LEVELS]
        )

        # ── 聚焦：聚焦区域亮度 ────────────────────────────────
        def make_brightness_item(label, value):
            def _set(icon, item):
                self.get_spotlight().set_focus_brightness(value)
                self._refresh()
            return MenuItem(
                label, _set,
                checked=lambda item, v=value: (
                    abs(self.get_spotlight().cfg.focus_brightness - v) < 0.01),
                radio=True,
            )

        spotlight_brightness_menu = Menu(
            *[make_brightness_item(lbl, val)
              for lbl, val in SPOTLIGHT_BRIGHTNESS_LEVELS]
        )

        # ── 主菜单（聚焦三项直接放一级）─────────────────────
        menu = Menu(
            # 标题
            MenuItem("CircleMagnifier v1.0", None, enabled=False),
            Menu.SEPARATOR,

            # 快捷键说明
            MenuItem("按住 Alt 显示放大镜",              None, enabled=False),
            MenuItem("双击 Alt 持续放大镜",              None, enabled=False),
            MenuItem("Alt + ↑/↓  调整放大倍数",         None, enabled=False),
            MenuItem("Alt+Shift+↑/↓  调整放大镜大小",   None, enabled=False),
            MenuItem("双击 Ctrl  开启/关闭聚焦",         None, enabled=False),
            MenuItem("Ctrl + ↑/↓  调整聚焦圈大小",      None, enabled=False),
            Menu.SEPARATOR,

            # ── 放大镜设置 ────────────────────────────────────
            MenuItem("放大镜显示位置", display_mode_menu),
            MenuItem("显示十字准线",
                     self._toggle_crosshair,
                     checked=lambda item: self.get_config().show_crosshair),
            MenuItem("显示参数信息",
                     self._toggle_info,
                     checked=lambda item: self.get_config().show_info),
            MenuItem("重置放大镜参数", self._reset_magnifier),
            Menu.SEPARATOR,

            # ── 聚焦设置（一级菜单直接展示三项）─────────────
            MenuItem(
                lambda item: (
                    "● 聚焦：开启中  (双击Ctrl关闭)"
                    if self.get_spotlight().is_active
                    else "○ 聚焦：已关闭  (双击Ctrl开启)"
                ),
                None, enabled=False,
            ),
            MenuItem("聚焦圆大小",   spotlight_radius_menu),
            MenuItem("外部区域暗度", spotlight_darkness_menu),
            MenuItem("聚焦区域亮度", spotlight_brightness_menu),
            MenuItem("重置聚焦参数", self._reset_spotlight),
            Menu.SEPARATOR,

            MenuItem("关于", self._about),
            Menu.SEPARATOR,
            MenuItem("退出", self._exit),
        )

        self.icon = pystray.Icon(
            "CircleMagnifier",
            create_tray_icon(),
            "CircleMagnifier\n按住Alt放大镜 | 双击Ctrl聚焦",
            menu,
        )
        self.icon.run()

    # ── 放大镜回调 ────────────────────────────────────────────
    def _set_mode_center(self, icon, item):
        self.on_set_mode_center()
        self._refresh()

    def _set_mode_beside(self, icon, item):
        self.on_set_mode_beside()
        self._refresh()

    def _toggle_crosshair(self, icon, item):
        self.on_toggle_crosshair()

    def _toggle_info(self, icon, item):
        self.on_toggle_info()

    def _reset_magnifier(self, icon, item):
        self.on_reset()
        self._refresh()
        threading.Thread(
            target=show_message_box,
            args=("CircleMagnifier", "放大镜参数已重置为默认值", 0x40),
            daemon=True,
        ).start()

    # ── 聚焦回调 ──────────────────────────────────────────────
    def _reset_spotlight(self, icon, item):
        self.get_spotlight().reset()
        self._refresh()
        threading.Thread(
            target=show_message_box,
            args=("CircleMagnifier", "聚焦参数已重置为默认值", 0x40),
            daemon=True,
        ).start()

    # ── 关于 / 退出 ───────────────────────────────────────────
    def _about(self, icon, item):
        threading.Thread(target=self._show_about, daemon=True).start()

    def _show_about(self):
        show_message_box(
            "关于 CircleMagnifier",
            "CircleMagnifier v1.0\n\n"
            "── 放大镜 ──────────────────────────\n"
            "  按住 Alt                 → 临时放大镜\n"
            "  双击 Alt                 → 持续放大镜模式\n"
            "  持续模式点击鼠标/按键     → 退出持续模式\n"
            "  Alt + ↑/↓               → 调整放大倍数\n"
            "  Alt + Shift + ↑/↓       → 调整放大镜大小\n\n"
            "── 鼠标聚焦 ────────────────────────\n"
            "  双击 Ctrl                → 开启/关闭聚焦\n"
            "  Ctrl + ↑/↓              → 调整聚焦圈大小\n"
            "  点击鼠标或按任意键        → 退出聚焦模式\n"
            "  托盘菜单直接调节聚焦参数\n\n"
            "── 范围 ────────────────────────────\n"
            "  放大倍数：1.5x ~ 10.0x\n"
            "  显示半径：50 ~ 400px\n"
            "  聚焦半径：60 ~ 500px（默认 200px）",
            0x40,
        )

    def _exit(self, icon, item):
        self.stop()
        self.on_exit()

    def stop(self):
        if self.icon:
            self.icon.stop()
            self.icon = None
