# ============================================================
# 放大镜核心模块
# ============================================================
import threading
import time
import ctypes
import ctypes.wintypes as wintypes
from ctypes import windll, byref

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import MagnifierConfig

# ============================================================
# Windows API 常量
# ============================================================
WS_EX_TOPMOST          = 0x00000008
WS_EX_TOOLWINDOW       = 0x00000080
WS_EX_NOACTIVATE       = 0x08000000
WS_EX_LAYERED          = 0x00080000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
ULW_ALPHA              = 0x00000002
AC_SRC_OVER            = 0x00
AC_SRC_ALPHA           = 0x01
WM_NCHITTEST           = 0x0084
HTTRANSPARENT          = -1
SWP_NOACTIVATE         = 0x0010
SWP_NOZORDER           = 0x0004
SWP_NOSIZE             = 0x0001
SWP_NOMOVE             = 0x0002
WS_POPUP               = 0x80000000
CS_HREDRAW             = 0x0002
CS_VREDRAW             = 0x0001

# ============================================================
# Windows API 函数
# ============================================================
user32 = windll.user32
gdi32  = windll.gdi32

_DefWindowProcW = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t,
    wintypes.HWND,
    ctypes.c_uint,
    wintypes.WPARAM,
    wintypes.LPARAM
)(("DefWindowProcW", user32))

WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t,
    wintypes.HWND,
    ctypes.c_uint,
    wintypes.WPARAM,
    wintypes.LPARAM
)


# ============================================================
# 结构体定义
# ============================================================
class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize",        ctypes.c_uint),
        ("style",         ctypes.c_uint),
        ("lpfnWndProc",   WNDPROC),
        ("cbClsExtra",    ctypes.c_int),
        ("cbWndExtra",    ctypes.c_int),
        ("hInstance",     wintypes.HINSTANCE),
        ("hIcon",         wintypes.HICON),
        ("hCursor",       wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName",  wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm",       wintypes.HICON),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp",             ctypes.c_byte),
        ("BlendFlags",          ctypes.c_byte),
        ("SourceConstantAlpha", ctypes.c_byte),
        ("AlphaFormat",         ctypes.c_byte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize",          ctypes.c_uint32),
        ("biWidth",         ctypes.c_int32),
        ("biHeight",        ctypes.c_int32),
        ("biPlanes",        ctypes.c_uint16),
        ("biBitCount",      ctypes.c_uint16),
        ("biCompression",   ctypes.c_uint32),
        ("biSizeImage",     ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed",       ctypes.c_uint32),
        ("biClrImportant",  ctypes.c_uint32),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", ctypes.c_uint32 * 3),
    ]


class OSVERSIONINFOW(ctypes.Structure):
    _fields_ = [
        ("dwOSVersionInfoSize", ctypes.c_ulong),
        ("dwMajorVersion",      ctypes.c_ulong),

        ("dwMinorVersion",      ctypes.c_ulong),
        ("dwBuildNumber",       ctypes.c_ulong),
        ("dwPlatformId",        ctypes.c_ulong),
        ("szCSDVersion",        ctypes.c_wchar * 128),
    ]

# ============================================================
# 屏幕捕获
# BitBlt 不含 CAPTUREBLT → 自动排除所有 WS_EX_LAYERED 分层窗口
# 因此放大镜窗口（分层窗口）天然不会出现在截图中，无需移窗口
# ============================================================
class ScreenCapture:
    """使用 GDI BitBlt 捕获屏幕区域（不含 CAPTUREBLT）"""

    def __init__(self):
        self.screen_dc  = user32.GetDC(None)
        self.mem_dc     = None
        self.mem_bitmap = None
        self._width     = 0
        self._height    = 0

    def capture(self, x: int, y: int,
                width: int, height: int) -> Image.Image | None:
        if width <= 0 or height <= 0:
            return None

        if width != self._width or height != self._height:
            self._rebuild_mem_dc(width, height)

        # 纯 SRCCOPY，不含 CAPTUREBLT
        # Windows 自动排除 WS_EX_LAYERED 分层窗口 → 无递归
        result = gdi32.BitBlt(
            self.mem_dc, 0, 0, width, height,
            self.screen_dc, x, y,
            0x00CC0020
        )
        if not result:
            return None

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize        = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth       = width
        bmi.bmiHeader.biHeight      = -height
        bmi.bmiHeader.biPlanes      = 1
        bmi.bmiHeader.biBitCount    = 32
        bmi.bmiHeader.biCompression = 0

        buf   = (ctypes.c_byte * (width * height * 4))()
        lines = gdi32.GetDIBits(
            self.mem_dc, self.mem_bitmap,
            0, height, buf, byref(bmi), 0
        )
        if not lines:
            return None

        arr = np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 4)
        return Image.fromarray(arr[:, :, [2, 1, 0]], "RGB")

    def _rebuild_mem_dc(self, width: int, height: int):
        if self.mem_dc:
            gdi32.DeleteDC(self.mem_dc)
        if self.mem_bitmap:
            gdi32.DeleteObject(self.mem_bitmap)

        self.mem_dc     = gdi32.CreateCompatibleDC(self.screen_dc)
        self.mem_bitmap = gdi32.CreateCompatibleBitmap(
            self.screen_dc, width, height)
        gdi32.SelectObject(self.mem_dc, self.mem_bitmap)
        self._width  = width
        self._height = height

    def release(self):
        if self.mem_dc:
            gdi32.DeleteDC(self.mem_dc)
            self.mem_dc = None
        if self.mem_bitmap:
            gdi32.DeleteObject(self.mem_bitmap)
            self.mem_bitmap = None
        if self.screen_dc:
            user32.ReleaseDC(None, self.screen_dc)
            self.screen_dc = None


