"""离线归档与拆帧；透明化另用 Pillow、NumPy、OpenCV，不参与桌宠启动。"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen

from PIL import Image, ImageDraw, ImageFont


FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[2]
RESOURCE_DIRS = {
    "yier": ROOT / "res/yier",
    "bubu": ROOT / "res/bubu",
    "shared": ROOT / "res/shared",
}
GROUP_NAMES = {"yier": "一二", "bubu": "布布", "shared": "双人"}


def resource_dir(item):
    """使用人工核对的角色归属，不把两只熊或双人动作混在一起。"""
    return RESOURCE_DIRS[item["resource_group"]]


def atomic_bytes(path, content):
    """素材文件先完整写到同目录临时文件，再替换目标。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
        temporary = Path(f.name)
        f.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def archive_original(item):
    """已归档的文件直接复用；下载内容须完整解码后才归档。"""
    path = FOLDER / "originals" / (item["action_id"] + ".gif")
    data = path.read_bytes() if path.exists() else urlopen(item["source_url"], timeout=30).read()
    with Image.open(BytesIO(data)) as image:
        if image.format != "GIF" or image.n_frames <= 1 or image.size != (480, 480):
            raise ValueError(f"{item['action_id']} 不是预期的 480×480 多帧 GIF")
        for index in range(image.n_frames):
            image.seek(index)
            image.load()
            if image.info.get("duration", 0) <= 0:
                raise ValueError(f"{item['action_id']} 第 {index} 帧缺少有效时长")
    if not path.exists():
        atomic_bytes(path, data)
    return item, path, data


def split_frames(item, path, data):
    frames = []
    transparent = False
    action_root = (resource_dir(item) / 'action').resolve()
    output_dir = (action_root / item['action_directory']).resolve()
    if not output_dir.is_relative_to(action_root) or output_dir == action_root:
        raise ValueError('动作目录必须位于对应角色的 action 目录内')
    with Image.open(BytesIO(data)) as image:
        loop = image.info.get("loop")
        for index in range(image.n_frames):
            image.seek(index)
            # Pillow 按 GIF 的局部帧和处置方式合成完整画布，保留原背景与文字。
            rgba = image.convert("RGBA")
            duration = image.info["duration"]
            source_buffer = BytesIO()
            rgba.save(source_buffer, format='PNG')
            source_sha256 = sha256(source_buffer.getvalue()).hexdigest()
            if item.get('background_mode') == 'transparent':
                from white_background import remove_white_background
                rgba = remove_white_background(
                    rgba, close_open_body=item.get('background_removal', {}).get('close_open_body', False))
            transparent |= rgba.getextrema()[3][0] < 255
            output = output_dir / f"{index:04d}.png"
            buffer = BytesIO()
            rgba.save(buffer, format="PNG")
            encoded = buffer.getvalue()
            if output.exists() and output.read_bytes() != encoded:
                raise FileExistsError(f"拒绝覆盖已有不同内容的素材：{output.name}")
            if not output.exists():
                atomic_bytes(output, encoded)
            frames.append({"index": index, "file": output.relative_to(ROOT).as_posix(),
                           "duration_ms": duration, "sha256": sha256(encoded).hexdigest(),
                           "source_sha256": source_sha256})
    total = sum(frame["duration_ms"] for frame in frames)
    return {**item, "status": "ok", "original_file": path.relative_to(ROOT).as_posix(),
            "original_sha256": sha256(data).hexdigest(), "original_bytes": len(data),
            "format": "GIF", "width": 480, "height": 480, "output_mode": "RGBA",
            "has_transparency": transparent, "original_loop": loop, "frame_count": len(frames),
            "total_duration_ms": total, "frame_refresh_seconds": total / len(frames) / 1000,
            "frames": frames}


