# 模型调研库自动化运行指南

每轮从 SQLite 渠道表读取全部登记渠道，采集模型线索，再把有来源依据的结果写入本地 SQLite 和飞书。采集配置可以补充官方 API、发布账号、仓库和订阅。扩展渠道时，Agent 依据已有覆盖情况搜索公开网页并核验候选。 [模型库设计](spec/model-library.md) · [Agent 工作流程须知](spec/agent-workflow.md)

```mermaid
flowchart LR
    A[遍历渠道表全部记录] --> B[按入口与可选配置采集]
    B --> C[符合入库规则的模型]
    B --> D[模型线索和新渠道候选]
    D --> E[Agent 核对一手来源]
    C --> F[合并到本地 SQLite]
    E --> F
    F --> G[预览飞书差异]
    G --> H[写回并读取验证]
```

## 首次接入

以下命令在 `modelexp` 仓库根目录用 PowerShell 运行。需要 Python 3.10 或以上版本以及初始化好的 SQLite 文件。访问飞书时，运行账号需要 `lark-cli` 用户登录态和目标 Base 权限。数据库、运行产物和个人采集配置保存在仓库外。请替换下列占位符。 [SQLite 初始化指南](sqlite.md)

```powershell
$db = '<已初始化的 SQLite 文件绝对路径>'
$base = '<目标飞书 Base 链接>'
$config = '<仓库外的采集配置 JSON 路径>'
$runs = '<仓库外的运行产物目录>'
Copy-Item skills/model-research/automation.example.json $config
python scripts/model_research_sync.py --db $db --base $base import --dry-run
```

