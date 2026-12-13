# modelexp 项目约定

## 当前用途

当前流程维护模型、发布方和渠道三张业务表。采集、核验、入库和飞书写回的入口见 [自动化运行指南](docs/automation.md)，建库使用 [SQLite 初始化脚本](sql/schema.sql)。字段和入库规则以以下两份规范为准。

- [模型库设计](docs/spec/model-library.md)
- [Agent 工作流程须知](docs/spec/agent-workflow.md)

对应多维表格是 [AI 模型评测与 Benchmark 管理库](https://dreamsoul.feishu.cn/base/L47LbtaVWabz1qs7pz8c6jYunbb)。历史实现留在 Git 记录里，不作为新流程的依据。

## 文档布局

规范在 `docs/spec/`。导航是 [docs/README.md](docs/README.md)。实现和运行记录等新流程落地后再按日期补。

## 配置与协作

使用现有 `gyd` checkout；推送和部署依据当前用户授权。凭据、真实个人配置、数据库、原始资料和参考集合放仓外；不提交令牌、个人路径或真实目标配置。个人身份和偏好写在仓库根目录的 `USER.md`，该文件已被 Git 忽略。未采用共享数据、模型或产物目录。飞书显式 `--as user`，不切换身份绕过权限；授权使用官方 CLI，不在聊天索取密码或令牌。

先读上一级工作目录的 [AGENTS.md](../AGENTS.md)、本目录 [AGENTS.md](AGENTS.md) 和当前[文档导航](docs/README.md)，再按需要读规范。外部技能正文在工作目录的 [skills](../skills)，来源和指纹在 [skills-lock.json](../skills-lock.json)，不在本仓库内。

## Workspace 采用记录

- 来源 [Workspace 098bd2e](https://github.com/DreamSoul-AI/workspace/tree/098bd2eccf23eb1e6d77a3eec6db51e6bc387daf)。采用范围为Learnings 命名与分发、文档规范配置、长作业检查点与恢复、调研、研究计划与研究结论归档、发布前分支对齐。项目专用流程见本文件。
- 2026-11-21 按[工作环境接入教程](https://dreamsoul.feishu.cn/docx/B7OBd11vfow4xwxvtjJcQ9f6nSd)核对研发入口。共用规则留在上一级 AGENTS.md，本文件保留仓库专有约定。个人配置为根目录 USER.md。
- 2026-11-22 按[工作环境模板文件夹](https://dreamsoul.feishu.cn/drive/folder/LidJfLEoRln9tXdXJVlcO6RHnLg)更新。对照研发模板 [AGENTS.template.md](https://dreamsoul.feishu.cn/file/IhUObKewgoqhZexnAxTcc2Nsnkf) 与空白 [USER.template.md](https://dreamsoul.feishu.cn/file/DyaebLPSvoe64FxVIvUcplMSnwc)。GitHub 仓库当时不可读，未取得新的 commit。上一级 AGENTS.md 补入通用文档规范入口、旧对话重读、共享资源核对、链接补齐、浏览器标签收尾和飞书临时目录。空白模板改为当前身份分组。本文件的英文文档布局和专有流程未改。个人已填内容保留在 USER.md，共享根仍为空。
- 2026-11-23 按同一文件夹里的 [Agent 工作环境模板.zip](https://dreamsoul.feishu.cn/file/L93Ub9kUkoj0HJx7arZcmsxVn5c) 更新。GitHub 上的 workspace 仓库仍无权限，未取 commit。上一级 AGENTS.md 补入资料工作区入口、`.shared/` 符号链接、`.tmp/` 临时目录，以及本地定稿后再同步云端。空白 USER 模板增加资料工作区根目录。本仓库英文文档布局和专有流程未改。USER.md 已填内容保留，资料工作区根目录和共享根仍为空。
- 2026-11-25 按同一文件夹当天 05:22 的研发模板 [AGENTS.template.md](https://dreamsoul.feishu.cn/file/IhUObKewgoqhZexnAxTcc2Nsnkf)、空白 [USER.template.md](https://dreamsoul.feishu.cn/file/DyaebLPSvoe64FxVIvUcplMSnwc) 和 [使用教程](https://dreamsoul.feishu.cn/docx/B7OBd11vfow4xwxvtjJcQ9f6nSd) 更新。GitHub 上的 workspace 仓库仍无权限，未取 commit。上一级 AGENTS.md 补入常规问题直接处理、下一步建议、加粗标点、共享根忽略和技能更新入口。空白模板只改了路径说明。本仓库英文文档布局和专有流程未改。`.gitignore` 增加 `.shared/`。同日按要求把空白模板的路径、留言、日期和会议说明合并进 USER.md。已填的称呼、文档规范、留言板和会议来源保留。随后按 knowledge `404a65c` 更新了 `skills/` 里 13 个有内容差异的 knowledge 技能；5 个仅换行不同，25 个 lark-cli 技能内容一致，均未重写。本地多出的 `ai-work-message/agents/openai.yaml` 保留。
- 2026-11-28 按同一文件夹当天 07:22 的研发模板 [AGENTS.template.md](https://dreamsoul.feishu.cn/file/IhUObKewgoqhZexnAxTcc2Nsnkf)（版本 33，对照 11 月 25 日版本 29）和同刻的 [AGENTS.md](https://dreamsoul.feishu.cn/file/XqtbbO12oofwXqxr2rKcCXVnnGf) 更新。GitHub 上的 workspace 仓库仍无权限，未取 commit。上一级 AGENTS.md 补入资料工作区根规则的读取、新建对话时的项目选择，以及按读者组织文档。空白 USER 模板、使用教程和本仓库英文文档布局、专有流程未改。USER.md 已填内容保留，资料工作区根目录和共享根仍为空。
- 2026-11-28 随后按 knowledge `1ba71932` 安装 `skills/knowledge-update/`，并更新 7 个有内容差异的技能：`codex-conversation-archive`、`document-sync`、`general-search`、`github-summary`、`grok-bot-cli`、`work-summary`、`workspace-update`。其余 knowledge 技能内容与该提交一致，只推进了采用提交，没有重写文件。`ai-work-message/agents/openai.yaml` 仍是本地额外文件。25 个 lark-cli 技能的来源提交仍是 `c5fbf1a`，未改。`codex-conversation-archive` 现在依赖尚未安装的 `codex-conversation-review`。
- 2026-11-28 同日按同一 knowledge `1ba71932` 补装已采用技能缺少的包：`codex-conversation-review`、`work-message`、`paper-intake`。review 的 4 个本地测试通过。未安装仓库里其余未被当前技能引用的包。
- 2026-12-01 按飞书 [Agent 工作环境模板.zip](https://dreamsoul.feishu.cn/file/L93Ub9kUkoj0HJx7arZcmsxVn5c) 对照 11 月 28 日已采用模板。GitHub 上的 workspace 仓库返回 404，未取 commit。研发模板 [AGENTS.template.md](https://dreamsoul.feishu.cn/file/IhUObKewgoqhZexnAxTcc2Nsnkf) 仍是版本 33。上一级 AGENTS.md 只改了创建新对话的规则，并把工作区更新入口改为 workspace-sync。空白 USER 模板新增「输入习惯」，已写入 USER.template.md；USER.md 增加同名空白字段，已填内容保留。本仓库英文文档布局和专有流程未改。
- 2026-12-01 同日按 knowledge `f919b37` 更新已采用技能。`workspace-update` 更名为 `workspace-sync`，`codex-conversation-archive` 更名为 `conversation-archive`，`codex-conversation-review` 更名为 `conversation-review`。有内容差异并已写入的还有 `agent-experiment`、`calendar-meeting-archive`、`code-architecture-analysis`、`cpu-memory-cleanup`、`document-sync`、`general-search`、`github-summary`、`grok-bot-cli`、`knowledge-update`、`literature-search`、`meeting-minutes`、`paper-analysis`、`public-website-deployment`、`python-environment`、`research-plan`、`work-message`、`work-summary`。`paper-intake` 与 `ai-work-message` 正文无变化，只推进了采用提交。`ai-work-message/agents/openai.yaml` 仍是本地额外文件。25 个 lark-cli 技能的来源提交仍是 `c5fbf1a`，未改。未安装本次比较里出现、但当前未采用的新技能。document-sync、conversation-review、conversation-archive 的本地测试通过。
- 2026-12-03 再对照飞书 [Agent 工作环境模板.zip](https://dreamsoul.feishu.cn/file/L93Ub9kUkoj0HJx7arZcmsxVn5c)。已采用的 AGENTS、USER 模板与 12 月 1 日一致，未改本地规则。压缩包里的通用调研规范正文有更新，本工作区仍用飞书文档入口，没有另存本地副本。同日按 knowledge `305a664` 更新 `general-search`、`grok-bot-cli`、`knowledge-update`、`work-message`。其余已采用 knowledge 技能正文无变化，只推进了采用提交。`ai-work-message/agents/openai.yaml` 仍保留。lark-cli 仍是 `c5fbf1a`。未安装 `knowledge-install`、`workspace-install`、`workspace-management` 等新技能。随后清掉工作区根目录的旧更新缓存、登录二维码和落在根上的表格导出。
- 2026-12-03 再次核对飞书 [Agent 工作环境模板.zip](https://dreamsoul.feishu.cn/file/L93Ub9kUkoj0HJx7arZcmsxVn5c)（版本 79）和研发模板（版本 33），沿用当天已采用的规则与空白 USER 模板。按 [Knowledge 88b7d2b](https://github.com/DreamSoul-AI/knowledge/tree/88b7d2b25fbcb304a09e42761ca36efc8f488baf) 更新工作区的 `workspace-sync`，新增飞书与本地路径对照说明。其余 21 个已采用的 Knowledge 技能沿用现有内容并推进来源提交，lark-cli 技能仍沿用 `c5fbf1a`。
- 2026-12-10 本地更新。GitHub 上的 workspace 仓库仍返回 404，未取 commit。飞书 [Agent 工作环境模板.zip](https://dreamsoul.feishu.cn/file/L93Ub9kUkoj0HJx7arZcmsxVn5c) 当前仍是版本 79，与 12 月 3 日已采用的是同一文件；空白 USER 模板与本地 `USER.template.md` 一致。根目录 `AGENTS.md` 继续沿用已采用的研发简化规则。使用教程修订 111（12 月 4 日）重申同一更新流程，没有新增要写入本地规则的条目。按 [Knowledge fb1c5abd](https://github.com/DreamSoul-AI/knowledge/tree/fb1c5abd6b08390ea465c06d03b964cf3499c813) 更新有内容差异的 `conversation-review`、`github-summary`、`knowledge-update`、`meeting-minutes`、`workspace-sync`。其余 17 个已采用 Knowledge 技能正文无变化，采用提交推进到该版本。未按全量清单补装 `brainstorm`、`filescan`、`code-to-figma-workflow` 等新技能。`ai-work-message/agents/openai.yaml` 仍保留。按 [lark-cli 8c3fe096](https://github.com/larksuite/cli/tree/8c3fe096675f7acf8faa8638be10e6527e9ab2e8) 更新 `lark-apps`、`lark-doc`、`lark-wiki`；`lark-doc` 撤下与旧来源一致的 `references/lark-doc-create-workflow.md`。其余 22 个 lark-cli 技能正文无变化。conversation-review 的 4 个本地测试通过，新增脚本可编译。用户目录 `.agents/skills` 里的 lark 副本不在本工作区采用位置，未改。未提交，未向组织仓库分发。
