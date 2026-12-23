"""加载 pet_conf.json 和 act_conf.json，构建 PetConfig + Act 对象"""
import json
import os
import math
from pathlib import Path
import re

from PySide6.QtGui import QPixmap, QTransform
from PySide6.QtCore import Qt

from core import settings


SCENES = ('idle', 'click', 'drag', 'message_received', 'timer_finished', 'task_completed', 'startup')
IDLE_BEHAVIOR_KEYS = frozenset({
    'enabled', 'patrol_mode', 'patrol_radius', 'patrol_step_px',
    'night_hours', 'yawn_after_s', 'lie_after_s', 'night_speedup',
    'micro_interval_s', 'pace_interval_s', 'actions',
})
IDLE_ACTION_SLOTS = frozenset({
    'awake', 'micro', 'walk', 'walk_facing',
    'yawn', 'lie_down', 'lying', 'sleep', 'wake', 'focus',
})


class Act:
    """单个动画动作：一组帧图片 + 播放参数"""
    def __init__(self, images, act_name=None, act_num=1, need_move=False,
                 direction=None, frame_move=10, frame_refresh=0.04, anchor=(0, 0)):
        self.images = images              # list[QPixmap]
        self.act_name = act_name          # 动作名
        self.act_num = act_num            # 图片序列循环次数
        self.need_move = need_move        # 是否带动画位移
        self.direction = direction        # 位移方向 left/right/up/down
        self.frame_move = frame_move      # 单帧位移像素
        self.frame_refresh = frame_refresh # 每帧停留秒数
        self.anchor = anchor              # 锚点偏移 [x, y]
        self._mirrored_images = None      # 水平镜像帧缓存（踱步反向复用）

    def mirrored_images(self):
        """按需生成并缓存水平镜像帧，避免播放循环里重复做图像变换。"""
        if self._mirrored_images is None:
            transform = QTransform().scale(-1, 1)
            self._mirrored_images = [
                img.transformed(transform, Qt.SmoothTransformation)
                for img in self.images
            ]
        return self._mirrored_images

    @classmethod
    def init_act(cls, conf_param, pic_dict, scale, pet_name):
        """从 act_conf.json 的一个条目创建 Act 对象"""
        img_dir = Path(settings.BASEDIR) / 'res' / pet_name / 'action'
        if 'directory' in conf_param:
            # 新格式：每套动作一个目录，内部使用 0000.png、0001.png 等数字帧名。
            directory = conf_param['directory']
            if not isinstance(directory, str) or not directory:
                raise ValueError('动作 directory 必须是非空的相对目录')
            folder = (img_dir / directory).resolve()
            if not folder.is_relative_to(img_dir.resolve()) or folder == img_dir.resolve():
                raise ValueError(f'动作目录必须位于角色 action 目录内：{directory}')
            if not folder.is_dir():
                raise ValueError(f'动作目录不存在：{folder}')
            paths = sorted((p for p in folder.iterdir()
                            if p.is_file() and re.fullmatch(r'\d+\.png', p.name)),
                           key=lambda p: int(p.stem))
            keys = [p.relative_to(img_dir).with_suffix('').as_posix() for p in paths]
        else:
            # 兼容旧角色包：action/default_0.png 这类前缀式平铺文件仍可加载。
            images_key = conf_param['images']
            pattern = re.compile(rf"^{re.escape(images_key)}_(\d+)\.png$")
            names = [(int(match.group(1)), p.stem) for p in img_dir.glob('*.png')
                     if (match := pattern.fullmatch(p.name))]
            keys = [name for _, name in sorted(names)]
        if not keys:
            raise ValueError(f'动作没有可播放的 PNG 帧：{conf_param}')
        frame_refresh = conf_param.get('frame_refresh', 0.5)
        act_num = conf_param.get('act_num', 1)
        if not isinstance(frame_refresh, (int, float)) or not math.isfinite(frame_refresh) or frame_refresh <= 0:
            raise ValueError('动作 frame_refresh 必须是大于 0 的有限秒数')
        if not isinstance(act_num, int) or act_num < 1:
            raise ValueError('动作 act_num 必须是至少为 1 的整数')
        imgs = [pic_dict[key] for key in keys]

        # 缩放
        if scale != 1.0:
            imgs = [i.scaled(int(i.width() * scale), int(i.height() * scale),
                             Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    for i in imgs]

        return cls(
            images=imgs,
            act_name=conf_param.get('act_name'),
            act_num=act_num,
            need_move=conf_param.get('need_move', False),
            direction=conf_param.get('direction'),
            frame_move=conf_param.get('frame_move', 10) * scale,
            frame_refresh=frame_refresh,
            anchor=conf_param.get('anchor', [0, 0]),
        )


class PetConfig:
    """宠物角色配置：尺寸、缩放、各动作映射"""
    def __init__(self):
        self.petname = None
        self.width = 128
        self.height = 128
        self.scale = 1.0
        self.interact_speed = 20       # 交互动画定时器间隔 (ms)
        self.default = None            # 默认待机 Act
        self.drag = None               # 拖拽时 Act
        self.patpat = None             # 点击反馈 Act
        self.random_act = []           # list[list[Act]] 随机动作组
        self.act_prob = []             # 各随机动作的归一化概率
        self.act_name = []             # 随机动作名列表
        self.actions = {}             # 稳定动作 ID -> Act；目录序号只用于整理
        self.scene_actions = {}       # 场景 -> Act / None（None 表示禁用）
        self.idle_probability = 0.85   # 每轮优先播放待机动作的概率
        self.entrances = {}            # 稳定方案 ID -> 名称、登场动作、配套待机
        self.entrance_id = None        # 下次启动选择；None 表示关闭登场
        self.startup = None            # 本次启动的有限动作
        self.idle_behavior = None      # 可选待机状态机配置；None 表示沿用旧随机待机

    def action_for_scene(self, scene):
        """只读查询场景绑定；未绑定的自动场景不会播放。"""
        return self.scene_actions.get(scene)

    @classmethod
    def init_config(cls, pet_name):
        """从 res/{pet_name}/ 加载完整角色配置"""
        base_dir = os.path.join(settings.BASEDIR, 'res', pet_name)
        conf_path = os.path.join(base_dir, 'pet_conf.json')

        with open(conf_path, 'r', encoding='utf-8') as f:
            conf = json.load(f)

        o = cls()
        o.petname = pet_name
        o.scale = conf.get('scale', 1.0)
        o.width = conf.get('width', 128) * o.scale
        o.height = conf.get('height', 128) * o.scale
        o.interact_speed = conf.get('interact_speed', 0.02) * 1000

        # 加载所有帧图片
        pic_dict = _load_all_pic(pet_name)

        # 加载所有动作定义
        act_path = os.path.join(base_dir, 'act_conf.json')
        with open(act_path, 'r', encoding='utf-8') as f:
            act_conf = json.load(f)
        act_dict = {k: Act.init_act(v, pic_dict, o.scale, pet_name)
                    for k, v in act_conf.items()}
        o.actions = act_dict
        for key, act in act_dict.items():
            act.action_id = key

        # 新角色集中使用 scenes；旧 default / drag / patpat / random_act 继续兼容。
        scenes = conf.get('scenes', {})
        if not isinstance(scenes, dict) or set(scenes) - set(SCENES) - {'random'}:
            raise ValueError(f'{pet_name} 的 scenes 含未知场景或不是对象')
        defaults = {'idle': conf.get('default', 'default'),
                    'drag': conf.get('drag', conf.get('default', 'default')),
                    'click': conf.get('patpat', conf.get('default', 'default'))}
        for scene in SCENES:
            key = scenes.get(scene, defaults.get(scene))
            if key is not None and (not isinstance(key, str) or key not in act_dict):
                raise ValueError(f'{pet_name} 的场景 {scene} 引用了不存在的动作：{key}')
            o.scene_actions[scene] = act_dict[key] if key is not None else None
        # 登场与待机成对配置，新增方案只需追加资源和配置，不修改窗口。
        entrances = conf.get('entrances', {})
        if not isinstance(entrances, dict):
            raise ValueError(f'{pet_name} 的 entrances 必须是对象')
        for key, entry in entrances.items():
            if (not isinstance(key, str) or not key or not isinstance(entry, dict)
                    or not isinstance(entry.get('name'), str) or not entry['name']):
                raise ValueError(f'{pet_name} 的登场方案需要非空 ID 与名称')
            for field in ('action', 'idle'):
                action_id = entry.get(field)
                if not isinstance(action_id, str) or action_id not in act_dict:
                    raise ValueError(f'{pet_name} 的登场方案 {key}.{field} 引用了不存在的动作')
        selected = conf.get('entrance')
        if selected is not None and (not isinstance(selected, str) or selected not in entrances):
            raise ValueError(f'{pet_name} 的 entrance 引用了不存在的登场方案：{selected}')
        o.entrances = entrances
        o.entrance_id = selected
        if selected is not None:
            entry = entrances[selected]
            o.scene_actions['startup'] = act_dict[entry['action']]
            if o.scene_actions['drag'] is o.scene_actions['idle']:
                o.scene_actions['drag'] = act_dict[entry['idle']]
            o.scene_actions['idle'] = act_dict[entry['idle']]
        o.startup = o.scene_actions['startup']
        if o.scene_actions['idle'] is None:
            raise ValueError(f'{pet_name} 的 idle 场景必须绑定默认动作')
        o.default = o.scene_actions['idle']
        o.drag = o.scene_actions['drag'] or o.default
        o.patpat = o.scene_actions['click'] or o.default
        probability = conf.get('idle_probability', 0.85)
        if not isinstance(probability, (int, float)) or not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError(f'{pet_name} 的 idle_probability 必须在 0 到 1 之间')
        o.idle_probability = probability

        # 随机动作池
        random_acts = []
        act_probs = []
        act_names = []
        entries = scenes.get('random', conf.get('random_act', [])) or []
        if not isinstance(entries, list):
            raise ValueError(f'{pet_name} 的 random 必须是动作组列表')
        for ra in entries:
            if not isinstance(ra, dict) or not isinstance(ra.get('act_list'), list) or not ra['act_list']:
                raise ValueError(f'{pet_name} 的随机动作组至少需要一个动作 ID')
            if any(not isinstance(key, str) or key not in act_dict for key in ra['act_list']):
                raise ValueError(f'{pet_name} 的随机动作组引用了不存在的动作')
            weight = ra.get('act_prob', 0.2)
            if not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight < 0:
                raise ValueError(f'{pet_name} 的随机动作权重必须是非负有限数字')
            random_acts.append([act_dict[a] for a in ra['act_list']])
            act_probs.append(weight)
            act_names.append(ra.get('name', None))

        o.random_act = random_acts
        total = sum(act_probs)
        if random_acts and total <= 0:
            raise ValueError(f'{pet_name} 的随机动作组至少需要一个正权重')
        o.act_prob = [p / total if total > 0 else 0 for p in act_probs]
        o.act_name = act_names
        o.idle_behavior = _parse_idle_behavior(pet_name, conf.get('idle_behavior'), act_dict)

        return o


def _parse_idle_behavior(pet_name, raw, act_dict):
    """解析并强校验可选的 idle_behavior；缺失时返回 None 保持旧角色兼容。"""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f'{pet_name} 的 idle_behavior 必须是对象')
    unknown = set(raw) - IDLE_BEHAVIOR_KEYS
    if unknown:
        raise ValueError(f'{pet_name} 的 idle_behavior 含未知字段：{sorted(unknown)}')

    enabled = raw.get('enabled', True)
    if not isinstance(enabled, bool):
        raise ValueError(f'{pet_name} 的 idle_behavior.enabled 必须是布尔值')

    patrol_mode = raw.get('patrol_mode', 'nearby')
    if patrol_mode not in ('nearby', 'screen'):
        raise ValueError(f'{pet_name} 的 idle_behavior.patrol_mode 必须是 nearby 或 screen')

    def _num(field, default, *, min_val=0.0, strict=False, max_val=None):
        val = raw.get(field, default)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f'{pet_name} 的 idle_behavior.{field} 必须是有限数字')
        if (val <= min_val if strict else val < min_val):
            raise ValueError(f'{pet_name} 的 idle_behavior.{field} 超出允许范围')
        if max_val is not None and val > max_val:
            raise ValueError(f'{pet_name} 的 idle_behavior.{field} 超出允许范围')
        return float(val)

    def _range(field, default):
        val = raw.get(field, default)
        if not isinstance(val, (list, tuple)) or len(val) != 2:
            raise ValueError(f'{pet_name} 的 idle_behavior.{field} 必须是两个数字的区间')
        lo, hi = val
        if (isinstance(lo, bool) or isinstance(hi, bool)
                or not isinstance(lo, (int, float)) or not isinstance(hi, (int, float))
                or not math.isfinite(lo) or not math.isfinite(hi)
                or lo <= 0 or hi < lo):
            raise ValueError(f'{pet_name} 的 idle_behavior.{field} 区间无效')
        return (float(lo), float(hi))

    night_hours = raw.get('night_hours', [23, 6])
    if (not isinstance(night_hours, (list, tuple)) or len(night_hours) != 2
            or any(isinstance(h, bool) or not isinstance(h, int) or not 0 <= h <= 23 for h in night_hours)):
        raise ValueError(f'{pet_name} 的 idle_behavior.night_hours 必须是两个 0~23 的整数')

    actions_raw = raw.get('actions', {})
    if not isinstance(actions_raw, dict):
        raise ValueError(f'{pet_name} 的 idle_behavior.actions 必须是对象')
    unknown_slots = set(actions_raw) - IDLE_ACTION_SLOTS
    if unknown_slots:
        raise ValueError(f'{pet_name} 的 idle_behavior.actions 含未知槽位：{sorted(unknown_slots)}')

    walk_facing = actions_raw.get('walk_facing', 'right')
    if walk_facing not in ('right', 'left'):
        raise ValueError(f'{pet_name} 的 idle_behavior.actions.walk_facing 必须是 right 或 left')

    micro_raw = actions_raw.get('micro', [])
    if not isinstance(micro_raw, list) or any(not isinstance(k, str) or k not in act_dict for k in micro_raw):
        raise ValueError(f'{pet_name} 的 idle_behavior.actions.micro 包含不存在的动作')

    actions = {'walk_facing': walk_facing, 'micro': list(micro_raw)}
    for slot in ('awake', 'walk', 'yawn', 'lie_down', 'lying', 'sleep', 'wake', 'focus'):
        key = actions_raw.get(slot)
        if key is not None and (not isinstance(key, str) or key not in act_dict):
            raise ValueError(f'{pet_name} 的 idle_behavior.actions.{slot} 引用了不存在的动作：{key}')
        actions[slot] = key

    return {
        'enabled': enabled,
        'patrol_mode': patrol_mode,
        'patrol_radius': int(_num('patrol_radius', 140, min_val=0)),
        'patrol_step_px': int(_num('patrol_step_px', 2, min_val=0, strict=True)),
        'night_hours': (night_hours[0], night_hours[1]),
        'yawn_after_s': _num('yawn_after_s', 180, min_val=0, strict=True),
        'lie_after_s': _num('lie_after_s', 120, min_val=0, strict=True),
        'night_speedup': _num('night_speedup', 0.5, min_val=0, strict=True, max_val=1.0),
        'micro_interval_s': _range('micro_interval_s', [18, 35]),
        'pace_interval_s': _range('pace_interval_s', [35, 70]),
        'actions': actions,
    }


