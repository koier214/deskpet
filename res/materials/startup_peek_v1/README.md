# 一二 B「探头蹦出」登场与固定形象待机

**历史初版，2026-11-03 已由 [B 原图校准版](../startup_peek_b_v2/README.md) 替代。** 初版的体型、头部姿态与动画节奏偏离所选 B，不再作为当前形象。保留本目录用于追溯及复用离线特效和 GIF 编码；重制当前动作应运行 v2 的脚本，不要把本目录的旧生成帧重新安装到角色目录。

制作日期：2026-11-02。用户选择 B 分镜，并要求从无到有地登场、加入少量场景特效、固定登场后的默认形象，为以后多个登场动作留出选择方式。

动态 GIF 预览仅在制作电脑本地保留，不纳入 Git；桌宠运行使用角色动作目录中的 PNG 帧。

## 成品

| 动作 | 稳定 ID | 安装目录 | 帧率 / 帧数 / 时长 |
|---|---|---|---|
| 默认轻呼吸 | `idle_soft` | `../../yier/action/00_默认_轻呼吸` | 30 fps / 90 帧 / 3 秒循环 |
| 探头蹦出 | `entrance_peek_pop` | `../../yier/action/10_探头蹦出` | 60 fps / 144 帧 / 2.4 秒 |

所有帧为 480×480 RGBA。第 0000 帧完全透明，登场末帧与待机首帧相同。米白预览背景仅存在于 GIF，安装到桌宠的 PNG 保留透明 alpha。登场有小光圈、探头、跃出、落地缓冲、微尘、星点和招手，特效结束后只保留柔和脚下阴影与轻呼吸。待机不随机换回旧造型，旧默认背包原帧仍在 09 目录，原表情动作仍可手选。

当前一二缩放为 0.245，窗口约 117×117 像素；形象站立约 87 像素高，剩余画布供起跳和特效使用。GIF 使用 10/20ms 时间分摊编码，桌宠按 1/60 秒调度登场原始 PNG。

## 母版与可复现制作

- `yier_rig.png`：内置 **image_gen** 参考已选 B 分镜生成的原始透明母版；单个身体（含脸和双脚）及双臂分离，不覆盖原素材。
- `prompt.json`：生成方式、参考图及完整提示词。
- `rig.json`：母版图层裁取坐标、显示大小、肩关节位置、画布、帧率及帧数。
- 左右一律按画面方向：画面左臂使用母版下方的图层，画面右臂使用母版右上的图层，两臂凹弯朝身体内侧。2026-11-03 修正最初的图层交换错误，登场及待机均已重新合成。
- `build_animation.py`：离线 Qt 图层动画合成器。同一份身体与双臂做平移、旋转、压缩拉伸、遮罩与连续插值，脸部始终使用同一母版，保持形象稳定。
- `generated/manifest.json`：母版校验值、制作参数和全部成品帧的 SHA-256。
- `generated/`：离线输出与本地 GIF 预览。运行时只读取角色 action 中安装的 PNG 帧，不执行此脚本。

在项目根目录执行：

```powershell
python res/materials/startup_peek_v1/build_animation.py --output res/materials/startup_peek_v1/rebuild_v2
```

离线需要 PySide6 和 Pillow；桌宠运行依赖不变。修改节奏或图层时以 `rig.json` 及 `Composer` 的时间段为入口。建议使用新的输出目录做版本对比；只有明确覆盖原离线生成结果时才使用 `--replace-generated`。改帧数时使用新目录，避免混入旧帧。检查预览、首尾衔接与透明边缘后，再把新帧安装到新动作目录，并同步 `act_conf.json` 的 `frame_refresh = 1 / fps`。

原素材的 `make_transparent.py` 只处理它自己 ZIP 备份里的 12 套动作，不处理本批原生透明图层。旧默认搬到 09 后通过稳定 ID 跟随当前路径，不会因重做旧素材而覆盖新母版动画。

## 增加第二套登场

1. 新建下一号动作目录，保存从 `0000.png` 开始的连续透明帧。第一帧保持透明，最后一帧和配套待机第一帧一致。
2. 在 `res/yier/act_conf.json` 增加稳定动作 ID、目录、中文名、帧时长。不要把新登场加入待机随机池。
3. 在 `res/yier/pet_conf.json.entrances` 追加一个稳定方案 ID：

```json
"cloud_pop": {
  "name": "云朵登场",
  "action": "entrance_cloud_pop",
  "idle": "idle_soft"
}
```

`entrance_cloud_pop` 应先在动作配置中登记。可以共用 `idle_soft`，也可以指定另一套配套待机。右键「登场动画」自动读取登记表，不需要修改 `PetWindow` 或动作服务。选项保存到角色 `pet_conf.json.entrance`，下次启动生效；设为 `null` 关闭登场，仍使用 `scenes.idle`。正在播放时选择其他方案不会让本次角色突然变形。

## 验证

```powershell
python tests/test_startup_animation.py
python tests/test_startup_animation.py --desktop --capture
python tests/test_pet_actions.py
```

新脚本使用 `res/__test_startup*/` 隔离目录，不连接网络、不注册热键，不写真实待办、账号或陪伴数据。验证包括透明首帧、成品校验、旧素材保护、144 帧实际节奏、首尾衔接、首次显示一次、交互接管、自动事件队列、第二套方案动态出现、选择跨重启保持、未知键保留和保存失败反馈。

设计规格位于 `docs/superpowers/specs/2026-11-02-startup-peek-and-idle-design.md`；实际截图、播放节奏与全量回归结果位于 `docs/superpowers/validation/2026-11-02-startup/`。
