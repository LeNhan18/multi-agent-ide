<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-name-dark.svg">
  <img src="docs/images/logo-name.svg" alt="Lê Thành Nhân, AI Office" height="64">
</picture>

# AI Office

**Claude, GPT and Gemini working together on your own computer.** They share one conversation and one memory, divide work among themselves, check each other, and edit your real projects in drafts that you approve. An editor with files, search, Git and terminals is built in.

You use the accounts you already have, through each vendor's official command-line tool (CLI). No API key is needed for the chat or the squads.

![The editor with a project open and the shared chat beside the code](docs/images/soan-thao.png)

*Screenshots use sample data on a Linux computer; on Windows your paths look like `E:\projects`. The interface is in Vietnamese, so this guide gives each label with its meaning.*

**[Set up](#set-up)** · [Quick start](#quick-start) · [More to try](#more-to-try) · [Freefall](#freefall-let-an-ai-use-a-desktop-app) · [Skills](#skills) · [Memory](#memory) · [What it does](#what-it-does) · [Safety](#safety-and-privacy) · [Settings](#settings) · [Troubleshooting](#troubleshooting) · [Update and uninstall](#update-and-uninstall) · [For developers](#for-developers) · **[User guide](docs/guide.md)**

## Set up

### The desktop app: Windows, macOS, Linux

AI Office is a program with a window of its own. It carries Python and everything else it needs, so there is nothing to install first and no browser is involved.

| System | File | Open it |
| --- | --- | --- |
| Windows 10/11 | `AI-Office-…-win-x64.exe` | Double-click. It is not signed, so Windows may say it does not know the publisher: **More info** → **Run anyway** |
| macOS, Apple chip | `AI-Office-…-mac-arm64.dmg` | Drag it to Applications and open it. Not notarized by Apple: the first time, allow it in **System Settings → Privacy & Security → Open Anyway** |
| macOS, Intel | `AI-Office-…-mac-x64.dmg` | Same |
| Ubuntu, Debian, Mint | `AI-Office-…-linux-amd64.deb` | `sudo apt install ./AI-Office-*.deb` |
| Other Linux | `AI-Office-…-linux-x86_64.AppImage` | `chmod +x` it, then double-click |

Get the files from [Releases](https://github.com/LeNhan18/multi-agent-ide/releases), or from the newest green run of [Desktop app](https://github.com/LeNhan18/multi-agent-ide/actions/workflows/desktop.yml) under **Artifacts** (you must be signed in to GitHub). To be sure what is inside, [build it yourself](docs/developer.md#desktop-app).

Then open **Kết nối** (Connections): **Cài** (Install) fetches the official program of Claude, GPT or Gemini, and **Đăng nhập** (Sign in) opens its sign-in page. Closing the window on Windows leaves AI Office beside the clock, so schedules keep running; **Thoát AI Office** (Quit) in that icon's menu stops all of it. For Git projects, install [Git](https://git-scm.com/downloads) too. Conversations are kept in `.ai-office` in your home folder and are the same as with `run.bat`.

### From the source on Windows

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

Double-click **AI Office** on the desktop, or `AI Office.exe` in the project folder. `run.bat` makes both the first time it runs. There is no black window any more:

- AI Office runs beside the clock. Closing its window leaves it running, so work that is going on or scheduled continues.
- Click its icon there to open the window again. Right-click for **Khởi động cùng Windows** (Start with Windows), **Xem nhật ký** (See the log) and **Tắt AI Office** (Quit).
- If you installed AI Office from Edge or Chrome, that icon works too. When nothing is running it shows **Khởi động AI Office** (Start AI Office), and the page opens by itself a few seconds later.
- When an update needs new libraries, it opens the setup window by itself.

`AI Office.exe` is built on your computer from `launcher/AIOffice.cs`, with the compiler that is part of Windows. Keep it in the project folder. To open it from elsewhere, make a shortcut. `run.bat` still works, for example to see what goes wrong.

The first time, AI Office also offers **Cài đặt** (Install), which gives it a window of its own with a matching title bar.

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
| **Skills** for your field | Type `/skills` in the chat and choose a [pack](#skills) |
| **Freefall**, to let an AI click and type in a desktop app (preview) | [Set it up and use it](#freefall-let-an-ai-use-a-desktop-app) |

Office files, the browser tool and FFmpeg need no setup. The browser tool uses the Edge or Chrome you already have.

## Quick start

**1. Get to know the chat.** Open **Chat chung** (Shared chat).

![The shared chat with its parts numbered](docs/images/chat.png)

| | Part | |
| --- | --- | --- |
| 1 | Conversations | Open, rename or delete them |
| 2 | Who answers | Turn each AI on or off, or let the app choose |
| 3 | Text box | Type a message, `@` for a file, `/` for a command |
| 4 | The **+** menu | Files, task templates, **Viết rõ yêu cầu** (Write it out for me), web, browser, how to work, and skills |
| 5 | Project | The project the AIs may use, and their permission |
| 6 | Send | Becomes a stop button while an AI answers |
| 7 | **Sổ công việc** (Work log) | Goal, steps, rules and the next action |
| 8 | **Bộ nhớ chung** (Shared memory) | What every AI knows in every conversation |

7 and 8 are in the **Bảng điều khiển** (Control panel). It is closed at first; open it with its button on the left. AI Office remembers whether you keep it open.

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

**Watch an AI use a web page.** Turn on **Trình duyệt** (Browser) and ask. The page opens beside the chat, live, and you can press and type in it too.

![The page an AI is using, live beside the chat](docs/images/trinh-duyet.png)

**Start from a template.** `/samples` has ready-made tasks for finance, sales, marketing, economics, HR, law, teaching and programming.

<img src="docs/images/mau-viec.png" alt="Task templates by field" width="560">

**Work with office files.** The AIs read and write Word, Excel, PowerPoint and more when you ask. `/tools` shows them all.

<img src="docs/images/cong-cu.png" alt="The tools the AIs can use" width="560">

**Find any command** by typing `/`.

![The list of commands after typing /](docs/images/lenh.png)

The [user guide](docs/guide.md) explains every screen in detail.

## Freefall: let an AI use a desktop app

[Freefall](https://github.com/walidboulanouar/freefall) is a separate open source program that sees one app on your computer and clicks and types in it. Use it for what the other tools cannot do. For Word, Excel and PowerPoint files, just ask in the chat: that is faster, costs fewer tokens and does not need Freefall. **Its Windows version is a preview.**

**Set it up once**

1. Download `Freefall-windows-x64.msi` from the [official releases](https://github.com/walidboulanouar/freefall/releases/latest) and install it. It is not signed, so Windows warns you.
2. In the chat, type `/tools`, scroll to **Freefall** and choose a model. **Dùng gói ChatGPT qua Codex** (Use the ChatGPT plan) needs no key, only that GPT is signed in under **Kết nối**. Click **Bật** (Turn on).
3. Click **Mở cửa sổ đồng ý** (Open the consent window). A command window names who receives the pictures. Press Enter to accept, or type `n` and Enter to refuse. Freefall then says hello once, seeing only Notepad. Close the window when it is done.

**Use it**

1. Open the app you want used. Notepad, Calculator, Settings and File Explorer open by themselves.
2. Ask in the chat, naming the app and what to do:
   - *"Use Freefall to type 'Hello' in Notepad"*
   - *"Use Freefall in Calculator to work out 125 × 48"*
3. A card shows the app and the task. Click **Cho phép** (Allow), or **Không** (No).
4. Wait for the result in the chat; a task may take up to 10 minutes. It works in the background without moving your mouse. **Press Esc twice to stop it.**

**What to know**

| | |
| --- | --- |
| **It sees** | Only the windows of the app on the card. Those pictures go to the model you chose, so close private content in that app first |
| **It refuses** | Steps that send, delete, pay or sign in |
| **It cannot** | Use shortcuts such as Ctrl+C, or work across several apps in one task |
| **App not found** | Use the name of its program: in Task Manager, right-click the app → **Go to details**, for example `EXCEL.EXE` |
| **"chưa được bạn đồng ý" (no consent yet)** | Do step 3 of the setup again, also after changing the model |
| **"đang mở sẵn" (already open)** | Close the other Freefall window and try again |
| **Turn it off** | `/tools` → **Freefall** → **Tắt** |

## Skills

A **skill** is a set of written instructions for one kind of work, such as reviewing a contract. AI Office offers **85 skills in 12 packs**. None is installed at first: type `/skills` and click **Tải gói** (Get the pack) for the fields you need.

<img src="docs/images/ky-nang.png" alt="Skill packs by field" width="560">

| Pack | Skills | What is in it | Source |
| --- | :---: | --- | --- |
| **Tài chính, kế toán** (Finance and accounting) | 7 | `financial-statements`, `reconciliation`, `variance-analysis`, `journal-entry`, `close-management`, `audit-xls`, `sector-overview` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins), [anthropics/financial-services](https://github.com/anthropics/financial-services) |
| **Marketing, nội dung** (Marketing and content) | 10 | `copywriting`, `copy-editing`, `content-strategy`, `emails`, `social`, `seo-audit`, `pricing`, `marketing-plan`, `customer-research`, `launch` | [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) |
| **Bán hàng, chăm sóc khách** (Sales and customer care) | 6 | `account-research`, `call-prep`, `handle-objection`, `draft-response`, `kb-article`, `sales-enablement` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins), [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) |
| **Pháp lý, hợp đồng** (Legal and contracts) | 4 | `review-contract`, `triage-nda`, `legal-risk-assessment`, `compliance-check` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) |
| **Phân tích số liệu** (Data analysis) | 4 | `analyze`, `explore-data`, `statistical-analysis`, `validate-data` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) |
| **Nhân sự, vận hành** (People and operations) | 8 | `interview-prep`, `onboarding`, `performance-review`, `process-doc`, `process-optimization`, `status-report`, `vendor-review`, `risk-assessment` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) |
| **Sản phẩm, nghiên cứu** (Product and research) | 4 | `write-spec`, `synthesize-research`, `competitive-brief`, `doc-coauthoring` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins), [anthropics/skills](https://github.com/anthropics/skills) |
| **Lập trình, thiết kế** (Programming and design) | 10 | `code-review-and-quality`, `debugging-and-error-recovery`, `security-and-hardening`, `api-and-interface-design`, `planning-and-task-breakdown`, `spec-driven-development`, `test-driven-development`, `performance-optimization`, `documentation-and-adrs`, `frontend-design` | [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills), [anthropics/skills](https://github.com/anthropics/skills) |
| **Công nghệ web, Python** (Web and Python) | 13 | `python-patterns`, `python-testing`, `fastapi-patterns`, `backend-patterns`, `frontend-patterns`, `react-patterns`, `nextjs-turbopack`, `postgres-patterns`, `redis-patterns`, `database-migrations`, `deployment-patterns`, `error-handling`, `e2e-testing` | [affaan-m/ecc](https://github.com/affaan-m/ecc) |
| **Xây dựng AI, agent** (Building AI and agents) | 10 | `agent-harness-construction`, `agent-architecture-audit`, `agent-security-hardening`, `mcp-server-patterns`, `cost-aware-llm-pipeline`, `prompt-caching-strategy`, `eval-harness`, `iterative-retrieval`, `latency-critical-systems`, `pytorch-patterns` | [affaan-m/ecc](https://github.com/affaan-m/ecc) |
| **Kho, sản xuất, giao hàng** (Stock, production, delivery) | 5 | `inventory-demand-planning`, `production-scheduling`, `quality-nonconformance`, `logistics-exception-management`, `returns-reverse-logistics` | [affaan-m/ecc](https://github.com/affaan-m/ecc) |
| **Khởi nghiệp, gọi vốn** (Startups and funding) | 4 | `investor-materials`, `investor-outreach`, `market-research`, `council` | [affaan-m/ecc](https://github.com/affaan-m/ecc) |

You can also install skills from any public GitHub repository that has `SKILL.md` files.

**How a skill is used**

1. The text of an installed skill is stored in `chat.db`, at the version that was downloaded. It does not change by itself.
2. With **Tự chọn kỹ năng** (Choose skills automatically) each message carries only the names of your skills, with a short line each while there are 25 or fewer.
3. When one fits, the AI opens that skill alone, up to 30,000 characters of it. Only then does its text cost tokens.
4. To decide yourself, pick a skill in the **+** menu or type `/skill-name your request`. **Không dùng kỹ năng** (No skills) leaves them out.

Up to 150 skills can be installed, but each one you turn on makes every message a little longer, so keep to what you use. Skills are written by other people: read them first. AI Office takes only the instructions and never runs the scripts that come with them.

## Memory

What the AIs know is kept in **five parts**, all in files on your computer. Claude, GPT and Gemini read the same ones, so you can change AI without explaining again.

|  | Part | What it holds | How much is kept | What goes with each message |
| --- | --- | --- | --- | --- |
| 1 | **Bộ nhớ chung** (Shared memory)<br>every conversation | Facts about you, your work and your wishes, and the company profile | Any number of entries, 1,000 characters each, up to 30 pinned | Everything while it is under 6,000 characters in all. Above that: the pinned ones, the 10 newest, and up to 20 that match your question |
| 2 | **Conversation**<br>one conversation | Every message, word for word | All of it, until you delete the conversation | The latest part: up to 16,000, 40,000 or 60,000 characters, by [token level](docs/guide.md#conversations-and-settings). At the thriftiest level, long older messages are shortened |
| 3 | **Summary**<br>one conversation | Goals, decisions, names and numbers from the older messages | One summary of about 600 words, written when a conversation gets long | All of it. The last 8 messages are never folded in |
| 4 | **Sổ công việc** (Work log)<br>one conversation | Goal, steps, rules, decisions with reasons, files made, latest tool results, next action | Up to 40 steps, 30 each of rules, decisions and files, and 8 results | All of it |
| 5 | **Document index**<br>the open project | The text of the Word, Excel, PDF and other files you let the AIs search | Built when first needed | Nothing. The AI searches it and gets only the passages that match |

Parts 1 and 4 are shown beside the chat: numbers 9 and 8 in the [picture above](#quick-start).

**How something gets into the shared memory**

- You type it into **Bộ nhớ chung** beside the chat, or say *"remember that…"* to any AI.
- An AI may also save, correct or remove an entry when your message calls for it. The reply always lists what changed.
- **Ghim** (Pin) marks what must always apply. **Sửa** (Edit) and **Xóa** (Delete) are under each entry. The same text is never stored twice.

**Where it is stored**

| File in `C:\Users\<you>\.ai-office\` | Holds |
| --- | --- |
| `chat.db` | Parts 1 to 4, and the installed skills |
| `library.db` | Part 5. It can be deleted; it is built again when needed |
| `backups\` | A copy of `chat.db` for each day you use the app, the last 7 kept |

The files are not encrypted, so do not store passwords or keys in the memory. What goes with a message is sent to the AI you ask.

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
| `chat.db` | Conversations, [memory](#memory), skills and runs |
| `library.db` | Index of the documents the AIs searched |
| `backups\` | Daily copies of `chat.db`, the last 7 |
| `attachments\` | Files you attached |
| `checkpoints\` | Earlier states of drafts, for going back. Removed with the conversation |
| `keys\` | Keys you connected, such as Notion's, encrypted for your Windows account |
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
| "Chưa áp dụng được…" (could not apply) | Uncommitted changes in the same files are joined with the AI's by themselves. This appears when some of them are only partly staged: commit or unstage them and apply again |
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

**Update:** quit AI Office (right-click its icon beside the clock, or press Ctrl+C in the `run.bat` window), run `git pull` or download the ZIP again, then open `run.bat` once. New libraries are installed by themselves. Your conversations and memory are kept.

**Uninstall:** turn off **Khởi động cùng Windows** if you turned it on, quit AI Office, then delete the project folder and the desktop shortcut. Delete `C:\Users\<you>\.ai-office\` as well if you no longer need your conversations. Python, Node.js, Git and the AI CLIs stay installed; remove them in Windows settings if you do not use them elsewhere.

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

GitHub Actions runs the Python and Node tests on Ubuntu and Windows, and starts the app with `run.bat` on Windows. Another workflow builds the desktop app on all three systems, installs it, uses it and checks that it quits cleanly.

| Path | Contents |
| --- | --- |
| `desktop/` | The desktop app for Windows, macOS and Linux |
| `run.bat` | Setup and launcher from the source, on Windows |
| `launcher/` | Source of `AI Office.exe` |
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
