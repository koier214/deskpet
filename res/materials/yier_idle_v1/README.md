# 一二待机动作素材

以 `res/yier/action/12_微笑待机/0000.png` 为母版，生成两组 480×480 透明 PNG 动作。桌宠运行时只加载角色动作目录中的帧，本目录保存离线生成脚本和检查图。

| 文件 | 用途 |
| --- | --- |
| `generate_p0.py` | 离线生成眨眼与张望帧；需要 Pillow、NumPy、OpenCV |
| `sheet_blink.png` | 眨眼动作的帧预览 |
| `sheet_look.png` | 歪头张望动作的帧预览 |
| `cursor_preview.png` | 桌宠鼠标手形预览 |

运行成品位于 `res/yier/action/13_眨眼待机/`（32 帧）和 `res/yier/action/14_歪头张望/`（20 帧）。需要重建时，在项目根目录运行 `python res/materials/yier_idle_v1/generate_p0.py`。