核对导入数量与差异后，执行 `import` 建立本地渠道表和同步基线。每个 SQLite 文件绑定一套飞书表。配置中的 `channel` 使用渠道表里的名称。首次可先省略 `--config`，只按渠道表扫描。 [飞书导入与写回](sqlite.md#导入和写回飞书)

```powershell
python scripts/model_research_sync.py --db $db --base $base import
python scripts/model_research_automation.py --db $db --output-dir $runs collect
```

## 日常运行

### 采集、入库和写回

`run` 扫描渠道表并合并已达到入库规则的模型。`--config` 可以补充更精确的采集范围。提供 `--base` 时，它还会读取飞书生成差异预览。对已获准自动写回的数据库与 Base，增加 `--publish`。写回复用现有同步基线，跳过有冲突的字段。发现记录身份冲突或本轮批次之外的新增、更新时，保留预览供核对。 [自动化入口](../scripts/model_research_automation.py) · [同步规则](sqlite.md#预览并写回飞书)

```powershell
python scripts/model_research_automation.py --db $db --output-dir $runs run --config $config --base $base
python scripts/model_research_automation.py --db $db --output-dir $runs run --config $config --base $base --publish
```

### Agent 核对模型和新渠道

1. 让 Agent 读取 [model-research Skill](../skills/model-research/SKILL.md)，运行 `collect` 并打开 `collection.json`
2. Agent 核对 `model_leads` 与采集批次中的候选。遇到模型卡信息缺口，按[字段证据复查](../skills/model-research/references/field-evidence.md)读取对应版本的配置、源码片段或制品元数据。用 `channel_target_coverage`、`channel_coverage` 与错误明细核对渠道覆盖。需要扩展时按[渠道扩展与复查](spec/agent-workflow.md#三渠道扩展与复查)处理
3. 将已核验内容按下方格式保存为 `reviewed.json`，确认的新渠道写入 `channels`。用 `run --collection` 重用采集结果并合并核验批次。需要对正式批次先做本地检查时，可以用 `ingest --dry-run`
4. 新渠道入库后可随批次同步飞书，下一轮自动读取其登记链接。有稳定公开 API 或 feed 时，可用个人采集配置补充入口

```powershell
$collection = '<本轮 collection.json 的路径>'
$batch = '<Agent 已核验的 reviewed.json 路径>'
python scripts/model_research_automation.py --db $db --output-dir $runs ingest --batch $batch --dry-run
python scripts/model_research_automation.py --db $db --output-dir $runs run --collection $collection --batch $batch --base $base
```

`ingest` 去掉 `--dry-run` 后可以单独提交 SQLite 事务。`run --collection` 也可以用于恢复同一轮，避免重复访问已成功采集的渠道。 [批次入库脚本](../scripts/research_ingest.py)

### 定时运行

在 Windows 任务计划程序中，可将上面的 `run` 命令设为定时动作。**程序**填写实际 `python.exe` 路径，**起始于**填写仓库根目录，**参数**填写脚本路径和选项。使用已登录飞书的 Windows 用户，设置“请勿启动新实例”以避免重叠运行。先核对一次任务的 `summary.json` 和 `sync-preview.json`，再根据授权开启 `--publish`。定时运行 Python 会采集已登记的渠道。需要扩展渠道时，由能访问网页的 Agent 执行上一节的搜索与核验步骤。

## 渠道配置

脚本逐条扫描渠道表。登记入口是 Hugging Face 总目录时，会通过公共模型列表查找各发布方的近期模型。其他渠道默认请求登记页面或 feed，提取当前页面可见的模型、发布或评测链接。网页入口检查 `robots.txt`，遇到公开 HTTPS 跳转时也核对目标站点的规则，并在 `sources` 中记录成功读取的地址。发现的链接作为待核线索，发布时间由 Agent 进一步确认。`channel_lead_limit` 可调整每个登记入口保留的线索数，默认 15 条。 [Hugging Face API](https://huggingface.co/docs/hub/en/api) · [robots.txt 协议](https://www.rfc-editor.org/rfc/rfc9309.html)

| 配置项 | 采集行为 |
| --- | --- |
| `huggingface` | 指定 `author`。默认按 `createdAt` 取新增仓库，设 `sort` 为 `lastModified` 可跟踪近期更新。核实发布方并启用 `accept_native` 后，脚本可生成原生模型候选，并核对当前 revision 的发布标签。只有模型卡摘要的新增候选先留在采集结果中，交给 Agent 补齐证据 |
| `github_releases` | 指定 `repo`，格式为 `owner/repo`。公开正式 Release 作为线索，待核对标签是否代表模型版本 |
| `arxiv` | 指定 `query`，从论文 API 获取线索，供 Agent 查找模型发布入口 |
| `rss` | 指定公开 HTTPS feed 的 `url`。支持 RSS 2.0 和 Atom，可以用 `keywords` 按标题和摘要筛选。订阅项保留为线索 |

示例额外配置 Qwen、GitHub Releases 和 arXiv RSS。ModelScope、Artificial Analysis、OpenCompass 等其它渠道随渠道表扫描。`lookback_days` 限制有日期的 API 或 feed 条目，每源 `limit` 限制专用采集器的单轮结果。登记入口的 `has_more` 表示当前上限之外还有线索。旧配置中的 `discovery` 现已停用，脚本会提示并继续扫描已有渠道。 [配置示例](../skills/model-research/automation.example.json) · [模型卡元数据](https://huggingface.co/docs/hub/main/model-cards) · [GitHub Releases](https://docs.github.com/en/rest/releases/releases#list-releases) · [arXiv API](https://info.arxiv.org/help/api/user-manual.html)

## 复查在库空值

`audit-gaps` 只读 SQLite。它统计全表空值，并输出一批带名称、版本、发布入口、渠道和已有备注的候选到 `model-gaps.json`。`--field` 只限定候选队列，字段统计仍覆盖全表。

```powershell
python scripts/model_research_automation.py --db $db --output-dir $runs audit-gaps --field 输入 --limit 30
```

候选包括需要复查的空值。简介等允许空白的字段不计入。用 `--field 限制或缺失` 可单独复查仍有备注的记录。核验时沿同版本证据追查实际原因，补值后重新统计并核对该批记录。 [字段证据复查](../skills/model-research/references/field-evidence.md)

## 核验批次格式

以下为结构示例。模型和渠道须保留可核对的 `source_url`。`publisher` 可以是已入库的名称，也可以是含正式名称和可选官网链接的对象。`parents` 每项使用模型的实际名称和版本。模型可选字段使用 SQLite 列名，多选字段传 JSON 数组。 [SQLite 字段定义](../sql/schema.sql)

`weight_bits` 使用正数数组，例如 `[2.5, 3, 8]`。已核验的 `precisions` 全部对应同一档位时，入库会补齐缺少的位宽。来源确认当前记录另有档位时，核验批次填写该记录确认过的全部档位，以便保留已有选项并补入新值。 [精度与位宽规则](spec/agent-workflow.md#二精度与位宽)

```json
{
  "channels": [
    {
      "name": "Example Model Releases",
      "url": "https://example.org/models",
      "source_url": "https://example.org/models",
      "channel_types": ["官方"],
      "collection_targets": ["原生模型"]
    }
  ],
  "models": [
    {
      "name": "Example-Model",
      "version": "default",
      "publisher": {"name": "Example Research", "url": "https://example.org"},
      "channel": "Example Model Releases",
      "source_url": "https://example.org/models/example-model",
      "url": "https://example.org/models/example-model",
      "input_modalities": ["文本"]
    }
  ]
}
```

## 日志与补跑

| 产物 | 核对内容 |
| --- | --- |
| `summary.json` | 时间、状态、渠道扫描计数、来源错误和待处理线索数 |
| `collection.json` | 结构化批次、模型线索、按采集对象汇总的 `channel_target_coverage`，以及逐条登记渠道的 `channel_coverage` |
| `reviewed-batch.json` | 本轮核验批次，供追溯和重跑 |
| `ingestion.json` | 新增、补全、关联数和未覆盖的冲突或上游缺失 |
| `sync-preview.json`、`sync-result.json` | 飞书写回计划及回读验证结果 |

- 单个来源异常或模型采集达到上限时，命令退出码为 `1`，成功来源仍可入库和写回。`summary.json` 分别记录 SQLite 提交情况和飞书状态
- `channel_coverage` 中，`scanned` 表示其采集入口成功读取，`partial` 表示部分采集入口失败，`failed` 表示没有成功读取入口。读取成功且没有线索时，线索数显示为 `0`。遇到入口变更或访问限制时，错误明细会保留渠道名称和链接
- 遇到 HTTP `429` 时，按服务方提示等候后补跑，必要时降低频率。证书校验失败时检查本机信任链，Windows 上脚本可以用系统 `curl.exe` 校验证书并重新请求
- 飞书写回中断时，用原 `collection.json` 和核验批次重新预览，脚本会匹配已经写入的数据。待核上游入库后，也可重跑原批次补关联
- 字段有冲突时，根据 `ingestion.json` 和 `sync-preview.json` 核对来源和飞书现值

流程优先级来自 12 月 3 日研发会议 `04:19–08:27`。Benchmark 和其他主题等对应表结构明确后再扩展。 [会议妙记](https://dreamsoul.feishu.cn/minutes/obcnlo28mwyy49on4v7wp897)
