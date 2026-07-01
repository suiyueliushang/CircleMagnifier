# ============================================================
# 鼠标聚焦模块
# ============================================================
import ctypes
import ctypes.wintypes as wintypes
import threading
import time
from ctypes import windll, byref

import numpy as np
from PIL import Image, ImageDraw

from magnifier import (
    WNDPROC, WNDCLASSEXW, POINT, SIZE, BLENDFUNCTION,
    BITMAPINFO, BITMAPINFOHEADER,
    _DefWindowProcW,
    user32, gdi32,
    WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_LAYERED,
    WS_POPUP, CS_HREDRAW, CS_VREDRAW,
    WM_NCHITTEST, HTTRANSPARENT,
    ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA,
)


# ============================================================
# 聚焦配置
# ============================================================
class SpotlightConfig:
    radius:           int   = 200      # 默认 200px
    overlay_color:    tuple = (0, 0, 0)
    overlay_alpha:    int   = 128
    focus_brightness: float = 1.0
    feather:          int   = 0

    min_radius:           int   = 60
    max_radius:           int   = 500
    radius_step:          int   = 20

    min_overlay_alpha:    int   = 40
    max_overlay_alpha:    int   = 240
    overlay_alpha_step:   int   = 20

    min_focus_brightness: float = 0.5
    max_focus_brightness: float = 2.0
    brightness_step:      float = 0.1

    fps: int = 120

    def adjust_radius(self, d: int) -> int:
        self.radius = max(self.min_radius,
                          min(self.max_radius,
                              self.radius + d * self.radius_step))
        return self.radius

    def adjust_overlay_alpha(self, d: int) -> int:
        self.overlay_alpha = max(
            self.min_overlay_alpha,
            min(self.max_overlay_alpha,
                self.overlay_alpha + d * self.overlay_alpha_step))
        return self.overlay_alpha

    def adjust_focus_brightness(self, d: int) -> float:
        self.focus_brightness = max(
            self.min_focus_brightness,
            min(self.max_focus_brightness,
                round(self.focus_brightness + d * self.brightness_step, 2)))
        return self.focus_brightness

    def reset(self):
        self.radius           = 200    # 与默认值保持一致
        self.overlay_alpha    = 128
        self.focus_brightness = 1.0
        self.feather          = 0


# ============================================================
# 持久化 DIB — 全屏常驻显存缓冲区
# 只创建一次，每帧直接写像素，省去反复 CreateDIBSection 开销
# ============================================================
class PersistentDIB:
    """在 mem_dc 中常驻的全屏 32-bit DIB"""

    def __init__(self, width: int, height: int):
        self.w = width
        self.h = height

        self.screen_dc = user32.GetDC(None)
        self.mem_dc    = gdi32.CreateCompatibleDC(self.screen_dc)

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize        = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth       = width
        bmi.bmiHeader.biHeight      = -height   # top-down
        bmi.bmiHeader.biPlanes      = 1
        bmi.bmiHeader.biBitCount    = 32
        bmi.bmiHeader.biCompression = 0

        self._pbits  = ctypes.c_void_p()
        self.hbitmap = gdi32.CreateDIBSection(
            self.mem_dc, byref(bmi), 0,
            byref(self._pbits), None, 0)

        if not self.hbitmap or not self._pbits:
            raise RuntimeError("PersistentDIB: CreateDIBSection 失败")

        gdi32.SelectObject(self.mem_dc, self.hbitmap)

        # 用 numpy 数组直接映射到 DIB 内存（零拷贝写入）
        buf = (ctypes.c_uint8 * (width * height * 4)).from_address(
            self._pbits.value)
        # shape: (H, W, 4)  通道顺序 BGRA（Windows DIB 格式）
        self.pixels = np.frombuffer(buf, dtype=np.uint8).reshape(
            height, width, 4)

    def release(self):
        if self.hbitmap:
            gdi32.DeleteObject(self.hbitmap)
            self.hbitmap = None
        if self.mem_dc:
            gdi32.DeleteDC(self.mem_dc)
            self.mem_dc = None
        if self.screen_dc:
            user32.ReleaseDC(None, self.screen_dc)
            self.screen_dc = None


