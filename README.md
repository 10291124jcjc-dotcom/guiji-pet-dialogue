# 用两张宠物照和一张空景，做一集有声短剧

https://github.com/user-attachments/assets/86fae110-39c2-40dc-9756-80ea7d6d8178

**《秒睡怪》 · 30 秒**　[下载高清有声原片](https://github.com/10291124jcjc-dotcom/guiji-pet-dialogue/raw/refs/heads/main/demo/sleepy.mp4) · [读完整视频提示词](examples/sleepy-prompt.txt) · [查看样片的做法](references/demo.md)

左边的银白猫还在认真解释，右边已经睡着了。它把同伴吓醒，又把它哄睡，最后再吓一次。

这集用 ImageGen 做了下面三张图，用 Renoise MCP 调 MAGI-2 一次生成画面、中文对白和环境声。镜头从头到尾停在床面上。下一集可以只换剧本，也可以用你自己的宠物当主角。

| 图 1 · 左边 | 图 2 · 右边 | 图 3 · 夜间床面 |
| :---: | :---: | :---: |
| [<img src="assets/left.png" width="176" alt="戴浅粉蝴蝶结的银白幼猫">](assets/left.png) | [<img src="assets/right.png" width="176" alt="困倦的金橘色幼猫">](assets/right.png) | [<img src="assets/scene.png" width="290" alt="无人无宠的浅蓝碎花垫">](assets/scene.png) |
| 认脸、花纹和蝴蝶结 | 认脸、毛色和体型 | 定光线、机位和空间 |

## 安装到 Codex

可以把这句话发给 Codex。

> 请从 https://github.com/10291124jcjc-dotcom/guiji-pet-dialogue 安装根目录的 Skill。装好后先用样例生成一份本地提示词预览，先别调用付费接口。

也可以自己安装。Windows PowerShell 运行

```powershell
git clone https://github.com/10291124jcjc-dotcom/guiji-pet-dialogue.git "$HOME/.codex/skills/guiji-pet-dialogue"
```

macOS / Linux 运行

```bash
git clone https://github.com/10291124jcjc-dotcom/guiji-pet-dialogue.git ~/.codex/skills/guiji-pet-dialogue
```

重启 Codex，新开会话。只要创意和台词可以直接聊。脚本需要 Python 3.10+，可直接运行，无需安装额外 Python 包。出图使用宿主提供的 ImageGen，视频服务单独配置、单独计费。

## 三种用法，挑一句发给 Codex

**① 保留猫，换剧情**

> 用 $guiji-pet-dialogue，保留两只猫的长相、声音设定和夜里的碎花垫。下一集演《谁抢了被子》，两只都说自己没动，最后发现是左边自己的脚。给我看 30 秒剧本和动作，先不跑视频。

**② 保留剧情，换成自家宠物**

> 用 $guiji-pet-dialogue，第一张照片的柯基在左，第二张照片的垂耳兔在右。沿用《秒睡怪》的两次惊醒，按狗和兔子的习惯改动作。用 ImageGen 分别做两张白底定妆，床面沿用仓库里的。先让我看图。

**③ 角色、场景和剧情都换**

> 用 $guiji-pet-dialogue，左边是急性子的黑柴，右边是慢吞吞的白猫。傍晚的厨房里，黑柴追问谁偷吃了蛋糕，白猫默默舔掉黑柴鼻尖上的奶油。写 15 秒普通话对白、安排动作，准备三张参考图，再给我看生成报价。

[角色卡](examples/cats.json) 和 [剧本](examples/sleepy.json) 各自独立。仓库另附 [柯基和垂耳兔设定](examples/puppy-bunny.json) 与 [抢被子剧本](examples/blanket.json)。狗和兔子的设定供换角练习，需按自己的照片另出两张图。下一集的制作步骤见 [换角色与写剧本](references/writing.md)。

## 选择视频生成方式

| 入口 | 使用模型 | 30 秒怎么做 |
| --- | --- | --- |
| [Renoise MCP](references/renoise.md) | MAGI-2 | 样片实测，三图一次生成。宿主负责上传、报价、提交、取片 |
| [MAGI-2 API](references/api.md#magi-2-直连) | Sand AI magi-2 | 三张本地图上传到 Sand AI，一次提交 |
| [OpenRouter API](references/api.md#openrouter-直连) | ByteDance Seedance 2.5 | 一次提交，三图和提示词一同发送 |
| [MiniMax API](references/api.md#minimax-h3-直连) | MiniMax H3 | 两段各 15 秒，以相同姿势衔接，最后合成 |

[直连操作指南](references/api.md) 给出了密钥设置、请求预览、付费提交、取片和断线续查。三种直连适配做了离线测试，未分别付费生成样片。要求完整 30 秒一镜到底时，可选前三条。

## 不花视频积分，先试一次

在仓库根目录运行。前两条分别输出三条生图提示词和《秒睡怪》完整请求预览。第三条使用同一对猫预览下一集的两个 15 秒段落。

```bash
python scripts/episode.py art
python scripts/episode.py preview magi
python scripts/episode.py preview minimax --story examples/blanket.json
```

运行 `python -m unittest discover -s tests` 可以离线检查角色与台词绑定、拆段、三种 API 的请求和异常恢复。

《秒睡怪》的创意与台词参考 [宋跑跑（无课）的制作演示](https://www.douyin.com/video/7718351776935677219)。本仓库收录用三张新图生成的练习样片。用于自己的系列时，推荐用自有角色与原创剧本。
