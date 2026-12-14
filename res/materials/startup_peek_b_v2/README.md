# B 原图校准版：体型、姿态与登场节奏

日期：2026-11-03。用户指出初版实际体型与动态偏离已选 B，提供了 B 的招手截图。本版以该截图和原四格分镜为参照重新校准。

[左原图、右实际待机对照](generated/B_reference_vs_idle.png)。动态 GIF 预览仅在制作电脑本地保留，仓库中的运行素材为 PNG 帧。

## 当前成品

- 登场：`entrance_peek_pop`，`res/yier/action/10_探头蹦出`，**60fps、96 帧、1.6 秒**。
- 待机：`idle_soft`，`res/yier/action/00_默认_轻呼吸`，**30fps、90 帧、3 秒循环**，保持 B 的倾斜头部、窄身体及贴脸招手姿态。
- 画布均为 480×480 透明 RGBA。登场首帧为空，末帧等于待机首帧。本地 GIF 的米白底只用于预览。
- 动作按 B 顺序：探头、张手跃起（张嘴）、收手轻落、贴脸招手。头部、躯干、双臂分别运动，落地有头部滞后和身体压低；举起的手臂处在脸颊前方。

角色方案选择与稳定动作 ID 沿用既有登记表，旧配置不会失去引用。旧安装帧已完整保存在 `backups/installed_v1/`，原 331 帧素材未修改。

## 素材与参数

本批使用内置 **image_gen** 提取和分解 B 原姿态，原始提示词保存在 [prompts.json](prompts.json)。

- `user_b_reference.png`：用户提供的原 B 截图原样归档。
- `b_wave_reference.png`：B 招手姿态的透明提取，供比例对照。
- `b_jump_reference.png`：B 跃起姿态的透明提取，供动作对照。
- `b_parts.png`：B 的倾斜头部、窄身体、下垂手臂及斜向举起手臂的图层母版。
- `mouth_open.png`：跃起时的张嘴表情。
- `rig.json`：图层裁取范围、最终布局、脚底厚度、手腕位置，以及带时间的姿势表。
- `generated/manifest.json`：原图与母版校验值、制作参数、186 张成品帧的 SHA-256。

`pose_fields` 定义每一列的含义，`poses` 每行以秒为时间。可以调整头部缓冲、躯干压低、双臂根部位置与角度、张嘴和收拳权重。最后一行应回到待机姿态。左右按画面方向；右臂在头前、左臂按姿态在身体前后切换。不同手势共享腕部位置过渡，避免出现两只手。

## 离线重制

在项目根目录执行：

```powershell
python res/materials/startup_peek_b_v2/build_animation.py --stills-only
python res/materials/startup_peek_b_v2/build_animation.py --output res/materials/startup_peek_b_v2/rebuild_v3
```

先检查 `B_reference_vs_idle.png` 和四张关键姿势，再检查动态预览。已有生成目录需要明确指定 `--replace-generated`；变更帧数应使用新目录，避免混入旧帧。确认后备份角色现有动作目录，再安装完整的新帧目录。动作定义中的帧时长为 `1/fps`，本版不修改既有稳定动作 ID。

本脚本只在制作时使用 PySide6、Pillow，并复用 v1 脚本中的离线特效和 GIF 编码，请保留对应源脚本。桌宠运行不加载这些制作工具。

## 验证与扩展

```powershell
python tests/test_startup_animation.py
python tests/test_startup_animation.py --desktop --capture
python tests/test_pet_actions.py
```

增加了直接读取用户原图与成品像素的检查：眼线倾斜、身体相对头部的宽度比例，以及招手前臂是否覆盖在脸颊前方。这些检查用于防止再次退回正面圆胖造型；视觉效果同时通过并排图与实际动态预览核对。

后续新增登场方案仍在 `act_conf.json` 登记新动作，再在 `pet_conf.json.entrances` 添加 name/action/idle；菜单自动列出，无需修改窗口和业务服务。可以共享本版 `idle_soft`，保持统一形象。
