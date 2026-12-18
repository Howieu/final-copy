# 成稿 · Final Copy

[English](README_EN.md) · [下载技能](https://github.com/Howieu/final-copy/releases/latest/download/final-copy-skill.zip) · [安装与会话续用](docs/setup.md) · [对照试写](docs/comparisons.md)

**改到第十轮，AI 还记得哪句话只该写给同事吗？**

成稿是一款给 Codex、Claude Code 等 AI 助手用的写作技能。改稿时，它会按读者区分哪些话该留下。配好会话钩子后，第一轮调用一次，后面即使只说“再短点”“换成短信”“定稿”，助手也会收到同样的写作提醒。

[![两份展览告示的同题对照，点击在线播放](docs/preview.gif)](https://howieu.github.io/final-copy/)

[在线播放 · 57 秒](https://howieu.github.io/final-copy/) · [下载横版](https://github.com/Howieu/final-copy/releases/latest/download/Final-Copy.mp4) · [下载竖版](https://github.com/Howieu/final-copy/releases/latest/download/Final-Copy-Vertical.mp4)

## 门口告示该不该提演出？

> 展览叫《夜航》，周五延长开放至 21:00，20:30 停止入场。最开始大家提议请乐队，后来没采纳，别让人以为会有演出。帮我在门口写一张短告示。

| 未加载技能 | 启用 Final Copy |
|---|---|
| **《夜航》周五延长开放**<br>21:00 闭馆<br>20:30 停止入场<br>当晚无演出。 | **《夜航》周五延长开放**<br>开放至 21:00<br>20:30 停止入场 |

这次，乐队只在策划会上提过。把条件改成“上周海报已经公布的当晚乐队演出刚刚取消”，两组都写出了取消消息。启用组写的是“原定周五晚举行的乐队演出已取消。”

成稿也会提醒模型保留容易被润色掉的事实。比如一份论文摘要里，漏检率从 12% 降到 7%，每份合同的审阅时间也从 2 秒增到 3 秒。改善和代价都要写清楚。

## 试一轮

把 [技能目录](skills/final-copy) 交给你常用的技能管理器，或先把 [SKILL.md](skills/final-copy/SKILL.md) 放到对话里试写。已有 Magpie 共享库的用户见[分发说明](docs/setup.md)。

使用 macOS 或 Linux，并且装有 Git 和 Python 3.10 或更高版本时，可以在本地检查并安装。下方命令同时安装给两个助手，按需保留一个 `--host` 即可。

```sh
git clone https://github.com/Howieu/final-copy.git
cd final-copy
python3 -I -B scripts/install.py --check
python3 -I -B scripts/install.py --host codex --host claude
```

在 Codex 里输入下面这条消息。Claude Code 用 `/final-copy` 开头。

```text
$final-copy 明天 9 点在图书馆集合，带借书证。
活动组提过请摄影师，没定下来，家长没听说过这件事。
帮我写一条能直接发到家长群的消息。
```

## 让提醒留在这段对话里

安装技能后，先阅读[提醒脚本](skills/final-copy/scripts/session_hook.py)，再选择需要的宿主。下列命令使用上方安装器生成的路径。

```sh
python3 -I -B scripts/configure_hooks.py install --host codex --runtime "$HOME/.local/share/final-copy/current"
python3 -I -B scripts/configure_hooks.py install --host claude --runtime "$HOME/.local/share/final-copy/current"
```

在 Codex 的 `/hooks` 或 Hooks 设置里审核两个命令。Claude Code 重新打开会话后检查钩子。

在项目根目录运行 `python3 -I -B scripts/check_codex.py`，可以查看 Codex CLI 发现的技能和两条命令。如果显示 `untrusted` 或 `modified`，请在 `/hooks` 中核对具体命令。提醒需要宿主允许执行才会生效。

启用后，命令放在消息开头。

| 你输入的内容 | 本地钩子做什么 |
|---|---|
| `$final-copy 帮我写通知` | 为这段对话开启提醒 |
| `再短点` | 再发一次写作规则 |
| `$final-copy --off` | 关闭这段对话的提醒 |
| `$final-copy --once 只给标题` | 只用于本轮，原有开关状态不变 |

钩子只在本地留下一个按会话 ID 摘要命名的空文件，不保存稿件，不联网。对话恢复或压缩后，只要宿主沿用同一个会话 ID，钩子就能重发写作规则。具体事实仍靠上下文和原稿保留。其他助手能使用技能正文，逐轮提醒取决于宿主支持。

## 看完整结果

- [10 道单轮题](docs/comparisons.md)包含两组全部 20 份回答，也保留了两组表现相近和仍需修改的例子。
- [14 轮对照](docs/compaction.md)在第 9 轮后真实压缩上下文。两组最后都分清了学员通知和助教手册。该试验由测试程序传递提醒。
- [10 轮改稿](docs/ten-turns.md)记录从志愿者手册切回门口告示的过程。
- [本地回放与复测](docs/testing.md)分别检查程序行为和模型输出。两种宿主格式各模拟了 128 次追问、8 次压缩和 4 次恢复。

以上用例用于开发和复测，每组每题只展示一次运行结果，不能用来估算普遍效果。

[MIT](LICENSE) · Howieu
