# 安装与会话续用

## 选择一个来源

可以通过宿主的技能管理器安装 `skills/final-copy/`。使用共享库时只登记这一份。安装技能提供写作规则，逐轮提醒需要另行配置。若只想试写，直接把 [SKILL.md](../skills/final-copy/SKILL.md) 作为任务指令即可。

### 用本地脚本安装

macOS 和 Linux 需要 Python 3.10 或更新版本。以下命令在仓库根目录运行。

```sh
python3 -I -B scripts/install.py --check
python3 -I -B scripts/install.py --host codex --host claude
```

按需保留一种或多种 `--host`。支持的默认目录如下。

| 参数 | 技能目录 |
|---|---|
| codex | `~/.agents/skills` |
| claude | `~/.claude/skills` |
| cursor | `~/.cursor/skills` |
| dsh | `~/.dsh/skills` |

脚本只处理名为 `final-copy` 的目录项。若同名目录由其他工具管理，安装会停止。若使用自定义技能目录或 Windows，按宿主提供的方式安装。不要混用多个安装器。

脚本按固定文件清单核对 `runtime.sha256`，将版本放到 `~/.local/share/final-copy/` 下，通过 `current` 链接切换。更新时运行相同的安装命令即可，共用该链接的宿主会同时切换。回读失败时尝试恢复前一版本，无法自动恢复时报告原路径。保留旧版本供检查。同一来源内的摘要可检查文件一致性，不能单独证明发布者身份。

### 通过 Magpie 共享

已配置本地 `skill-add` 辅助命令的用户可在稳定的项目目录中运行以下命令。辅助命令由本机环境提供，未随本项目分发。

```sh
skill-add "$PWD/skills/final-copy"
magpie library sync
```

用 Magpie 选择接收技能的目标。若共享库使用链接，移动或删除源目录会影响所有目标。使用这种方式时，下方各命令的 `--runtime` 应指定共享库中 `final-copy` 的绝对路径。更新前先在副本上测试。

## 开启会话续用

在 macOS 或 Linux 上，先审阅 [提醒脚本](../skills/final-copy/scripts/session_hook.py) 和 [配置脚本](../scripts/configure_hooks.py)。使用自带安装器时执行以下命令。只运行你需要的宿主对应的那一行。

```sh
python3 -I -B scripts/configure_hooks.py install --host codex --runtime "$HOME/.local/share/final-copy/current"
python3 -I -B scripts/configure_hooks.py install --host claude --runtime "$HOME/.local/share/final-copy/current"
```

配置脚本向 Codex 的 `hooks.json` 或 Claude Code 的 `settings.json` 加入两个命令。它保留已有配置和其他钩子，无法解析的 JSON、链接配置和禁用的钩子会让安装停止。设置了 `CODEX_HOME` 或 `CLAUDE_CONFIG_DIR` 时使用相应目录。配置保存的是当前 Python 解释器及所指定脚本的绝对路径。路径变更后重新配置并按宿主提示审核。

