"""从透明角色母版做分层动画合成；只在离线制作时运行，不参与桌宠启动。"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PIL import Image
from ui.theme import PET_FX

HERE = Path(__file__).resolve().parent


def smooth(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def between(t, start, end):
    return smooth((t - start) / (end - start))


def color(name, alpha=1):
    result = QColor(PET_FX[name])
    result.setAlphaF(max(0.0, min(1.0, alpha)))
    return result


class Composer:
    """固定一份身体与双臂母版，只改变骨骼姿势，脸型及配色始终一致。"""

    def __init__(self):
        self.rig = json.loads((HERE / 'rig.json').read_text(encoding='utf-8'))
        atlas = QImage(str(HERE / self.rig['source']))
        if atlas.isNull() or not atlas.hasAlphaChannel():
            raise ValueError('角色母版必须是可读取的透明 PNG')
        self.parts = {name: atlas.copy(*rect) for name, rect in self.rig['parts'].items()}
        self.size, self.floor = self.rig['canvas'], self.rig['floor']

    def blank(self):
        frame = QImage(self.size, self.size, QImage.Format_ARGB32_Premultiplied)
        frame.fill(Qt.transparent)
        return frame

    def character(self, painter, offset=0, sx=1, sy=1, tilt=0, arms=(0, 0), clip=False):
        painter.save()
        if clip:
            painter.setClipRect(QRectF(0, 0, self.size, self.floor + 1))
        painter.translate(self.size / 2, self.floor + offset)
        painter.rotate(tilt)
        painter.scale(sx, sy)
        aw, ah = self.rig['arm_size']
        for name, shoulder, angle in zip(('left_arm', 'right_arm'), self.rig['shoulders'], arms):
            painter.save()
            painter.translate(*shoulder)
            painter.rotate(angle)
            painter.drawImage(QRectF(-aw / 2, -12, aw, ah), self.parts[name])
            painter.restore()
        bw, bh = self.rig['body_size']
        painter.drawImage(QRectF(-bw / 2, -bh, bw, bh), self.parts['body'])
        painter.restore()

    def shadow(self, painter, opacity=1, lift=0):
        painter.setPen(Qt.NoPen)
        for step in range(8, 0, -1):
            width = (132 + step * 5) * (1 - lift * .18)
            painter.setBrush(color('shadow', .012 * opacity))
            painter.drawEllipse(QRectF(240 - width / 2, self.floor - 3 - step * .4, width, 8 + step))

    def portal(self, painter, t, front=False):
        amount = between(t, .015, .22) * (1 - between(t, 1.12, 1.46))
        if amount <= 0:
            return
        rect = QRectF(240 - 108 * amount, self.floor - 9 * amount,
                      216 * amount, 20 * amount)
        if not front:
            painter.setPen(Qt.NoPen)
            for step in range(9, 0, -1):
                painter.setBrush(color('glow', .028 * amount))
                painter.drawEllipse(rect.adjusted(-step * 2, -step, step * 2, step))
            painter.setBrush(color('portal', .28 * amount))
            painter.drawEllipse(rect)
        painter.setPen(QPen(color('portal', .85 * amount), 3.5, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        if front:
            painter.drawArc(rect, 180 * 16, 180 * 16)
        else:
            painter.drawEllipse(rect)

    def star(self, painter, x, y, radius, opacity, rotation=0):
        if radius <= 0 or opacity <= 0:
            return
        painter.save()
        painter.translate(x, y)
        painter.rotate(rotation)
        path = QPainterPath()
        path.moveTo(0, -radius)
        for point in ((radius * .26, -radius * .26), (radius, 0),
                      (radius * .26, radius * .26), (0, radius),
                      (-radius * .26, radius * .26), (-radius, 0),
                      (-radius * .26, -radius * .26)):
            path.lineTo(*point)
        path.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(color('sparkle', opacity))
        painter.drawPath(path)
        painter.restore()

    def effects(self, painter, t):
        # 起跳前围绕小光圈的星点；位置和节奏完全可复现。
        for index, (x, y) in enumerate(((134, 408), (352, 414), (156, 373))):
            phase = max(0.0, min(1.0, (t - .14 - index * .06) / .8))
            pulse = math.sin(math.pi * phase)
            self.star(painter, x, y - phase * 28, 5 * pulse, pulse * .9, phase * 30)
        land = (t - 1.34) / .56
        if 0 < land < 1:
            painter.setPen(QPen(color('portal', (1 - land) * .55), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QRectF(240 - 98 - land * 45, self.floor - 4,
                                      196 + land * 90, 13 + land * 8))
            painter.setPen(Qt.NoPen)
            for side in (-1, 1):
                for index in range(3):
                    radius = (7 + index * 2) * math.sin(math.pi * land)
                    painter.setBrush(color('dust', (1 - land) * .85))
                    x = 240 + side * (74 + land * 65 + index * 13)
                    y = self.floor - 3 - math.sin(math.pi * land) * (9 + index * 5)
                    painter.drawEllipse(QRectF(x - radius, y - radius, radius * 2, radius * 1.5))
        for index, (x, y) in enumerate(((106, 230), (398, 218), (385, 310))):
            phase = max(0.0, min(1.0, (t - 1.44 - index * .07) / .63))
            pulse = math.sin(math.pi * phase)
            self.star(painter, x, y - phase * 18, (9 - index) * pulse,
                      pulse * .9, phase * 35)

    def idle(self, index):
        total = self.rig['idle']['frames']
        phase = math.tau * index / total
        breath = (1 - math.cos(phase)) / 2
        frame = self.blank()
        painter = QPainter(frame)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.shadow(painter)
        self.character(painter, sx=1 + breath * .003, sy=1 + breath * .006,
                       arms=(breath * 1.5, -breath * 1.5))
        painter.end()
        return frame

    def startup(self, index):
        config = self.rig['startup']
        if index == 0:
            return self.blank()
        if index == config['frames'] - 1:
            return self.idle(0)
        t = index / config['fps']
        frame = self.blank()
        painter = QPainter(frame)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if t >= .2:
            if t < .53:
                offset = 376 + (178 - 376) * between(t, .2, .53)
                sx, sy, tilt, arms = 1, 1, -2 * between(t, .3, .53), (0, 0)
            elif t < .72:
                offset = 178 + math.sin((t - .53) / .19 * math.pi) * 5
                sx, sy, tilt, arms = 1, 1, -2, (0, 0)
            elif t < 1.05:
                u = (t - .72) / .33
                offset = 178 - 230 * (1 - (1 - u) ** 2)
                sx, sy, tilt = .98, 1.025, -5 * math.sin(math.pi * u)
                arms = (65 * smooth(u), -70 * smooth(u))
            elif t < 1.35:
                u = (t - 1.05) / .30
                offset, sx, sy, tilt = -52 * (1 - u * u), 1, 1, -2 * (1 - u)
                arms = (65 * (1 - smooth(u)), -70 * (1 - smooth(u)))
            elif t < 1.60:
                u = (t - 1.35) / .25
                squash = math.sin(math.pi * u) * math.exp(-u * .8)
                offset, sx, sy, tilt, arms = 0, 1 + squash * .10, 1 - squash * .13, 0, (0, 0)
            else:
                wave = between(t, 1.60, 1.78) * (1 - between(t, 2.10, 2.36))
                offset, sx, sy, tilt = 0, 1, 1, 0
                arms = (0, (-143 + 13 * math.sin((t - 1.60) * 23)) * wave)
            visible = between(t, .78, 1.35)
            self.shadow(painter, visible, max(0, -offset / 60))
        self.portal(painter, t)
        if t >= .2:
            self.character(painter, offset, sx, sy, tilt, arms, clip=t < 1.35)
        self.portal(painter, t, front=True)
        self.effects(painter, t)
        painter.end()
        return frame


def encode_preview(paths, fps, target):
    """只做动画格式编码；成品透明 PNG 不经 GIF 的调色板或透明度量化。"""
    frames = []
    for path in paths:
        rgba = Image.open(path).convert('RGBA')
        background = Image.new('RGBA', rgba.size, PET_FX['preview'])
        background.alpha_composite(rgba)
        frames.append(background.convert('RGB'))
    # GIF 只支持 10ms 单位，因此按累计时间分摊，实际 PNG 播放使用准确帧率。
    durations = [max(10, round((i + 1) * 100 / fps) * 10 - round(i * 100 / fps) * 10)
                 for i in range(len(frames))]
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=durations,
                   loop=0, optimize=False, disposal=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE / 'generated')
    parser.add_argument('--replace-generated', action='store_true', help='仅重新合成指定生成目录中的数字 PNG')
    args = parser.parse_args()
    app = QGuiApplication.instance() or QGuiApplication([])
    composer = Composer()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    manifest = {'schema': 1, 'source_sha256': hashlib.sha256((HERE / 'yier_rig.png').read_bytes()).hexdigest(),
                'rig': composer.rig, 'actions': {}}
    for kind in ('startup', 'idle'):
        conf = composer.rig[kind]
        folder = output / conf['directory']
        folder.mkdir(exist_ok=True)
        existing = list(folder.glob('*.png'))
        if existing and not args.replace_generated:
            raise ValueError(f'{folder} 已有 PNG；需要明确指定 --replace-generated 才能重做')
        expected_names = {f'{index:04d}.png' for index in range(conf['frames'])}
        if any(path.name not in expected_names for path in existing):
            raise ValueError('生成目录包含当前帧数以外的 PNG，请改用新的 --output 目录，避免混入旧帧')
        frames = []
        records = []
        for index in range(conf['frames']):
            path = folder / f'{index:04d}.png'
            image = getattr(composer, kind)(index)
            if not image.save(str(path)):
                raise OSError(f'帧保存失败：{path}')
            frames.append(path)
            records.append({'file': path.relative_to(output).as_posix(),
                            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        manifest['actions'][kind] = {'fps': conf['fps'], 'frames': records}
        encode_preview(frames, conf['fps'], output / f'{kind}.gif')
    # 启动加两轮待机的可观看预览，展示形象和首尾衔接。
    entrance = sorted((output / composer.rig['startup']['directory']).glob('*.png'))
    idle = sorted((output / composer.rig['idle']['directory']).glob('*.png'))
    encode_preview(entrance + [path for path in idle for _ in range(2)] * 2, 60,
                   output / 'startup_and_idle.gif')
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'已合成登场 {len(entrance)} 帧、待机 {len(idle)} 帧：{output}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
