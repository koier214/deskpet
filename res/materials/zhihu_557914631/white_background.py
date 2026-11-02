"""确定性地去除表情包外部白底；只用于离线素材处理，不在桌宠运行时加载。"""
import cv2
import numpy as np
from PIL import Image


ALGORITHM = 'corner-connected-white-v1'


def remove_white_background(image, *, close_open_body=False):
    """保持画布和人物颜色，只把与画布角落相通的白底改成透明。

    GIF 白底带有浅黄／浅粉抖动点，先用中值图判断背景；原始深色笔画
    始终作为屏障，避免误删细文字。只从角落识别外部背景，不把所有边缘
    白色都当成背景，因此可保留延伸至画布底部的一二白色身体。
    """
    rgba = np.array(image.convert('RGBA'), dtype=np.uint8)
    rgb = rgba[:, :, :3]
    alpha = rgba[:, :, 3]
    # 透明像素在分类时按白色观察；原有 alpha 最后仍保留。
    fraction = alpha[:, :, None].astype(np.float32) / 255
    observed = np.rint(rgb * fraction + 255 * (1 - fraction)).astype(np.uint8)
    smooth = cv2.medianBlur(observed, 3)
    raw_white = (observed.min(axis=2) >= 244) & (np.ptp(observed, axis=2) <= 16)
    smooth_white = (smooth.min(axis=2) >= 244) & (np.ptp(smooth, axis=2) <= 16)
    isolated_tint = np.zeros(alpha.shape, dtype=bool)
    for color in ((252, 252, 170), (252, 216, 255)):
        tint = np.all(observed == color, axis=2).astype(np.uint8)
        neighbors = cv2.boxFilter(tint, cv2.CV_16U, (3, 3), normalize=False)
        isolated_tint |= (tint > 0) & (neighbors <= 3)
    ink = (observed.astype(np.float32).mean(axis=2) < 190) & (alpha > 0)
    allowed = ((raw_white | smooth_white | isolated_tint | (alpha == 0)) & ~ink).astype(np.uint8)
    if close_open_body:
        # 部分原图的白色上身没有画底边。按主体轮廓末端封住分类屏障，
        # 只用于防止背景漫入躯干，不在成品中添加线条或改变人物颜色。
        count, ink_labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
        if count > 1:
            # 双人动作里棕色布布的实心区域可能比一二的轮廓大，按包围框内
            # 的白色面积寻找白色主体，避免把布布误作需要封口的一二躯干。
            white = (observed.min(axis=2) >= 235).astype(np.uint8)
            integral = cv2.integral(white)
            scores = []
            for left, top, width, height, area in stats[1:]:
                white_area = (integral[top + height, left + width] - integral[top, left + width]
                              - integral[top + height, left] + integral[top, left])
                scores.append(int(white_area) if area >= 128 else 0)
            main = 1 + int(np.argmax(scores))
            x0 = int(stats[main, cv2.CC_STAT_LEFT])
            x1 = x0 + int(stats[main, cv2.CC_STAT_WIDTH])
            # 动作变化时，上身两侧可能分成不同连通轮廓；一起寻找主体横向
            # 范围内的下端，避免只封住一侧而漏掉白色手掌或躯干。
            body_ink = ink.copy()
            body_ink[:, :x0] = False
            body_ink[:, x1:] = False
            ys, xs = np.nonzero(body_ink)
            bottom = int(ys.max())
            lower_x = xs[ys >= bottom - 4]
            allowed[max(0, bottom - 4):bottom + 1, int(lower_x.min()):int(lower_x.max()) + 1] = 0
    _, labels = cv2.connectedComponents(allowed, connectivity=4)
    corner_ids = {int(labels[0, 0]), int(labels[0, -1]),
                  int(labels[-1, 0]), int(labels[-1, -1])} - {0}
    background = np.isin(labels, tuple(corner_ids))
    rgba[background, 3] = 0
    # 旧透明素材留有大量浅色独立噪点；不移除深色文字和有色小道具。
    count, parts, stats, _ = cv2.connectedComponentsWithStats((rgba[:, :, 3] > 0).astype(np.uint8), connectivity=8)
    if count > 1:
        brightness = observed.astype(np.float32).mean(axis=2)
        sums = np.bincount(parts.ravel(), weights=brightness.ravel(), minlength=count)
        areas = stats[:, cv2.CC_STAT_AREA]
        light_specks = (areas <= 64) & (sums / np.maximum(areas, 1) >= 220)
        light_specks[0] = False
        rgba[light_specks[parts], 3] = 0
    # 清空不可见的底色，避免 Qt 预乘 alpha 或后续缩放出现白底残色。
    rgba[rgba[:, :, 3] == 0, :3] = 0
    return Image.fromarray(rgba)
