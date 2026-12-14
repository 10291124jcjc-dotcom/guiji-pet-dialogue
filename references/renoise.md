# Renoise MCP 接入

《秒睡怪》这次使用了内置 ImageGen 出图，Renoise MCP 调 MAGI-2 生成视频与原声。输入只有两张角色图和一张空景。无需向 Renoise 上传参考视频或原音轨。

## 连接一次

已能调用 Renoise 工具就复用现有连接。新用户可在 Codex 对话里使用[官方插件安装指令](https://renoise.ai/docs/codex)，安装后重启，打开插件，连接账号。

```text
Install plugin from the repo https://github.com/renoise-ai/renoise-plugins-official
```

也可用 [Renoise 官方 MCP](https://github.com/renoise-ai/renoise-plugins-official) 连接，二选一。用当前平台给出的 OAuth 页面登录，密钥留在本地。

```bash
codex mcp add renoise --url https://renoise.ai/api/public/mcp
codex mcp login renoise
codex mcp list
```

## 每集操作

1. 用 `get_account` 核对连接与额度。按当前工具说明用 `search_skills`、`load_skill` 查导演工作流和模型路由。三张独立参考图从零生成用 director。调用 `list_models` 核对 MAGI-2 的可用名称、时长、比例、参考图数量和原声选项。样片当时的模型名为 `magi-2-cn`。如当前账号不支持，先说明差异。
2. 审核三张图，分别记录左、右、空景。已有当前账号素材就用 `search_media` 和 `view_image` 逐张对照。新图用 `upload_files` 填路径、内容类型、字节数和 SHA-256，执行返回的上传命令，再用 uploadIds 注册。只在本地保留返回的 materialId，文件上传 ID 与素材 ID 不通用。若任务卡已有现成素材也要看图核对。
3. 把下面的三个示意数字换成当前账号的真实 ID。预览输出的 references 顺序和正文 @material 引用必须一致。每张均为 `reference_image`。两张白底图只锁角色，开头姿势由剧本决定。没有 ID 时省略 `--ids` 可离线看文案，带尖括号的占位符不能提交。

```bash
python scripts/episode.py preview mcp --ids 101 102 103 --resolution 1080p
```

4. 命令里的 1080p 是复现本次画质的选项。按用户要求与当前模型能力调整。未指定分辨率可省略该项，让 MCP 估价时填默认档。确认有声音、一条任务、实际模型正确，使用 `estimate_cost` 对完整 tasks 报价。有模型回退、素材错序或不支持的参数先纠正。向用户展示实际提示词、上传内容、时长、清晰度和扣费。授权覆盖本次报价后，将估价返回的任务原样交给 `create_tasks` 一次。
5. 保存返回的任务 ID。还在排队或生成中就继续 `wait_tasks` 查同一个 ID。完成后用 `download_results` 取回原始文件，按工具给出的临时命令下载。网络中断先查旧任务，避免重复扣费。仓库里不保存临时链接、签名、用户账号或素材 ID。

Python 脚本只组装 MCP 请求。需要已连接的宿主来执行上面的工具。只上传文字提示词会丢失三张图的真实绑定。
