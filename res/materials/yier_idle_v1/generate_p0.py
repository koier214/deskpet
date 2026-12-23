"""离线生成围巾一二 P0 待机动画（13_眨眼待机、14_歪头张望），严格基于 12_微笑待机 母版。

运行方式（项目根目录）：
    python res/materials/yier_idle_v1/generate_p0.py
"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[3]
MASTER_PATH = ROOT / 'res/yier/action/12_微笑待机/0000.png'
OUT_BLINK = ROOT / 'res/yier/action/13_眨眼待机'
OUT_LOOK = ROOT / 'res/yier/action/14_歪头张望'
PREVIEW_DIR = Path(__file__).resolve().parent

# 从 12_微笑待机/0000.png 实测得到的坐标与颜色
LEFT_EYE = (183.6, 203.6)
RIGHT_EYE = (279.1, 201.5)
EYE_RGB = (74, 45, 37)
FACE_RGB = (253, 253, 253)
FEET_Y = 433.0
NECK_PIVOT = (232.0, 278.0)


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _remap_rgba(rgba, map_x, map_y):
    """使用预乘 Alpha 做双三次重采样，防止透明边缘出现黑边或发灰。"""
    f = rgba.astype(np.float32)
    alpha = f[:, :, 3:4] / 255.0
    premul = np.empty_like(f)
    premul[:, :, :3] = f[:, :, :3] * alpha
    premul[:, :, 3:4] = f[:, :, 3:4]

    warped = cv2.remap(
        premul,
        map_x.astype(np.float32),
        map_y.astype(np.float32),
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    out_a = np.clip(warped[:, :, 3:4], 0.0, 255.0)
    out = np.zeros_like(warped)
    nz = out_a[:, :, 0] > 1.0
    out[nz, :3] = np.clip(warped[nz, :3] / (out_a[nz] / 255.0), 0.0, 255.0)
    out[:, :, 3:4] = out_a
    # 清理极低 Alpha 残留，确保角落与背景完全透明
    out[out[:, :, 3] < 2, :] = 0
    return np.round(out).astype(np.uint8)


def _apply_blink(rgba, phase):
    """phase ∈ [0, 1]：0=完全睁眼，0.5=半眯，1.0=完全闭合微笑弧线。"""
    if phase <= 0.0:
        return rgba.copy()
    h, w = rgba.shape[:2]
    out = rgba.copy()

    # 1. 用柔和羽化椭圆盖掉原始圆眼
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for cx, cy in (LEFT_EYE, RIGHT_EYE):
        dist = np.sqrt(((xx - cx) / 14.5) ** 2 + ((yy - cy) / 14.5) ** 2)
        mask = np.clip((1.08 - dist) / 0.22, 0.0, 1.0)[:, :, None]
        for c in range(3):
            out[:, :, c] = np.round(
                out[:, :, c] * (1.0 - mask[:, :, 0]) + FACE_RGB[c] * mask[:, :, 0]
            ).astype(np.uint8)

    # 2. 4 倍超采样绘制抗锯齿眼睑
    ss = 4
    overlay = Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    color = (*EYE_RGB, 255)
    for cx, cy in (LEFT_EYE, RIGHT_EYE):
        scx, scy = cx * ss, cy * ss
        if phase < 0.85:
            # 半闭：压扁圆眼并微向下移
            rx = 11.2 * ss
            ry = max(2.2, 10.5 * (1.0 - phase * 0.72)) * ss
            y_off = phase * 2.2 * ss
            draw.ellipse(
                (scx - rx, scy + y_off - ry, scx + rx, scy + y_off + ry),
                fill=color,
            )
        else:
            # 全闭：柔和微弯笑眼线（带圆头）
            pts = []
            span = 11.2 * ss
            y_base = scy + 2.4 * ss
            arch = 2.6 * ss
            for i in range(17):
                u = -1.0 + 2.0 * i / 16.0
                px = scx + u * span
                py = y_base - arch * (1.0 - u * u)
                pts.append((px, py))
            stroke_w = int(round(4.4 * ss))
            draw.line(pts, fill=color, width=stroke_w, joint='curve')
            r = stroke_w / 2.0
            for ex, ey in (pts[0], pts[-1]):
                draw.ellipse((ex - r, ey - r, ex + r, ey + r), fill=color)

    overlay_small = np.array(overlay.resize((w, h), Image.Resampling.LANCZOS))
    oa = overlay_small[:, :, 3:4].astype(np.float32) / 255.0
    out[:, :, :3] = np.round(
        out[:, :, :3].astype(np.float32) * (1.0 - oa)
        + overlay_small[:, :, :3].astype(np.float32) * oa
    ).astype(np.uint8)
    return out


def _apply_breathe(rgba, breath):
    """以脚底为锚点的轻微呼吸起伏（breath ∈ [0, 1]），脚底与阴影稳固不动。"""
    if abs(breath) < 1e-6:
        return rgba.copy()
    h, w = rgba.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = 232.0

    # 脚底附近权重平滑归零，上半身柔和上抬（最多 ~5px，缩放后约 1.2px）
    w_y = _smoothstep(FEET_Y - 2.0, 315.0, yy)
    dy = 4.8 * breath * w_y
    # 轻微水平收放保持体积感
    scale_x = 1.0 - 0.009 * breath * w_y
    src_y = yy + dy
    src_x = cx + (xx - cx) / scale_x
    return _remap_rgba(rgba, src_x, src_y)


def _apply_head_tilt(rgba, angle_deg):
    """以围巾颈结为枢轴平滑歪头，身体和脚底基本保持稳定，过渡区零撕裂。"""
    if abs(angle_deg) < 1e-4:
        return rgba.copy()
    h, w = rgba.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    px, py = NECK_PIVOT

    # 围巾上方(y<=255)完整随头旋转，围巾区(255..298)平滑过渡，身体以下极轻跟随
    w_head = _smoothstep(298.0, 255.0, yy)
    w_body = _smoothstep(FEET_Y - 6.0, 300.0, yy) * 0.14
    theta = np.deg2rad(-angle_deg) * (w_head + (1.0 - w_head) * w_body)

    dx = xx - px
    dy = yy - py
    cos_t = np.cos(theta)
    sin_t = np.sin(theta)
    src_x = px + dx * cos_t - dy * sin_t
    src_y = py + dx * sin_t + dy * cos_t
    return _remap_rgba(rgba, src_x, src_y)


def _save_sequence(frames, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob('*.png'):
        old.unlink()
    for idx, frame in enumerate(frames):
        Image.fromarray(frame, mode='RGBA').save(folder / f'{idx:04d}.png')


def _save_sheet(frames, path, cols=8, thumb=120):
    rows = math.ceil(len(frames) / cols)
    sheet = Image.new('RGBA', (cols * thumb, rows * thumb), (34, 36, 42, 255))
    for i, frame in enumerate(frames):
        tile = Image.fromarray(frame, mode='RGBA').resize(
            (thumb, thumb), Image.Resampling.LANCZOS
        )
        sheet.alpha_composite(tile, ((i % cols) * thumb, (i // cols) * thumb))
    sheet.save(path)


def generate():
    master = np.array(Image.open(MASTER_PATH).convert('RGBA'))

    # 1. 13_眨眼待机：32 帧 @ 12fps（约 2.67 秒循环），首尾帧严格贴合 12_微笑待机
    blink_phases = {21: 0.5, 22: 1.0, 23: 1.0, 24: 0.5}
    blink_frames = []
    total_blink = 32
    for i in range(total_blink):
        t = i / total_blink
        breath = 0.5 * (1.0 - math.cos(2.0 * math.pi * t))
        f = _apply_blink(master, blink_phases.get(i, 0.0))
        f = _apply_breathe(f, breath)
        blink_frames.append(f)
    _save_sequence(blink_frames, OUT_BLINK)
    _save_sheet(blink_frames, PREVIEW_DIR / 'sheet_blink.png', cols=8)

    # 2. 14_歪头张望：20 帧 @ 12fps（约 1.67 秒单次），左歪头停顿 → 右微歪 → 回正
    angles = [
        0.0, -1.6, -3.8, -5.6, -6.5, -6.5, -6.2, -4.4, -1.8, 1.2,
        3.6, 5.0, 5.4, 5.4, 4.6, 3.0, 1.4, 0.4, 0.0, 0.0,
    ]
    look_blink = {5: 0.5, 6: 1.0, 7: 0.5}
    look_frames = []
    for i, ang in enumerate(angles):
        f = _apply_blink(master, look_blink.get(i, 0.0))
        f = _apply_head_tilt(f, ang)
        look_frames.append(f)
    _save_sequence(look_frames, OUT_LOOK)
    _save_sheet(look_frames, PREVIEW_DIR / 'sheet_look.png', cols=5)

    print(f'生成完成：13_眨眼待机 ({len(blink_frames)} 帧), 14_歪头张望 ({len(look_frames)} 帧)')


if __name__ == '__main__':
    generate()