def preview_tile(path, size):
    """预览用灰格显示透明区域；灰格不会写入真正的动作 PNG。"""
    tile = Image.new('RGBA', size, '#e9edf2')
    draw = ImageDraw.Draw(tile)
    for y in range(0, size[1], 16):
        for x in range(0, size[0], 16):
            if (x // 16 + y // 16) % 2:
                draw.rectangle((x, y, x + 15, y + 15), fill='#cdd5df')
    with Image.open(path) as image:
        tile.alpha_composite(image.convert('RGBA').resize(size, Image.Resampling.LANCZOS))
    return tile.convert('RGB')


def make_previews(items):
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 18)
    for start in (0, 5):
        sheet = Image.new("RGB", (720, 5 * 292), "#eeeeee")
        draw = ImageDraw.Draw(sheet)
        for row, item in enumerate(items[start:start + 5]):
            top = row * 292
            group = GROUP_NAMES[item["resource_group"]]
            draw.text((10, top + 4), f"{item['number']:03d}  {group} · {item['name']}", font=font, fill="#222222")
            indices = [0, item["frame_count"] // 2, item["frame_count"] - 1]
            for col, index in enumerate(indices):
                thumb = preview_tile(ROOT / item['frames'][index]['file'], (240, 240))
                sheet.paste(thumb, (col * 240, top + 30))
                draw.text((col * 240 + 8, top + 270), f"第 {index} 帧", font=font, fill="#222222")
        sheet.save(FOLDER / f"contact_sheet_{start + 1:03d}_{start + 5:03d}.png")
    overview = Image.new("RGB", (1000, 2 * 240), "#eeeeee")
    draw = ImageDraw.Draw(overview)
    for i, item in enumerate(items):
        left, top = (i % 5) * 200, (i // 5) * 240
        overview.paste(preview_tile(ROOT / item['frames'][0]['file'], (200, 200)), (left, top))
        label = f"{item['number']:03d} {GROUP_NAMES[item['resource_group']]} · {item['name']}"
        if font.getlength(label) > 188:
            while font.getlength(label + "…") > 188:
                label = label[:-1]
            label += "…"
        draw.text((left + 6, top + 204), label, font=font, fill="#222222")
    overview.save(FOLDER / "preview.png")


def main():
    sources = json.loads((FOLDER / "sources.json").read_text(encoding="utf-8"))
    # 用户只需在动作配置中维护目录名；再次提取时跟随当前目录，不复活旧目录。
    catalogs = {}
    for group, directory in RESOURCE_DIRS.items():
        path = directory / 'act_conf.json'
        catalogs[group] = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    for item in sources['items']:
        configured = catalogs[item['resource_group']].get(item['action_id'], {})
        item['action_directory'] = configured.get('directory', item['action_directory'])
        item['display_name'] = configured.get('act_name', item.get('display_name', item['name']))
        item['background_mode'] = sources.get('background_mode', 'original')
    items, failures = [], []
    # 并发只用于这份离线素材工具的下载，桌宠运行代码不使用此工具。
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [(item, pool.submit(archive_original, item)) for item in sources["items"]]
        for item, job in jobs:
            try:
                result = split_frames(*job.result())
                items.append(result)
                print(f"{item['number']:03d}: {result['frame_count']} 帧，{result['total_duration_ms']} ms", flush=True)
            except Exception as error:
                failures.append({**item, "status": "failed", "error": str(error)})
                print(f"{item['number']:03d}: 失败，{error}", flush=True)
    manifest = {"schema": 1, "layout_version": 2,
                "background_mode": sources.get('background_mode', 'original'),
                "article_url": sources["article_url"], "collected_on": sources["collected_on"],
                "processing": sources["processing"], "timing_policy": "配置使用平均帧间隔；frames 保留原始逐帧毫秒时长。",
                "asset_count": len(items), "total_frames": sum(item["frame_count"] for item in items),
                "failed_count": len(failures),
                "groups": {group: {"asset_count": sum(item["resource_group"] == group for item in items),
                                   "frame_count": sum(item["frame_count"] for item in items if item["resource_group"] == group)}
                           for group in RESOURCE_DIRS},
                "items": items, "failures": failures}
    atomic_bytes(FOLDER / "manifest.json", json_bytes(manifest))
    if failures:
        raise SystemExit("存在失败素材，已记录到 manifest.json；不使用后续素材替补，不更新动作配置。")
    # 分角色更新配置；先检查全部配置，再落盘，保留各角色已有条目。
    pending = []
    for group, directory in RESOURCE_DIRS.items():
        path = directory / "act_conf.json"
        current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        for item in items:
            if item["resource_group"] != group:
                if item["action_id"] in current:
                    raise ValueError(f"{group} 的动作归属错误，请先迁移：{item['action_id']}")
                continue
            key = item["action_id"]
            value = {"directory": item['action_directory'],
                     "act_name": item.get('display_name', item['name']), "act_num": 1,
                     "frame_refresh": item["frame_refresh_seconds"]}
            if key in current and current[key] != value:
                raise ValueError(f"动作配置同名冲突：{group}/{key}")
            current[key] = value
        pending.append((path, current))
    for path, current in pending:
        ordered = dict(sorted(current.items(), key=lambda entry: entry[1].get('directory', entry[0])))
        atomic_bytes(path, json_bytes(ordered))
    atomic_bytes(FOLDER / 'sources.json', json_bytes(sources))
    make_previews(items)
    print(f"完成：{len(items)} 个动图，{manifest['total_frames']} 帧，失败 {len(failures)} 个。", flush=True)


if __name__ == "__main__":
    main()
