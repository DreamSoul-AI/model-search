# 本地 SQLite 数据库使用指南

本地库用于保存模型调研记录，并可与飞书多维表格同步。字段和填写规则沿用 [模型库设计](spec/model-library.md) 与 [Agent 工作流程须知](spec/agent-workflow.md)。

## 初始化数据库

1. 在 Navicat 中创建 SQLite 3 连接，数据库文件命名为 `model-research.db`，保存在 Git 仓库外。工作空间内与 `modelexp` 并排的数据目录可以存放这个文件。
2. 打开 SQLite 连接，右键该数据库，选择「运行 SQL 文件」（Execute SQL File）。选中仓库内的 [建表脚本](../sql/schema.sql)，编码选 UTF-8，并取消勾选「遇到错误时继续」。[Navicat Windows 手册](https://www.navicat.com/manual/pdf_manual/en/navicat/win_manual/navicat_en.pdf#page=167)
3. 执行后刷新「表」。初次运行会看到三张业务表 `publishers`、`channels`、`models`，以及两张关联表 `model_channels`、`model_parents`。初始表内没有记录。重复运行建表脚本会保留已有记录，后续表结构变更需单独执行迁移。

## 数据与关联

| SQLite 表 | 内容 |
| --- | --- |
| `publishers` | 发布方，名称唯一。`accounts` 保存渠道账号，每行 `渠道｜账号主页` |
| `channels` | 渠道，名称唯一 |
| `models` | 模型，以发布方和名称去重，名称比较不分大小写。`url` 可有多行，一行一个仓库地址 |
| `model_channels` | 每行对应一个模型和一个来源渠道 |
| `model_parents` | 每行对应一个模型和一个直接上游模型 |

无值的选填字段使用 SQL `NULL`。输入、输出、运行框架、精度、任务类型、渠道性质和采集对象等多选字段以 JSON 数组文本保存，例如 `["文本", "图像"]`。写入记录时，按现有词表核对选项。模型名称照仓库名填写。下载量和收藏数在合并时取较大值。

`models.weight_bits` 对应飞书多选「位宽」，单位为 bit，以正数 JSON 数组保存，如 `[2.5,3,8]`。`models.published_at` 对应飞书日期「发布时间」，以 `YYYY-MM-DD` 文本保存；`models.downloads`、`models.likes` 对应飞书数字「下载量」「收藏数」，以非负整数保存（无数据时为 `NULL`，`0` 表示有效计数）。旧库在首次正式入库、导入或写回时自动补齐缺失列并将原整数位宽 `4` 转成 `[4]`。预览可直接读取旧库。 [精度与位宽](spec/agent-workflow.md#二精度与位宽)

## 验证和程序入口

在 Navicat 的 SQLite 查询窗口执行以下命令。第一条查询显示上文的五张模型库表，首次正式导入或写回后还会看到记录同步基线的 `feishu_sync_state`。第二条查询在外键一致时返回空结果。

```sql
SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name;
PRAGMA foreign_key_check;
```

Agent 可以用 Python 标准库 `sqlite3` 连接实际的数据库文件，并用 `Connection.executescript()` 执行 [建表脚本](../sql/schema.sql)。每次建立写入连接后，在开启事务前执行 `PRAGMA foreign_keys = ON`，让 SQLite 校验关联记录是否存在。[SQLite 外键文档](https://www.sqlite.org/foreignkeys.html#fk_enable)

## 导入和写回飞书

在 `modelexp` 仓库根目录运行以下命令。需要 Python 3.10 或以上版本、已初始化的 SQLite 文件，以及已登录的 `lark-cli` 用户身份。默认读取 Base 内与设计同名的三张业务表。将文件路径和 Base 链接替换为实际值。[同步命令](../scripts/model_research_sync.py) · [Agent Skill](../skills/model-research/SKILL.md)

### 从飞书导入

`--dry-run` 在内存副本中验证导入，显示每张表预计新增的记录数量及已有记录差异。

```powershell
$db = '<SQLite 文件路径>'
$base = '<飞书 Base 链接>'
python scripts/model_research_sync.py --db $db --base $base import --dry-run
```

正式导入时运行同一条命令并省略 `--dry-run`。它会补充本地缺少的记录，按照飞书记录 ID 解析发布方、渠道和主模型关系，并保存同步基线。本地已有的同键记录保留，差异列在 `different_records`。单个数据库应绑定同一套飞书表。

### 预览并写回飞书

`preview` 只读两端，显示新增、更新、冲突及计划值 `plan`。匹配优先使用已关联的飞书记录 ID 和业务主键。已跟踪的字段只有在飞书值仍等于原基线时才会用本地值更新。新匹配的记录可补飞书空字段。两端对同一字段给出不同修改时，该字段会进入 `conflicts`。业务主键变动或已关联记录被删除时，预览会给出 `blocked` 项，需先人工核对。

```powershell
python scripts/model_research_sync.py --db $db --base $base preview
```

确认变更和写入范围后，用该次输出的 `plan` 值执行写回。写回会新建或更新记录，使用重新读取的结果验证写入。

```powershell
python scripts/model_research_sync.py --db $db --base $base push --plan '<预览输出的 plan 值>'
```

由于飞书分批接收变更，发生中断时可能已有部分记录成功。重新预览会匹配已写入的记录，此时按新计划处理剩余差异。飞书协作方在写回期间也能编辑，涉及同一批记录时宜约定一个写入窗口。

## 查看模型家族

本机页面按根模型列出有后代的家族。点开一行看到直接变体，再点看到下一层。页面只读 SQLite，不写入，也不改飞书。

```powershell
python scripts/family_tree.py --db $db
```

浏览器打开命令打印的地址。命令运行期间库或页面文件有更新时，直接刷新浏览器即可看到新内容。文件和 `modelexp` 放在同一层的 `modelexp-data\model-research.db` 时，可以省略 `--db`。
