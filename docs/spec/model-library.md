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
  }
  模型表 {
    text 名称 PK
    ref 发布方 FK
    text 版本 PK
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
    link 链接
    text 简介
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
| 名称 | 文本 | | 机构的官方英文名称 |
| 链接 | 链接 | | 机构官网链接 |

## 模型表

| **字段** | **类型** | **范围** | **说明** |
| --- | --- | --- | --- |
| 名称 | 文本 | | 模型卡或仓库上的正式名称。与「版本」组成主键 |
| 发布方 | 关联发布方表 | | 发布该模型的机构或主体 |
| 版本 | 文本 | | 版本号、发布标签或 revision。与「名称」组成主键 |
| 渠道 | 关联渠道表，可多条 | | 发现或核对过该模型的采集入口 |
| 主模型 | 关联模型表，可多条 | | 该模型所依据的直接上游模型。记录本身就是主模型时关联自身 |
| 变体类型 | 单选 | `主体`、`量化`、`微调`、`继续训练`、`偏好对齐`、`蒸馏`、`剪枝`、`权重编辑`、`适配器`、`合并`、`格式转换` | 衍生模型相对主模型的主要变更方式。记录本身就是主模型时选 `主体` |
| 输入 | 多选 | `文本`、`图像`、`音频`、`视频` | 模型接受的模态 |
| 输出 | 多选 | `文本`、`图像`、`音频`、`视频`、`向量`、`分数` | 模型直接产出的内容 |
| 运行框架 | 多选 | `Transformers`、`PEFT`、`llama.cpp`、`Strata`、`vLLM`、`SGLang`、`TensorRT-LLM`、`MLX`、`Diffusers`、`DiffSynth-Studio`、`ComfyUI`、`ONNX Runtime`、`OpenVINO`、`LiteRT`、`PyTorch`、`PaddlePaddle`、`ESPnet`、`Cactus`、`LM Studio`、`Core ML`、`Transformers.js`、`WebLLM`、`NeMo`、`sherpa-onnx`、`Sentence Transformers`、`timm`、`Ollama`、`ExLlamaV3`、`transcribe.cpp`、`audio.cpp`、`speech.cpp`、`stable-audio-tools`、`diffgemma-mps`、`CrispASR`、`Haas-ASR-Java`、`parakeet.cpp`、`RapidSpeech.cpp`、`Starling`、`onnx-asr` | 文档写明可用于运行该模型的框架或推理引擎 |
| 规模 | 文本 | | 权重总参数量 |
| 精度 | 多选 | `FP32`、`BF16`、`FP16`、`FP8`、`MXFP8`、`FP4`、`MXFP4`、`NVFP4`、`INT8`、`INT4`、`NF4`、`CQ4`、`Q8_0`、`Q6_K`、`Q5_K`、`Q5_K_M`、`Q5_0`、`Q5_1`、`Q4_K`、`Q4_K_M`、`IQ4_XS`、`Q1_0`、`Q2_0`、`Q2_K`、`Q2_K_S`、`Q3_K`、`Q3_K_S`、`Q3_K_M`、`Q3_K_L`、`Q4_0`、`Q4_K_S`、`IQ1_S`、`IQ1_M`、`IQ2_XXS`、`IQ2_XS`、`IQ2_S`、`IQ2_M`、`IQ3_XXS`、`IQ3_XS`、`IQ3_S`、`IQ3_M`、`IQ4_NL`、`PQ2_0`、`PTQ1_0`、`TQ1_0`、`TQ2_0`、`T3_2`、`P5_1`、`U27_1`、`U81_1`、`TQ9_128`、`TQ27_128`、`EXL3`、`AI65NL`、`AIF25_V3`、`AIT3_U`、`AIT3_U2_512`、`AIT4_U`、`AIT4_U2_512`、`AIT5_U`、`FITQ_T2`、`FITQ_T2P5`、`FITQ_T3`、`FITQ_T3P5`、`FITQ_T4`、`FITQ_T5`、`PT3_0`、`SD4_256`、`MLX-Affine` | 权重采用的精度 |
| 位宽 | 多选 | `1`、`2`、`2.5`、`3`、`3.5`、`4`、`5`、`6`、`8`、`16`、`32`，单位 bit | 权重的标称位宽 |
| 任务类型 | 多选 | `基座`、`通用`、`专项问答`、`推理`、`代码`、`数学`、`Agent`、`环境模拟`、`翻译`、`文本续写`、`文本编辑`、`结构化生成`、`向量`、`重排序`、`分类与决策`、`评测与安全`、`OCR`、`视觉感知`、`图像生成`、`图像编辑`、`视频生成`、`语音识别`、`语音合成`、`音乐与音效`、`音频处理` | 该模型承担的任务 |
| 开放与许可 | 单选 | `Apache-2.0`、`MIT`、`BSD-2-Clause`、`BSD-3-Clause`、`GPL-3.0`、`CC-BY-4.0`、`CC-BY-NC-4.0`、`CC-BY-NC-SA-4.0`、`CC-BY-NC-ND-3.0`、`Llama-2`、`Llama-3.1`、`Llama-3.2`、`Gemma`、`OpenMDW-1.1`、`LFM Open License v1.0`、`PLaMo Community License`、`Sapiens2 License`、`Qwen Research License Agreement`、`NVIDIA Nemotron Open Model License`、`NVIDIA Open Models License`、`NVIDIA One-Way Noncommercial License`、`AGPL-3.0`、`CC-BY-SA-3.0`、`CC-BY-SA-4.0`、`Lyric Community License`、`Qwen Community License 1.0`、`Health AI Developer Foundations Terms of Use`、`BigCode OpenRAIL-M`、`NetEase Youdao Model Use License Agreement`、`balbal Community License 1.1`、`Fastino Community License`、`MiniMax H3 Community License`、`MiniMax Community License`、`PolyForm Strict 1.0.0`、`Coqui Public Model License 1.0.0`、`Tencent Hy License 1.0`、`Stability AI Community License`、`Modified AI Pubs OpenRAIL-M`、`Underdog Non-Commercial License 1.0`、`DealignAI Community Model License v0.3`、`DeepSeek Model License`、`Fish Audio Community License Agreement`、`Fish Audio Research License Agreement`、`FLUX Non-Commercial License`、`Distil Labs R&D Model License`、`dots.mocr License Agreement`、`Apache-2.0 与 Gemma`、`Milliwatt Labs Model License 1.0`、`MiniMax-Music3 Community License`、`Qwen License Agreement`、`Swift Open License 1.0`、`Tencent Hunyuan Community License Agreement`、`Tontaube Community Model License 1.0`、`专有`、`未声明` | 模型适用的许可证 |
| 链接 | 链接 | | 模型的获取地址 |
| 简介 | 文本 | | 模型特有能力或定位的简短说明 |
| 限制或缺失 | 文本 | | 仍待核实的字段及具体原因 |

## 渠道表

| **字段** | **类型** | **范围** | **说明** |
| --- | --- | --- | --- |
| 名称 | 文本 | | 站点或栏目的正式名称 |
| 链接 | 链接 | | 采集入口的首页 |
| 性质 | 多选 | `官方`、`聚合`、`评测`、`论文` | 采集入口的性质 |
| 采集对象 | 多选 | `原生模型`、`Benchmark`、`模型变体` | 该入口覆盖的类别 |

## 关联范例

以下以 `Qwen3-8B` 系列的一组真实记录为例，说明三张表的跨表关联及模型表内的自关联（飞书文档中以画板完整呈现全部字段）：

```mermaid
flowchart BT
  subgraph Models["模型表（主键：名称 + 版本）"]
    Base["原生模型 · Qwen3-8B-Base<br/>版本：default｜任务：基座｜规模：8.2B｜精度：BF16｜位宽：16<br/>输入/输出：文本 → 文本｜框架：Transformers｜许可：Apache-2.0<br/>主模型：自身｜变体类型：主体"]
    Var["衍生变体 · Qwen3-8B<br/>版本：b968826d...｜任务：通用｜规模：8.2B｜精度：BF16｜位宽：16<br/>输入/输出：文本 → 文本｜框架：Transformers｜许可：Apache-2.0<br/>主模型：Qwen3-8B-Base｜变体类型：微调"]
    Var -- "主模型（表内自关联）" --> Base
  end

  Pub["发布方表<br/>名称（PK）：Alibaba Cloud<br/>链接：https://www.alibabacloud.com"]
  Chan["渠道表<br/>名称（PK）：Hugging Face<br/>性质：聚合｜采集对象：原生模型、Benchmark、模型变体"]

  Base -- "发布方（FK）" --> Pub
  Var -- "发布方（FK）" --> Pub
  Base -- "渠道（FK）" --> Chan
  Var -- "渠道（FK）" --> Chan
```