# ============================================================
# 放大镜窗口
# ============================================================
class MagnifierWindow:
    """Win32 分层窗口实现的圆形放大镜"""

    _wnd_proc_instance = None
    _class_registered  = False
    CLASS_NAME         = "CircleMagOverlay_v2"

    def __init__(self, config: MagnifierConfig):
        self.config     = config
        self.hwnd       = None
        self._visible   = False
        self._lock      = threading.Lock()
        self.screen_cap = ScreenCapture()

        self.screen_w = user32.GetSystemMetrics(0)
        self.screen_h = user32.GetSystemMetrics(1)

        self._register_class()
        self._create_window()
        self._apply_anti_recursion()

    # ----------------------------------------------------------
    # 注册窗口类
    # ----------------------------------------------------------
    def _register_class(self):
        if MagnifierWindow._class_registered:
            return

        MagnifierWindow._wnd_proc_instance = WNDPROC(self._wnd_proc_static)

        import win32api
        h_instance = win32api.GetModuleHandle(None)

        wc               = WNDCLASSEXW()
        wc.cbSize        = ctypes.sizeof(WNDCLASSEXW)
        wc.style         = CS_HREDRAW | CS_VREDRAW
        wc.lpfnWndProc   = MagnifierWindow._wnd_proc_instance
        wc.hInstance     = h_instance
        wc.lpszClassName = MagnifierWindow.CLASS_NAME

        atom = user32.RegisterClassExW(byref(wc))
        if atom == 0:
            err = ctypes.GetLastError()
            if err != 1410:  # ERROR_CLASS_ALREADY_EXISTS
                raise RuntimeError(f"注册窗口类失败，错误码: {err}")

        MagnifierWindow._class_registered = True
        print("[Window] 窗口类注册成功")

    # ----------------------------------------------------------
    # 静态窗口过程（鼠标穿透）
    # ----------------------------------------------------------
    @staticmethod
    def _wnd_proc_static(hwnd, msg, wp, lp):
        if msg == WM_NCHITTEST:
            return HTTRANSPARENT
        return _DefWindowProcW(hwnd, msg, wp, lp)

    # ----------------------------------------------------------
    # 创建窗口
    # ----------------------------------------------------------
    def _create_window(self):
        import win32api
        h_instance = win32api.GetModuleHandle(None)
        diameter   = self.config.display_radius * 2

        user32.CreateWindowExW.restype  = wintypes.HWND
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.DWORD, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU,
            wintypes.HINSTANCE, wintypes.LPVOID,
        ]

        self.hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW |
            WS_EX_NOACTIVATE | WS_EX_LAYERED,
            MagnifierWindow.CLASS_NAME,
            "", WS_POPUP,
            0, 0, diameter, diameter,
            None, None, h_instance, None
        )

        if not self.hwnd:
            err = ctypes.GetLastError()
            raise RuntimeError(f"创建窗口失败，错误码: {err}")

        print(f"[Window] 窗口创建成功，句柄: {self.hwnd}")

    # ----------------------------------------------------------
    # 检查系统是否支持 WDA_EXCLUDEFROMCAPTURE（Win10 2004+）
    # ----------------------------------------------------------
    def _is_wda_supported(self) -> bool:
        try:
            ntdll = ctypes.windll.ntdll
            info  = OSVERSIONINFOW()
            info.dwOSVersionInfoSize = ctypes.sizeof(OSVERSIONINFOW)
            ntdll.RtlGetVersion(byref(info))
            build = info.dwBuildNumber
            print(f"[System] Windows Build: {build}")
            return build >= 19041
        except Exception as e:
            print(f"[System] 版本检测失败: {e}")
            return False

    # ----------------------------------------------------------
    # 防递归（双重防护）
    # 主防护：BitBlt 不含 CAPTUREBLT → 分层窗口自动排除
    # 辅助：WDA_EXCLUDEFROMCAPTURE（Win10 2004+ 额外保险）
    # 中央模式不再需要移走窗口，彻底消除闪烁
    # ----------------------------------------------------------
    def _apply_anti_recursion(self):
        if not self.hwnd:
            return

        if self._is_wda_supported():
            try:
                user32.SetWindowDisplayAffinity.argtypes = [
                    wintypes.HWND, wintypes.DWORD]
                user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
                ok = bool(user32.SetWindowDisplayAffinity(
                    self.hwnd, WDA_EXCLUDEFROMCAPTURE))
                if ok:
                    print("[AntiRecursion] WDA_EXCLUDEFROMCAPTURE 已启用")
            except Exception as e:
                print(f"[AntiRecursion] WDA 异常: {e}")

        print("[AntiRecursion] BitBlt(SRCCOPY) 排除分层窗口已生效")

    # ----------------------------------------------------------
    # 显示 / 隐藏
    # ----------------------------------------------------------
    def show(self):
        if self._visible or not self.hwnd:
            return
        self._visible = True
        user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE

    def hide(self):
        if not self._visible or not self.hwnd:
            return
        self._visible = False
        user32.ShowWindow(self.hwnd, 0)  # SW_HIDE

    @property
    def is_visible(self) -> bool:
        return self._visible

    # ----------------------------------------------------------
    # 渲染主入口
    # 关键改动：中央模式不再移走窗口再移回
    # BitBlt(SRCCOPY) 天然不捕获分层窗口，直接原地截图即可
    # ----------------------------------------------------------
    def render(self, mouse_x: int, mouse_y: int):
        with self._lock:
            cfg    = self.config
            radius = cfg.display_radius
            mag    = cfg.magnification

            # 计算需要捕获的屏幕区域（鼠标周围 cap_radius 范围）
            cap_radius = max(1, int(radius / mag))
            cap_size   = cap_radius * 2

            cap_x    = mouse_x - cap_radius
            cap_y    = mouse_y - cap_radius
            offset_x = max(0, -cap_x)
            offset_y = max(0, -cap_y)
            cap_x    = max(0, cap_x)
            cap_y    = max(0, cap_y)
            actual_w = min(cap_size - offset_x, self.screen_w - cap_x)
            actual_h = min(cap_size - offset_y, self.screen_h - cap_y)

            if actual_w <= 0 or actual_h <= 0:
                return

            # 直接捕获，无需移走窗口
            # SRCCOPY 不含 CAPTUREBLT → 分层窗口不进入截图
            captured = self.screen_cap.capture(
                cap_x, cap_y, actual_w, actual_h)
            if captured is None:
                return

            # 边缘补黑
            if (offset_x > 0 or offset_y > 0 or
                    actual_w < cap_size or actual_h < cap_size):
                full = Image.new("RGB", (cap_size, cap_size), (0, 0, 0))
                full.paste(captured, (offset_x, offset_y))
                captured = full

            # 计算窗口目标位置
            win_x, win_y = self._calc_display_position(
                mouse_x, mouse_y, radius, cfg)

            frame = self._render_frame(captured, radius, mag, cfg)
            self._update_layered_window(frame, win_x, win_y)

    # ----------------------------------------------------------
    # 计算窗口显示位置
    # ----------------------------------------------------------
    def _calc_display_position(self, mouse_x, mouse_y, radius, cfg):
        if cfg.is_center_mode():
            return mouse_x - radius, mouse_y - radius

        # 旁边模式：优先右下，自动避免出屏
        gap      = cfg.offset_distance
        offset   = radius + gap
        center_x = mouse_x + offset
        center_y = mouse_y + offset

        if center_x + radius > self.screen_w:
            center_x = mouse_x - offset
        if center_x - radius < 0:
            center_x = mouse_x + offset
        if center_y + radius > self.screen_h:
            center_y = mouse_y - offset
        if center_y - radius < 0:
            center_y = mouse_y + offset

        center_x = max(radius, min(center_x, self.screen_w - radius))
        center_y = max(radius, min(center_y, self.screen_h - radius))
        return center_x - radius, center_y - radius

    # ----------------------------------------------------------
    # 生成一帧图像
    # ----------------------------------------------------------
    def _render_frame(self, captured, radius, mag, cfg):
        diameter = radius * 2

        zoomed = captured.resize((diameter, diameter), Image.LANCZOS)

        mask = Image.new("L", (diameter, diameter), 0)
        ImageDraw.Draw(mask).ellipse(
            [0, 0, diameter - 1, diameter - 1], fill=255)

        output = Image.new("RGBA", (diameter, diameter), (0, 0, 0, 0))
        output.paste(zoomed.convert("RGBA"), (0, 0), mask)

        draw = ImageDraw.Draw(output)
        self._draw_border(draw, radius, cfg)

        if cfg.show_crosshair:
            self._draw_crosshair(draw, radius, cfg)

        if cfg.show_info:
            self._draw_info(draw, output, radius, cfg)

        return output

    def _draw_border(self, draw, radius, cfg):
        d  = radius * 2
        bw = cfg.border_width
        draw.ellipse([0, 0, d - 1, d - 1],
                     outline=(10, 10, 10, 255), width=bw + 2)
        draw.ellipse([bw, bw, d - bw - 1, d - bw - 1],
                     outline=(200, 200, 200, 180), width=bw)

    def _draw_crosshair(self, draw, radius, cfg):
        cx = cy = radius
        gap = 6
        arm = 14
        cr, cg, cb = cfg.cross_color

        lines = [
            [(cx - arm - gap, cy), (cx - gap, cy)],
            [(cx + gap, cy),       (cx + arm + gap, cy)],
            [(cx, cy - arm - gap), (cx, cy - gap)],
            [(cx, cy + gap),       (cx, cy + arm + gap)],
        ]
        # 阴影
        for line in lines:
            draw.line(
                [(line[0][0] + 1, line[0][1] + 1),
                 (line[1][0] + 1, line[1][1] + 1)],
                fill=(0, 0, 0, 200), width=3)
        # 主线
        for line in lines:
            draw.line(line, fill=(cr, cg, cb, 255), width=1)

        d = 3
        draw.ellipse([cx - d, cy - d, cx + d, cy + d],
                     fill=(cr, cg, cb, 255))

    def _draw_info(self, draw, img, radius, cfg):
        text = f"{cfg.magnification:.1f}x  R:{cfg.display_radius}"
        try:
            font = ImageFont.truetype("consola.ttf", 13)
        except Exception:
            font = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), text, font=font)
        tw   = bbox[2] - bbox[0]
        th   = bbox[3] - bbox[1]
        tx   = radius - tw // 2
        ty   = radius * 2 - th - 18

        pad     = 5
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(overlay).rounded_rectangle(
            [tx - pad, ty - pad, tx + tw + pad, ty + th + pad],
            radius=4, fill=(0, 0, 0, 160))
        img.alpha_composite(overlay)

        draw = ImageDraw.Draw(img)
        draw.text((tx + 1, ty + 1), text, font=font, fill=(0, 0, 0, 200))
        draw.text((tx, ty),         text, font=font, fill=(255, 230, 80, 255))

    # ----------------------------------------------------------
    # 更新分层窗口（位置+内容一次性提交）
    # ----------------------------------------------------------
    def _update_layered_window(self, img: Image.Image,
                                win_x: int, win_y: int):
        diameter = self.config.display_radius * 2

        if img.size != (diameter, diameter):
            img = img.resize((diameter, diameter), Image.LANCZOS)

        r, g, b, a = img.convert("RGBA").split()
        img_bgra   = Image.merge("RGBA", (b, g, r, a))
        img_data   = img_bgra.tobytes()

        screen_dc = user32.GetDC(None)
        mem_dc    = gdi32.CreateCompatibleDC(screen_dc)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize        = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth       = diameter
        bmi.bmiHeader.biHeight      = -diameter
        bmi.bmiHeader.biPlanes      = 1
        bmi.bmiHeader.biBitCount    = 32
        bmi.bmiHeader.biCompression = 0

        pbits    = ctypes.c_void_p()
        h_bitmap = gdi32.CreateDIBSection(
            mem_dc, byref(bmi), 0, byref(pbits), None, 0)

        if not h_bitmap or not pbits:
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(None, screen_dc)
            return

        ctypes.memmove(pbits, img_data, len(img_data))
        old_bmp = gdi32.SelectObject(mem_dc, h_bitmap)

        blend                     = BLENDFUNCTION()
        blend.BlendOp             = AC_SRC_OVER
        blend.BlendFlags          = 0
        blend.SourceConstantAlpha = 255
        blend.AlphaFormat         = AC_SRC_ALPHA

        pt_dst = POINT(win_x, win_y)
        pt_src = POINT(0, 0)
        sz     = SIZE(diameter, diameter)

        user32.UpdateLayeredWindow(
            self.hwnd, screen_dc,
            byref(pt_dst), byref(sz),
            mem_dc, byref(pt_src),
            0, byref(blend), ULW_ALPHA)

        gdi32.SelectObject(mem_dc, old_bmp)
        gdi32.DeleteObject(h_bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)

    def destroy(self):
        self.screen_cap.release()
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None


