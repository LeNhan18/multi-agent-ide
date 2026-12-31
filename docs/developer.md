# Developer guide

How AI Office is built and configured. To install and use it, read the [README](../README.md). Architecture and engineering rules are in [`CLAUDE.md`](../CLAUDE.md).

## Dev

No service from `docker-compose.yml` is needed to run AI Office on one computer; the compose file is for the squad runtime.

```bash
docker compose -f docker/docker-compose.yml up -d
pip install -e ".[dev]"
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
pytest
```

## Agent file tools and drafts

`backend/app/tools/files.py` gives each agent `list_directory`, `grep_search`, `read_file_lines`, `apply_search_replace_diff` and `write_file`, all confined to the agent's draft. Tools return a `ToolResult` instead of raising; failures carry an error code and a fix hint for the model. `write_file` refuses to overwrite files longer than 100 lines.

`backend/app/tools/isolation.py` creates one draft per agent task. A Git repository root gets a worktree in `.agent-worktrees/<agent>-<task>` on branch `agent/<agent>/<task>`; any other folder gets a snapshot copy in `.agent-drafts/<agent>-<task>`. `promote()` needs an `Approval` with the reviewer's `APPROVE` verdict and a human approver. It merges the branch or copies changed files back, and stops with `DraftConflictError` if the same files changed in the main workspace. `promote(only=[...])` applies some files and moves the draft's base, so store the draft again afterwards; `drop()` takes files back out of a draft.

## Squad governance

`templates/*.yaml` are checked when loaded (`backend/app/agents/spec.py`, `catalog.py`):

- Models come from the shared catalog (same ids as the Workflow Lab); the provider is derived from the model.
- Each tool needs a permission: `read`, `write_draft`, `execute` or `external`. Unknown tools are denied.
- `delete_file`, `install_system_package` and `notion_append` must be listed in `hitl_tools`, so they stop for human approval.
- The supervisor only reads and routes. Reviewers read and run checks; they cannot edit. No agent can merge: drafts reach the main workspace only through `DraftManager.promote()`.
- Every worker has a reviewer on a different provider, and agent budgets must fit inside `budget_limit_usd`.

## LLM calls and budget

`backend/app/agents/llm.py` calls Claude, GPT and Gemini with structured output. Agents use `MeteredLLM`, which checks the agent and squad budget before each call, records the real cost from the provider's token usage, and publishes `TOKEN_USAGE_UPDATE`. A call that could exceed the budget is refused before it is sent.

Fill `config/model_prices.yaml` with USD per million tokens from each provider's pricing page. Models without a price cannot be called through `MeteredLLM`. Keys come from `<PROVIDER>_API_KEY`, or `<PROVIDER>_API_KEY_<SQUAD>_<ROLE>` for a dedicated key, which never falls back to the shared one.

## Event stream

`/ws/events?token=<session token>` streams `AgentEventPayload` from the runtime and replays the last 200 events on connect. Clients cannot send events. Allowed origins default to `localhost:3000`, `127.0.0.1:3000` and the Workflow Lab at `127.0.0.1:8080`; override with `WS_ALLOWED_ORIGINS`. Set `AI_OFFICE_SESSION_TOKEN` to keep the token stable across restarts.

## Desktop app

`desktop/` is an Electron program. `main.js` holds the window, the tray and the links to the system; `servers.js` starts the backend (`backend/desktop.py`) with a bundled Python and the page server with the Node inside Electron. Both end when their input closes, so nothing survives the app, even after a crash. Ports are 8080 and 8000 like `run.bat`; if something else has them, a fixed other pair from 47800 up. When AI Office already runs, the window opens onto it. Logs are in the app's data folder (`%APPDATA%\ai-office`, `~/Library/Application Support/ai-office`, `~/.config/ai-office`).

