<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-name-dark.svg">
  <img src="docs/images/logo-name.svg" alt="Lê Thành Nhân, AI Office" height="64">
</picture>

# AI Office

**Claude, GPT and Gemini working together on your own computer.** They share one conversation and one memory, divide work among themselves, check each other, and edit your real projects in drafts that you approve. An editor with files, search, Git and terminals is built in.

You use the accounts you already have, through each vendor's official command-line tool (CLI). No API key is needed for the chat or the squads.

![The editor with a project open and the shared chat beside the code](docs/images/soan-thao.png)

*Screenshots use sample data on a Linux computer; on Windows your paths look like `E:\projects`. The interface is in Vietnamese, so this guide gives each label with its meaning.*

**[Set up](#set-up)** · [Quick start](#quick-start) · [More to try](#more-to-try) · [What it does](#what-it-does) · [Safety](#safety-and-privacy) · [Settings](#settings) · [Troubleshooting](#troubleshooting) · [Update and uninstall](#update-and-uninstall) · [For developers](#for-developers) · **[User guide](docs/guide.md)**

## Set up

**In short:** download the project, double-click `run.bat`, sign in to one AI. The first run takes several minutes.

### Before you start

| You need | Details |
| --- | --- |
| Windows 10 or 11, 64-bit | The launcher is for Windows only |
| Internet | For installing, and for every AI reply |
| One AI plan with CLI access | Claude (Claude Code), ChatGPT (Codex) or Google (Antigravity). One is enough; with two, one can review the other's work |

You do not need to install Python, Node.js or Git first. `run.bat` does that.

### 1. Download

**Without Git:** on [GitHub](https://github.com/LeNhan18/multi-agent-ide) choose **Code → Download ZIP**, then right-click the file and choose **Extract All**. Do not run it from inside the ZIP.

**With Git:**

```powershell
git clone https://github.com/LeNhan18/multi-agent-ide.git
```

Put the folder somewhere you can write to, such as `Documents` or `E:\projects`, not `Program Files`.

### 2. Run `run.bat`

Double-click `run.bat` in the project folder. Its window shows four steps, and skips what you already have:

| Shown | What it does | What you do |
| --- | --- | --- |
| `[1/4]` | Installs Python 3.13 if there is no Python 3.11 or newer, and creates the `.venv` folder | Wait |
| `[2/4]` | Downloads the Python libraries | Wait; this is the longest step |
| `[3/4]` | Installs Node.js 22 or newer and Git | Choose **Yes** if Windows asks for permission |
| `[4/4]` | Installs the missing AI tools from their official sources | Press **N** within 10 seconds to skip, or any other key to start at once |

It then lists which accounts are signed in and opens the app. **Keep this window open** while you use AI Office, and press Ctrl+C in it to stop.

### 3. Sign in

If no account is signed in, the **Kết nối** (Connections) page opens. Click **Đăng nhập** (Sign in) next to each AI you want and finish in the browser. You do this once.

![The Connections page](docs/images/dang-nhap.png)

### 4. Check that it works

Open **Chat chung** (Shared chat), pick the AI you signed in to, type *"Hello"* and press Enter. If a reply comes back, the setup is done. If not, see [Troubleshooting](#troubleshooting).

### Next time

Open `run.bat` again. It starts directly, and if AI Office is already running it only opens its window. The first time, it also offers **Cài đặt** (Install), which gives AI Office a window of its own with a matching title bar.

### If the automatic setup fails

1. Install [Python](https://www.python.org/downloads/) 3.11+, [Node.js](https://nodejs.org/) 22+ and [Git](https://git-scm.com/downloads/win) yourself.
2. Install the AI tools you want, in PowerShell:

   | AI | Install | Sign in |
   | --- | --- | --- |
   | Claude | `irm https://claude.ai/install.ps1 \| iex` | `claude auth login` |
   | GPT | `npm install -g @openai/codex` | `codex login` |
   | Gemini | `irm https://antigravity.google/cli/install.ps1 \| iex` | `agy login` |

3. Run `run.bat` again.

### Optional extras

None of these is needed to start.

| Extra | How to set it up |
| --- | --- |
| **Notion** | [Paste a Notion key](docs/guide.md#word-excel-powerpoint-pdf-and-notion) |
| **Skills** for your field | Type `/skills` in the chat and choose a pack. [More](docs/guide.md#skills) |
| **Freefall**, to let an AI click and type in a desktop app (preview) | [Install and turn it on](docs/guide.md#web-browser-apps-and-media) |

Office files, the browser tool and FFmpeg need no setup. The browser tool uses the Edge or Chrome you already have.

## Quick start

**1. Get to know the chat.** Open **Chat chung** (Shared chat).

![The shared chat with its parts numbered](docs/images/chat.png)

| | Part | |
| --- | --- | --- |
| 1 | Conversations | Open, rename or delete them |
| 2 | Who answers | Turn each AI on or off, or let the app choose |
| 3 | Text box | Type a message, `@` for a file, `/` for a command |
| 4 | Tools for this message | Attach files, search the web, use a browser, task templates, the wand, the microphone |
| 5 | How to work, and skills | Direct reply, plan first, divide the work, or a squad |
| 6 | Project | The project the AIs may use, and their permission |
| 7 | Send | Becomes a stop button while an AI answers |
| 8 | **Sổ công việc** (Work log) | Goal, steps, rules and the next action |
| 9 | **Bộ nhớ chung** (Shared memory) | What every AI knows in every conversation |

**2. Open a project.** Type `/folder`, then follow the numbers: **1** grant the folder that holds your projects, **2** choose a project, **3** choose **Sửa tệp** (Edit files), **4** open it. A small project in Git is best for a first try.

<img src="docs/images/thu-muc.png" alt="Granting a folder, choosing a project and a permission" width="560">

**3. Ask for a small change,** for example *"Add a short description at the top of the README"*. When an AI wants to run a command, it asks first. Changed files wait above the text box.

![A command waiting for permission, and two changed files waiting for review](docs/images/cho-duyet.png)

**4. Review and apply.** Click **Duyệt** (Review), read the changes and click **Áp dụng** (Apply). Until then your folder is untouched.

![Reviewing a draft file by file](docs/images/duyet.png)

## More to try

**Give bigger work to a squad.** Choose a squad beside the text box. Each role does its part, and the one that makes the work can have assistants, such as Frontend and Backend.

![A squad at work in the chat](docs/images/chia-viec.png)

**Watch the agents.** **Mạng agent** (Agent network) shows each agent, the files it touched and the handoffs, live.

![The agent network while a squad works](docs/images/mang-agent.png)

**Start from a template.** `/samples` has ready-made tasks for finance, sales, marketing, economics, HR, law, teaching and programming.

<img src="docs/images/mau-viec.png" alt="Task templates by field" width="560">

**Work with office files.** The AIs read and write Word, Excel, PowerPoint and more when you ask. `/tools` shows them all.

<img src="docs/images/cong-cu.png" alt="The tools the AIs can use" width="560">

**Add skills for your field** with `/skills`.

<img src="docs/images/ky-nang.png" alt="Skill packs by field" width="560">

**Find any command** by typing `/`.

![The list of commands after typing /](docs/images/lenh.png)

The [user guide](docs/guide.md) explains every screen in detail.

## What it does

| You want to | AI Office gives you |
| --- | --- |
| Ask several AIs the same question | One chat where you pick Claude, GPT, Gemini or all three for each message |
| Change AI without explaining everything again | A shared history and memory that every AI reads |
| Let an AI work on real files without risk | Drafts: nothing reaches your folder until you review and apply it |
| Hand over a bigger task | Squads of six roles that plan, produce, test, review and deliver |
| See what the AIs are really doing | A live map of each agent, the files it touched and the commands it ran |
| Do business work, not only code | Ready-made tasks for finance, sales, marketing, economics, HR, law and teaching, exact calculations on your spreadsheets, and web research with sources |
| Work with office documents | Tools for Word, Excel, PowerPoint, PDF and Notion that all three AIs can use |
| Code in the same place | An editor with search, Git, terminals and AI edits shown as a diff |

**Usage.** Every message counts against your own AI plans. Asking three AIs costs three times as much as asking one, and squads and teams use several runs per task. The app is set to its thriftiest level at first; [change it](docs/guide.md#conversations-and-settings) for hard work.

## Safety and privacy

**What leaves your computer.** Your messages, the memory, attachments and any project files an AI reads go to that AI's vendor. Do not open a project whose data you may not share.

**What stays.** AI Office listens only on `127.0.0.1`, so other computers cannot open it. It has no server of its own and does not read or store the passwords and tokens of the CLIs.

**What protects your files**

- AIs reach only granted folders. After you withdraw access, later messages cannot use that folder.
- Edits go to a draft that you review.
- Writing to Notion waits for your permission each time.
- The commit helper in the editor does not send files that usually hold keys, such as `.env`, and blanks out common key formats it finds in other files.

**What to be careful with**

- Allowed commands run with your own Windows permissions and may execute code an AI has just written. List only commands you understand.
- Your list covers the commands AI Office runs. Codex may also run commands inside its own sandbox, and Gemini follows the settings of `agy`.
- AIs make mistakes. Read the changes before you apply them.

## Your data

Everything is in `C:\Users\<you>\.ai-office\`:

| Path | Contents |
| --- | --- |
| `chat.db` | Conversations, memory, skills and runs |
| `attachments\` | Files you attached |
| `checkpoints\` | Earlier states of drafts, for going back. Removed with the conversation |
| `keys\` | The Notion key, encrypted for your Windows account |
| `trash\` | Files that were deleted or overwritten. Nothing empties it, so clear it when it grows |

**Back up:** stop AI Office and copy the whole folder. The Notion key works only on the same Windows account, so paste it again on another computer.

The project folder also has its own `.ai-office` folder with the log `backend.log` and the documents folder of the **Đội agent** tools.

## Settings

Set these in PowerShell before you start `run.bat` from the same window:

```powershell
$env:AI_OFFICE_BACKEND_PORT = "8010"
$env:WORKFLOW_LAB_PORT = "8090"
.\run.bat
```

| Variable | Effect |
| --- | --- |
| `AI_OFFICE_BACKEND_PORT` | Port of the backend. Default `8000` |
| `WORKFLOW_LAB_PORT` | Port of the interface. Default `8080` |
| `AI_OFFICE_WINDOW=tab` | Open in a normal browser tab |
| `AI_OFFICE_NO_BROWSER=1` | Do not open a window |
| `AI_OFFICE_NO_SETUP=1` | Skip the checks for Node.js, Git and the CLIs |
| `AI_OFFICE_CHAT_DB` | Full path of `chat.db`, to keep the chat data somewhere else |
| `AI_OFFICE_CLAUDE_BIN`, `AI_OFFICE_CODEX_BIN`, `AI_OFFICE_AGY_BIN` | Full path of a CLI that is installed but not found |
| `NOTION_API_KEY` | Notion key, instead of pasting it in the app |

## Troubleshooting

| Problem | What to do |
| --- | --- |
| Python, Node.js or Git could not be installed | Your Windows may lack `winget` (App Installer in the Microsoft Store). Install [Python](https://www.python.org/downloads/) 3.11+, [Node.js](https://nodejs.org/) 22+ and [Git](https://git-scm.com/downloads/win) yourself, then run `run.bat` again |
| An AI is marked "(chưa cài)" (not installed) | Run `run.bat` again. If you pressed N before, delete `.ai-office\skip-clis` in the project folder first |
| "Cổng 8000 đang được dùng" (port in use) | Close the program that uses it, or [change the port](#settings) |
| "Chat chung chưa chạy" (Shared chat is not running) | Open `run.bat` again. If it still fails, read `.ai-office\backend.log` in the project folder |
| An AI is not signed in | Sign in under **Kết nối**. If that fails, run `claude auth login`, `codex login` or `agy login` in PowerShell |
| `/model` shows no GPT or Gemini models | Sign in to that CLI, or type the model's name under **Model** beside the memory |
| The folder dialog does not open | Paste the path into the box below the button and click **Cấp quyền** (Grant) |
| "Chưa áp dụng được…" (could not apply) | You have uncommitted changes in the same files. Commit them and apply again |
| A squad's checks "không chạy được trong bản nháp" (cannot run in the draft) | A library or tool is missing there. This is only reported and does not count as a failure |
| Notion pages are not found | In Notion, add your connection to the page: **•••** → connections |
| "đang mở ở chương trình khác" (open in another program) | Close the file in Word, Excel or PowerPoint and try again |
| No notifications | Allow them for AI Office in the browser and in Windows settings |

## Known limits

- The launcher is for Windows only.
- The interface is in Vietnamese only.
- The editor has no debugger, extensions or split view, and no completion for languages other than JavaScript, TypeScript and Python.
- Google Docs, Google Sheets and Outlook are not available in the chat. Outlook can be set up for the **Đội agent** tools; see the [developer guide](docs/developer.md).
- AI Office is made for one person on one computer. It has no user accounts or sharing.

## Update and uninstall

**Update:** press Ctrl+C in the `run.bat` window, run `git pull` (or download the ZIP again), then open `run.bat`. New libraries are installed by themselves. Your conversations and memory are kept.

**Uninstall:** stop AI Office, then delete the project folder. Delete `C:\Users\<you>\.ai-office\` as well if you no longer need your conversations. Python, Node.js, Git and the AI CLIs stay installed; remove them in Windows settings if you do not use them elsewhere.

## For developers

```mermaid
flowchart LR
  UI["Interface<br/>plain JS, Monaco, xterm.js"] --> Node["Node server :8080<br/>files, search, Git, terminals"]
  UI --> API["FastAPI backend :8000<br/>shared chat, squads, MCP"]
  Node --> API
  API --> CLI["claude · codex · agy"]
  API --> DB[("SQLite<br/>chat.db")]
  API --> Draft["Drafts<br/>Git worktree or copy"]
  API --> Tools["Office files, Notion"]
```

Install the development tools and run the tests:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
node frontend\workflow-lab-server\tests\ide.mjs
```

GitHub Actions runs the Python and Node tests on Ubuntu and Windows, and starts the app with `run.bat` on Windows.

| Path | Contents |
| --- | --- |
| `run.bat` | Setup and launcher |
| `backend/app/chat/` | Shared chat: CLIs, memory, skills, projects, run log |
| `backend/app/graphs/office.py` | The six-role workflow (LangGraph) |
| `backend/app/tools/isolation.py` | Drafts: create, compare, apply |
| `backend/app/tools/connectors.py` | The list of Office and Notion tools |
| `backend/app/api/` | HTTP API and MCP endpoints |
| `frontend/public/` | Interface |
| `frontend/workflow-lab-server/` | Node server for the interface and the editor |
| `templates/` | Squad templates for the separate squad runtime |
| `docker/` | Services for that runtime. The desktop app does not need them |
| `tests/` | Python tests |

[`docs/guide.md`](docs/guide.md) is the user guide. [`docs/developer.md`](docs/developer.md) covers MCP, API keys, the event stream and squad governance. [`CLAUDE.md`](CLAUDE.md) has the architecture and coding rules, in Vietnamese.

**Contributing:** open an issue or a pull request on [GitHub](https://github.com/LeNhan18/multi-agent-ide). Run the tests first, and keep `run.bat` in CRLF with its batch half in ASCII.
