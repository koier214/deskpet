"""B 原分镜校准版：头、身体及前后双臂独立演出，离线输出透明动画帧。"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

# 仅复用离线特效及格式编码；运行中的桌宠仍只播放 PNG。
spec = importlib.util.spec_from_file_location('startup_effects_v1', HERE.parent / 'startup_peek_v1/build_animation.py')
effects = importlib.util.module_from_spec(spec)
spec.loader.exec_module(effects)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Composer(effects.Composer):
    """B 的固定图层与姿势表；右臂始终在头部前方，头与躯干独立运动。"""

    def __init__(self):
        self.rig = json.loads((HERE / 'rig.json').read_text(encoding='utf-8'))
        atlas = QImage(str(HERE / self.rig['source']))
        if atlas.isNull() or not atlas.hasAlphaChannel():
            raise ValueError('B 图层母版必须是透明 PNG')
        self.parts = {name: atlas.copy(*rect) for name, rect in self.rig['parts'].items()}
        self.mouth = QImage(str(HERE / 'mouth_open.png')).copy(*self.rig['layout']['mouth_source'])
        self.size, self.floor = self.rig['canvas'], self.rig['floor']
        self.fields = self.rig['pose_fields'][1:]
        self.poses = self.rig['poses']
        if any(b[0] <= a[0] for a, b in zip(self.poses, self.poses[1:])):
            raise ValueError('B 姿势关键帧时间必须递增')

    def pose(self, t):
        if t <= self.poses[0][0]:
            row = self.poses[0][1:]
        elif t >= self.poses[-1][0]:
            row = self.poses[-1][1:]
        else:
            for a, b in zip(self.poses, self.poses[1:]):
                if a[0] <= t <= b[0]:
                    u = effects.smooth((t - a[0]) / (b[0] - a[0]))
                    row = [x + (y - x) * u for x, y in zip(a[1:], b[1:])]
                    break
        return dict(zip(self.fields, row))

    def arm(self, painter, side, pose):
        painter.save()
        painter.translate(pose[f'{side}_x'], pose[f'{side}_y'])
        painter.rotate(pose[f'{side}_angle'])
        if side == 'right':
            painter.scale(pose['right_scale'], pose['right_scale'])
            painter.setOpacity(painter.opacity() * (1 - pose['right_fist']))
            # 分解素材在肩端有临时封口，根部藏在身体内部，不能当作一条接缝露出。
            painter.setClipRect(QRectF(10, -150, 140, 170))
        else:
            stretch = 1 + .25 * effects.smooth((pose['left_angle'] - 25) / 42)
            painter.scale(stretch, stretch)
        painter.drawImage(QRectF(*self.rig['layout'][f'{side}_arm']), self.parts[f'{side}_arm'])
        painter.restore()
        if side == 'right' and pose['right_fist'] > 0:
            # 收手时让小拳头沿同一个腕部位置过渡，避免把长前臂缩成一根斜杆。
            angle = math.radians(pose['right_angle'])
            tx, ty = self.rig['layout']['right_hand_tip']
            scale = pose['right_scale']
            x = pose['right_x'] + (tx * math.cos(angle) - ty * math.sin(angle)) * scale
            y = pose['right_y'] + (tx * math.sin(angle) + ty * math.cos(angle)) * scale
            painter.save()
            painter.setOpacity(painter.opacity() * pose['right_fist'])
            painter.translate(x, y)
            painter.scale(-1, 1)
            painter.drawImage(QRectF(-18, -22, 36, 44), self.parts['left_arm'])
            painter.restore()

    def character(self, painter, pose, clip=False):
        left_in_front = pose['left_x'] > 185 or pose['left_angle'] > 30
        painter.save()
        if clip:
            painter.setClipRect(QRectF(0, 0, self.size, self.floor + 1))
        painter.translate(0, pose['offset'])
        if not left_in_front:
            self.arm(painter, 'left', pose)
        # 身体以双脚为锚点压低，头部有自己的落地缓冲和倾斜，避免整块贴图升降。
        painter.save()
        painter.translate(249, self.floor)
        painter.rotate(pose['body_angle'])
        painter.scale(1, pose['body_y_scale'])
        painter.translate(-249, -self.floor)
        body = self.parts['torso']
        # B 的脚底是小段棕边，图层分解时扩大的脚掌单独压回参照厚度。
        torso = self.rig['layout']['torso']
        cut = self.rig['layout']['foot_cut']
        foot_height = self.rig['layout']['foot_height']
        upper_height = torso[3] - foot_height
        painter.drawImage(QRectF(torso[0], torso[1], torso[2], upper_height), body,
                          QRectF(0, 0, body.width(), cut))
        painter.drawImage(QRectF(torso[0], torso[1] + upper_height, torso[2], foot_height), body,
                          QRectF(0, cut, body.width(), body.height() - cut))
        painter.restore()
        if left_in_front:
            self.arm(painter, 'left', pose)
        painter.save()
        px, py = self.rig['layout']['head_pivot']
        painter.translate(px, py + pose['head_y'])
        painter.rotate(pose['head_angle'])
        painter.translate(-px, -py)
        painter.drawImage(QRectF(*self.rig['layout']['head']), self.parts['head'])
        if pose['mouth'] > 0:
            painter.save()
            painter.setOpacity(pose['mouth'])
            painter.drawImage(QRectF(*self.rig['layout']['mouth']), self.mouth)
            painter.restore()
        painter.restore()
        # B 的标志姿态：白色前臂从脸颊前经过，不能被头部遮挡成朝外伸手。
        self.arm(painter, 'right', pose)
        painter.restore()

    def idle(self, index):
        phase = math.tau * index / self.rig['idle']['frames']
        breath = (1 - math.cos(phase)) / 2
        pose = self.pose(self.poses[-1][0])
        pose['head_y'] = -breath * .9
        pose['head_angle'] = -breath * .25
        pose['body_y_scale'] = 1 + breath * .004
        pose['right_angle'] = -breath * 1.4
        frame = self.blank()
        painter = QPainter(frame)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.shadow(painter, .7)
        self.character(painter, pose)
        painter.end()
        return frame

    def startup(self, index):
        conf = self.rig['startup']
        if index == 0:
            return self.blank()
        if index == conf['frames'] - 1:
            return self.idle(0)
        t = index / conf['fps']
        frame = self.blank()
        painter = QPainter(frame)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        pose = self.pose(t)
        # 旧版特效的时间压回原 B 的 1.6 秒；光圈与星点只作陪衬。
        fx_time = t * 1.5
        self.shadow(painter, effects.between(t, .55, .96) * .7, max(0, -pose['offset'] / 60))
        painter.save()
        painter.setOpacity(.65)
        self.portal(painter, fx_time)
        painter.restore()
        if t >= .12:
            self.character(painter, pose, clip=t < .96)
        painter.save()
        painter.setOpacity(.65)
        self.portal(painter, fx_time, front=True)
        self.effects(painter, fx_time)
        painter.restore()
        painter.end()
        return frame

    def comparison(self, path):
        """原 B 用户截图与实际合成待机并排，便于直接核对比例和招手姿态。"""
        canvas = QImage(720, 480, QImage.Format_ARGB32_Premultiplied)
        canvas.fill(QColor(effects.PET_FX['preview']))
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        reference = QImage(str(HERE / 'user_b_reference.png'))
        painter.drawImage(QRectF(45, 14, 338, 428), reference)
        # 成品与参照的可见形象均约 320px 高。
        painter.drawImage(QRectF(340, 12, 440, 440), self.idle(0))
        painter.end()
        canvas.save(str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE / 'generated')
    parser.add_argument('--replace-generated', action='store_true')
    parser.add_argument('--stills-only', action='store_true', help='先输出关键帧和原 B 对照图')
    args = parser.parse_args()
    app = QGuiApplication.instance() or QGuiApplication([])
    composer = Composer()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    composer.comparison(output / 'B_reference_vs_idle.png')
    for timepoint, name in ((.28, 'peek'), (.67, 'jump'), (.96, 'land'), (1.34, 'wave')):
        composer.startup(round(timepoint * composer.rig['startup']['fps'])).save(str(output / f'{name}.png'))
    composer.idle(0).save(str(output / 'idle.png'))
    if args.stills_only:
        print(f'关键姿势与 B 对照图已生成：{output}')
        return 0
    manifest = {'schema': 2, 'source_sha256': digest(HERE / composer.rig['source']),
                'reference_sha256': digest(HERE / 'user_b_reference.png'),
                'rig': composer.rig, 'actions': {}}
    frame_paths = {}
    for kind in ('startup', 'idle'):
        conf = composer.rig[kind]
        folder = output / conf['directory']
        folder.mkdir(exist_ok=True)
        existing = list(folder.glob('*.png'))
        expected = {f'{i:04d}.png' for i in range(conf['frames'])}
        if existing and not args.replace_generated:
            raise ValueError('生成目录已有帧，需使用新目录或明确 --replace-generated')
        if any(path.name not in expected for path in existing):
            raise ValueError('有超出当前帧数的旧帧，请使用新目录')
        records, paths = [], []
        for i in range(conf['frames']):
            target = folder / f'{i:04d}.png'
            if not getattr(composer, kind)(i).save(str(target)):
                raise OSError(f'帧保存失败：{target}')
            paths.append(target)
            records.append({'file': target.relative_to(output).as_posix(), 'sha256': digest(target)})
        manifest['actions'][kind] = {'fps': conf['fps'], 'frames': records}
        frame_paths[kind] = paths
        effects.encode_preview(paths, conf['fps'], output / f'{kind}.gif')
    effects.encode_preview(frame_paths['startup'] + [p for p in frame_paths['idle'] for _ in range(2)],
                           60, output / 'startup_and_idle.gif')
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'B 校准版已生成：{len(frame_paths["startup"])} 帧登场、{len(frame_paths["idle"])} 帧待机')
    return 0


if __name__ == '__main__':
    sys.exit(main())
