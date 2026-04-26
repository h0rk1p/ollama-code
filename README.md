<h1 align="center">ollama-code</h1>

<p align="center">
  <strong>A terminal-native AI coding agent powered by local Ollama models.</strong><br>
  Runs offline, uses your machine, costs nothing.<br>
  Linux · macOS · Windows.
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/install-one--liner-blue?style=flat-square" alt="Install"></a>
  <img src="https://img.shields.io/badge/python-3.9+-yellow?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="License">
  <img src="https://img.shields.io/badge/platform-linux%20%7C%20macOS%20%7C%20windows-lightgrey?style=flat-square" alt="Platforms">
</p>

---

## What is this

A small, hackable CLI that lets a local LLM (running through [Ollama](https://ollama.com)) drive your shell, read and edit files, search the codebase, and complete coding tasks end-to-end. Same shape as the commercial agents -- one binary, an interactive REPL, slash commands, native tool-calling -- but the model never leaves your machine.

It works because modern Ollama models (`llama3.1`, `qwen2.5-coder`, `qwen3`, `mistral-nemo`, `command-r`, ...) support proper tool-calling against the `/api/chat` endpoint. ollama-code wires a tool registry -- `bash`, `read_file`, `write_file`, `edit_file`, `list_dir`, `grep` -- into that loop.

## Install

### Linux / macOS

```bash
curl -fsSL https://raw.githubusercontent.com/h0rk1p/ollama-code/main/install.sh | bash
```

### Windows (PowerShell)

```powershell
irm https://raw.githubusercontent.com/h0rk1p/ollama-code/main/install.ps1 | iex
```

### From source (any platform)

```bash
git clone https://github.com/h0rk1p/ollama-code.git
cd ollama-code
pip install -e .
```

You also need [Ollama](https://ollama.com) running locally and at least one tool-calling-capable model:

```bash
ollama pull qwen2.5-coder:7b   # recommended
# or:  ollama pull llama3.1:8b
# or:  ollama pull qwen3:8b
```

## Quick start

```bash
# Interactive REPL
ollama-code

# One-shot
ollama-code -p "explain what this repo does"

# Pick a different model
ollama-code -m llama3.1:8b

# Different host (e.g. Ollama on another machine)
ollama-code --host http://192.168.1.50:11434

# List installed models
ollama-code --list-models
```

## Safety modes

By default ollama-code asks for confirmation before any tool that touches the system. There are two flags to relax this -- pick the one that fits your trust level.

| Mode      | Flag        | Behavior |
|-----------|-------------|----------|
| confirm   | _(default)_ | Prompt y/N before every `bash`, `write_file`, `edit_file`. Read-only tools auto-run. Press `a` at a prompt to allow-all for the rest of the session. |
| yolo      | `--yolo`    | Auto-run everything **except** patterns on a built-in deny-list (`rm -rf /`, fork bombs, `mkfs`, `format C:`, `curl ... \| sh`, `git push --force`, ...). |
| unsafe    | `--unsafe`  | Auto-run everything. No filters, no prompts. Use only in throwaway sandboxes. |

The deny-list lives in [`ollama_code/safety.py`](ollama_code/safety.py) -- edit it to taste.

## Slash commands

Inside the REPL:

```
/help          Show command list
/clear         Reset conversation history
/model NAME    Switch model mid-session
/mode NAME     Switch safety mode (confirm | yolo | unsafe)
/exit          Quit
```

## Environment variables

| Variable       | Purpose                                  | Default                  |
|----------------|------------------------------------------|--------------------------|
| `OLLAMA_HOST`  | Ollama server URL                         | `http://localhost:11434` |
| `OLLAMA_MODEL` | Default model name                        | `qwen2.5-coder:7b`       |

## How it works

```
   user input
       |
       v
   +---------+        tools schema
   |  Agent  |---->  +---------------+
   +---------+       | bash          |
       |             | read_file     |
       v             | write_file    |
   +-----------+     | edit_file     |
   |  Ollama   |     | list_dir      |
   |  /api/chat|     | grep          |
   +-----------+     +---------------+
       |
       | tool_calls -> Gatekeeper.check()
       |                    |
       |                    +-- confirm? ask user
       |                    +-- yolo?    deny-list filter
       |                    +-- unsafe?  pass
       v
   tool result -> back to model -> next iteration
```

- `ollama_code/agent.py` -- the loop: send → tool calls → run → feed back
- `ollama_code/ollama_client.py` -- streaming `/api/chat` wrapper
- `ollama_code/tools.py` -- tool registry and handlers
- `ollama_code/safety.py` -- the gatekeeper and deny-list
- `ollama_code/cli.py` -- argparse, REPL, slash commands
- `ollama_code/ui.py` -- rich-based terminal output

## Platform notes

**Windows**: shell commands are executed through PowerShell (preferring `pwsh.exe`, falling back to built-in `powershell.exe`, then `cmd.exe`). Unix-style aliases like `ls`, `cat`, `pwd`, `rm`, `cp` work in PowerShell out of the box, so most prompts written with a Linux mindset still run.

**macOS / Linux**: `/bin/sh` via `subprocess` with `shell=True`.

The system prompt tells the model which OS it's running on, so it should adapt command syntax automatically.

## Recommended models

| Model | Size | Notes |
|-------|------|-------|
| `qwen2.5-coder:7b` | ~4.7 GB | Best general default. Strong tool calling, code-focused. |
| `qwen2.5-coder:14b` | ~9 GB | Sharper, slower. |
| `llama3.1:8b` | ~4.7 GB | Solid all-rounder, reliable tool calls. |
| `qwen3:8b` | ~5 GB | Newer, good reasoning. |
| `mistral-nemo:12b` | ~7 GB | Wide context, good for larger codebases. |

Models without tool-calling support (`codellama`, `gemma2`, ...) will chat but won't be able to drive the tools.

## Contributing

PRs welcome. If you add a tool, register it in `ollama_code/tools.py` and -- if it can mutate state -- set `needs_confirm=True`.

## License

MIT. See [LICENSE](LICENSE).