# ============================================================
# 放大镜控制器
# ============================================================
# ============================================================
# 放大镜控制器
# ============================================================
class MagnifierController:

    DOUBLE_CLICK_INTERVAL = 0.35

    def __init__(self):
        self.config           = MagnifierConfig()
        self.window           = MagnifierWindow(self.config)
        self._running         = threading.Event()
        self._running.set()

        self._alt_down        = False
        self._shift_down      = False
        self._ctrl_down       = False
        self._persistent_mode = False

        # Alt 双击
        self._last_alt_release_time = 0.0
        self._alt_click_count       = 0
        self._alt_double_click_timer = None

        # Ctrl 双击
        self._last_ctrl_release_time = 0.0
        self._ctrl_click_count       = 0
        self._ctrl_double_click_timer = None

        self._mouse_x = 0
        self._mouse_y = 0

        self._render_thread  = None
        self._listener_kb    = None
        self._listener_mouse = None

        # 聚焦模式
        from spotlight import SpotlightController
        self._spotlight = SpotlightController()

    def start(self):
        from pynput import keyboard, mouse

        self._render_thread = threading.Thread(
            target=self._render_loop, daemon=True)
        self._render_thread.start()

        self._listener_kb = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release)
        self._listener_kb.start()

        self._listener_mouse = mouse.Listener(
            on_move=self._on_mouse_move,
            on_click=self._on_mouse_click)
        self._listener_mouse.start()

        print("[Controller] 启动成功")
        print("[Controller] 按住 Alt              → 临时放大镜")
        print("[Controller] 双击 Alt              → 持续放大镜模式")
        print("[Controller] Alt + ↑/↓            → 调整放大倍数")
        print("[Controller] Alt + Shift + ↑/↓    → 调整显示大小")
        print("[Controller] 双击 Ctrl             → 切换鼠标聚焦模式")

    def stop(self):
        self._running.clear()
        self._cancel_timers()
        if self._listener_kb:
            self._listener_kb.stop()
        if self._listener_mouse:
            self._listener_mouse.stop()
        self.window.hide()
        self.window.destroy()
        self._spotlight.stop()

    # ----------------------------------------------------------
    # 渲染循环
    # ----------------------------------------------------------
    def _render_loop(self):
        interval = 1.0 / self.config.target_fps
        while self._running.is_set():
            t0 = time.perf_counter()
            try:
                should_show = self._alt_down or self._persistent_mode
                if should_show:
                    if not self.window.is_visible:
                        self.window.show()
                    self.window.render(self._mouse_x, self._mouse_y)
                else:
                    if self.window.is_visible:
                        self.window.hide()
            except Exception as e:
                print(f"[Render] 错误: {e}")

            elapsed = time.perf_counter() - t0
            sleep_t = interval - elapsed
            if sleep_t > 0:
                time.sleep(sleep_t)

    # ----------------------------------------------------------
    # Alt 双击
    # ----------------------------------------------------------
    def _on_alt_press(self):
        now = time.perf_counter()
        self._alt_down = True
        if self._alt_double_click_timer:
            self._alt_double_click_timer.cancel()
            self._alt_double_click_timer = None
        if (now - self._last_alt_release_time < self.DOUBLE_CLICK_INTERVAL
                and self._alt_click_count >= 1):
            self._alt_click_count = 0
            self._enter_persistent_mode()
        else:
            self._alt_click_count += 1

    def _on_alt_release(self):
        self._alt_down = False
        self._last_alt_release_time = time.perf_counter()
        self._alt_double_click_timer = threading.Timer(
            self.DOUBLE_CLICK_INTERVAL, self._reset_alt_clicks)
        self._alt_double_click_timer.daemon = True
        self._alt_double_click_timer.start()

    def _reset_alt_clicks(self):
        self._alt_click_count = 0

    # ----------------------------------------------------------
    # Ctrl 双击 → 聚焦模式
    # ----------------------------------------------------------
    def _on_ctrl_press(self):
        now = time.perf_counter()
        self._ctrl_down = True
        if self._ctrl_double_click_timer:
            self._ctrl_double_click_timer.cancel()
            self._ctrl_double_click_timer = None
        if (now - self._last_ctrl_release_time < self.DOUBLE_CLICK_INTERVAL
                and self._ctrl_click_count >= 1):
            self._ctrl_click_count = 0
            self._spotlight.toggle()
        else:
            self._ctrl_click_count += 1

    def _on_ctrl_release(self):
        self._ctrl_down = False
        self._last_ctrl_release_time = time.perf_counter()
        self._ctrl_double_click_timer = threading.Timer(
            self.DOUBLE_CLICK_INTERVAL, self._reset_ctrl_clicks)
        self._ctrl_double_click_timer.daemon = True
        self._ctrl_double_click_timer.start()

    def _reset_ctrl_clicks(self):
        self._ctrl_click_count = 0

    def _cancel_timers(self):
        for attr in ("_alt_double_click_timer", "_ctrl_double_click_timer"):
            t = getattr(self, attr, None)
            if t is not None:
                t.cancel()
                setattr(self, attr, None)

    # ----------------------------------------------------------
    # 持续模式
    # ----------------------------------------------------------
    def _enter_persistent_mode(self):
        if not self._persistent_mode:
            self._persistent_mode = True
            print("[Controller] 进入持续放大镜模式")

    def _exit_persistent_mode(self, reason=""):
        if self._persistent_mode:
            self._persistent_mode = False
            print(f"[Controller] 退出持续模式"
                  + (f"（{reason}）" if reason else ""))

    # ----------------------------------------------------------
    # 键盘事件
    # ----------------------------------------------------------
    def _on_key_press(self, key):
        from pynput.keyboard import Key

        if key in (Key.alt, Key.alt_l, Key.alt_r, Key.alt_gr):
            self._on_alt_press()
            return

        if key in (Key.ctrl, Key.ctrl_l, Key.ctrl_r):
            self._on_ctrl_press()
            return

        if key in (Key.shift, Key.shift_l, Key.shift_r):
            self._shift_down = True
            return

        # ── 上下键 ────────────────────────────────────────────
        if key in (Key.up, Key.down):
            direction = 1 if key == Key.up else -1

            # Ctrl + 上/下：调整聚焦半径（无需聚焦模式激活）
            if self._ctrl_down:
                new_r = self._spotlight.cfg.adjust_radius(direction)
                self._spotlight._window.invalidate()
                print(f"[Spotlight] 半径: {new_r}px")
                return

            # Alt + 上/下：调整放大镜参数
            if self._alt_down or self._persistent_mode:
                cfg = self.config
                if self._shift_down:
                    new_r = cfg.adjust_radius(direction)
                    print(f"[Config] 放大镜半径: {new_r}px")
                else:
                    new_m = cfg.adjust_magnification(direction)
                    print(f"[Config] 倍数: {new_m}x")
                return

        # ── 其他非修饰键 → 退出持续模式 & 聚焦模式 ──────────
        modifier_keys = {
            Key.ctrl, Key.ctrl_l, Key.ctrl_r,
            Key.cmd, Key.cmd_l, Key.cmd_r,
            Key.caps_lock, Key.num_lock, Key.scroll_lock,
        }
        if key not in modifier_keys:
            self._exit_persistent_mode("键盘输入")
            if self._spotlight.is_active:
                self._spotlight.deactivate()

    def _on_key_release(self, key):
        from pynput.keyboard import Key
        if key in (Key.alt, Key.alt_l, Key.alt_r, Key.alt_gr):
            self._on_alt_release()
        elif key in (Key.ctrl, Key.ctrl_l, Key.ctrl_r):
            self._on_ctrl_release()
        elif key in (Key.shift, Key.shift_l, Key.shift_r):
            self._shift_down = False

    def _on_mouse_move(self, x, y):
        self._mouse_x = x
        self._mouse_y = y
        self._spotlight.update_mouse(x, y)

    def _on_mouse_click(self, x, y, button, pressed):
        if pressed:
            self._exit_persistent_mode("鼠标点击")
            if self._spotlight.is_active:
                self._spotlight.deactivate()

    # ----------------------------------------------------------
    # 公开控制接口
    # ----------------------------------------------------------
    def toggle_crosshair(self):
        self.config.show_crosshair = not self.config.show_crosshair

    def toggle_info(self):
        self.config.show_info = not self.config.show_info

    def reset_config(self):
        self.config.reset()
        print("[Config] 已重置")

    def toggle_display_mode(self):
        new_mode = self.config.toggle_display_mode()
        from config import DisplayMode
        name = "鼠标中央" if new_mode == DisplayMode.CENTER else "鼠标旁边"
        print(f"[Config] 显示模式: {name}")
        return new_mode

    def set_display_mode_center(self):
        from config import DisplayMode
        self.config.display_mode = DisplayMode.CENTER
        print("[Config] 显示模式: 鼠标中央")

    def set_display_mode_beside(self):
        from config import DisplayMode
        self.config.display_mode = DisplayMode.BESIDE
        print("[Config] 显示模式: 鼠标旁边")
