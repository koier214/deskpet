"""批量生成透明 PNG；先备份和校验全部输出，再原位替换，保留帧序和场景配置。"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from extract_frames import atomic_bytes, json_bytes, make_previews, preview_tile
from white_background import ALGORITHM, remove_white_background


FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[2]
BACKUP = FOLDER / 'backups/pre-transparent-v1.zip'
PROCESSING = '保留人物、内部白色、文字、道具、画布尺寸和帧序；程序移除外部白底及浅色独立噪点，输出透明 RGBA PNG。'
OPEN_BODY = {'zhihu_557914631_002', 'zhihu_557914631_006', 'zhihu_557914631_008'}


def collect_frames():
    """只处理本批备份里的稳定动作 ID；新增透明母版动作不进入旧去白底流程。"""
    frames = []
    archived_actions = None
    if BACKUP.exists():
        with ZipFile(BACKUP) as archive:
            snapshot = json.loads(archive.read('snapshot.json'))
        archived_actions = {(item['role'], item['action_id']) for item in snapshot['frames']}
    for role in ('yier', 'bubu', 'shared'):
        base = ROOT / 'res' / role
        catalog = json.loads((base / 'act_conf.json').read_text(encoding='utf-8'))
        for action_id, params in sorted(catalog.items(), key=lambda item: item[1]['directory']):
            if archived_actions is not None and (role, action_id) not in archived_actions:
                continue
            directory = (base / 'action' / params['directory']).resolve()
            if not directory.is_relative_to((base / 'action').resolve()):
                raise ValueError('动作目录越出项目角色范围')
            files = sorted(directory.glob('*.png'))
            if [file.name for file in files] != [f'{i:04d}.png' for i in range(len(files))] or not files:
                raise ValueError(f'动作帧编号不连续：{directory}')
            for index, path in enumerate(files):
                frames.append({'role': role, 'action_id': action_id, 'index': index,
                               'directory': params['directory'], 'file': path.relative_to(ROOT).as_posix()})
    return frames


def ensure_backup(frames):
    if BACKUP.exists():
        return
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=BACKUP.parent, suffix='.tmp', delete=False) as temporary:
        temp = Path(temporary.name)
    try:
        snapshot = []
        with ZipFile(temp, 'w', compression=ZIP_DEFLATED) as archive:
            for frame in frames:
                data = (ROOT / frame['file']).read_bytes()
                archive.writestr(frame['file'], data)
                snapshot.append({**frame, 'sha256': sha256(data).hexdigest()})
            archive.writestr('snapshot.json', json_bytes({'created_on': '2026-11-02', 'frames': snapshot}))
        os.replace(temp, BACKUP)
    finally:
        temp.unlink(missing_ok=True)


def make_catalog():
    font = ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 17)
    entries = []
    for role, title in [('yier', '一二（白色）'), ('bubu', '布布（棕色）'), ('shared', '双人（共享）')]:
        catalog = json.loads((ROOT / 'res' / role / 'act_conf.json').read_text(encoding='utf-8'))
        for params in sorted(catalog.values(), key=lambda item: item['directory']):
            files = sorted((ROOT / 'res' / role / 'action' / params['directory']).glob('*.png'))
            preview = files[len(files) // 2] if role == 'shared' else files[0]
            with Image.open(preview) as image:
                if image.getbbox() is None:
                    preview = files[-1]  # 登场首帧为空白，目录总览展示其最终形象。
            entries.append((title, params['directory'], preview))
    canvas = Image.new('RGB', (960, ((len(entries) + 3) // 4) * 290), '#eeeeee')
    draw = ImageDraw.Draw(canvas)
    for index, (title, directory, path) in enumerate(entries):
        x, y = (index % 4) * 240, (index // 4) * 290
        canvas.paste(preview_tile(path, (240, 240)), (x, y))
        draw.text((x + 8, y + 243), title, font=font, fill='#222222')
        draw.text((x + 8, y + 267), directory, font=font, fill='#222222')
    canvas.save(ROOT / 'res/action_catalog.png')


def main():
    frames = collect_frames()
    ensure_backup(frames)
    outputs, records = [], []
    prior_path = FOLDER / 'transparency.json'
    prior = json.loads(prior_path.read_text(encoding='utf-8')) if prior_path.exists() else {}
    prior_hashes = {(item['role'], item['action_id'], item['index']): item['sha256']
                    for item in prior.get('frames', [])}
    with ZipFile(BACKUP) as archive:
        snapshot = json.loads(archive.read('snapshot.json'))
        originals = {(item['role'], item['action_id'], item['index']): item for item in snapshot['frames']}
        if set(originals) != {(item['role'], item['action_id'], item['index']) for item in frames}:
            raise ValueError('素材集合已变化，需建立新版本的透明化备份后再处理')
        for frame in frames:
            old = originals[(frame['role'], frame['action_id'], frame['index'])]
            data = archive.read(old['file'])
            if sha256(data).hexdigest() != old['sha256']:
                raise ValueError(f'备份校验失败：{old["file"]}')
            current_sha = sha256((ROOT / frame['file']).read_bytes()).hexdigest()
            if current_sha not in (old['sha256'], prior_hashes.get((frame['role'], frame['action_id'], frame['index']))):
                raise FileExistsError(f'素材有处理记录之外的编辑，拒绝覆盖：{frame["file"]}')
            before = Image.open(BytesIO(data)).convert('RGBA')
            after = remove_white_background(before, close_open_body=frame['action_id'] in OPEN_BODY)
            a, b = np.asarray(before), np.asarray(after)
            if after.size != before.size or after.mode != 'RGBA' or not np.any(b[:, :, 3] == 0):
                raise ValueError(f'透明化结果无效：{frame["file"]}')
            if np.any(b[:, :, 3] > a[:, :, 3]):
                raise ValueError('透明化不得增加原图 alpha')
            visible = b[:, :, 3] > 0
            if not np.array_equal(a[:, :, :3][visible], b[:, :, :3][visible]):
                raise ValueError('人物、文字和道具的可见 RGB 颜色发生变化')
            dark = (a[:, :, :3].astype(np.float32).mean(axis=2) < 160) & (a[:, :, 3] == 255)
            if not np.all(b[:, :, 3][dark] == 255):
                raise ValueError('深色文字或轮廓被误删')
            if frame['action_id'] in {'zhihu_557914631_002', 'zhihu_557914631_006'}:
                for x, y in ((210, 430), (230, 430), (270, 440)):
                    if a[y, x, :3].min() >= 240 and b[y, x, 3] != 255:
                        raise ValueError(f'未闭合的白色躯干被误删：{frame["file"]}')
            if any(b[y, x, 3] for x, y in [(0, 0), (479, 0), (0, 479), (479, 479)]):
                raise ValueError(f'画布角落仍有背景：{frame["file"]}')
            buffer = BytesIO()
            after.save(buffer, format='PNG')
            encoded = data if np.array_equal(a, b) else buffer.getvalue()
            outputs.append((ROOT / frame['file'], encoded))
            records.append({**frame, 'source_sha256': old['sha256'], 'sha256': sha256(encoded).hexdigest(),
                            'width': after.width, 'height': after.height,
                            'transparent_pixels': int((b[:, :, 3] == 0).sum()),
                            'close_open_body': frame['action_id'] in OPEN_BODY})
    # 上面任意一帧失败都不会替换动作 PNG。全部校验完成后才落盘。
    for path, encoded in outputs:
        if path.read_bytes() != encoded:
            atomic_bytes(path, encoded)
    sources = json.loads((FOLDER / 'sources.json').read_text(encoding='utf-8'))
    sources['background_mode'] = 'transparent'
    sources['processing'] = PROCESSING
    manifest = json.loads((FOLDER / 'manifest.json').read_text(encoding='utf-8'))
    manifest['background_mode'] = 'transparent'
    manifest['processing'] = PROCESSING
    by_file = {record['file']: record for record in records}
    for source, item in zip(sources['items'], manifest['items']):
        for target in (source, item):
            target['background_mode'] = 'transparent'
            target['background_removal'] = {'algorithm': ALGORITHM, 'close_open_body': target['action_id'] in OPEN_BODY}
        item['has_transparency'] = True
        for frame in item['frames']:
            frame['source_sha256'] = by_file[frame['file']]['source_sha256']
            frame['sha256'] = by_file[frame['file']]['sha256']
    atomic_bytes(FOLDER / 'sources.json', json_bytes(sources))
    atomic_bytes(FOLDER / 'manifest.json', json_bytes(manifest))
    report = {'processed_on': '2026-11-02', 'algorithm': ALGORITHM,
              'frame_count': len(records), 'action_count': 12,
              'backup': BACKUP.relative_to(ROOT).as_posix(),
              'all_frames_have_transparency': True, 'canvas_frame_order_and_timing_preserved': True,
              'all_visible_rgb_preserved': True, 'all_dark_text_and_outlines_preserved': True,
              'frames': records}
    atomic_bytes(FOLDER / 'transparency.json', json_bytes(report))
    make_previews(manifest['items'])
    make_catalog()
    print(f'完成：{len(records)} 帧透明 PNG，人物颜色及深色文字轮廓校验通过。')
    print(f'原 PNG 备份：{BACKUP.relative_to(ROOT).as_posix()}')


if __name__ == '__main__':
    main()