# ============================================================
# 全屏遮罩窗口
# ============================================================
class SpotlightWindow:
    _wnd_proc_ref     = None
    _class_registered = False
    CLASS_NAME        = "CircleMagSpotlight_v1"

    def __init__(self, cfg: SpotlightConfig):
        self.cfg      = cfg
        self.hwnd     = None
        self._visible = False
        self._lock    = threading.Lock()

        self.screen_w = user32.GetSystemMetrics(0)
        self.screen_h = user32.GetSystemMetrics(1)

        # 持久 DIB（只创建一次）
        self._dib = PersistentDIB(self.screen_w, self.screen_h)

        # 预计算静态遮罩（不含圆孔，纯色半透明）
        # 圆孔挖掘在 render 中完成
        self._static_bgra: np.ndarray | None = None
        self._static_key = None      # 记录生成静态层时的参数

        # 缓存上一帧，避免重复上传
        self._last_mx         = None
        self._last_my         = None
        self._last_cfg_key    = None

        self._register_class()
        self._create_window()

    # ----------------------------------------------------------
    # 窗口类 / 创建
    # ----------------------------------------------------------
    def _register_class(self):
        if SpotlightWindow._class_registered:
            return

        SpotlightWindow._wnd_proc_ref = WNDPROC(self._wnd_proc_static)
        import win32api
        h_instance = win32api.GetModuleHandle(None)

        wc               = WNDCLASSEXW()
        wc.cbSize        = ctypes.sizeof(WNDCLASSEXW)
        wc.style         = CS_HREDRAW | CS_VREDRAW
        wc.lpfnWndProc   = SpotlightWindow._wnd_proc_ref
        wc.hInstance     = h_instance
        wc.lpszClassName = SpotlightWindow.CLASS_NAME

        atom = user32.RegisterClassExW(byref(wc))
        if atom == 0:
            err = ctypes.GetLastError()
            if err != 1410:
                raise RuntimeError(f"Spotlight 窗口类注册失败: {err}")
        SpotlightWindow._class_registered = True

    @staticmethod
    def _wnd_proc_static(hwnd, msg, wp, lp):
        if msg == WM_NCHITTEST:
            return HTTRANSPARENT
        return _DefWindowProcW(hwnd, msg, wp, lp)

    def _create_window(self):
        import win32api
        h_instance = win32api.GetModuleHandle(None)

        user32.CreateWindowExW.restype  = wintypes.HWND
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.DWORD, ctypes.c_int, ctypes.c_int,
            ctypes.c_int,   ctypes.c_int,
            wintypes.HWND,  wintypes.HMENU,
            wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        self.hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW |
            WS_EX_NOACTIVATE | WS_EX_LAYERED,
            SpotlightWindow.CLASS_NAME,
            "", WS_POPUP,
            0, 0, self.screen_w, self.screen_h,
            None, None, h_instance, None,
        )
        if not self.hwnd:
            raise RuntimeError(
                f"Spotlight 窗口创建失败: {ctypes.GetLastError()}")
        print(f"[Spotlight] 窗口创建成功，句柄: {self.hwnd}")

    # ----------------------------------------------------------
    # 显示 / 隐藏
    # ----------------------------------------------------------
    def show(self):
        if self._visible or not self.hwnd:
            return
        self._visible = True
        self.invalidate()
        user32.ShowWindow(self.hwnd, 4)

    def hide(self):
        if not self._visible or not self.hwnd:
            return
        self._visible = False
        user32.ShowWindow(self.hwnd, 0)

    @property
    def is_visible(self) -> bool:
        return self._visible

    def invalidate(self):
        """强制下一帧完整重绘（参数变化时调用）"""
        self._last_mx      = None
        self._last_cfg_key = None

    # ----------------------------------------------------------
    # 预计算静态遮罩层（overlay_alpha / focus_brightness 变化时重建）
    # 结果：(H, W, 4) uint8，BGRA 预乘格式，圆孔尚未挖掘
    # ----------------------------------------------------------
    def _rebuild_static(self):
        cfg = self.cfg
        key = (cfg.overlay_alpha, cfg.focus_brightness,
               cfg.overlay_color)
        if key == self._static_key and self._static_bgra is not None:
            return
        self._static_key = key

        H, W = self.screen_h, self.screen_w
        oa   = cfg.overlay_alpha
        r0, g0, b0 = cfg.overlay_color   # 遮罩 RGB（通常 0,0,0）

        # ── 遮罩层（预乘 BGRA）────────────────────────────────
        # 预乘：B = b0*oa/255, G = g0*oa/255, R = r0*oa/255, A = oa
        # 因为 r0=g0=b0=0，预乘 RGB 全为 0
        arr = np.zeros((H, W, 4), dtype=np.uint8)
        arr[:, :, 0] = int(b0 * oa / 255)
        arr[:, :, 1] = int(g0 * oa / 255)
        arr[:, :, 2] = int(r0 * oa / 255)
        arr[:, :, 3] = oa

        self._static_bgra = arr
        print(f"[Spotlight] 静态层已重建 oa={oa} fb={cfg.focus_brightness}")

    # ----------------------------------------------------------
    # 渲染主入口
    # ----------------------------------------------------------
    def render(self, mx: int, my: int):
        cfg = self.cfg
        cfg_key = (cfg.radius, cfg.overlay_alpha,
                   cfg.focus_brightness, cfg.feather)

        if (mx == self._last_mx and my == self._last_my
                and cfg_key == self._last_cfg_key):
            return

        with self._lock:
            self._rebuild_static()
            self._paint(mx, my)
            self._upload()

        self._last_mx      = mx
        self._last_my      = my
        self._last_cfg_key = cfg_key

    # ----------------------------------------------------------
    # 绘制到持久 DIB（直接操作 numpy 映射内存，零拷贝）
    # ----------------------------------------------------------
    def _paint(self, mx: int, my: int):
        cfg    = self.cfg
        pixels = self._dib.pixels          # (H, W, 4) BGRA，直接写显存
        H, W   = self.screen_h, self.screen_w

        # Step 1：把静态遮罩复制进 DIB
        np.copyto(pixels, self._static_bgra)

        # Step 2：计算圆孔包围盒，只处理包围盒内像素
        r   = cfg.radius
        x0  = max(0,  mx - r)
        y0  = max(0,  my - r)
        x1  = min(W,  mx + r)
        y1  = min(H,  my + r)
        if x1 <= x0 or y1 <= y0:
            return

        # Step 3：在包围盒内计算距离掩码（硬边）
        rows = np.arange(y0, y1, dtype=np.int32)
        cols = np.arange(x0, x1, dtype=np.int32)
        cg, rg = np.meshgrid(cols, rows)               # (box_h, box_w)
        inside = ((cg - mx) ** 2 + (rg - my) ** 2) <= r * r

        # Step 4：圆内区域清零（alpha=0 → 完全透明，露出屏幕原色）
        roi = pixels[y0:y1, x0:x1]                    # 包围盒切片（视图）
        roi[inside] = 0                                # BGRA 全 0 = 透明

        # Step 5：聚焦亮度调整（仅 fb != 1.0 时处理）
        fb = cfg.focus_brightness
        if abs(fb - 1.0) > 0.01:
            STRENGTH = 128
            if fb > 1.0:
                # 叠加白色提亮：预乘白色 (v,v,v,v)
                v = min(255, int((fb - 1.0) * STRENGTH))
                bright = np.array([v, v, v, v], dtype=np.uint8)
                # 只写圆内像素
                roi_inside = roi[inside]
                # alpha_composite: dst=0, src=bright → 结果=bright
                roi[inside] = bright
            else:
                # 叠加黑色压暗：预乘黑色 (0,0,0,v)
                v = min(255, int((1.0 - fb) * STRENGTH))
                dark = np.array([0, 0, 0, v], dtype=np.uint8)
                roi[inside] = dark

    # ----------------------------------------------------------
    # 上传持久 DIB 到分层窗口（无额外内存拷贝）
    # ----------------------------------------------------------
    def _upload(self):
        blend                     = BLENDFUNCTION()
        blend.BlendOp             = AC_SRC_OVER
        blend.BlendFlags          = 0
        blend.SourceConstantAlpha = 255
        blend.AlphaFormat         = AC_SRC_ALPHA

        pt_dst = POINT(0, 0)
        pt_src = POINT(0, 0)
        sz     = SIZE(self.screen_w, self.screen_h)

        user32.UpdateLayeredWindow(
            self.hwnd, self._dib.screen_dc,
            byref(pt_dst), byref(sz),
            self._dib.mem_dc, byref(pt_src),
            0, byref(blend), ULW_ALPHA,
        )

    def destroy(self):
        self._dib.release()
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None