Build it on the system it is for, with Node 22+, Python 3.11+ and [uv](https://docs.astral.sh/uv/):

```sh
cd desktop
npm install
python pack.py                     # this project's files and a Python with every package, in bundle/
npx electron-builder --publish never
```

The installer lands in `desktop/dist`. `check.py <program>` starts an installed app, walks through its pages and quits it. The workflow `desktop.yml` does all of this on Windows, Linux and both kinds of Mac; pushing a tag such as `v1.0.0` also puts the files into a draft release.

The Windows installer and the Mac app carry no paid signature. To sign them, give electron-builder `CSC_LINK` and `CSC_KEY_PASSWORD`, and on a Mac an Apple Developer ID instead of `"identity": "-"`.

## Run on Windows

`run.bat` is two programs in one file. The batch half finds Python 3.11+ (or installs it with `winget`), creates `.venv` and installs the dependencies again whenever `pyproject.toml` changes. The Python half installs missing Node.js, Git and AI CLIs, starts both servers and opens the sign-in page when no CLI is signed in. `AI_OFFICE_NO_SETUP=1` skips the installs and `AI_OFFICE_NO_BROWSER=1` leaves the browser closed. Keep the batch half in ASCII and the file in CRLF; `tests/test_launcher.py` covers the Python half.

`AI Office.exe` comes from `launcher/AIOffice.cs`; `make_program()` in `run.bat` builds it with the .NET Framework compiler of Windows, so keep to C# 5. It starts the same Python half with `AI_OFFICE_HIDDEN=1` and holds its standard input: when that closes, `stop_with_parent()` stops everything as Ctrl+C does. Exit code 3 asks it to open the setup in a window (`AI_OFFICE_SETUP_ONLY=1`). `--quit` stops a running one, `--hidden` starts without a window. It registers `ai-office:`, which the page of `sw.js` uses when nothing answers; a web page can only ask it to start.

The launcher starts FastAPI at port 8000 and Workflow Lab at port 8080, then opens <http://127.0.0.1:8080/workflow-lab/>. Press Ctrl+C to stop both servers. When the default browser is Chrome, Edge, Brave, Vivaldi or Cốc Cốc, AI Office opens in a window of its own; set `AI_OFFICE_WINDOW=tab` for an ordinary tab. For port conflicts, set `AI_OFFICE_BACKEND_PORT` or `WORKFLOW_LAB_PORT` before running.

With no custom MCP configuration, select **Chuyên viên vận hành** in **Vận hành chung** under **Đội agent** and open **Công cụ** to use Word in `.ai-office/word`. Put DOCX files in that folder and use **Tải công cụ**. The launcher keeps the workspace and backend log under `.ai-office/`. AI planning, Notion and Outlook use the server credentials described below.

## Shared chat

`run.bat` also serves <http://127.0.0.1:8000/chat>: one conversation and one memory for Claude, GPT and Gemini. It runs the official CLIs with your own sign-in and uses no API key. Install and sign in to the ones you want: `claude` (then `/login`), `codex login`, `agy`.

- Pick one or more assistants per message. Each receives the same history and memory, so switching mid-conversation keeps the thread. Assistants asked together answer independently.
- An assistant saves, corrects or removes a memory when your message calls for it, and the reply lists the change with the old text. Add, edit, pin or delete entries in **Bộ nhớ chung**.
- Up to 40 entries are sent whole. Beyond that, each question sends the pinned entries (30 at most), the 10 newest and those matching the question. Pin whatever must always apply, such as how to answer.
- Long conversations are folded into a summary by the first selected assistant. A long message is shortened to its start and end before older messages are left out. A note under your message says when either happens.
- **Skills:** with **Tự chọn kỹ năng**, the assistants see one line for each installed [Agent Skill](https://agentskills.io/specification) and open one with `skill_read` when it fits. The note under the reply says which. Pick a skill by hand to send it along, or turn skills off.
- Install skills under **Quản lý kỹ năng**: packs by field in one click (`PACKS`, with pinned commits, in `backend/app/chat/skills.py`), or any public GitHub repository with `SKILL.md` files. Skills are third-party text, so read them first. Only the instructions are kept; bundled scripts are never downloaded to disk or run.
- **Cách làm:** *Trả lời trực tiếp* sends the message to the selected AIs. *Cả đội* has six roles work on it in turn (`backend/app/graphs/office.py`): intake divides the work, a specialist gathers inputs, the producer makes it, the reviewer approves or sends it back (after 3 rejections it asks you), delivery writes the answer, and an audit step checks by code that what was delivered is what was approved. With two or more AIs selected, the producer and the reviewer are different AIs. A squad costs at least 5 CLI runs per message. If a step fails or you stop it, **Chạy tiếp** continues from that step.
- **Chọn dự án** works in two steps. First grant a folder on this computer (the system's folder dialog opens, or paste a path such as `E:\`); then choose a project inside it for this chat. Nothing outside granted folders can be opened, and withdrawing a grant stops the AIs from using it. *Chỉ đọc* lets the AIs read it. *Sửa tệp* has them edit a draft (a git worktree from the latest commit, or a copy); nothing reaches your folder until you press **Áp dụng vào thư mục**. In a git repository that creates a merge commit on the current branch and never pushes. Uncommitted work, `node_modules` and `.venv` are not in a git draft. When you and the AI changed the same files, you choose a version of each. Applying is refused while a merge or rebase is in progress, or on another branch than the draft came from. Files the AI made that `.gitignore` covers are copied but not committed. In a plain folder the overwritten versions go to `~/.ai-office/trash`.
- *Sửa tệp và chạy lệnh* adds a list of commands. AI Office runs a command only when it equals a line you wrote. It runs in the draft but with your own Windows permissions, and it can execute code an AI just wrote. This list does not govern Codex, which may also run commands inside its own sandbox, or Antigravity, which follows its own `settings.json`. **Lệnh tự kiểm tra** are run by AI Office itself after each version a squad makes (a failure sends the work back to the producer and counts as a rejection) and after a direct answer that changed the draft (a failure goes back to the same AI, at most twice). A command that cannot run in the draft is only reported.
- **Project context** (`backend/app/chat/project.py`): the first rules file found (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursorrules`) goes into every prompt, nested `AGENTS.md` files are named, and `@path` or `@path:10-20` in a message adds that file.
- **Checkpoints** (`backend/app/chat/checkpoints.py`) keep the draft's changed files before each message in `~/.ai-office/checkpoints`; `ChatHub.rewind` restores one and removes the later messages and runs.
- **Prompt order and the KV cache.** Vendors reuse their work on the longest beginning that two prompts share. `build_prompt` therefore sends rules, tools and project rules first, then the history, which only grows at its end, and only then memories, skills and attachments chosen for the question. The share taken from the cache is read from each CLI's usage report and shown under **Mức dùng**. Claude Code caches per message block, so a one-shot call gains less there than GPT does.
- **Saving tokens.** `HISTORY`, `EFFORT` and `CHEAP` in `hub.py` set what each level sends and how long the models think. Squad members other than intake get 6,000 characters of history. Assistants see one line for each skill and open one with `skill_read` when it fits, instead of an extra run that chooses. Old long messages are cut to 700 characters and opened again with `history_read`. Summaries are written after the answer, so nobody waits for them. A reply that only calls tools that write is the last one. Tools are described only for kinds of files that are there (`connectors.needs`). In the thrifty level the approved work of a squad is delivered without another run.
- **Codex on Windows.** Codex turns `workspace-write` into read-only there, and then refuses every command, unless `windows.sandbox` is set. The app sets `unelevated`, which needs no administrator. Reading works in a copy that is thrown away, as for Antigravity.
- **Work log** (`backend/app/chat/worklog.py`): assistants send changes in a `<work>` tag, the app adds files and tool results itself, and one row per message lets rewind take it back.
- **Harness.** Results over 8,000 characters stay outside the prompt and are read on with `result_more`. The same call is refused after two identical runs. `_standby` and `retry` in `hub.py` hand work to another AI at a limit; a squad goes on from the step that stopped.
- **Document search** (`backend/app/tools/library.py`): SQLite FTS5 with BM25. Each piece is indexed with its file name and heading, and stored by file content, so a draft copy is not read twice. Text of removed files is dropped when a conversation is deleted.
- **Choosing the AI** (`backend/app/chat/route.py`): plain rules score a message and pick the AI and, for Claude, Haiku, Sonnet or Opus. No model is asked.
- **Jev** (`backend/app/chat/decide.py`, optional): TypeSafe's decision model picks the skills for a question instead of an extra run of a large model. Its answer counts only from 70% certainty; otherwise the large model decides as before. The question and up to four recent messages go to `api.typesafe.ai`. The key can also come from `JEV_API_KEY`.
- **Backups.** Each day's first start copies `chat.db` to `~/.ai-office/backups` and keeps seven. A damaged database is set aside and replaced by the newest sound copy.
- **Business tasks.** `backend/app/chat/templates.json` holds the task templates: each `ask` id fills the matching `{id}` in `text`. `web` adds web search to the CLI call (`build_args` in `cli.py`; Antigravity has no such switch and follows its own settings). The company profile is one pinned memory that starts with `Hồ sơ doanh nghiệp.`.
- **Figures** (`backend/app/tools/tables.py`): `table_query` loads .xlsx or .csv into an in-memory SQLite that only accepts reads, with a time limit; `calculate` evaluates arithmetic and finance functions without `eval`.
- **Đính kèm:** choose, drop or paste files and images (10 per message, 25 MB each). They are stored next to `chat.db` and removed with the chat.
- Type **/** for commands and skills: `/model`, `/project`, `/folder`, `/permission`, `/team`, `/file`, `/skills`, `/new`, and `/skill-name` followed by your request to use one installed skill for that message. GPT and Gemini model lists come from `codex debug models` and `agy models`; Claude Code has no such command, so its latest-version aliases are listed.
- Data lives in `~/.ai-office/chat.db`; set `AI_OFFICE_CHAT_DB` to move it. If a CLI is not on `PATH`, set `AI_OFFICE_CLAUDE_BIN`, `AI_OFFICE_CODEX_BIN` or `AI_OFFICE_AGY_BIN`.
- API-key variables are removed from the CLI processes. Without a project folder they start in an empty one: Claude has no tools, Codex uses its read-only sandbox, and Antigravity uses its terminal sandbox.

To use the same memory inside the CLIs themselves, register the MCP server (`memory_search`, `memory_save`, `memory_update`, `memory_delete`, `chat_history`) with the full path to this repository's Python:

```bash
claude mcp add --scope user shared-memory -- C:\path\to\multi-agent-ide\.venv\Scripts\python.exe -m backend.app.chat.mcp_server
codex mcp add shared-memory -- C:\path\to\multi-agent-ide\.venv\Scripts\python.exe -m backend.app.chat.mcp_server
```

For `agy`, add the same command and arguments to its MCP configuration.

## Editor page

**Soạn thảo** works on real folders: file tree, tabs, search, Git, terminals and AI. The page is `frontend/public/workflow-lab/workbench.js`; the work on disk is done by `frontend/workflow-lab-server/ide.mjs`.

- **Folders.** Only folders granted in the shared chat, or through **Chọn thư mục trên máy**, can be opened. The Python backend keeps that list, so it must be running. Paths and links that lead outside the open folder are refused, and withdrawing a grant closes the folder within 15 seconds.
- **Editor.** [Monaco Editor](https://microsoft.github.io/monaco-editor/), kept in `frontend/public/vendor` so it works offline. JavaScript, TypeScript, JSON, CSS and HTML get completion and syntax errors; the project's JS/TS files (first 400) are loaded too, so rename, references and Go to Definition work across files. Python gets the same from Jedi and Ruff (`python_host.py`). Other languages get colouring only. Files up to 5 MB, UTF-8. Markdown and SVG have a preview (`Ctrl+Shift+V`).
- **Saving** compares the file with the version you opened, and asks when another program changed it. Unsaved text is also kept in the browser and comes back after a crash.
- **Trash.** Deleted, discarded, replaced and overwritten files go to `~/.ai-office/trash`. **Khôi phục tệp đã xóa hoặc đã bị ghi đè** brings them back. Nothing empties that folder; do it yourself when it grows.
- **Search and replace** covers every text file up to 5 MB that Git does not ignore. Replacing keeps the old versions in the trash.
- **Terminals** are real ones (`terminal_host.py`): ConPTY through `pywinpty` on Windows, `pty` elsewhere. They run with your own permissions, survive a page reload and end with the server. `claude`, `codex` and `agy` can be started from the terminal's AI menu, and scripts of `package.json` from the command list.
- **Git** runs your own `git`: stage, commit, amend, undo, stash, branches (local and remote), merge, pull (asks for merge or rebase when both sides moved), push, commit details. Conflicts get their own list, choices above each block and a way back. It uses the credentials Git already has and never prompts in the page. **AI viết nội dung** and **AI soát lỗi** send the staged changes (or all of them) to the connected AI, at most 36,000 characters, without files that usually hold keys such as `.env`.
- **AI.** `Ctrl+K` sends the selection, or the whole file, to the connected assistant and shows its proposal as a diff; nothing changes until you accept it. `Alt+\` asks for a continuation at the cursor and `Tab` accepts it. Suggestions while typing are off until you turn them on: they need an API key, and each one is a paid call that sends up to 7,500 characters around the cursor. `Ctrl+L` opens the shared chat beside the code with the same project and pastes the selection.
- `Ctrl+P` finds a file and `Ctrl+Shift+P` lists every command. Browsers keep `Ctrl+W` and `Ctrl+N`, so in a browser tab closing a file is `Alt+W` and a new file is `Alt+N`. In AI Office's own window the usual keys work.

There is no debugger, extension support, split editor or language server for languages other than JavaScript, TypeScript and Python.

## AI Office Workflow Lab

Start the loopback-only demo server with Node.js 22 or later:

```bash
node frontend/workflow-lab-server/local.mjs
```

Open <http://127.0.0.1:8080/workflow-lab/>. The task board starts empty and reads previously saved browser data. **Tổng quan** shows the state of the backend, AI connections, MCP tools, tasks, shared chat and squads. **Chat chung** opens the shared chat inside the app. Under **Đội agent**, choose a squad and an agent to set its model, read its skills and constraints, and use its tools.

The short task form works without credentials. To enable AI planning, provide `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY` in the server process environment. The key is read on the server. Keep this local server bound to loopback. The optional `WORKFLOW_LAB_PORT` defaults to 8080.

Add industry profiles in `frontend/public/workflow-lab/squads.js` and corresponding role policies in `policies.js`. The backend reads squad and role names from `squads.js`.

### Agent network

**Mạng agent** shows real runs, live or afterwards. It also sits under **Chat chung**: press **Xem mạng agent** or scroll down while the agents work. Each agent is a card with its AI and state, a handoff runs between two cards, and rejected work turns red. Each small node is one file, command or search from the run, tied to every agent that used it; its shape tells which, and pointing at it lists who did what. An agent with more than 14 keeps the most useful and groups the rest. Select an agent to read its task, the files and commands it touched, and what it handed over. Select **Quản lý yêu cầu** (or that squad's intake role) to see how the work was divided. Drag to orbit, Ctrl+scroll to zoom, scrub the timeline to replay. Steps are drawn at a readable pace; the event list has the real durations.

The Python backend records the events in `chat.db` (last 60 runs) and also publishes them on `/ws/events`; the local server reads them through `/api/local/runs`.

### Handoff board for local agents

Open **Bàn giao agent** in the local Workflow Lab and select a Git project. Enter one instruction, choose an agent, and assign a repository-relative file or directory. AI Office creates a detached worktree from the project's current commit and prevents overlapping assignments while a task is active, including during review. Commit the baseline to Git first if agents need to see changes from the primary worktree.

Open **Mở hướng dẫn giao việc**, open the assigned worktree in the agent's own tool, and copy the instructions into that tool. Agents can read the shared board to see assignments, messages, and accepted handoffs. Each agent writes its result to its own handoff file. Click **Nhận bàn giao** to publish the note to the shared board after AI Office checks the committed, staged, unstaged and untracked Git changes against the assigned scope. Review and integrate the worktree manually, then click **Đóng và nhả phạm vi**.

The local board and worktrees live in the OS user's application data. This feature does not launch third-party tools, manage their login, or merge changes. Git worktrees isolate normal edits, but are not an OS sandbox. Grant external tools access to their own worktree and the specific handoff paths shown in the instructions.

### Web IDE and API keys

The **Soạn thảo** tab is the editor. See [Editor page](#editor-page).

Paste a shared OpenAI, Anthropic or Gemini key under **Kết nối**. For an agent-specific key, select the agent under **Đội agent**, open **Model & kết nối**, then choose **Dùng key riêng cho agent**. Pasted keys live in page memory and reset on reload. The server uses them for the current provider request. Environment-based keys remain available as a fallback for the selected connection type.

### Sign in with ChatGPT on localhost

Open **Kết nối** → **Tiếp tục bằng ChatGPT** and authorize AI Office in the browser. This requires a ChatGPT plan eligible for [plan usage in local apps](https://developers.openai.com/siwc/token-sharing-open-source). Use **Thêm tài khoản ChatGPT** to connect more accounts. The first connected account becomes the default for planning and the file assistant. Set **Tài khoản mặc định** to change it, or assign a specific account to an agent under **Model & kết nối**. Requests for different agents can run concurrently and use their assigned accounts. An account reaching its limit never triggers an automatic account switch.

Credentials are stored in the current OS user's application data on the machine running Workflow Lab, outside the repository and browser storage. Connect only on a machine you control. **Ngắt kết nối** clears the local session and attempts to revoke it. This login applies to the local Workflow Lab. The hosted Site and the Python runtime use their existing connections. Google AI Pro (Antigravity) and Claude subscriptions are separate from the Gemini and Anthropic API connections.

### Sign in with Claude, Gemini or Codex

**Kết nối** → **Claude, Gemini và Codex** opens each vendor's own sign-in through its official CLI (`claude auth login`, `agy login`, `codex login`). Finish in the browser. On Windows a console window opens too, in case the CLI asks for a code. AI Office never reads the credentials: the CLI keeps them, and Shared chat uses the same sign-in. Choose the account under **Tài khoản mặc định** or per agent under **Model & kết nối**; it then answers planning and file-assistant requests with the CLI's default model.

The sign-in survives restarts because the CLI stores it. The browser remembers only the last known state (name, signed in or not, Claude email), so accounts appear at once while the real check runs.

Each CLI holds one account per machine, so **Đăng xuất** signs that CLI out everywhere. This needs the Python backend (`run.bat`) and is not available on the hosted Site.

### Per-agent models and terminals

Select an agent, open **Model & kết nối**, and choose its model, reasoning level, and shared or dedicated connection. Dedicated keys use `<PROVIDER>_API_KEY_<SQUAD>_<ROLE>` (for example `ANTHROPIC_API_KEY_CONSTRUCTION_REVIEW`). Role suffixes are `PRODUCE`, `REVIEW`, `DELIVERY`, `AUDIT`, `INTAKE`, and `SPECIALIST`. A missing dedicated key never falls back to the shared key. Model availability and supported parameters depend on provider access; adapter tests do not establish live model availability.

The terminal follows the selected agent and industry, with filters for submitted prompts, AI outputs, API lifecycle logs, and explicitly labelled simulated events. Logs stay in sessionStorage in the current tab, bounded to 300 entries across the office; export JSON or clear one agent's history. The terminal is a viewer, not an operating-system shell or an internal reasoning stream. No keys are included in API catalog responses or application-generated terminal entries. User-entered prompts and outputs are stored verbatim, so avoid including secrets in task descriptions.

Planning supports cancel/timeout handling and preserves edits made while a request is pending. Saved AI proposals retain agent/model provenance; this is not completion evidence.

Run the focused tests from the repository root:

```bash
node frontend/workflow-lab-server/tests/planner.mjs
node frontend/workflow-lab-server/tests/terminal.mjs
```

Provider adapters are verified with mocked responses. Live provider calls and visual browser QA are not covered by these tests. On local runs, configure the process environment; the Site-specific environment-variable instructions in the shared UI apply only to hosted Sites.

### Browser, media and the review page

- `backend/app/tools/browser.py` drives the installed Edge or Chrome through Playwright, with a profile in `~/.ai-office/browser` and an event loop of its own. Pages go to the assistant as text with numbered elements. `risky()` decides what waits for the user; a waiting step is stored as a `browser_confirm` action and is pressed only while the page, the button and the filled-in values are still the same. `AI_OFFICE_BROWSER` names another program, `AI_OFFICE_BROWSER_HIDDEN=1` hides the window (used by the tests).
- The page beside the chat (`frontend/public/shared-chat/site.js`) is a picture: `Browser.look` hands out JPEG frames from the browser's own screencast, only when something changed and only while somebody watches; `Browser.act` does what the user presses or types there. The real window waits off the screen at `AWAY`.
- `backend/app/tools/media.py` builds FFmpeg commands from a fixed set of options. The program comes from `imageio-ffmpeg`.
- `backend/app/tools/desktop.py` starts Freefall's own client for one task in one named app (`--mode background --private APP`). The tool is offered only when the user turned it on and the client is installed, and each call waits in `actions` for a yes. Never pass `--yes`: it would accept, in the user's name, that the screen is sent.
- `frontend/public/shared-chat/review.js` is the review page: Monaco's diff editor over `GET` and `PUT /api/chat/sessions/{id}/draft/file`. In the Workflow Lab the chat's frame fills the window meanwhile (`ai-office:full`).

### Teams made for a request

`backend/app/chat/team.py` holds the lead's, the members' and the joiner's prompts, the order of tasks, and `merge()`; `ChatHub._divided` runs them. Members edit throw-away copies of the draft. `merge()` takes over a file that only one member changed, joins changes to different lines with `git merge-file`, and hands the rest to the joiner as a diff. Members are stored in the run's config (`Run.team`); events use the member's number as role.

### MCP tools for Word, Excel, PowerPoint, PDF, Notion and Outlook

The Workflow Lab and hosted Site use the same Streamable HTTP MCP gateway. The selected agent determines the tools listed and allowed by the gateway. Calls start from the **Công cụ** tab under **Công cụ & nhật ký** and require confirmation of the exact arguments. The terminal keeps the call and result in the current tab. 
In **Chat chung** the assistants use the same tools by themselves (`backend/app/tools/connectors.py` holds the one list). The CLIs get no MCP configuration: a reply asks with `<tool name="excel_read">{"path": "a.xlsx"}</tool>`, the app runs it and sends the result back, up to 6 rounds per message, so all three behave alike. File tools see only the project (or its draft) and the chat's attachments, and change only the draft, whose review shows the words and cells that changed. Writes to Notion wait in the `actions` table until the user allows them. **Word, Excel, Notion…** in the chat holds the Notion key, stored in `~/.ai-office/keys` (encrypted with DPAPI on Windows). `excel_write` refuses workbooks with charts, images or pivot tables, which openpyxl would drop.


The FastAPI server exposes these MCP endpoints when `MCP_BRIDGE_TOKEN` is set to a strong secret of at least 32 characters:

| Endpoint | Tools | Backend environment |
| --- | --- | --- |
| `/mcp/word`, `/mcp/excel`, `/mcp/powerpoint`, `/mcp/pdf` | `office_list`, `word_read`, `word_write`, `word_edit`, `excel_read`, `excel_write`, `excel_chart`, `powerpoint_read`, `powerpoint_write`, `powerpoint_edit`, `pdf_read` | `MCP_WORD_WORKSPACE` points to an existing directory. Changes are made to copies in `.agent-drafts/`. |
| `/mcp/data` | `office_list`, `docs_search`, `table_describe`, `table_query`, `calculate` | The same directory. |
| `/mcp/notion` | `notion_search`, `notion_read`, `notion_rows`, `notion_append`, `notion_create` | The key saved in the chat, or `NOTION_API_KEY`. The integration needs access to the target pages. |
| `/mcp/outlook` | `outlook_list`, `outlook_create_draft` | `OUTLOOK_ACCESS_TOKEN` is a valid delegated Microsoft Graph token. Use `Mail.ReadBasic` to list metadata or `Mail.ReadWrite` to create drafts. |

Install backend dependencies and start FastAPI as shown above. Give the server a dedicated Word workspace. It never changes the originals. Outlook only creates drafts. OAuth sign-in and token refresh are managed outside AI Office in this version.

Set `MCP_SERVERS_JSON` in the Node server environment or the hosted Site's **Environment variables**. The Site panel generates a read-only example for the selected agent. The example below gives the first agent in **Vận hành chung** permission to list, read and create Word drafts:

```json
[
  {
    "id": "word",
    "name": "Word / DOCX",
    "url": "https://office-backend.example.com/mcp/word",
    "tokenEnv": "MCP_OFFICE_TOKEN",
    "grants": {
      "general:0": {
        "office_list": "read",
        "word_read": "read",
        "word_write": "write"
      }
    }
  }
]
```

Set `MCP_OFFICE_TOKEN` as a server secret equal to the bridge token. Keep provider credentials in FastAPI's environment. Agent keys use `squad_id:role_index` (0–5). Grant individual tool names and classify each tool as `read` or `write`. Unknown tools are denied. A trusted external Streamable HTTP server can be configured using its endpoint and the same grants format. The client handles JSON and SSE responses and MCP session cleanup. It does not launch stdio processes.

For a local bridge, set `MCP_ALLOW_LOOPBACK=true` in the Node server process and use `http://127.0.0.1:8000/mcp/word`. The hosted Site needs a reachable HTTPS endpoint with valid TLS. When publishing the bridge behind a reverse proxy, route only the MCP paths needed by the Site. After configuring, select the agent, choose a connection, then click **Tải công cụ**. Listing tools verifies the MCP bridge. Running a provider tool verifies the actual account connection.

```bash
python -m unittest discover -s tests -p test_mcp_office.py
node frontend/workflow-lab-server/tests/mcp.mjs
node frontend/workflow-lab-server/tests/mcp-e2e.mjs
```

The end-to-end check starts a local FastAPI bridge, then creates and reads a real DOCX through the JavaScript gateway. Notion and Graph API tests use mocked responses.