- **Codex**　检查 [Hooks](https://learn.chatgpt.com/docs/hooks) 中的 `UserPromptSubmit` 与 `SessionStart`。在 CLI 的 `/hooks` 或桌面端的 Hooks 设置中审核新命令。未信任的钩子会被跳过。
- **Claude Code**　重开会话，确认技能可以通过斜杠菜单找到。按 [Hooks 文档](https://code.claude.com/docs/en/hooks) 检查是否允许这两个事件。
- **其他宿主**　可以使用技能正文。没有相应事件时，续用取决于宿主保留的上下文。在项目的长期指令中可加入下面的约定。

> 用户启用 Final Copy 后，本会话每次交付前都按最新要求核对读者、事实和格式。只在内部提过的方案无需向读者解释。保留已发布的变化、风险和证据范围。只要成品时，直接输出成品。用户停用后停止沿用这条约定。

## 确认 Codex 是否允许运行

在出现问题的工作目录中，使用指向下列脚本的路径。下例假设当前目录是本仓库。

```sh
python3 -I -B scripts/check_codex.py
```

该脚本通过本机 Codex CLI 的 App Server 请求技能和钩子列表，核对当前版本的文件摘要、Python 路径、命令、事件和审核状态。它不调用模型，不运行查到的钩子，不更改信任设置，不输出其他技能或命令。CLI 自身的日志和联网规则仍然适用。

| 结果 | 检查方法 |
|---|---|
| `skill: enabled` | CLI 找到了相同版本的技能。再看下面两个事件。 |
| `untrusted` / `modified` | 运行 `/hooks`，分别核对每个事件的命令、脚本和来源，确认可信后再允许执行。 |
| `missing` / `disabled` | 确认技能目录和对应事件是否可用。检查是否在另一套配置里安装了技能。 |
| `multiple` / `inconsistent` | 核对重复配置及两个事件的会话目录标识。不要覆盖其他工具管理的配置。 |
| `different-runtime` / `missing-python` | 检查技能文件是否与当前版本一致，解释器和脚本路径是否有效。 |
| `trusted` / `managed` | 该事件获宿主允许。实际发一条调用和一条追问，检查运行记录。 |

退出码 0 表示 CLI 报告技能和两项事件可用，1 表示发现待处理项，2 表示无法核实。结果只代表这套 CLI 和当前工作目录。桌面端使用另一套环境时，另行检查桌面端设置。

## 触发和停用

把调用放在消息开头。Codex 用 `$final-copy`，Claude Code 用 `/final-copy`。会话中间提到名称、引用别人说过的话或模型自行选择技能，都不会自动写入持续启用标记。

| 输入 | 效果 |
|---|---|
| `$final-copy 请把这段话写给客户看` | 从这一轮起为当前会话添加提醒 |
| `再短些` | 已启用时再次添加同一条提醒 |
| `$final-copy --off` 或 `关闭 final-copy` | 关闭当前会话的提醒 |
| `$final-copy --once 只给标题` | 只用一次，不改变已有开关状态 |

钩子从标准输入取得当前事件。只在本地识别开头的调用语法，用会话 ID 的 SHA-256 作为空文件名。不同配置使用各自的随机目录，位于 `~/.local/state/final-copy/`。脚本不记录输入、稿件、路径清单或对话内容，不读取历史，不调用模型，不联网。以上只描述此脚本，宿主自己的日志规则另计。

普通追问触发 `UserPromptSubmit`。收到 `compact` 或 `resume` 事件且会话 ID 不变时，`SessionStart` 恢复规则。停用或收到同一 ID 的 `clear` 后移除标记。新会话默认关闭。宿主更换 ID 时需要重新启用。未显式关闭的旧会话可能留下空标记。

规则能提醒模型核对最新稿件，无法复原已经丢失的具体事实。重要改动请保留可回读的定稿或决定记录。不要凭钩子已配置就认定模型每次都会遵守。

## 状态和移除

```sh
python3 -I -B scripts/configure_hooks.py status --host codex --runtime "$HOME/.local/share/final-copy/current"
python3 -I -B scripts/configure_hooks.py remove --host codex
```

Claude Code 将 `codex` 换成 `claude`。状态只反映配置，宿主信任和实际执行需要分别检查。卸载前先停用会话并移除相应钩子，然后通过原来的技能管理器取消分发。使用脚本安装时，只移除你确认指向上述 `current` 的技能链接。在所有引用都解除前保留快照。

## 可选的文字检查

```sh
python3 -I -B skills/final-copy/scripts/inspect_copy.py --terms terms.txt --root . report.md
```

词表每行一个非敏感词。只检查列出的普通文件和相对路径，未传 `--root` 时只检查文件名及正文。根目录模式要求 POSIX 文件描述符支持，拒绝上级目录跳转和下级链接。英文单词默认按字母数字边界匹配，`--literal` 允许词内匹配。输出按输入顺序给出文件编号。退出码 0 表示未命中，1 表示命中或需复核，2 表示输入问题。语义和事实仍需单独检查。
