# 视频 API 直连

三条路线任选其一，均独立于 Renoise。使用 Python 3.10 或更高版本，仅依赖标准库。以下在仓库根目录执行。三张图片由本地文件读取，不需要公开图床。预览和输出生图提示词不会读取 API Key 或发出请求。

| 路线 | 使用模型 | 样例的 30 秒如何生成 | 需配置的环境变量 |
| --- | --- | --- | --- |
| [Sand AI](https://platform.sand.ai/docs/api-reference/) | magi-2 | 一条，4:3，1080p，原生声音 | SAND_API_KEY |
| [OpenRouter](https://openrouter.ai/docs/guides/overview/multimodal/video-generation) | [bytedance/seedance-2.5](https://openrouter.ai/bytedance/seedance-2.5) | 一条，4:3，默认 1080p，原生声音 | OPENROUTER_API_KEY |
| [MiniMax](https://platform.minimax.cn/docs/api-reference/video-generation-v2-create) | MiniMax-H3 | 两条各 15 秒，4:3，默认 768P，原生声音 | MINIMAX_API_KEY |

样片使用 [Renoise MCP](renoise.md)。三条直连根据平台文档实现，做过本地请求、模拟响应和错误恢复测试。账户权限、计费、地域和实际音画效果请按当前服务检查。三家不共享密钥或素材编号。表中配置都走视频生成，OpenRouter 选用另一款支持三图的有声模型。

## 先看完整请求

```bash
python scripts/episode.py art
python scripts/episode.py preview magi
python scripts/episode.py preview openrouter --story examples/blanket.json
python scripts/episode.py preview minimax
python scripts/episode.py preview minimax --part 2
```

配置详见 [换角色与写剧本](writing.md)。默认输入 [双猫](../examples/cats.json) 与 [秒睡怪](../examples/sleepy.json)。自建一集时，预览和提交都加上同一组 `--cast work/cast.json --story work/story.json`。预览用简写代替图片数据与 Sand 素材 ID，标准错误显示各文件是否找到。请看图并核对文件路径，尤其是从他人拿到的角色卡。

## 确认费用后提交

把自己选用的那个密钥放在当前终端环境或本地秘密管理器中。可在 PowerShell 7 用 `$env:SAND_API_KEY = Read-Host 'Sand API Key' -MaskInput`。macOS 或 Linux 的 Bash 可用 `read -rs SAND_API_KEY && export SAND_API_KEY`。替换环境变量名即可切换服务。脚本不自动读取 .env，不把密钥放进 JSON、聊天或命令参数。

下面每条 run 都会将该集的提示词和三张图传给指定服务，产生一条**付费**任务。不要把三个方案连跑。确认画幅、时长、额度和本次费用后才使用 `--confirm-paid`。默认国际站。中国站的 Sand AI、MiniMax 用户需在 run 和 resume 都加 `--region cn`。

### MAGI-2 直连

```bash
python scripts/episode.py run magi --confirm-paid --output output/sleepy.mp4
```

[国际站](https://platform.sand.ai/docs/api-reference/) 使用 api.sand.ai，[国内站](https://platform.sandai.cn/docs/api-reference/) 使用 api.sandai.cn。先逐张 POST `/v1/assets`，按左、右、空景把精确 ID 放进 parts。POST `/v2/generations`，关闭提示词自动增强，开启 generateAudio。GET `/v2/generations/{id}`，成功后立即下载 output.videoUrl。图号和作用见 [MAGI-2 指南](https://sand.ai/resource/magi-2-prompt-guide/)。单图小于 30 MB，最多 1600 万像素。

### OpenRouter 直连

```bash
python scripts/episode.py run openrouter --story examples/blanket.json --confirm-paid --output output/blanket.mp4
```

先查[视频模型目录](https://openrouter.ai/api/v1/videos/models)是否支持目标时长、比例、分辨率与声音。默认使用 https://openrouter.ai，向 `/api/v1/videos` 提交三张 data URL 到 input_references，跟随 polling_url 查询。完成后读取 unsigned_urls 的第一项原样鉴权下载。需要区域接入可将 OPENROUTER_API_ORIGIN 设为 https://eu.openrouter.ai 或 https://us.openrouter.ai，续查沿用同一配置。还可用 `--resolution 480p` 或 `--resolution 720p`。账号提供的模型如有变化，先核对能力再配置。

### MiniMax H3 直连

H3 单条 4 至 15 秒。[申请任务](https://platform.minimax.cn/docs/api-reference/video-generation-v2-create)使用 `/v2/video_generation`，三图按 reference_image 放在 content 中。以 `/v2/query/video_generation/{task_id}` [轮询](https://platform.minimax.io/docs/api-reference/video-generation-v2-query)，成功后取 task.content.url。国际站 api.minimax.io，国内站 api.minimax.cn。可用 `--resolution 2K`。本脚本限制请求体不超过 64 MB。

```bash
python scripts/episode.py run minimax --part 1 --confirm-paid --output output/a.mp4
```

先看第一段末帧和最后一句。若末帧和计划不同，把实际姿势写回本集 join.pose，重新预览第二段。保留同一角色卡、机位、环境底噪和语速。确保第二段不重复上一句，再按本次授权范围运行。

```bash
python scripts/episode.py run minimax --part 2 --confirm-paid --output output/b.mp4
```

若剧本总长不超过 15 秒，去掉 `--part`。超过 15 秒时必须选段。两次生成的声线和姿态可能有差异。要求原生一镜到底时选择支持足够时长的路线。

若两段分辨率相同且各含音轨，可用 FFmpeg 合成。先检查第一段末帧和第二段首帧，确认接点自然。保留两段原件。

```bash
ffmpeg -n -i output/a.mp4 -i output/b.mp4 -filter_complex "[0:v]setpts=PTS-STARTPTS,setsar=1[v0];[1:v]setpts=PTS-STARTPTS,setsar=1[v1];[0:a]asetpts=PTS-STARTPTS[a0];[1:a]asetpts=PTS-STARTPTS[a1];[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" -map "[v]" -map "[a]" -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart output/joined.mp4
```

## 续查与排错

脚本在提交时独占创建 `输出名.mp4.task.json`，得到任务 ID 后马上记录并打印。默认最多等待 1800 秒。下载失败、等待超时或本地退出后，按同一地区、服务和 ID 继续查。下面的数字换成实际 ID。resume 不创建新任务、不需要三张图。

```bash
python scripts/episode.py resume magi --task-id 123456 --output output/sleepy.mp4
```

若记录里的 task_id 为空，服务端可能已经受理。先到平台任务页查证。不要通过不断换文件名来绕过重发保护。失败任务需要新的付费决定。下载后用 `ffprobe -v error -show_entries stream=codec_name,width,height,duration -of compact output/sleepy.mp4` 检查文件，实际播放并听完整段声音。
