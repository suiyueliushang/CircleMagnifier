# ============================================================
# 配置管理模块
# ============================================================
from dataclasses import dataclass
from enum import Enum


class DisplayMode(Enum):
    """放大镜显示位置模式"""
    BESIDE = "beside"   # 显示在鼠标旁边（默认）
    CENTER = "center"   # 显示在鼠标正中央


@dataclass
class MagnifierConfig:
    """放大镜配置"""

    # 放大参数
    magnification: float = 2.0
    display_radius: int  = 250

    # 范围限制
    min_mag:    float = 1.5
    max_mag:    float = 10.0
    min_radius: int   = 50
    max_radius: int   = 800

    # 步进
    mag_step:    float = 0.25
    radius_step: int   = 10

    # 外观
    border_width:  int   = 3
    border_color:  tuple = (30, 30, 30)
    cross_color:   tuple = (255, 50, 50)
    bg_color:      tuple = (0, 0, 0)
    show_crosshair: bool = True
    show_info:      bool = True

    # 显示模式
    display_mode:    DisplayMode = DisplayMode.BESIDE
    offset_distance: int         = 30    # 旁边模式间距(px)
    show_connector:  bool        = True  # 是否显示连接线

    # 性能
    target_fps: int = 60

    def reset(self):
        """重置为默认值"""
        default = MagnifierConfig()
        for f in self.__dataclass_fields__:
            setattr(self, f, getattr(default, f))

    def toggle_display_mode(self):
        """切换显示模式"""
        self.display_mode = (
            DisplayMode.CENTER
            if self.display_mode == DisplayMode.BESIDE
            else DisplayMode.BESIDE
        )
        return self.display_mode

    def is_center_mode(self) -> bool:
        return self.display_mode == DisplayMode.CENTER

    def is_beside_mode(self) -> bool:
        return self.display_mode == DisplayMode.BESIDE

    def adjust_magnification(self, direction: int) -> float:
        """调整放大倍数，direction: +1 增大，-1 减小"""
        self.magnification = max(
            self.min_mag,
            min(self.max_mag,
                round(self.magnification + direction * self.mag_step, 2))
        )
        return self.magnification

    def adjust_radius(self, direction: int) -> int:
        """调整显示半径，direction: +1 增大，-1 减小"""
        self.display_radius = max(
            self.min_radius,
            min(self.max_radius,
                self.display_radius + direction * self.radius_step)
        )
        return self.display_radius
