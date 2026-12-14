# 从天而降

用户提供的原始 GIF 在制作电脑本地保留为 `source.gif`，不纳入 Git；桌宠运行使用从中提取的 PNG 帧。[逐帧预览](sheet.png) 以深色底展示透明区域，按从左到右、从上到下排列。

本地备有 `source.gif` 时，可在项目根目录执行 python res/materials/gemini_startup/extract.py 重建动作，需要 Pillow、NumPy 和 OpenCV。全程使用中央 360×360 区域，依据空景和轮廓分离背景，等比输出 480×480 RGBA。原片 30 帧，每帧 100 毫秒。

- [登场](../../yier/action/11_从天而降/) 使用 0000.png 至 0033.png。末尾追加 4 帧，按原图编号 22、21、20、19 的顺序放下手臂，保留微笑。
- [待机](../../yier/action/12_微笑待机/) 使用登场末帧。
