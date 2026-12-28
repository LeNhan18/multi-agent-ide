# AI Office

An AI office that runs on your own computer. Claude, GPT and Gemini share one conversation and one memory, divide work among themselves, check each other and work on your real projects. You use the accounts you already have, through each vendor's official CLI. No API key is needed.

![The agent network while the software engineering squad works](docs/images/mang-agent.png)

*Screenshots use sample data. The interface is in Vietnamese; this guide gives each label with its meaning.*

**Contents:** [Install](#install) · [First message](#first-message) · [Slash commands](#slash-commands) · [Folders and permissions](#folders-and-permissions) · [Give work to a squad](#give-work-to-a-squad) · [Memory and skills](#memory-and-skills) · [Other screens](#other-screens) · [Safety and data](#safety-and-data) · [Troubleshooting](#troubleshooting) · [For developers](#for-developers)

## Install

You need Windows 10 or 11 and an internet connection.

1. Download the project: on GitHub choose **Code → Download ZIP** and extract it, or run `git clone https://github.com/LeNhan18/multi-agent-ide.git`.
2. Double-click **`run.bat`**.

That one file does the rest:

| Step | What happens |
| --- | --- |
| 1 | Installs Python 3.13 if you have no Python 3.11 or newer |
| 2 | Creates `.venv` and downloads the Python libraries |
| 3 | Installs Node.js and Git if they are missing. Windows may ask for permission; choose **Yes** |
| 4 | Installs the missing AI CLIs from their official sources: Claude Code, Codex and Antigravity. Press **N** within 10 seconds to skip |
| 5 | Starts AI Office, lists which accounts are signed in and opens your browser |

If no account is signed in, the **Kết nối** (Connections) page opens. Click **Đăng nhập** (Sign in) next to each AI you want and finish in the browser. The CLI keeps the sign-in, so you do this once.

The first run takes several minutes. Later runs start directly. Keep the `run.bat` window open while you use AI Office, and press Ctrl+C there to stop it.

One AI is enough to start. With two or more, one can review another's work. Your plan must include CLI access, and every message counts against that plan's limits.

**Update:** press Ctrl+C, run `git pull` (or download the ZIP again), then open `run.bat`.

## First message

1. Open **Chat chung** (Shared chat).
2. Tick one or more AIs below the message box.
3. Type and press Enter. Shift+Enter starts a new line.

Every AI you pick sees the same history, so you can switch in the middle of a conversation. **Dừng** (Stop) interrupts a reply.

To send files or images, use **Đính kèm** (Attach), drop them on the page, or paste with Ctrl+V. A message takes up to 10 files of 25 MB each.

Double-click a conversation's name to rename it.

## Slash commands

Type `/` in the message box. Keep typing to filter, move with the arrow keys and press Enter to choose.

![The list of commands and skills after typing /](docs/images/lenh.png)

| Command | What it does |
| --- | --- |
| `/model` | Choose a model for Claude, GPT or Gemini |
| `/project` | Choose a project inside a granted folder |
| `/folder` | Grant or withdraw access to a folder on this computer |
| `/permission` | Change what the AIs may do in the open project |
| `/team` | Get a direct reply or give the work to a squad |
| `/file` | Attach files or images |
| `/skills` | Install and manage skills |
| `/new` | Start a new conversation |
| `/skill-name your request` | Use that skill for this message |

Example: `/copywriting write three ad lines for a coffee shop`.

## Folders and permissions

At first the AIs are given no files except the ones you attach. To let them work on a project:

1. Type `/folder` and click **Cấp quyền thư mục…** (Grant a folder), then pick the folder that holds your projects. You can also paste a path such as `E:\projects`.
2. Choose a project from the list. Next time, `/project` is enough.
3. Choose a permission:

| Permission | What the AIs can do |
| --- | --- |
| **Chỉ đọc** (Read only) | Read files to answer you |
| **Sửa tệp** (Edit files) | Edit a draft that waits for your review |
| **Sửa tệp và chạy lệnh** (Edit and run commands) | The same, and ask to run the commands you listed, such as `pytest -q` |

**Review.** The AIs edit a draft, not your folder. When a draft is ready, click **Xem thay đổi** (View changes), read each file's changes, then choose **Áp dụng vào thư mục** (Apply) or **Bỏ bản nháp** (Discard). Untick a file to leave it in the draft, click **Bỏ tệp này** to drop its change, or **Nhờ AI sửa tiếp** to ask for more work.

**Notices.** Click **Báo khi AI làm xong** (Tell me when the AIs finish) at the bottom of the menu to get a notification while you are in another window.

**In a Git project:**

- The draft starts from your latest commit. Commit before you hand over work, or the AIs will not see your unfinished edits.
- Applying creates a merge commit on the current branch. AI Office never pushes.
- `node_modules` and `.venv` are not in the draft, so some test commands may fail because libraries are missing.

## Word, Excel, PowerPoint, PDF and Notion

All three AIs can read and edit Office files. Open a project with **Sửa tệp** (or attach a file to read it) and ask, for example *"Thêm cột thành tiền vào gia.xlsx"*. Changes wait for your review like any other edit. Microsoft Office does not need to be installed.

For Notion, click **Word, Excel, Notion…** in the chat, follow the three steps and paste the key. The AIs can then search and read the pages you shared with that connection. Before anything is written to Notion, you see the text and choose **Cho phép** (Allow) or **Không** (No).

## Give work to a squad

Under **Cách làm** (How to work), or with `/team`, choose one of ten squads, for example *Cả đội: Kỹ thuật phần mềm* (software engineering), and send the task. Six roles work in turn:

1. **Intake** sets the scope and criteria and divides the work. It asks you if something essential is missing.
2. **Specialist** gathers facts, related files and risks.
3. **Producer** makes the result.
4. **Reviewer** checks it against the criteria and approves it or sends it back. After three rejections the squad stops and asks you to decide.
5. **Delivery** writes the answer you read.
6. **Audit** confirms that what was delivered is what was approved. This step is code, not an AI.

Tick two or more AIs so that the producer and the reviewer are different ones.

**Watch the squad.** Click **Xem mạng agent** (View agent network) above the message box, or scroll down. Click an agent to see its task, the files it opened and its result. Click the intake role to see how the work was divided. **Lượt làm việc** (Run) opens earlier runs.

**If a step fails or you reach a usage limit,** click **Chạy tiếp** (Continue). The squad resumes at the unfinished step and does not repeat finished ones.

> A squad uses at least five AI runs per task. For quick questions, keep *Trả lời trực tiếp* (Direct reply).

## Memory and skills

**Bộ nhớ chung** (Shared memory), to the right of the chat, is used in every conversation by all three AIs. Add entries yourself or say "remember that…". Pin what must always apply, such as how you like answers. Do not store passwords or keys in it.

A **skill** is a set of instructions for one kind of work. Type `/skills` and click **Tải bộ gợi ý** (Get the suggested set), or enter a GitHub repository that has `SKILL.md` files. Skills are written by other people, so read them before you turn them on. AI Office keeps only the instructions and never downloads or runs bundled scripts.

With **Tự chọn kỹ năng** (Choose skills automatically), an AI looks for a fitting skill for each message, which costs one short extra run. Choose **Không dùng kỹ năng** (No skills) to avoid it.

## Other screens

| Screen | Use it to |
| --- | --- |
| **Tổng quan** (Overview) | See the state of the backend, AI connections and tasks |
| **Soạn thảo** (Editor) | Edit a project like in VS Code: file tree, tabs, search, Git, terminals, and AI edits you review as a diff |
| **Bảng công việc** (Task board) | Plan work and track progress and evidence |
| **Bàn giao agent** (Agent handoff) | Give work to AI tools you open yourself, each in its own worktree |
| **Đội agent** (Agent squads) | Set models and see the skills, limits and MCP tools of each role |
| **Mạng agent** (Agent network) | Watch a run live or replay it |
| **Kết nối** (Connections) | Sign in to AI accounts and enter API keys if you use them |

Models set under **Đội agent** do not apply to Shared chat. Use `/model` there.

## Safety and data

- AI Office listens only on `127.0.0.1`, so other computers cannot open it.
- Your messages, memory, attachments and the project files an AI reads are sent to that AI's vendor. Do not open a project whose data you may not share.
- AI Office does not read or store the passwords and tokens of the CLIs.
- Allowed commands run with your own Windows permissions and may execute code an AI has just written. List only commands you understand.
- That list covers the commands AI Office runs. Codex may also run commands inside its own sandbox, and Gemini follows the settings of `agy`.
- After you withdraw access to a folder, later messages cannot use it.

Your data is in `C:\Users\<you>\.ai-office\`, mainly `chat.db` and the `attachments` folder. To back it up, stop AI Office and copy the whole folder.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| Python, Node.js or Git could not be installed | Your Windows may lack `winget` (App Installer in the Microsoft Store). Install [Python](https://www.python.org/downloads/) 3.11+, [Node.js](https://nodejs.org/) 22+ and [Git](https://git-scm.com/downloads/win) yourself, then run `run.bat` again |
| An AI is marked "(chưa cài)" (not installed) | Run `run.bat` again. If you pressed N before, delete `.ai-office\skip-clis` in the project folder first |
| "Cổng 8000 đang được dùng" (port in use) | Close the old `run.bat` window or change the port, as shown below |
| "Chat chung chưa chạy" (Shared chat is not running) | Open `run.bat` again. If it still fails, read `.ai-office\backend.log` in the project folder |
| An AI is not signed in | Sign in under **Kết nối**. If that fails, run `claude auth login`, `codex login` or `agy` in PowerShell |
| `/model` shows no GPT or Gemini models | Sign in to that CLI, or type the model's name under **Model** on the right |
| The folder dialog does not open | Paste the path into the box below the button and click **Cấp quyền** (Grant) |
| "Chưa áp dụng được…" (could not apply) | Your project changed in the same places as the draft. Commit your work and apply again |

**Change the ports** in PowerShell, from the project folder:

```powershell
$env:AI_OFFICE_BACKEND_PORT = "8010"
$env:WORKFLOW_LAB_PORT = "8090"
.\run.bat
```

**Install the CLIs yourself:**

| AI | Command in PowerShell |
| --- | --- |
| Claude | `irm https://claude.ai/install.ps1 \| iex` |
| GPT | `npm install -g @openai/codex` |
| Gemini | `irm https://antigravity.google/cli/install.ps1 \| iex` |

If a CLI is installed but not found, put its full path in `AI_OFFICE_CLAUDE_BIN`, `AI_OFFICE_CODEX_BIN` or `AI_OFFICE_AGY_BIN` before you run `run.bat`. Set `AI_OFFICE_NO_SETUP=1` to skip the checks for Node.js, Git and the CLIs.

## For developers

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

| Path | Contents |
| --- | --- |
| `run.bat` | Setup and launcher |
| `backend/app/chat/` | Shared chat: CLIs, memory, skills, projects, run log |
| `backend/app/graphs/office.py` | The six-role workflow (LangGraph) |
| `backend/app/tools/isolation.py` | Drafts and applying them |
| `frontend/public/` | User interface |
| `frontend/workflow-lab-server/` | Node server for the interface |
| `tests/` | Tests |

[`docs/developer.md`](docs/developer.md) covers MCP, API keys, the event stream and squad governance. [`CLAUDE.md`](CLAUDE.md) has the architecture and coding rules (in Vietnamese).
