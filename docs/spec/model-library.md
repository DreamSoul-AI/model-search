# 模型库设计

对应多维表格：[AI 模型评测与 Benchmark 管理库](https://dreamsoul.feishu.cn/base/L47LbtaVWabz1qs7pz8c6jYunbb)

飞书文档：[模型库设计](https://dreamsoul.feishu.cn/docx/FZb8dLIyFozx3ZxRMlbcQlQdnVe)

## 表间关系

```mermaid
erDiagram
  发布方表 ||--o{ 模型表 : "发布"
  模型表 }o--o{ 渠道表 : "来源渠道"
  模型表 }o--o{ 模型表 : "主模型"

  发布方表 {
    text 名称 PK
    link 链接
    text 渠道账号
    integer 库内发布模型数
    integer 平台粉丝数
  }
  模型表 {
    text 名称 PK
    ref 发布方 PK, FK
    date 发布时间
    ref_many 渠道 FK
    ref_many 主模型 FK
    select_one 变体类型
    select_many 输入
    select_many 输出
    select_many 运行框架
    text 规模
    select_many 精度
    select_many 位宽
    select_many 任务类型
    select_one 开放与许可
    text 链接
    text 简介
    integer 下载量
    integer 收藏数
    text 限制或缺失
  }
  渠道表 {
    text 名称 PK
    link 链接
    select_many 性质
    select_many 采集对象
  }
```

## 发布方表

| **字段** | **类型** | **范围** | **说明** |
| --- | --- | --- | --- |
| 名称 | 文本 | | 机构的官方英文名称。个人或社区账号没有正式名称时，用其最常用的账号名。名称供人阅读，不用来判断是否同一发布方 |
| 链接 | 链接 | | 发布方自己的官网。渠道上的账号主页、模型页和渠道首页不填在这里，找不到官网时留空 |
| 渠道账号 | 文本 | | 该发布方在各渠道上发布模型的账号主页，每行写 `渠道｜账号主页`，例如 `Hugging Face｜https://huggingface.co/Qwen`。一个渠道上有多个账号时分行写 |
| 库内发布模型数 | 计算字段 | | 按模型表的发布方关联汇总，统计关联的模型条数 |
| 平台粉丝数 | 数字 | | 「渠道账号」里各账号主页公开的粉丝数，取最大值。无可核实数值时留空 |

同一发布方只占一行。判断依据是官网和渠道账号，名称相近不算。识别和合并规则见 [Agent 工作流程须知的发布方识别](agent-workflow.md#三发布方识别)。

## 模型表

| **字段** | **类型** | **范围** | **说明** |
| --- | --- | --- | --- |
| 名称 | 文本 | | 仓库名，即仓库地址里账号后面那一段，按原样填写，例如 `https://huggingface.co/Qwen/Qwen3-8B` 填 `Qwen3-8B`。与「发布方」组成主键，比较时不分大小写 |
| 发布方 | 关联发布方表 | | 发布该模型的机构或主体。与「名称」组成主键 |
| 发布时间 | 日期 | | 模型仓库或发布页的公开创建时间 |
| 渠道 | 关联渠道表，可多条 | | 本模型实际出现过的渠道。能打开仓库页的托管渠道都要关联。评测、榜单、论文入口只要该站有这个模型的页面或条目，也要关联。渠道表里有这个入口、但对不上这个模型的，不关联 |
| 主模型 | 关联模型表，可多条 | | 来源明确写明的直接上游。优先用模型卡上的模型树；没有模型树时，渠道来源里写明由哪个模型变体而来也可以。可关联多条。空着表示这条就是主体，不关联自己。不明确时不按名字推测。写明的上游不在库内时不关联 |
| 变体类型 | 单选 | `量化`、`微调`、`继续训练`、`偏好对齐`、`蒸馏`、`剪枝`、`权重编辑`、`适配器`、`合并`、`格式转换`、`镜像`、`后训练`、`组件组合`、`组件提取`、`随机初始化` | 衍生模型相对主模型的主要变更方式。记录本身就是主体时留空 |
| 输入 | 多选 | `文本`、`图像`、`音频`、`视频` | 模型接受的模态 |
| 输出 | 多选 | `文本`、`图像`、`音频`、`视频`、`向量`、`分数` | 模型直接产出的内容 |
| 运行框架 | 多选 | `Transformers`、`PEFT`、`llama.cpp`、`Strata`、`vLLM`、`SGLang`、`TensorRT-LLM`、`MLX`、`Diffusers`、`DiffSynth-Studio`、`ComfyUI`、`ONNX Runtime`、`OpenVINO`、`LiteRT`、`PyTorch`、`PaddlePaddle`、`ESPnet`、`Cactus`、`LM Studio`、`Core ML`、`Transformers.js`、`WebLLM`、`NeMo`、`sherpa-onnx`、`Sentence Transformers`、`timm`、`Ollama`、`ExLlamaV3`、`transcribe.cpp`、`audio.cpp`、`speech.cpp`、`stable-audio-tools`、`diffgemma-mps`、`CrispASR`、`Haas-ASR-Java`、`parakeet.cpp`、`RapidSpeech.cpp`、`Starling`、`onnx-asr`、`cortiq`、`NumPy`、`OpenASR`、`NInfer`、`fni8-serve`、`ExecuTorch`、`SkyVision.cpp`、`CrispEmbed`、`MercanRuntime`、`Candle`、`whisper.cpp`、`vLLM-Omni`、`Vibe`、`ATOM`、`Kapitsa`、`Oasis`、`mistral.rs`、`fusor-ai`、`Orinfer`、`transformers-mblt`、`magenta-realtime`、`pocket-tts`、`Ixian Hexagon SDK`、`MediaPipe`、`arc-transcriber` | 文档写明可用于运行该模型的框架或推理引擎 |
| 规模 | 文本 | | 权重总参数量 |
| 精度 | 多选 | `FP32`、`BF16`、`FP16`、`FP8`、`MXFP8`、`FP4`、`MXFP4`、`NVFP4`、`INT8`、`INT4`、`NF4`、`CQ4`、`Q8_0`、`Q6_K`、`Q5_K`、`Q5_K_M`、`Q5_0`、`Q5_1`、`Q4_K`、`Q4_K_M`、`IQ4_XS`、`Q1_0`、`Q2_0`、`Q2_K`、`Q2_K_S`、`Q3_K`、`Q3_K_S`、`Q3_K_M`、`Q3_K_L`、`Q4_0`、`Q4_K_S`、`IQ1_S`、`IQ1_M`、`IQ2_XXS`、`IQ2_XS`、`IQ2_S`、`IQ2_M`、`IQ3_XXS`、`IQ3_XS`、`IQ3_S`、`IQ3_M`、`IQ4_NL`、`PQ2_0`、`PTQ1_0`、`TQ1_0`、`TQ2_0`、`T3_2`、`P5_1`、`U27_1`、`U81_1`、`TQ9_128`、`TQ27_128`、`EXL3`、`AI65NL`、`AIF25_V3`、`AIT3_U`、`AIT3_U2_512`、`AIT4_U`、`AIT4_U2_512`、`AIT5_U`、`FITQ_T2`、`FITQ_T2P5`、`FITQ_T3`、`FITQ_T3P5`、`FITQ_T4`、`FITQ_T5`、`PT3_0`、`SD4_256`、`MLX-Affine`、`Q4_1`、`INT16`、`RCO4`、`TRL2`、`TRL3`、`TRL4`、`TRL5`、`SHI4P`、`SQ6`、`VQ12`、`VQ16`、`C1_G16_K2048`、`C1_G16_K512`、`SQ4-G4A1S1`、`SQ5-G4A1S1`、`SQ6-G4A1S1`、`SIQ3.00`、`SIQ3.50`、`SIQ4.25`、`q4tp`、`q8_2f`、`Q4_0_ROCMFP4`、`Q6_0_ROCMFPX`、`Q8_0_ROCMFPX`、`ROCMIQ2_XXS`、`Core ML 3-bit Palettization`、`Core ML 6-bit Palettization`、`int6p`、`IQ4_NT`、`IQ3_NT`、`IQ5_K`、`IQ4_KS`、`IQ3_KS`、`IQ4_K`、`IQ6_K`、`RDNA_Q4A`、`RDNA_Q5A`、`RDNA_Q6I`、`RDNA_Q8I`、`TURBOQUANT_TQ2_G32`、`TURBOQUANT_TQ3_G32`、`VQ3_64`、`EM1D_Q3`、`EM1D_Q4`、`EM1D_Q6`、`EM1D_Q8`、`EM2D_K16`、`EM2D_K32`、`TQ2_T`、`TQP6`、`TQP7`、`Q4_0_ROCMFP4_FAST`、`ROCMIQ1_S`、`CAN128`、`CAN128L`、`hVQ`、`UINT8`、`E8P_Q4`、`q4_g64_fp16`、`q5_g64_fp16`、`q6_g64_fp16`、`q8_g32_fp16`、`FERMION_FIVE_VALUE`、`LB2_BIN`、`Q4T`、`INT2`、`NF4DQ`、`q7b32`、`Q5_K_S`、`CQ2`、`Q8A64`、`UD-Q2_K_XL`、`UD-Q3_K_XL`、`UD-Q4_K_XL`、`UD-Q5_K_XL`、`UD-Q8_K_XL`、`UD-IQ4_XS`、`Q1_0_S`、`Q1_0_XS`、`Q2_K_XS`、`Q2_K_XXS`、`Q2_K_XL`、`Q4_K_XL`、`CPTC_INT8`、`Gyro-L`、`Gyro-M`、`m3_trellis`、`WV-v6.5` | 权重采用的精度 |
| 位宽 | 多选 | `1`、`2`、`2.1`、`2.47`、`2.5`、`2.6`、`2.9`、`3`、`3.1`、`3.5`、`3.7`、`4`、`4.01`、`4.33`、`4.5`、`4.6`、`5`、`5.1`、`6`、`6.05`、`7`、`8`、`16`、`32`，单位 bit | 权重的标称位宽 |
| 任务类型 | 多选 | `基座`、`通用`、`专项问答`、`推理`、`代码`、`数学`、`Agent`、`环境模拟`、`翻译`、`文本续写`、`文本编辑`、`结构化生成`、`向量`、`重排序`、`分类与决策`、`评测与安全`、`OCR`、`视觉感知`、`图像生成`、`图像编辑`、`视频生成`、`语音识别`、`语音合成`、`音乐与音效`、`音频处理`、`测试夹具`、`权重组件`、`推测解码` | 该模型承担的任务 |
| 开放与许可 | 单选 | `Apache-2.0`、`MIT`、`BSD-2-Clause`、`BSD-3-Clause`、`GPL-3.0`、`CC-BY-4.0`、`CC-BY-NC-4.0`、`CC-BY-NC-SA-4.0`、`CC-BY-NC-ND-3.0`、`Llama-2`、`Llama-3.1`、`Llama-3.2`、`Gemma`、`OpenMDW-1.1`、`LFM Open License v1.0`、`PLaMo Community License`、`Sapiens2 License`、`Qwen Research License Agreement`、`NVIDIA Nemotron Open Model License`、`NVIDIA Open Models License`、`NVIDIA Open Model Agreement`、`NVIDIA One-Way Noncommercial License`、`AGPL-3.0`、`CC-BY-SA-3.0`、`CC-BY-SA-4.0`、`Lyric Community License`、`Qwen Community License 1.0`、`Health AI Developer Foundations Terms of Use`、`BigCode OpenRAIL-M`、`NetEase Youdao Model Use License Agreement`、`balbal Community License 1.1`、`Fastino Community License`、`MiniMax H3 Community License`、`MiniMax Community License`、`PolyForm Strict 1.0.0`、`Coqui Public Model License 1.0.0`、`Tencent Hy License 1.0`、`Stability AI Community License`、`Modified AI Pubs OpenRAIL-M`、`Underdog Non-Commercial License 1.0`、`DealignAI Community Model License v0.3`、`DeepSeek Model License`、`Fish Audio Community License Agreement`、`Fish Audio Research License Agreement`、`FLUX Non-Commercial License`、`Distil Labs R&D Model License`、`dots.mocr License Agreement`、`Apache-2.0 与 Gemma`、`Apache-2.0 与 CC-BY-4.0`、`Apache-2.0 与 OpenMDW-1.1`、`License Terms of ContextPilot-8B`、`License Terms of ContextPilot-E4B`、`License Terms of ContextPilot-14B`、`Milliwatt Labs Model License 1.0`、`MiniMax-Music3 Community License`、`Qwen License Agreement`、`Swift Open License 1.0`、`Tencent Hunyuan Community License Agreement`、`Tontaube Community Model License 1.0`、`RLWRLD Model License v1.0`、`Stellon Labs Community License Agreement`、`CreativeML Open RAIL++-M`、`GLM-5.3 License`、`Dialogs OpenRAIL License`、`Omko Open Model License v1.0`、`Llama-3`、`BreezeBlue Research and Non-Commercial License Agreement`、`OPT-175B License Agreement`、`Kanana Open License Agreement`、`Mistral AI Research License`、`Apple Machine Learning Research Model License Agreement`、`Zhiman Non-Commercial Research License v1.0`、`FLUX Kommunity License v1.0 与 Apache-2.0`、`INF License (2024-07-16)`、`Qwen4-35B-A3B-Uncensored-ja 非商业使用条款`、`Qwen4-35B-A3B-Humanlike-Chat 非商业研究条款`、`按权重文件或组件分别授权`、`LTX-2.x Community License Agreement`、`StyleTTS 2 预训练权重使用条款`、`Qwen3.5-27B-WebNovel-Writer-zh 研究与个人使用条款`、`Wicked-Stuff 个人非商业使用条款`、`XORTRON Restricted Access & Authorized-Use Agreement`、`Mistral Modified MIT License`、`专有`、`未声明` | 模型适用的许可证 |
| 链接 | 文本 | | 本模型在各渠道上能打开的地址，一行一条。托管渠道写仓库地址。评测、榜单、论文入口写该模型在这个渠道上的页面；只有榜单条目、没有单独模型页时，可以只关联渠道 |
| 简介 | 文本 | | 模型特有能力或定位的简短说明 |
| 下载量 | 数字 | | 「链接」里各仓库页公开的累计下载次数，取最大值 |
| 收藏数 | 数字 | | 「链接」里各仓库页公开的 like、收藏或 star 数，取最大值 |
| 限制或缺失 | 文本 | | 仍待核实的字段及具体原因 |

## 渠道表

| **字段** | **类型** | **范围** | **说明** |
| --- | --- | --- | --- |
| 名称 | 文本 | | 站点或栏目的正式名称 |
| 链接 | 链接 | | 采集入口的首页 |
| 性质 | 多选 | `官方`、`聚合`、`评测`、`论文` | 采集入口的性质 |
| 采集对象 | 多选 | `原生模型`、`Benchmark`、`模型变体` | 该入口覆盖的类别 |

## 任务表

任务表设计为每行描述一项任务，写清楚要做什么、需要提供什么、会得到什么。

| **字段** | **类型** | **说明** |
| --- | --- | --- |
| 任务名称 | 文本 | 用简短的名称让人一眼看出要做什么，如「语音转录」。 |
| 输入 | 文本 | 写明执行任务需要提供的内容。有辅助输入时，在同一格注明哪些是可选的。 |
| 输出 | 文本 | 写明做完会得到什么。若格式影响后续使用，写出具体格式。 |
| 任务定义 | 文本 | 用一句平常的话描述任务做什么，以及产出用来做什么。 |

**填写示例**

| 任务名称 | 输入 | 输出 | 任务定义 |
| --- | --- | --- | --- |
| 按描述生成 SVG | 要画什么的文字描述。可选尺寸、配色、风格。 | 可打开和编辑的 SVG 文件。 | 根据文字描述画一张矢量图，方便后续编辑。 |

典型请求是「把登录、验证、进入首页画成一张可编辑的 SVG 流程图」。

## 关联范例

以下以 `Qwen3-8B` 系列的一组真实记录为例，说明三张表的跨表关联（飞书文档中以画板完整呈现全部字段）：

```mermaid
flowchart BT
  subgraph Models["模型表（主键：发布方 + 名称）"]
    Base["原生模型 · Qwen3-8B-Base<br/>发布：2025-04-28｜任务：基座｜规模：8.2B｜精度：BF16｜位宽：16<br/>输入/输出：文本 → 文本｜框架：Transformers｜许可：Apache-2.0<br/>主模型：空｜变体类型：空｜下载：14,851,364｜收藏：148"]
    Var["衍生变体 · Qwen3-8B<br/>发布：2025-04-27｜任务：通用｜规模：8.2B｜精度：BF16｜位宽：16<br/>输入/输出：文本 → 文本｜框架：Transformers｜许可：Apache-2.0<br/>主模型：Qwen3-8B-Base｜变体类型：微调｜下载：143,806,795｜收藏：1,570"]
    Var -- "主模型" --> Base
  end

  Pub["发布方表<br/>名称（PK）：Alibaba Cloud<br/>链接：https://www.alibabacloud.com<br/>渠道账号：Hugging Face｜https://huggingface.co/Qwen<br/>库内发布模型数：131<br/>平台粉丝数：127,929（Hugging Face）"]
  Chan["渠道表<br/>名称（PK）：Hugging Face<br/>性质：聚合｜采集对象：原生模型、Benchmark、模型变体"]

  Base -- "发布方（FK）" --> Pub
  Var -- "发布方（FK）" --> Pub
  Base -- "渠道（FK）" --> Chan
  Var -- "渠道（FK）" --> Chan
```