def save_entrance_choice(pet_name, entrance_id):
    """只改角色的下次登场选择，复用现有原子写、占用重试与未知键保留。"""
    from core.app_config import save_config
    path = Path(settings.BASEDIR) / 'res' / pet_name / 'pet_conf.json'
    with path.open('r', encoding='utf-8') as stream:
        conf = json.load(stream)
    if not isinstance(conf, dict) or not isinstance(conf.get('entrances', {}), dict):
        raise ValueError('角色配置格式已变更，未保存登场选择，请检查 pet_conf.json')
    if entrance_id is not None and entrance_id not in conf.get('entrances', {}):
        raise ValueError('登场方案已经变更，请重启后重新选择')
    save_config({'entrance': entrance_id}, path=str(path))


def _load_all_pic(pet_name):
    """递归加载 PNG，键为相对 action 的无扩展名路径，避免不同动作的 0000 重名。"""
    img_dir = Path(settings.BASEDIR) / 'res' / pet_name / 'action'
    pic_dict = {}
    for path in sorted(img_dir.rglob('*.png')):
        key = path.relative_to(img_dir).with_suffix('').as_posix()
        pix = QPixmap(str(path))
        if pix.isNull():
            raise ValueError(f'角色 PNG 无法解码：{path}')
        pic_dict[key] = pix
    return pic_dict
