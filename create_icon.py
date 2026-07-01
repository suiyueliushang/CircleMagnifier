# create_icon.py
from PIL import Image, ImageDraw

def create_icon():
    sizes = [16, 32, 48, 64, 128, 256]
    images = []

    for size in sizes:
        img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # 背景圆
        draw.ellipse(
            [2, 2, size - 2, size - 2],
            fill=(30, 144, 255, 255)
        )

        # 放大镜镜片
        s = size // 4
        e = size * 2 // 3
        draw.ellipse([s, s, e, e],
                     outline=(255, 255, 255, 255),
                     width=max(2, size // 16))

        # 放大镜手柄
        hw = max(2, size // 12)
        draw.line(
            [int(e * 0.85), int(e * 0.85),
             size - s // 2, size - s // 2],
            fill=(255, 255, 255, 255),
            width=hw
        )

        # 十字线
        cx = (s + e) // 2
        cy = (s + e) // 2
        lw = max(1, size // 24)
        arm = (e - s) // 4
        draw.line([(cx - arm, cy), (cx + arm, cy)],
                  fill=(255, 255, 100, 200), width=lw)
        draw.line([(cx, cy - arm), (cx, cy + arm)],
                  fill=(255, 255, 100, 200), width=lw)

        images.append(img)

    # 保存为 ico
    images[0].save(
        "icon.ico",
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=images[1:]
    )
    print("图标已生成：icon.ico")

if __name__ == "__main__":
    create_icon()
