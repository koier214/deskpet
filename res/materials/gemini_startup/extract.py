"""从用户给的 GIF 拆出透明登场帧，保留原始时序和落地位置。"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageSequence

HERE = Path(__file__).resolve().parent
ACTION = HERE.parents[1] / 'yier/action'


def extract(frame, background):
    # 上沿切过下落中的身体，镜像后再填充封闭轮廓，避免白色身体变透明。
    rgb = np.asarray(frame.convert('RGB').crop((140, 0, 500, 360)))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(float)
    outline = (gray < 162).astype('uint8')
    closed = cv2.morphologyEx(outline, cv2.MORPH_CLOSE, np.ones((3, 3), 'uint8'))
    mirrored = np.vstack((closed[::-1], closed))
    contours, _ = cv2.findContours(mirrored, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    body = np.zeros_like(mirrored)
    for contour in contours:
        if cv2.contourArea(contour) > 500:
            cv2.drawContours(body, [contour], -1, 1, -1)
    inside = body[360:]
    # 首帧是空景。轮廓外保留半透明速度线、脚下阴影，滤去纸纹。
    delta = background - gray
    edge = cv2.dilate(inside, np.ones((3, 3), 'uint8'))
    alpha = np.clip((delta - np.where(edge, 3, 12)) / 170, 0, 1)
    alpha[inside.astype(bool)] = 1
    color = np.where(inside[:, :, None], rgb, [78, 49, 42])
    rgba = np.dstack((color, alpha * 255)).astype('uint8')
    return Image.fromarray(rgba).resize((480, 480), Image.Resampling.LANCZOS)


def main():
    start = ACTION / '11_从天而降'
    idle = ACTION / '12_微笑待机'
    start.mkdir(exist_ok=True)
    idle.mkdir(exist_ok=True)
    with Image.open(HERE / 'source.gif') as gif:
        if gif.size != (640, 360) or gif.n_frames != 30:
            raise ValueError('原图尺寸或帧数不符')
        background = np.asarray(gif.convert('L').crop((140, 0, 500, 360)), dtype=float)
        for i, frame in enumerate(ImageSequence.Iterator(gif)):
            if frame.info['duration'] != 100:
                raise ValueError('帧间隔与动作配置不符')
            result = extract(frame, background)
            result.save(start / f'{i:04d}.png')
        # 先做一张固定底图。保留 19 帧完整的左右腮红，微笑区域不含腮红。
        with Image.open(start / '0019.png') as source:
            base = source.copy()
        mask = np.zeros((480, 480), dtype='uint8')
        # 分离深色五官，不带入原脸的腮红和汗滴。
        pixels = np.array(base)
        for x, y, w, h in [(180, 202, 23, 24), (272, 202, 23, 24),
                           (226, 227, 24, 25), (187, 164, 20, 13),
                           (263, 164, 20, 13), (313, 161, 12, 17),
                           (328, 193, 10, 16)]:
            cv2.ellipse(pixels, (x, y), (w, h), 0, 0, 360, (253, 252, 252, 255), -1)
        for x, y, w, h in [(170, 144, 123, 23), (169, 184, 126, 36)]:
            patch = np.array(result.crop((x+9, y, x+9+w, y+h)))
            dark = patch[:, :, 0] < 235
            pixels[y:y+h, x:x+w][dark] = patch[dark]
        # 从同一底图保留双颊，包括边缘的抗锯齿色。
        original = np.asarray(base)
        pixels[211:260, 130:165] = original[211:260, 130:165]
        pixels[222:266, 282:335] = original[222:266, 282:335]
        settled = Image.fromarray(pixels)
        # 只替换右侧手臂及其遮住的区域，沿原手臂外缘取样。
        arms = {
            22: [(285, 218), (289, 206), (298, 200), (316, 199), (343, 216), (385, 218),
                 (385, 384), (322, 368), (287, 340), (287, 301), (306, 278),
                 (314, 269), (309, 251), (295, 243)],
            21: [(289, 237), (299, 228), (319, 227), (350, 241), (385, 242),
                 (385, 384), (322, 368), (287, 340), (287, 301), (308, 274),
                 (301, 266), (290, 257)],
            20: [(292, 292), (319, 276), (385, 275), (385, 384),
                 (322, 368), (287, 340), (287, 301)],
        }
        for index, (pose, points) in enumerate(arms.items(), start=30):
            mask.fill(0)
            cv2.fillPoly(mask, [np.array(points)], 255)
            with Image.open(start / f'{pose:04d}.png') as source:
                layer = Image.fromarray(cv2.GaussianBlur(mask, (3, 3), .6))
                Image.composite(source, settled, layer).save(start / f'{index:04d}.png')
        settled.save(start / '0033.png')
        settled.save(idle / '0000.png')

    sheet = Image.new('RGB', (6 * 160, 6 * 160), '#405265')
    for i, path in enumerate(sorted(start.glob('*.png'))):
        with Image.open(path) as frame:
            tile = frame.resize((160, 160), Image.Resampling.LANCZOS)
            sheet.paste(tile, (i % 6 * 160, i // 6 * 160), tile)
    sheet.save(HERE / 'sheet.png')


if __name__ == '__main__':
    main()
