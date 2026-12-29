<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-name-dark.svg">
  <img src="docs/images/logo-name.svg" alt="Lê Thành Nhân, AI Office" height="64">
</picture>

# AI Office

**Claude, GPT and Gemini working together on your own computer.** They share one conversation and one memory, divide work among themselves, check each other, and edit your real projects in drafts that you approve. An editor with files, search, Git and terminals is built in.

You use the accounts you already have, through each vendor's official command-line tool (CLI). No API key is needed for the chat or the squads.

![The editor with a project open and the shared chat beside the code](docs/images/soan-thao.png)

*Screenshots use sample data. The interface is in Vietnamese, so this guide gives each label with its meaning.*

## Contents

- **Start:** [What it does](#what-it-does) · [Requirements](#requirements) · [Install](#install) · [Your first ten minutes](#your-first-ten-minutes)
- **Use:** [Shared chat](#shared-chat) · [Folders and permissions](#folders-and-permissions) · [Review and apply changes](#review-and-apply-changes) · [Word, Excel, PowerPoint, PDF and Notion](#word-excel-powerpoint-pdf-and-notion) · [Squads](#squads) · [Agent network](#agent-network) · [Memory](#memory) · [Skills](#skills) · [Editor](#editor) · [Other screens](#other-screens)
- **Reference:** [Safety and privacy](#safety-and-privacy) · [Your data](#your-data) · [Settings](#settings) · [Troubleshooting](#troubleshooting) · [Known limits](#known-limits) · [Update and uninstall](#update-and-uninstall) · [For developers](#for-developers)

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

## Requirements

| | |
| --- | --- |
| **System** | Windows 10 or 11, 64-bit |
| **Internet** | Needed for installing and for every AI reply |
| **Account** | At least one plan with CLI access: Claude (Claude Code), ChatGPT (Codex) or Google (Antigravity) |
| **Software** | Python 3.11+, Node.js 22+ and Git. `run.bat` installs what is missing |

One AI is enough to start. With two or more, one can review another's work. Every message counts against that plan's own limits. **Mức dùng** (Usage), below the memory, shows the tokens each CLI reported today and in the last 7 days.

## Install

1. **Download.** On GitHub choose **Code → Download ZIP** and extract it, or run:

   ```powershell
   git clone https://github.com/LeNhan18/multi-agent-ide.git
   ```

2. **Double-click `run.bat`.** It does the rest:

   | Step | What happens |
   | --- | --- |
   | 1 | Installs Python 3.13 if there is no Python 3.11 or newer, and creates the `.venv` folder |
   | 2 | Downloads the Python libraries |
   | 3 | Installs Node.js and Git if they are missing. Windows may ask for permission; choose **Yes** |
   | 4 | Installs the missing AI CLIs from their official sources. Press **N** within 10 seconds to skip this |

   It then starts AI Office, lists which accounts are signed in, and opens the app.

3. **Sign in.** If no account is signed in, the **Kết nối** (Connections) page opens. Click **Đăng nhập** (Sign in) next to each AI you want and finish in the browser. The CLI keeps the sign-in, so you do this once.

The first run takes several minutes. Later runs start directly.

**Keep the `run.bat` window open** while you use AI Office. Press Ctrl+C in it to stop. Opening `run.bat` again while AI Office is running only opens its window again.

If your default browser is Chrome, Edge, Brave, Vivaldi or Cốc Cốc, AI Office opens in a window of its own, without tabs or an address bar. In other browsers it opens as a normal tab.

## Your first ten minutes

1. Open **Chat chung** (Shared chat), pick an AI above the message box, type a question and press Enter.
2. Pick a second AI and ask *"Do you agree?"*. It has read the first answer.
3. Type `/folder`, click **Cấp quyền thư mục…** (Grant a folder) and choose the folder that holds your projects.
4. Choose a project and the permission **Sửa tệp** (Edit files). A small project in Git is best for a first try.
5. Ask for a small change, for example *"Add a short description at the top of the README"*.
6. When the reply arrives, click **Xem thay đổi** (View changes), read the diff and click **Áp dụng vào thư mục** (Apply).
7. Open **Soạn thảo** (Editor) to see the result in your project.

## Shared chat

**Choose who answers.** The buttons above the text box turn Claude, GPT and Gemini on or off for the next message. If you pick several, each answers on its own. The arrow on a button chooses that AI's model.

**Send.** Enter sends, Shift+Enter starts a new line. **Dừng** (Stop) interrupts a reply.

**Attach files or images** with the paper clip, by dropping them on the page, or with Ctrl+V. A message takes up to 10 files of 25 MB each. Text, Word, Excel, PowerPoint and PDF files are read as text.

**Start from a ready-made task.** The grid button under the text box, or `/samples`, opens **Mẫu việc** (Task templates): 29 tasks in eight fields, such as a cash-flow forecast, a sales analysis, a campaign plan or a contract review. Fill in a few boxes and the full request is written for you to check and send. **Lưu làm mẫu** (Save as template) under one of your messages keeps it for next time, in this browser.

**Tell the AIs about your business once.** **Hồ sơ doanh nghiệp** (Company profile) in the memory panel, or `/company`, holds your products, customers, tone of voice and number conventions. Every AI reads it in every conversation.

**Have work repeat.** **Việc định kỳ** (Scheduled work) in the memory panel, or `/schedule`, sends a message on the days and time you choose, for example a news summary every weekday at 8:00. It runs only while AI Office is open. A time missed while it was closed is made up once.

**Ask across all your documents.** With a project open, the AIs can search the text of every Word, Excel, PowerPoint, PDF, CSV, Markdown and text file in it at once, and name the file and section they used. Accents do not matter. The index stays on your computer in `~/.ai-office/library.db`.

**See figures as charts.** When an answer compares numbers, the AI can draw a column, bar or line chart in the chat, with a table of the values. Every table has **Chép bảng** (Copy table), which pastes into Excel, and **Lưu CSV** (Save CSV).

**Speak and listen.** The microphone under the text box types what you say, in browsers that offer it; the browser sends the sound to its maker's service. **Đọc** (Read aloud) under a reply uses the voices installed on your computer.

**Keep going at a limit.** When one AI has used up its allowance, buttons under the error let another one take over, without asking again. Tick **Tự chuyển AI khi hết lượt** (Switch AI at a limit) in the memory panel to have that happen by itself, also for scheduled work. The other AI then receives the conversation.

**Install it as an app.** Edge and Chrome paint the title bar of an ordinary window in a colour of their own. Installed as an app, AI Office gets a title bar in its own colour. The first time `run.bat` opens AI Office it offers this: wait until **Cài đặt** (Install) becomes active, click it and confirm. Later, use **Cài thành ứng dụng** (Install as an app) at the bottom of the menu. From then on `run.bat` opens the app. To hide the bar altogether, click the small arrow beside the minimise button once.

**Pick up where the work stopped.** For work of several steps the AIs keep a **Sổ công việc** (Work log) beside the chat: the goal, the plan and its progress, your rules, decisions with their reasons, files made, recent tool results and the next action. Every AI reads it in every message, so you can switch AI or come back days later. You can tick steps, add rules and remove entries. **Làm tiếp** (Go on) above the text box starts the next action.

**Spend fewer tokens.** **Mức chi token** (Token level) in the side panel is set to **Tiết kiệm nhất** (Thriftiest): short thinking, less old history, and squads that skip one run. Choose **Cân bằng** (Balanced) or **Kỹ nhất** (Deepest) for hard work. Sending a message to one AI instead of three costs a third.

**Let the app choose the AI.** **Tự chọn** (Choose for me) above the text box picks the AI and its model for each message: a fast model for easy questions, a strong one for hard work. It keeps a running talk with the same AI, spreads work over your plans and avoids an AI that has just hit its limit. The reason stands under your message. The rules run on your computer and cost no extra run. They go by words and length, so they can misjudge; click an AI to choose it yourself.

**See how an answer came about.** While an AI works you see its steps: files read and changed, commands, tools and the time. Afterwards they fold into a line under the answer, with the tokens it cost. **Nhật ký bàn giao** (Handover log) in the work log lists which AI took over from which, when and why.

**Have several agents share the work.** Choose **Chia việc cho nhiều agent** (Divide the work) under the text box. A lead reads the project and divides your request into two to six parts made for it, such as Frontend, Backend, API calls, Database and Tests. Up to three agents work at once, spread over the AIs you turned on, each on its own copy of the draft. The app joins the copies, and one AI checks that the parts fit and answers you. You see every agent's progress in the chat, and the whole team in the agent network. With **Tự chia việc lớn cho nhiều agent** (Divide large work by itself, on by default) the app does this for large work in a project the AIs may edit. A team costs several times the tokens of one AI.

In the fixed squads the same option gives the role that makes the work, such as the programmer, **branches**: up to three assistants, for example Frontend and Backend, who work at the same time. The programmer then joins their work, and the reviewer checks it as usual.

**Let it finish by itself.** Tick **Tự làm tới khi xong** (Go on until done) in the side panel. When an AI that edits files names a next step, the app sends it on, at most four times. It stops when something waits for you, when the AI asks a question, or when a round changes nothing. After code changes the app also offers to run the project's tests (`pytest` or `npm test`), at no token cost until you allow it.

**Be understood.** Type a few words and click the wand under the text box: an AI writes them out as a full request, with its guesses in square brackets, for you to correct and send. This costs one short run. When an AI needs a decision from you, its answers appear as buttons.

**Search the web.** Turn on **Web** under the text box and the AIs may look things up, and are told to give the link and date of each fact. With a project open, Claude can search but not open whole pages, so that a web page cannot trick it into sending your files. Gemini searches with its own tools and opens pages only if you allow `read_url` in its settings. Check important figures at their source.

**Let an AI use a browser.** Turn on **Trình duyệt** (Browser) under the text box for a message such as *"Compare the price of this chair in three shops"* or *"Fill in the quote form on this page"*. The AI works in a separate Edge or Chrome window that you can watch, with its own sign-ins, apart from your everyday browser. Before it presses a button that sends, buys, deletes or agrees, the chat shows the button and everything filled in, and waits for **Cho phép** (Allow). It cannot type passwords, codes or card numbers, choose files to upload, or open AI Office itself: sign in yourself in that window when needed. Every page it reads costs tokens, so turn it off when the work is done.

**Work inside a desktop app (preview).** With [Freefall](https://github.com/walidboulanouar/freefall) installed, an AI can click and type in one app that is already open, for example *"In Excel, sort column B from A to Z"*. Freefall is a separate open source program that you install yourself. Its Windows version is a preview and its installer is not signed, so Windows will warn you. Then open **Word, Excel, Notion…** → **Freefall**, choose the model, click **Bật** (Turn on) and **Mở cửa sổ đồng ý** (Open the consent window), and read there who receives your screen. AI Office asks before every task. Freefall refuses steps that send, delete, pay or sign in, and pressing Esc twice stops it. Pictures of that app go to the model you chose, so close anything private in it first.

**Edit video and sound.** Attach a clip or open a project that holds some, then ask for example *"Cut 0:05 to 0:20, make it vertical and burn in the subtitles"*. The AIs can cut, join, crop, shrink and convert, change the speed, take out the sound, and make a GIF or a still. FFmpeg comes with the app, and the original stays as it is.

**While an AI is answering** you see its reply as it writes (Claude shows it word by word, GPT in whole messages). You can type the next message already: it waits and goes out when the reply is done.

**Compare answers.** When several AIs answered, click one under **So sánh và chốt một câu trả lời** (Compare and settle) and it weighs the answers and gives one.

**Conversations.** Double-click a conversation's name to rename it. The search box looks in titles and messages, with or without accents. `/export` saves the conversation as a Markdown file. **Tải Word** and **Tải PDF** under a reply download just that reply, charts and tables included, and `/pdf` prints the whole conversation. You can also ask for a file, for example “write the quotation and give me a Word file”: Word, PDF, Excel, PowerPoint, CSV, Markdown, text and HTML files then appear under the reply, without a project being open. Older messages in a long conversation are folded into a summary, and a note tells you when that happens.

**Notifications.** Click **Báo khi AI làm xong** (Tell me when the AIs finish) at the bottom of the menu to be told when a reply is ready while you are in another window.

**Point to a file.** Type `@` and choose a file or folder of the open project, for example `@src/refund.js`. Add lines with `@src/refund.js:10-20`. Its contents go with your message.

**Plan first.** Under **Cách làm** (How to work), choose **Lập kế hoạch trước** (Plan first), or type `/plan`. The AI only reads and replies with a plan. Change it by replying, then click **Làm theo kế hoạch này** (Follow this plan).

**Go back.** Under each of your messages, **Quay lại trước tin này** (Go back to before this message) removes that message and everything after it, returns the draft to how it was, and puts your text back in the box. Changes you have already applied stay in the project; undo those with Git.

### Slash commands

Type `/` in the text box. Keep typing to filter, move with the arrow keys and press Enter to choose.

![The list of commands after typing /](docs/images/lenh.png)

| Command | What it does |
| --- | --- |
| `/model` | Choose a model for Claude, GPT or Gemini |
| `/project` | Choose a project inside a granted folder |
| `/folder` | Grant or withdraw access to a folder on this computer |
| `/permission` | Change what the AIs may do in the open project |
| `/samples` | Task templates by field |
| `/schedule` | Give work that repeats on chosen days |
| `/web` | Turn web search on or off |
| `/company` | Edit the company profile |
| `/plan` | Get a plan to approve before anything is changed |
| `/rules` | Write or update `AGENTS.md`, the project's rules for AIs |
| `/team` | Get a direct reply or give the work to a squad |
| `/file` | Attach files or images |
| `/skills` | Install and manage skills |
| `/tools` | Word, Excel, PowerPoint, PDF and Notion |
| `/pdf` | Print the conversation or save it as a PDF |
| `/export` | Save the conversation as a Markdown file |
| `/new` | Start a new conversation |
| `/skill-name your request` | Use that skill for this message |

Example: `/copywriting write three ad lines for a coffee shop`.

## Folders and permissions

At first the AIs see no files except the ones you attach. Access has two steps: you grant a **folder**, then open one **project** inside it for a conversation.

1. Type `/folder` and click **Cấp quyền thư mục…** (Grant a folder). You can also paste a path such as `E:\projects`.
2. Choose a project from the list. Next time, `/project` is enough.
3. Choose a permission:

| Permission | What the AIs can do |
| --- | --- |
| **Chỉ đọc** (Read only) | Read files to answer you |
| **Sửa tệp** (Edit files) | Edit a draft that waits for your review |
| **Sửa tệp và chạy lệnh** (Edit and run commands) | The same, and ask to run commands from a list you write, such as `pytest -q` |

With permission to edit, an AI that needs another command, for example to test its work, asks for it. The chat shows the exact command, and **Chạy** (Run) runs it in the draft and lets the AI go on with the output. **Luôn cho phép** (Always allow) adds it to your list. Commands run with your own rights on this computer, so allow only what you understand. Nothing runs that is neither on the list nor allowed by you.

The third permission has a second list, **Lệnh tự kiểm tra** (Check commands). AI Office runs these by itself after an AI or a squad changes files. If one fails, the AI sees the output and must fix its work, at most twice for a direct reply.

**Project rules.** If the project has an `AGENTS.md` (or `CLAUDE.md`, `GEMINI.md`, `.cursorrules`), all three AIs follow it. Type `/rules` to have one written.

Folders that hold sign-ins or settings, such as `.ssh` and `AppData`, cannot be granted.

## Review and apply changes

The AIs always edit a **draft**, never your folder. When a draft is ready, the chat lists the changed files with their added and removed lines. Click one, or **Duyệt thay đổi** (Review changes), to see both versions side by side with colours, like in a code editor. You can also type corrections into the new version; they are saved to the draft.

![Reviewing a draft file by file](docs/images/duyet.png)

| Button | What it does |
| --- | --- |
| **Giữ** (Keep), **Bỏ đoạn này** (Drop this block) | Go through the changes block by block; `Ctrl+Z` brings a dropped block back |
| `F7`, `Shift+F7` | Next and previous block, across files |
| **Áp dụng** (Apply) or `Ctrl+Enter` | Puts the ticked files into your project |
| Untick a file | Leaves that file in the draft for later |
| **Bỏ tệp này** (Drop this file) | Removes one file's change from the draft |
| **Nhờ AI sửa tiếp** (Ask for more work) | Goes back to the chat to continue on the same draft |
| **Bỏ hết** (Discard) | Deletes the whole draft |

If you and the AI changed the same part of a file, you choose which version to keep, file by file.

**In a Git project**

- The draft starts from your latest commit. Commit first, or the AIs will not see your unfinished edits.
- Applying creates a merge commit on the current branch. AI Office never pushes by itself.
- `node_modules` and `.venv` are not in the draft, so some commands may not run there because libraries are missing.
- Applying waits while a merge or rebase is in progress.

**In an ordinary folder**

- The draft is a copy, so very large folders (over 500 MB) are refused. Use Git for those.
- Files that get overwritten are kept in the [trash](#your-data).

## Word, Excel, PowerPoint, PDF and Notion

All three AIs can use these tools by themselves when you ask in the chat. Microsoft Office does not need to be installed.

| | Read | Create | Edit |
| --- | :---: | :---: | --- |
| **Word** `.docx` | ✓ | ✓ | Replace text, keeping its formatting |
| **Excel** `.xlsx`, `.xlsm` | ✓ | `.xlsx` | Set cells and formulas, add rows, sheets and charts |
| **CSV** | ✓ | ✓ | – |
| **PowerPoint** `.pptx` | ✓ | ✓, with tables and charts | Replace text, keeping its look |
| **PDF** | ✓ | – | – |
| **Notion** | Pages and tables | Pages | Add to the end of a page |

**Figures.** Language models often add up wrongly, so the AIs are told not to calculate in their head. They query your Excel and CSV files with a real database and compute totals, averages, growth, NPV, IRR, loan payments and break-even points with exact tools. Vietnamese and English number formats are both understood. The queries cannot change your files.

**Office files.** To have files created or changed, open a project with **Sửa tệp** (Edit files) and ask, for example *"Add a total column to prices.xlsx"*. The change waits in the draft, and the review shows the words and cells that changed. To only read a file, attach it to a message.

**Notion**

1. In the chat, click the plug icon or type `/tools`.
2. Create an internal connection on Notion's integrations page and copy its key.
3. In Notion, open each page you want to use, click **•••** and add that connection.
4. Paste the key in AI Office and click **Kết nối** (Connect).

The AIs can then search and read those pages. Before anything is written to Notion, a card shows the exact text, and nothing is sent until you click **Cho phép** (Allow).

**What does not work:** scanned PDFs (there is no text to read), and editing workbooks that contain images, pivot tables or charts made in Excel. Editing would destroy those, so the AI is told to write a new file instead.

## Squads

A squad gives one task to six roles in turn. Under **Cách làm** (How to work), or with `/team`, choose a squad and send the task.

```mermaid
flowchart LR
  You([You]) --> Intake --> Specialist --> Producer --> Checks[Your check commands] --> Reviewer --> Delivery --> Audit --> Answer([Answer])
  Checks -- failed --> Producer
  Reviewer -- sent back --> Producer
```

| Role | Job |
| --- | --- |
| **Intake** | Sets the scope and criteria and divides the work. Asks you if something essential is missing |
| **Specialist** | Gathers facts, related files and risks |
| **Producer** | Makes the result |
| **Reviewer** | Checks it against the criteria, then approves it or sends it back |
| **Delivery** | Writes the answer you read |
| **Audit** | Confirms that what was delivered is what was approved. This step is code, not an AI |

After three rejections, by a check command or the reviewer, the squad stops and asks you to decide.

Ten squads are included, each with roles named for its field: general operations, software engineering, research and education, finance and accounting, legal and compliance, healthcare operations, marketing, manufacturing and logistics, sales and customer service, and construction and procurement.

**Tips**

- Pick two or more AIs, so that the producer and the reviewer are different ones.
- A squad uses at least five AI runs per task. For quick questions, keep **Trả lời trực tiếp** (Direct reply).
- If a step fails or you reach a usage limit, click **Chạy tiếp** (Continue). Finished steps are not repeated.

## Agent network

**Mạng agent** (Agent network) shows a real run, live or afterwards. In the chat, click **Xem mạng agent** or scroll down while the agents work.

![The agent network while the software engineering squad works](docs/images/mang-agent.png)

- **Large cards** are the agents, with the AI behind each role and its state.
- **Small nodes** are real things the run touched. A dot is a file that was read, a ringed dot a file that was edited, a square a command, and a diamond a search.
- **Lines from a small node** lead to every agent that used it. Point at the node to see who did what.
- **A thick line between two cards** is a handoff. Work that was sent back turns red.

Click an agent to read its task, its steps and its result. Drag the timeline to replay the run. **Lượt làm việc** (Run) opens earlier runs; the last 60 are kept.

## Memory

**Bộ nhớ chung** (Shared memory) is read by all three AIs in every conversation.

- Add an entry yourself, or say *"remember that…"*. The reply lists every entry an AI added, changed or removed.
- **Pin** what must always apply, such as how you like answers. Up to 30 entries can be pinned.
- With more than 40 entries, each message sends the pinned ones, the newest ones and those that match your question.

Do not store passwords or keys in it.

The Claude and Codex CLIs can use the same memory outside AI Office. See the [developer guide](docs/developer.md#shared-chat).

## Skills

A **skill** is a set of instructions for one kind of work, such as writing ads or reviewing code.

- Type `/skills` and install a pack for your field with **Tải gói** (Get the pack): finance, marketing, sales, legal, data, people and operations, product, programming, web and Python, building AI, supply chain, or startups. The last four come from [ECC](https://github.com/affaan-m/ecc) (MIT). Or enter a public GitHub repository that has `SKILL.md` files.
- With **Tự chọn kỹ năng** (Choose skills automatically), the AI sees the names of your skills and opens one itself when it fits. Most messages cost nothing extra.
- Choose **Không dùng kỹ năng** (No skills) to avoid that, or pick one skill by hand.

Skills are written by other people, so read them before you turn them on. AI Office keeps only the instructions and never downloads or runs bundled scripts.

## Editor

**Soạn thảo** (Editor) works on the folders you granted, much like VS Code, and is built on the same open-source text editor, Monaco.

| Area | What you get |
| --- | --- |
| **Files** | Tree, tabs, drag to move, duplicate, preview for Markdown and SVG, and a trash you can restore from |
| **Code** | Completion, errors, rename and go to definition across files for JavaScript and TypeScript, and for Python, which also gets formatting. Other languages get colours only |
| **Search** | Find and replace in the whole project, with regular expressions |
| **Git** | Stage, commit, amend, undo, stash, branches, merge, pull, push, file history, and help with conflicts |
| **Terminal** | Real terminals. Claude Code, Codex and Antigravity start from its menu |
| **AI** | Edit, explain or review the selection, continue at the cursor, write a commit message, check changes before you commit |

An AI edit is shown as a diff and changes nothing until you accept it. Unsaved text is kept and comes back after a crash.

### Keyboard shortcuts

| Keys | Action | Keys | Action |
| --- | --- | --- | --- |
| `Ctrl+P` | Find a file | `Ctrl+K` | AI: edit the selection |
| `Ctrl+Shift+P` | All commands | `Ctrl+L` | AI: open the chat with the selection |
| `Ctrl+Shift+F` | Search the project | `Alt+\` | AI: continue at the cursor, `Tab` accepts |
| `Ctrl+Shift+H` | Replace in the project | `` Ctrl+` `` | Show or hide the terminal |
| `Ctrl+Shift+G` | Git | `Ctrl+B` | Show or hide the side bar |
| `Ctrl+S` | Save | `Ctrl+Shift+V` | Preview Markdown or SVG |
| `Ctrl+G` | Go to a line | `Shift+Alt+F` | Format the file |
| `Alt+N` | New file | `Alt+W` | Close the tab |

Suggestions while you type are off by default. They need an API key, and every suggestion is a paid call.

## Other screens

| Screen | Use it to |
| --- | --- |
| **Tổng quan** (Overview) | See the state of the backend, AI connections and tasks |
| **Bảng công việc** (Task board) | Plan work and track progress and evidence |
| **Bàn giao agent** (Agent handoff) | Give work to AI tools you open yourself, each in its own Git worktree |
| **Đội agent** (Agent squads) | See the skills, limits and MCP tools of each role, and set models for the task board |
| **Kết nối** (Connections) | Sign in to AI accounts, and enter API keys if you use them |

Models set under **Đội agent** do not apply to the shared chat. Use `/model` there.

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
| An AI is not signed in | Sign in under **Kết nối**. If that fails, run `claude auth login`, `codex login` or `agy` in PowerShell |
| `/model` shows no GPT or Gemini models | Sign in to that CLI, or type the model's name under **Model** beside the memory |
| The folder dialog does not open | Paste the path into the box below the button and click **Cấp quyền** (Grant) |
| "Chưa áp dụng được…" (could not apply) | You have uncommitted changes in the same files. Commit them and apply again |
| A squad's checks "không chạy được trong bản nháp" (cannot run in the draft) | A library or tool is missing there. This is only reported and does not count as a failure |
| Notion pages are not found | In Notion, add your connection to the page: **•••** → connections |
| "đang mở ở chương trình khác" (open in another program) | Close the file in Word, Excel or PowerPoint and try again |
| No notifications | Allow them for AI Office in the browser and in Windows settings |

**Install the CLIs yourself:**

| AI | Command in PowerShell |
| --- | --- |
| Claude | `irm https://claude.ai/install.ps1 \| iex` |
| GPT | `npm install -g @openai/codex` |
| Gemini | `irm https://antigravity.google/cli/install.ps1 \| iex` |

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

[`docs/developer.md`](docs/developer.md) covers MCP, API keys, the event stream and squad governance. [`CLAUDE.md`](CLAUDE.md) has the architecture and coding rules, in Vietnamese.

**Contributing:** open an issue or a pull request on [GitHub](https://github.com/LeNhan18/multi-agent-ide). Run the tests first, and keep `run.bat` in CRLF with its batch half in ASCII.
