# 在 Codex 会话启动时提示读取项目记忆

在用户或受信项目的 `hooks.json` 中合并下面的 `SessionStart` 条目。用户文件位于 `$CODEX_HOME/hooks.json`，默认是 `~/.codex/hooks.json`。项目文件位于 `.codex/hooks.json`。把命令里的脚本替换成已安装技能中 `scripts/memory.py` 的绝对路径。

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "^(startup|resume|fork)$",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -B \"/absolute/path/to/project-memory/scripts/memory.py\" context --hook",
            "timeout": 3,
            "statusMessage": "定位项目记忆"
          }
        ]
      }
    ]
  }
}
```

在 Codex CLI 用 `/hooks` 审阅并信任这条配置。命令用事件的 `cwd` 查找 `项目记忆/当前状态.md`，有命中时给 Agent 返回当前状态、经验和错误图鉴的路径，以及待提炼经验、当前状态超长等待处理事项。未启用的项目保持静默。会话内切换项目时，Agent 按新项目目录运行 `context`。

用已启用记忆的项目开一个新会话，检查 Agent 开始任务前是否读取了该项目的当前状态和必读规则。要独立检查脚本，可把该项目的真实绝对路径放入 `{"cwd":"/absolute/project/path"}`，通过标准输入交给 `context --hook`，检查 `hookSpecificOutput.additionalContext` 中的文件入口。

[Codex Hooks 官方文档](https://learn.chatgpt.com/docs/hooks#sessionstart)
