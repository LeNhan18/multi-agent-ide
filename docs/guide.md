# User guide

How to use each part of AI Office. To install it, see the [README](../README.md). The interface is in Vietnamese, so each label is given with its meaning.

- [Find your way](#find-your-way)
- [Shared chat](#shared-chat): [Send messages and files](#send-messages-and-files) · [Work in several steps](#work-in-several-steps) · [Web, browser, apps and media](#web-browser-apps-and-media) · [Business work](#business-work) · [Conversations and settings](#conversations-and-settings) · [Slash commands](#slash-commands)
- [Folders and permissions](#folders-and-permissions)
- [Review and apply changes](#review-and-apply-changes)
- [Word, Excel, PowerPoint, PDF and Notion](#word-excel-powerpoint-pdf-and-notion)
- [Squads](#squads)
- [Agent network](#agent-network)
- [Memory](#memory)
- [Skills](#skills)
- [Editor](#editor)
- [Other screens](#other-screens)

Screenshots use sample data on a Linux computer. On Windows your paths look like `E:\projects`.

## Find your way

![The overview, with the menu on the left](images/tong-quan.png)

The menu on the left opens every screen. **Tổng quan** (Overview) is where you start: type what you want and press Enter to begin a new chat, or go on with a recent chat or project. **Chờ duyệt** (To review) marks a chat with changes waiting for you. It also shows the tokens each AI used, and tells you when there is a newer AI Office: **Cập nhật** (Update) fetches it, then close and open the app. To sign in or out of an AI, open **Kết nối** (Connections):

![Signing in to Claude, Gemini and Codex](images/dang-nhap.png)

## Shared chat

![The shared chat with its parts numbered](images/chat.png)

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

8 and 9 are in the **Bảng điều khiển** (Control panel). It is closed at first; open it with its button on the left. AI Office remembers whether you keep it open.

### Send messages and files

**Choose who answers.** The buttons above the text box turn Claude, GPT and Gemini on or off for the next message. If you pick several, each answers on its own. The arrow on a button chooses that AI's model.

**Let the app choose the AI.** **Tự chọn** (Choose for me) above the text box picks the AI and its model for each message: a fast model for easy questions, a strong one for hard work. It keeps a running talk with the same AI, spreads work over your plans and avoids an AI that has just hit its limit. The reason stands under your message. The rules run on your computer and cost no extra run. They go by words and length, so they can misjudge; click an AI to choose it yourself.

**Send.** Enter sends, Shift+Enter starts a new line, and ↑ in an empty box brings back your last message. Text that you did not send stays with its chat, also after a restart. The round **↓** button goes back to the newest message. **Dừng** (Stop) interrupts a reply.

**Attach files or images** with **+**, by dropping them on the page, or with Ctrl+V. A message takes up to 10 files of 25 MB each. Text, Word, Excel, PowerPoint and PDF files are read as text.

**Point to a file.** Type `@` and choose a file or folder of the open project, for example `@src/refund.js`. Add lines with `@src/refund.js:10-20`. Its contents go with your message.

**While an AI is answering** you see its reply as it writes (Claude shows it word by word, GPT in whole messages). You can type the next message already: it waits and goes out when the reply is done.

**Be understood.** Type a few words and choose **Viết rõ yêu cầu giúp tôi** (Write it out for me) in the **+** menu: an AI writes them out as a full request, with its guesses in square brackets, for you to correct and send. This costs one short run. When an AI needs a decision from you, its answers appear as buttons.

**Speak and listen.** The microphone in the text box types what you say, in browsers that offer it; the browser sends the sound to its maker's service. **Đọc** (Read aloud) under a reply uses the voices installed on your computer.

### Work in several steps

**Plan first.** Under **Cách làm** (How to work), choose **Lập kế hoạch trước** (Plan first), or type `/plan`. The AI only reads and replies with a plan. Change it by replying, then click **Làm theo kế hoạch này** (Follow this plan).

**Let it finish by itself.** Tick **Tự làm tới khi xong** (Go on until done) in the side panel. When an AI that edits files names a next step, the app sends it on, at most four times. It stops when something waits for you, when the AI asks a question, or when a round changes nothing. After code changes the app also offers to run the project's tests (`pytest` or `npm test`), at no token cost until you allow it.

**Pick up where the work stopped.** For work of several steps the AIs keep a **Sổ công việc** (Work log) beside the chat: the goal, the plan and its progress, your rules, decisions with their reasons, files made, recent tool results and the next action. Every AI reads it in every message, so you can switch AI or come back days later. You can tick steps, add rules and remove entries. **Làm tiếp** (Go on) above the text box starts the next action.

**Have several agents share the work.** Choose **Chia việc cho nhiều agent** (Divide the work) in the **+** menu. A lead reads the project and divides your request into two to six parts made for it, such as Frontend, Backend, API calls, Database and Tests. Up to three agents work at once, spread over the AIs you turned on, each on its own copy of the draft. The app joins the copies, and one AI checks that the parts fit and answers you. You see every agent's progress in the chat, and the whole team in the agent network. With **Tự chia việc lớn cho nhiều agent** (Divide large work by itself, on by default) the app does this for large work in a project the AIs may edit. A team costs several times the tokens of one AI.

In the fixed squads the same option gives the role that makes the work, such as the programmer, **branches**: up to three assistants, for example Frontend and Backend, who work at the same time. The programmer then joins their work, and the reviewer checks it as usual.

![A squad at work: the programmer has a Frontend and a Backend assistant](images/chia-viec.png)

**Go back.** Under each of your messages, **Quay lại trước tin này** (Go back to before this message) removes that message and everything after it, returns the draft to how it was, and puts your text back in the box. Changes you have already applied stay in the project; undo those with Git.

**Keep going at a limit.** When one AI has used up its allowance, buttons under the error let another one take over, without asking again. Tick **Tự chuyển AI khi hết lượt** (Switch AI at a limit) in the memory panel to have that happen by itself, also for scheduled work. The other AI then receives the conversation.

**See how an answer came about.** While an AI works you see its steps: files read and changed, commands, tools and the time. Afterwards they fold into a line under the answer, with the tokens it cost. **Nhật ký bàn giao** (Handover log) in the work log lists which AI took over from which, when and why.

### Web, browser, apps and media

**Search the web.** Turn on **Tìm trên web** (Search the web) in the **+** menu and the AIs may look things up, and are told to give the link and date of each fact. With a project open, Claude can search but not open whole pages, so that a web page cannot trick it into sending your files. Gemini searches with its own tools and opens pages only if you allow `read_url` in its settings. Check important figures at their source.

**Let an AI use a browser.** Turn on **Dùng trình duyệt** (Use a browser) in the **+** menu for a message such as *"Compare the price of this chair in three shops"* or *"Fill in the quote form on this page"*. The page opens in a panel beside the chat, live, and a red ring shows where the AI presses. You can press, scroll and type in it too, for example to sign in. It is an Edge or Chrome with its own sign-ins, apart from your everyday browser. **Mở cửa sổ riêng** (Open the window) shows the real window, which you need for choosing files and for drop-down lists. Before it presses a button that sends, buys, deletes or agrees, the chat shows the button and everything filled in, and waits for **Cho phép** (Allow). It cannot type passwords, codes or card numbers, choose files to upload, or open AI Office itself: sign in yourself in the panel when needed. Every page it reads costs tokens, so turn it off when the work is done.

![The page an AI is using, live beside the chat](images/trinh-duyet.png)

**Work inside a desktop app (preview).** With [Freefall](https://github.com/walidboulanouar/freefall) installed, an AI can click and type in one app, for example *"Use Freefall in Calculator to work out 125 × 48"*. AI Office asks before every task. The README explains [how to set it up and use it](../README.md#freefall-let-an-ai-use-a-desktop-app).

**Edit video and sound.** Attach a clip or open a project that holds some, then ask for example *"Cut 0:05 to 0:20, make it vertical and burn in the subtitles"*. The AIs can cut, join, crop, shrink and convert, change the speed, take out the sound, and make a GIF or a still. FFmpeg comes with the app, and the original stays as it is.

### Business work

**Start from a ready-made task.** **Mẫu việc theo ngành** in the **+** menu, or `/samples`, opens **Mẫu việc** (Task templates): 29 tasks in eight fields, such as a cash-flow forecast, a sales analysis, a campaign plan or a contract review. Fill in a few boxes and the full request is written for you to check and send. **Lưu làm mẫu** (Save as template) under one of your messages keeps it for next time, in this browser.

<img src="images/mau-viec.png" alt="Task templates by field" width="560">

**Tell the AIs about your business once.** **Hồ sơ doanh nghiệp** (Company profile) in the memory panel, or `/company`, holds your products, customers, tone of voice and number conventions. Every AI reads it in every conversation.

<img src="images/ho-so.png" alt="The company profile" width="560">

**Have work repeat.** **Việc định kỳ** (Scheduled work) in the memory panel, or `/schedule`, sends a message on the days and time you choose, for example a news summary every weekday at 8:00. It runs only while AI Office is open. A time missed while it was closed is made up once.

<img src="images/lich.png" alt="Work that repeats on weekdays at 8:00" width="560">

**Ask across all your documents.** With a project open, the AIs can search the text of every Word, Excel, PowerPoint, PDF, CSV, Markdown and text file in it at once, and name the file and section they used. Accents do not matter. The index stays on your computer in `~/.ai-office/library.db`.

**See figures as charts.** When an answer compares numbers, the AI can draw a column, bar or line chart in the chat, with a table of the values. Every table has **Chép bảng** (Copy table), which pastes into Excel, and **Lưu CSV** (Save CSV).

### Conversations and settings

**Conversations.** Double-click a conversation's name to rename it. The search box looks in titles and messages, with or without accents. `/export` saves the conversation as a Markdown file. **⋯** under a reply has **Tải Word**, **Tải PDF** and **Đọc thành tiếng** (Read aloud). The two files hold just that reply, charts and tables included, and `/pdf` prints the whole conversation. You can also ask for a file, for example “write the quotation and give me a Word file”: Word, PDF, Excel, PowerPoint, CSV, Markdown, text and HTML files then appear under the reply, without a project being open. Older messages in a long conversation are folded into a summary, and a note tells you when that happens.

**Compare answers.** When several AIs answered, click one under **So sánh và chốt một câu trả lời** (Compare and settle) and it weighs the answers and gives one.

**Spend fewer tokens.** **Mức chi token** (Token level) in the side panel is set to **Tiết kiệm nhất** (Thriftiest): short thinking, less old history, and squads that skip one run. Choose **Cân bằng** (Balanced) or **Kỹ nhất** (Deepest) for hard work. Sending a message to one AI instead of three costs a third.

**Notifications.** Click **Báo khi AI làm xong** (Tell me when the AIs finish) at the bottom of the menu to be told when a reply is ready while you are in another window.

**Install it as an app.** Edge and Chrome paint the title bar of an ordinary window in a colour of their own. Installed as an app, AI Office gets a title bar in its own colour. The first time `run.bat` opens AI Office it offers this: wait until **Cài đặt** (Install) becomes active, click it and confirm. Later, use **Cài thành ứng dụng** (Install as an app) at the bottom of the menu. From then on `run.bat` opens the app. To hide the bar altogether, click the small arrow beside the minimise button once.

### Slash commands

Type `/` in the text box. Keep typing to filter, move with the arrow keys and press Enter to choose.

![The list of commands after typing /](images/lenh.png)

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

<img src="images/thu-muc.png" alt="Granting a folder, choosing a project and a permission" width="560">

The numbers in the picture: **1** grant a folder, **2** choose a project, **3** choose what the AIs may do, **4** open it.

1. Type `/folder` and click **Cấp quyền thư mục…** (Grant a folder). You can also paste a path such as `E:\projects`.
2. Choose a project from the list. Next time, `/project` is enough.
3. Choose a permission:

| Permission | What the AIs can do |
| --- | --- |
| **Chỉ đọc** (Read only) | Read files to answer you |
| **Sửa tệp** (Edit files) | Edit a draft that waits for your review |
| **Sửa tệp và chạy lệnh** (Edit and run commands) | The same, and ask to run commands from a list you write, such as `pytest -q` |

With permission to edit, an AI that needs another command, for example to test its work, asks for it. The chat shows the exact command, and **Chạy** (Run) runs it in the draft and lets the AI go on with the output. **Luôn cho phép** (Always allow) adds it to your list. Commands run with your own rights on this computer, so allow only what you understand. Nothing runs that is neither on the list nor allowed by you.

![A command waiting for permission, and two changed files waiting for review](images/cho-duyet.png)

The third permission has a second list, **Lệnh tự kiểm tra** (Check commands). AI Office runs these by itself after an AI or a squad changes files. If one fails, the AI sees the output and must fix its work, at most twice for a direct reply.

**Project rules.** If the project has an `AGENTS.md` (or `CLAUDE.md`, `GEMINI.md`, `.cursorrules`), all three AIs follow it. Type `/rules` to have one written.

Folders that hold sign-ins or settings, such as `.ssh` and `AppData`, cannot be granted.

## Review and apply changes

The AIs always edit a **draft**, never your folder. When a draft is ready, the chat lists the changed files with their added and removed lines. Click one, or **Duyệt** (Review), to see both versions side by side with colours, like in a code editor. You can also type corrections into the new version; they are saved to the draft.

![Reviewing a draft file by file](images/duyet.png)

| Do this | What happens |
| --- | --- |
| **↶ Hoàn tác** (Undo) beside a change | Takes back that change only; `Ctrl+Z` brings it back. Everything else stays |
| **↶** on a file in the list, twice | Takes back all of that file |
| `F7`, `Shift+F7`, or the arrows | Next and previous change, across files. `↑` `↓` in the list move between files |
| Untick a file | Leaves that file in the draft for later |
| **Áp dụng** (Apply) or `Ctrl+Enter` | Puts the ticked files into your project |
| **⋯** | One or two columns, **Nhờ AI sửa tiếp** (Ask for more work on the same draft), **Bỏ mọi thay đổi** (Discard the whole draft) |

A new or deleted file opens as plain code with a green or red line beside it.

If you and the AI changed the same part of a file, you choose which version to keep, file by file.

**In a Git project**

- The draft starts from your latest commit. Commit first, or the AIs will not see your unfinished edits.
- Applying creates a merge commit on the current branch. AI Office never pushes by itself.
- `node_modules` and `.venv` are not in the draft, so some commands may not run there because libraries are missing.
- Applying waits while a merge or rebase is in progress.

**In an ordinary folder**

- The draft is a copy, so very large folders (over 500 MB) are refused. Use Git for those.
- Files that get overwritten are kept in the [trash](../README.md#your-data).

## Word, Excel, PowerPoint, PDF and Notion

<img src="images/cong-cu.png" alt="The tools the AIs can use" width="560">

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

1. In the chat, click **Word, Excel, Notion…** on the left or type `/tools`.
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

**Mạng agent** (Agent network) shows a real run, live or afterwards. While an AI works, the chat shows **Xem agent** (See the agents) above the text box. It opens this page, and **Quay lại chat** leads back.

![The agent network while the software engineering squad works](images/mang-agent.png)

- **Large cards** are the agents, with the AI behind each role and its state.
- **Small nodes** are real things the run touched. A dot is a file that was read, a ringed dot a file that was edited, a square a command, and a diamond a search.
- **Lines from a small node** lead to every agent that used it. Point at the node to see who did what.
- **A thick line between two cards** is a handoff. Work that was sent back turns red.

Click an agent to read its task, its steps and its result. Drag the timeline to replay the run. **Lượt làm việc** (Run) opens earlier runs; the last 60 are kept.

## Memory

**Bộ nhớ chung** (Shared memory) is read by all three AIs in every conversation.

- Add an entry yourself, or say *"remember that…"*. The reply lists every entry an AI added, changed or removed.
- **Pin** what must always apply, such as how you like answers. Up to 30 entries can be pinned.
- While the entries are short in all (under 6,000 characters), every message carries them all. Above that it carries the pinned ones, the 10 newest and those that match your question.

Do not store passwords or keys in it. The README explains [the five parts of the memory and where each is stored](../README.md#memory).

The Claude and Codex CLIs can use the same memory outside AI Office. See the [developer guide](developer.md#shared-chat).

## Skills

A **skill** is a set of instructions for one kind of work, such as writing ads or reviewing code.

<img src="images/ky-nang.png" alt="Skill packs by field" width="560">

- Type `/skills` and install a pack for your field with **Tải gói** (Get the pack): finance, marketing, sales, legal, data, people and operations, product, programming, web and Python, building AI, supply chain, or startups. The last four come from [ECC](https://github.com/affaan-m/ecc) (MIT). The README [lists every skill](../README.md#skills). Or enter a public GitHub repository that has `SKILL.md` files.
- With **Tự chọn kỹ năng** (Choose skills automatically), the AI sees the names of your skills and opens one itself when it fits. Most messages cost nothing extra.
- Choose **Không dùng kỹ năng** (No skills) to avoid that, or pick one skill by hand.

Skills are written by other people, so read them before you turn them on. AI Office keeps only the instructions and never downloads or runs bundled scripts.

## Editor

![The editor with a project open and the chat beside the code](images/soan-thao.png)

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
| **Tổng quan** (Overview) | Start something new, go on with recent chats and projects, and get updates |
| **Bảng công việc** (Task board) | Plan work and track progress and evidence |
| **Bàn giao agent** (Agent handoff) | Give work to AI tools you open yourself, each in its own Git worktree |
| **Đội agent** (Agent squads) | See the skills, limits and MCP tools of each role, and set models for the task board |
| **Kết nối** (Connections) | Sign in to AI accounts, and enter API keys if you use them |

Models set under **Đội agent** do not apply to the shared chat. Use `/model` there.