# ============================================================
# 聚焦控制器
# ============================================================
class SpotlightController:

    def __init__(self):
        self.cfg     = SpotlightConfig()
        self._window = SpotlightWindow(self.cfg)

        self._active  = False
        self._running = threading.Event()
        self._running.set()

        self._mouse_x = 0
        self._mouse_y = 0

        self._thread = threading.Thread(
            target=self._loop, daemon=True)
        self._thread.start()

    def update_mouse(self, x: int, y: int):
        self._mouse_x = x
        self._mouse_y = y

    def activate(self):
        if not self._active:
            self._active = True
            self._window.show()
            print("[Spotlight] 聚焦模式已开启")

    def deactivate(self):
        if self._active:
            self._active = False
            self._window.hide()
            print("[Spotlight] 聚焦模式已关闭")

    def toggle(self):
        self.deactivate() if self._active else self.activate()

    @property
    def is_active(self) -> bool:
        return self._active

    # ── 参数调节 ──────────────────────────────────────────────
    def set_radius(self, value: int):
        self.cfg.radius = max(self.cfg.min_radius,
                              min(self.cfg.max_radius, value))
        self._window.invalidate()

    def set_overlay_alpha(self, value: int):
        self.cfg.overlay_alpha = max(
            self.cfg.min_overlay_alpha,
            min(self.cfg.max_overlay_alpha, value))
        self._window.invalidate()

    def set_focus_brightness(self, value: float):
        self.cfg.focus_brightness = max(
            self.cfg.min_focus_brightness,
            min(self.cfg.max_focus_brightness, round(value, 2)))
        self._window.invalidate()

    def reset(self):
        self.cfg.reset()
        self._window.invalidate()
        print("[Spotlight] 参数已重置")

    # ── 渲染循环 ──────────────────────────────────────────────
    def _loop(self):
        interval = 1.0 / self.cfg.fps
        while self._running.is_set():
            t0 = time.perf_counter()
            if self._active:
                try:
                    self._window.render(self._mouse_x, self._mouse_y)
                except Exception as e:
                    print(f"[Spotlight] 渲染错误: {e}")
            elapsed = time.perf_counter() - t0
            sleep_t = interval - elapsed
            if sleep_t > 0:
                time.sleep(sleep_t)

    def stop(self):
        self._running.clear()
        self._window.hide()
        self._window.destroy()
