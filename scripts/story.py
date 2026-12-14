"""Read a two-pet cast and a separate, timed script. No network operations."""
import json
import re
from pathlib import Path

SLOTS = ("left", "right", "scene")
RATIOS = ("4:3", "3:4", "1:1", "9:16", "16:9", "21:9")
ROOT = Path(__file__).resolve().parents[1]


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("JSON 顶层需要是对象")
    return data


def require_text(s):
    if not isinstance(s, str) or not s.strip() or "@material:" in s:
        raise ValueError("请填写非空文字，不要沿用旧的素材编号")
    return s.strip()


def cast_info(path):
    cast = read(path)
    require_text(cast["group"])
    for key in SLOTS:
        fields = ["image", "description", "camera"] if key == "scene" else [
            "image", "name", "look", "portrait", "voice"]
        for field in fields:
            cast[key][field] = require_text(cast[key][field])
    if cast["scene"]["ratio"] not in RATIOS:
        raise ValueError(f"请选择画幅 {RATIOS}")
    if any(cast["left"][k] == cast["right"][k] for k in ("name", "voice", "look")):
        raise ValueError("两位角色的名字、外观、声音要能区分")
    return cast


def image_prompts(cast):
    for key in SLOTS[:2]:
        pet = cast[key]
        yield (f'{pet["name"]}定妆图\n只画一只。{pet["look"]}。{pet["portrait"]}。'
               '如提供宠物照片，保留照片里的脸型、毛色分区、左右特征和体型。'
               '3:4 竖幅，平视白底真实宠物摄影，全身约占高度八成，柔光照出细绒毛和脚底接触阴影。'
               '不增加衣服、饰品、道具或同伴。单张无字，不画拼图、卡通或塑料玩偶。')
    scene = cast["scene"]
    yield (f'空景图\n{scene["ratio"]}，{scene["description"]}。取景依据为{scene["camera"]}。'
           '按这个尺度预留左右两个位置。只输出空景，画面中没有宠物、人、爪子、残影、文字或水印。')


def cuts(story, provider):
    duration = story["seconds"]
    if type(duration) is not int or not 4 <= duration <= 30:
        raise ValueError("本模板支持 4 到 30 整秒")
    require_text(story["title"])
    require_text(story["opening"])
    last = 0
    ends = []
    for beat in story["beats"]:
        end = beat["end"]
        if type(end) is not int or not last < end <= duration:
            raise ValueError("每段的 end 必须递增且不能超出总时长")
        if not beat["events"]:
            raise ValueError("每段至少有一个动作")
        for event in beat["events"]:
            if (not isinstance(event, list) or len(event) not in (2, 3)
                    or event[0] not in ("L", "R", "LR")):
                raise ValueError("动作需写成 [L、R 或 LR, 动作, 可选对白]")
            for value in event[1:]:
                if re.search(r"[{}]", require_text(value).replace("{group}", "")):
                    raise ValueError("剧情中仅支持 {group} 占位符")
        ends.append(end)
        last = end
    if last != duration:
        raise ValueError("最后一段必须正好到总时长")
    if provider != "minimax" or duration <= 15:
        return [(0, duration)]
    join = story.get("join") or {}
    at = join.get("at")
    if type(at) is not int or at not in ends or not (4 <= at <= 15 and 4 <= duration - at <= 15):
        raise ValueError("H3 每段 4–15 秒。把 join.at 放在已有段尾，补上 join.pose 交接动作")
    require_text(join["pose"])
    return [(0, at), (at, duration)]


def render(cast, story, start, stop, refs):
    left, right, scene = (cast[key] for key in SLOTS)
    names = {"L": "左边的" + left["name"], "R": "右边的" + right["name"], "LR": "两只同时"}
    opening = story["opening"] if start == 0 else story["join"]["pose"]
    lines = [
        f'{stop-start}秒，{scene["ratio"]}，真实宠物摄影。全程同一连续镜头，以下时间只规定动作，不换机位。',
        f'{refs[0]} 只定左边的{left["name"]}，{left["look"]}。',
        f'{refs[1]} 只定右边的{right["name"]}，{right["look"]}。',
        f'{refs[2]} 只定环境、取景与光线。{scene["description"]}。{scene["camera"]}。',
        '角色图只定外形和体型，不带入白底和坐姿。全程只有这两只，不互换位置、花纹或饰品。'
        '保留动物的口鼻与肢体结构，动作有重量，接触面受力符合材质，脸和前爪保持入画。',
        '开场直接进入以下状态。' + opening,
        f'普通话原声。{names["L"]}用{left["voice"]}。{names["R"]}用{right["voice"]}。',
        '只念引号里的对白，每句一次。说话时口鼻微动，另一只只做反应。保留呼吸、布料声和现场底噪。'
        '无配乐、旁白、字幕或画面文字。'
    ]
    prev = 0
    for beat in story["beats"]:
        end = beat["end"]
        if start <= prev and end <= stop:
            lines.append(f'\n{prev-start:02d}–{end-start:02d}秒')
            for who, action, *speech in beat["events"]:
                line = names[who] + "，" + action.rstrip("。") + "。"
                if speech:
                    line += "“" + speech[0] + "”"
                lines.append(line.replace("{group}", cast["group"]))
        prev = end
    if stop < story["seconds"]:
        lines.append("最后自然停在这个姿势，保持环境声，不淡出。" + story["join"]["pose"])
    return "\n".join(lines)
