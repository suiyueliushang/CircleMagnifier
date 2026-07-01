# ============================================================
# 程序入口
# ============================================================
import sys
import ctypes
import ctypes.wintypes as wintypes
import threading

if sys.platform != "win32":
    print("错误：本程序仅支持 Windows 平台")
    sys.exit(1)

# DPI 感知（必须最先设置）
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def check_dependencies():
    missing = []
    for pkg, name in [
        ("PIL",     "Pillow"),
        ("pynput",  "pynput"),
        ("win32gui","pywin32"),
        ("numpy",   "numpy"),
    ]:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(name)
    if missing:
        print(f"缺少依赖包：{', '.join(missing)}")
        print("请运行：pip install " + " ".join(missing))
        sys.exit(1)

check_dependencies()


def check_single_instance():
    mutex = ctypes.windll.kernel32.CreateMutexW(
        None, False, "CircleMagnifier_Mutex_v2")
    if ctypes.windll.kernel32.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(
            None, "CircleMagnifier 已经在运行中！", "提示", 0x40)
        sys.exit(0)
    return mutex


def main():
    mutex = check_single_instance()

    from magnifier import MagnifierController
    from tray import TrayManager

    exit_event = threading.Event()
    controller = MagnifierController()

    def on_exit():
        print("[Main] 正在退出...")
        controller.stop()
        exit_event.set()

    tray = TrayManager(
        on_exit=on_exit,
        on_reset=controller.reset_config,
        on_toggle_crosshair=controller.toggle_crosshair,
        on_toggle_info=controller.toggle_info,
        on_set_mode_center=controller.set_display_mode_center,
        on_set_mode_beside=controller.set_display_mode_beside,
        get_config=lambda: controller.config,
        get_spotlight=lambda: controller._spotlight,   # 新增
    )


    controller.start()
    tray.start()

    print("=" * 52)
    print("  CircleMagnifier v1.0 已启动")
    print("=" * 52)
    print("  按住 Alt                   → 临时放大镜")
    print("  双击 Alt                   → 持续放大镜模式")
    print("  Alt + ↑/↓                 → 调整放大倍数")
    print("  Alt + Shift + ↑/↓         → 调整放大镜大小")
    print("  双击 Ctrl                  → 切换鼠标聚焦模式")
    print("  Ctrl + ↑/↓                → 调整聚焦圈大小")
    print("  托盘菜单 → 聚焦设置        → 调整暗度/亮度")
    print("  按 Ctrl+C                  → 退出程序")
    print("=" * 52)



    try:
        _run_message_loop(exit_event)
    except KeyboardInterrupt:
        print("\n[Main] 收到 Ctrl+C，正在退出...")
        on_exit()
    finally:
        if mutex:
            ctypes.windll.kernel32.ReleaseMutex(mutex)
            ctypes.windll.kernel32.CloseHandle(mutex)


def _run_message_loop(exit_event: threading.Event):
    import win32event
    import win32con

    win32_exit_event = win32event.CreateEvent(None, True, False, None)

    def watch_exit():
        exit_event.wait()
        win32event.SetEvent(win32_exit_event)

    threading.Thread(target=watch_exit, daemon=True).start()

    msg = wintypes.MSG()

    while not exit_event.is_set():
        ret = win32event.MsgWaitForMultipleObjects(
            [win32_exit_event], False, 100, win32con.QS_ALLINPUT)

        if ret == win32event.WAIT_OBJECT_0:
            break
        elif ret == win32event.WAIT_OBJECT_0 + 1:
            while ctypes.windll.user32.PeekMessageW(
                    ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0012:  # WM_QUIT
                    exit_event.set()
                    break
                ctypes.windll.user32.TranslateMessage(ctypes.byref(msg))
                ctypes.windll.user32.DispatchMessageW(ctypes.byref(msg))

    print("[Main] 消息循环已退出")


if __name__ == "__main__":
    main()
