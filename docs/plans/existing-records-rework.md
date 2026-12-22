# 存量记录调整计划

状态：**已执行**（2026-12-18）。当天又补了一轮渠道，并拆出发布方 `Wan`。补完后 SQLite 与飞书的同步预览是新增 0、更新 0、冲突 0、阻塞 0。备份在仓库外的 `modelexp-data/backup-20261218/model-research.db`，渠道补齐前的库在仓库 `.tmp/existing-channel-fill/before.db`。

日常流程改成按官网和渠道账号认发布方、每个新模型查遍托管渠道之后，库里已有的记录要按新规则重整一次。本文只管这一次性的调整。日常怎么做见 [自动化运行指南](../automation.md) 和 [Agent 工作流程须知](../spec/agent-workflow.md#三发布方识别)。

## 执行结果

2026-12-18 按本文做完。调整前是 1280 个发布方、4092 条模型；调整后是 1250 个发布方、4063 条模型。同一发布方下没有不分大小写的同名模型，外键检查为空。飞书已删除「版本」字段，发布方表已有「渠道账号」。

- **发布方**：有账号或官网对得上的合并了 30 组。`Qwen` 并入 `Alibaba Cloud`，`deepseek-ai` 并入 `DeepSeek`，`mistralai` 并入 `Mistral AI`，`google` 并入 `Google DeepMind`。名字相近的两对当时没有合并：`FreedomAI` / `FreedomAISVR`，`Ansu` / `ansulev`。`Alibaba Cloud` 的渠道账号里同时有 `huggingface.co/Qwen` 和 `huggingface.co/Wan-AI`。这三件事的核对结果见[渠道补齐](#渠道补齐)。
- **模型**：182 条名称改成了仓库名。同一发布方、同一仓库名的合并了 29 组。61 处字段不一致保留了原记录的值，没有用后读到的值覆盖。
- **渠道**：主体模型按 Hugging Face 上的同一个账号名，到 ModelScope 打开同名仓库。页面能打开、且组织页没有标明 mirror 的，补进「链接」和「渠道」。现在 375 条模型有 ModelScope 地址，只关联 1 个渠道的模型从 4001 条降到 3638 条。`Qwen4-35B-A3B` 同时有 Hugging Face 和 ModelScope 两行链接。
- **没有补上的**：241 条主体模型仍只有 Hugging Face。其中 217 条在同一账号名下打开不到页面，例如 `meta-llama/Meta-Llama-3.1-8B` 在 ModelScope 不存在；`LLM-Research` 上有同名仓库，但组织页没有指向已登记的 Meta 账号或官网，所以没有并进来。另外 24 条能打开，但组织页写明是 mirror（`microsoft`、`black-forest-labs`、`stabilityai`、`mixedbread-ai`、`osunlp`），别人转存的不并进原记录，这 24 条链接已从库里去掉。非主体模型和其他渠道这一轮没有补。

## 为什么要调整

2026-12-18 查本地 SQLite 的情况：

- **模型渠道不全**：4092 条模型里，4001 条只关联了 1 个渠道，4079 条链接在 `huggingface.co`。例如 `Qwen4-35B-A3B` 只有 Hugging Face 渠道，ModelScope 上的 11 个 Qwen4 GGUF 记在其他发布方名下
- **发布方重复**：旧流程只按名称逐字比对，同一家在不同渠道的叫法会各占一行。已看到的例子有 `Qwen` 与 `Alibaba Cloud`、`DeepSeek` 与 `deepseek-ai`、`Mistral AI` 与 `mistralai`、`Google DeepMind` 与 `google`
- **官网缺失**：1280 个发布方里 911 个没有链接，有链接的也混着渠道账号主页
- **版本号把同一模型拆成多行**：版本列里 3511 条是 commit 编号，569 条是 `default`，只有 12 条是 `2.5`、`v2` 这类版本号，而且基本和名字里的重复。commit 随仓库每次改动而变，各平台也各自生成，同一发布方、同一名称却占多行的有 20 组，例如 `agentionai/Qwen4-35B-A3B-AP-GGUF` 在 Hugging Face 和 ModelScope 各一行、`Mistral-7B-Instruct-v0.2` 同一个仓库两行
- **名称写法不统一**：182 条记录的名称和链接里的仓库名对不上，多是写成了展示名，例如 `Llama 3.1 8B`（仓库名 `Meta-Llama-3.1-8B`）、`Gemma 3 27B IT`（仓库名 `gemma-3-27b-it`）。改成按「发布方 + 名称」认模型后，这些会对不上

## 一、表结构改动

SQLite 和飞书多维表格同时改，改完两边字段保持一致。其他字段不动。

| 表 | 改动 |
| --- | --- |
| 发布方 | 新增「渠道账号」，多行文本，每行 `渠道｜账号主页` |
| 模型 | 「链接」改成可写多行，每行一个托管渠道上的仓库地址，与「渠道」对应 |
| 模型 | 「下载量」「收藏数」口径改为各渠道取最大值，字段类型不变 |
| 模型 | 删除「版本」。唯一约束从「名称 + 版本」改为「发布方 + 名称」，名称比较不分大小写 |

一起要改的还有：[SQLite 建库脚本](../../sql/schema.sql)、[SQLite 使用指南](../sqlite.md)、批次入库脚本（按账号和官网找发布方，按「发布方 + 名称」找模型，`url` 和 `channels` 接受数组）、飞书同步脚本（记录匹配改用「发布方 + 名称」）。

删版本列要在第三步合并完重复记录之后做，否则新的唯一约束建不起来。

## 二、发布方合并

1. **导出备份**：导出飞书三张表和 SQLite 文件，记下每个发布方的库内模型数
2. **拆出账号主页**：「链接」里是 Hugging Face、ModelScope、GitHub 等渠道账号主页的，移到「渠道账号」，「链接」留空待补官网
3. **按官网分组**：官网规范化后（忽略 `http`/`https`、`www.`、末尾斜杠和大小写）相同的发布方归为一组
4. **列出待确认的相似名称**：名称相近但官网对不上或缺官网的，列成清单给人确认，例如上面四组。确认前不合并
5. **合并**：每组保留一行，名称按[官网与账号的填写](../spec/agent-workflow.md#二官网与账号的填写)取，其他行的账号并入「渠道账号」，模型的「发布方」改指保留行，粉丝数取最大值
6. **核对**：合并后各组的模型数之和与合并前一致，被并掉的发布方行已删除

## 三、统一名称并合并重复模型

发布方合并完再做这一步，因为认模型要用合并后的发布方。

1. **名称改成仓库名**：链接在 Hugging Face 或 ModelScope 上的，名称改成链接里的仓库名。链接在其他网站、取不出仓库名的，列成清单给人确认
2. **找出重复**：同一发布方下名称不分大小写相同的记录归为一组，包括上面那 20 组，以及发布方合并、名称改写后新撞上的
3. **合并**：每组保留一条。渠道和链接并在一起，下载量和收藏数取最大值，其他字段已有值不覆盖，有冲突的列出来给人确认。其他记录的「主模型」原来指向被并掉的那条的，改指保留的那条
4. **删版本列**：确认没有重复后，SQLite 和飞书同时删「版本」，换上新的唯一约束
5. **核对**：合并前后各发布方的模型数变化等于被并掉的条数，「主模型」没有指向已删除的记录

## 四、补渠道

按发布方逐个处理，先做合并后有官网的发布方和「变体类型」为 `主体` 的模型，ModelScope 优先。

1. 对每个模型按[查遍托管渠道](../spec/agent-workflow.md#三每个新模型都要查遍托管渠道)找其他渠道上的同名仓库，能读到权重哈希时核对
2. 找到的渠道追加到「渠道」，地址追加到「链接」，下载量和收藏数取最大值
3. 原来记在别的账号名下、实为官方同一仓库的记录，合并进官方那条；别人转存的改为 `镜像`，「主模型」指向原模型
4. 每批先 `--dry-run`，核对新增、合并和冲突后再写回飞书

## 验收

- SQLite 和飞书字段一致，同步预览没有意外差异
- 抽查上面四组发布方只剩一行，模型数对得上
- 两张表都没有「版本」列，同一发布方下没有不分大小写同名的模型
- 抽查 `Qwen4-35B-A3B` 等主体模型同时关联 Hugging Face 和 ModelScope，「链接」两行
- 统计只有 1 个渠道的模型数比调整前下降，剩下的有查过的记录

## 渠道补齐

2026-12-18 晚按[同一模型跨渠道](../spec/agent-workflow.md#四同一模型跨渠道)把库里已有模型再过了一遍。只查「链接」里已经有 Hugging Face 或 ModelScope、但缺另一个的记录，不到全站列表里找新模型。账号或组织页的官网对得上才写入。这一轮没有比权重哈希。

**三件发布方。** 打开了账号主页和组织页之后决定：

- `FreedomAI` 与 `FreedomAISVR` 不合并。`FreedomIntelligence` 是香港中文大学（深圳）的 Freedom AI，官网 [freedomintelligence.github.io](https://freedomintelligence.github.io/)，Hugging Face 主页指向 [sds.cuhk.edu.cn/en/teacher/571](https://sds.cuhk.edu.cn/en/teacher/571)。`FreedomAISVR` 是个人账号，没有加入组织，主页也没有官网。
- `Ansu` 与 `ansulev` 不合并。`Ansu` 的主页名称是 Andoni Sudupe，模型指向 GitHub `ansuehu`。[ansulev](https://huggingface.co/ansulev) 的主页名称是 Angel，没有组织，也没有指向 `Ansu`。
- `Wan` 从 `Alibaba Cloud` 拆出。Hugging Face 的 [Wan-AI](https://huggingface.co/Wan-AI) 只写了官网 [wan.video](https://wan.video)，ModelScope 组织页没有指向 Qwen 或 `alibabacloud.com`。Qwen 的主页指向 [qwen.ai](https://qwen.ai/) 和 `twitter.com/alibaba_qwen`，没有指向 Wan。同属一家公司不是发布方认定规则里的依据。新行名称 `Wan`，链接 `https://wan.video`，Hugging Face 与 ModelScope 的 `Wan-AI` 账号都挂在这行。`Wan2.2-T2V-A14B`、`Wan2.1-T2V-1.3B` 改挂到这行。发布方从 1250 个变成 1251 个。

**渠道。** 3696 条只有一边仓库的模型，到另一边按同一个账号名打开同名仓库。1533 条那边有这个仓库。其中 629 条账号已登记，或组织页写的官网与已登记官网一致，补进了「链接」和「渠道」，下载量和收藏数取了较大值。8 个发布方因此补上 ModelScope 账号：`LM Studio`、`RedHatAI`、`AtomicChat`、`42ailab`、`manycore-research`、`Inferact`、`Diffuspace`、`MoziAier`。49 条组织页标明 mirror，没有并入，也没有另建镜像记录。855 条对不上已登记账号或官网，没有写入。没有链接冲突，查询错误重试后为 0。

补完后 996 条模型同时有 Hugging Face 和 ModelScope，只在 Hugging Face 的 3059 条，只在 ModelScope 的 8 条。模型仍是 4063 条。`gemma-3n-E4B-it` 原来写着权重需要申请，补链接时曾被清掉，已按原文写回。飞书写回 637 处（629 条模型、8 个发布方），回读后预览为新增 0、更新 0、冲突 0、阻塞 0。
