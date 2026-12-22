# 模型字段证据复查

## 锁定制品

使用库内的发布方、名称和链接定位实际制品。读文件时固定到某个 tag 或 commit，并把本轮查证时实际解析到的 commit 记在工作记录里。量化、微调、合并和草稿模型各自核对。只有来源明确说明某项属性延续时，才用上游证据补该项。

从模型卡和官方发布页开始。仍缺的字段继续读同版本的配置、加载或使用示例、权重元数据，以及示例实际调用的源码。每个字段查到充分证据就补入，其他字段沿各自路径继续。先用文本、文件清单和小体积元数据完成核验。 [Hugging Face Hub API](https://huggingface.co/docs/hub/en/api) · [Safetensors 远端元数据](https://huggingface.co/docs/safetensors/metadata_parsing)

Hugging Face 的具体版本可查 `https://huggingface.co/api/models/<owner>/<repo>/revision/<revision>?expand=sha&expand=siblings&expand=safetensors`。用返回的 SHA 核对版本，再检查文件清单和参数统计。固定版本网页打不开时，可直接读取公共 API 或该版本的 `raw/<revision>/<file>` 来核对其余字段。接口能读到仓库 ID，不表示模型页还能打开。「链接」只保存实际打开后返回 HTTP 200、且页面就是该仓库的地址。401、403、404，以及 Hugging Face 显示的 “404 Sorry, we can't find the page you are looking for.”，都不能写入。登录后仍打不开就留空，并写明打开时看到的状态。

复查 GGUF 时用固定版本的张量索引计算逻辑参数量。分片按编号聚合并检查遗漏或重复。同一版本发布多种档位时，先核对张量形状是否一致。图文模型按实际加载路径核对主权重和对应视觉投影器，再汇总两部分。区分文件的标称量化规格、各张量的数据类型和每权重实际占用。 [GGUF 读取器](https://github.com/ggml-org/llama.cpp/blob/e43fe3ba5c48839c749b328a44ea35cd85ce93df/gguf-py/gguf/gguf_reader.py#L349) · [多模态加载入口](https://github.com/ggml-org/llama.cpp/blob/e43fe3ba5c48839c749b328a44ea35cd85ce93df/tools/mtmd/mtmd.cpp#L948)

新增格式的精度选项用发布清单和实现里的类型名核对。以三值 GGUF 为例，对照源码中 PQ2_0、PTQ1_0 的打包结构及读取类型分别记录精度。平均存储位数写进取证记录，位宽按制品明确发布的标称档位填写。需要补充小数档位时，核对固定源码中的块容量、编码数据和缩放参数。 [GGUF 三值打包结构](https://github.com/DendriteLabs/llama.cpp/blob/62c418ccd7aefee37997e94c2d9fac1eed7fc89b/ggml/src/ggml-common.h#L189-L220)

自定义混合精度 GGUF 可能沿用转换器的 `general.file_type`。核对固定发布说明和所有主分片的张量类型，按已证实的权重精度填写。发布方明确标注 1 bit 的 `Q1_0` 用标称位宽 `1`，分组缩放等数据产生的平均存储开销保留在取证记录。 [量化类型和存储开销](https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/quantize.cpp)

发布引擎的分支可能复用其他引擎的张量类型号。用发布方指定的引擎提交核对类型号、块结构和分片加载方式，再比对固定权重头中的偏移和张量形状。遇到补充分片的元数据沿用旧编号时，按引擎实际加载方式确认张量总数、名称唯一性和覆盖范围。 [VoltaXceed 块格式定义](https://github.com/wjsghk7664/VoltaXceed/blob/fe1dae908662e8386afad5836176c2bbdc099bfc/src/quant/fitq.h) · [VoltaXceed 分片加载](https://github.com/wjsghk7664/VoltaXceed/blob/fe1dae908662e8386afad5836176c2bbdc099bfc/src/gguf/gguf.cpp)

引擎分支新增的 GGUF 张量类型按发行时使用的实现解析。核对对应提交的类型号、每组权重数和字节数，用分片大小验证张量偏移。同一个编号可能在不同分支表示不同的格式。 [MXFP8 类型表](https://github.com/michaelw9999/llama.cpp/blob/fbf9cdcb648594db81862d9335cc1188d74bdb6f/gguf-py/gguf/constants.py) · [Ternii 对应源码发布](https://github.com/ternii-ai/tritq-vllm/releases/tag/llama.cpp-tr-b11721-r12)

复查 Safetensors 规模时先读取完整权重索引及各分片的文件头，核对索引引用、张量覆盖和共享口径。遇到 MLX、AWQ、GPTQ 或 FP4 的打包张量时，沿相应版本的加载器或线性层实现核对打包轴、每组位宽和通道数。按原逻辑张量的形状计数，量化比例、零点和模型的持久化缓冲区分别按源码识别。处理 NF4 尾部填充时优先读量化状态中的原始形状。若只能确认参数量的上下界，且上下界都得到相同的表内规模值，可填写该值并记录区间。 [MLX 加载器](https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/utils.py) · [AWQ GEMM 层](https://github.com/casper-hansen/AutoAWQ/blob/88e4c76b20755db275574e6a03c83c84ba3bece5/awq/modules/linear/gemm.py) · [GPTQ 量化线性层](https://github.com/ModelCloud/GPTQModel/blob/e153931ac87bf524c43d6a60e2cf2398fd0dbbfa/gptqmodel/nn_modules/qlinear/__init__.py) · [bitsandbytes 量化状态](https://github.com/bitsandbytes-foundation/bitsandbytes/blob/d19644fd8a7a9e39250fd80ce8dbb3109da4eddc/bitsandbytes/functional.py#L499-L541)

`compressed-tensors` 的 `pack-quantized` 权重可能在末轴填充。存在 `weight_shape` 时，按 Safetensors 文件头标出的字节范围读取原始矩阵形状，并同打包后的维度交叉核对。分组缩放、零点和形状元数据按加载器处理。 [打包实现](https://github.com/vllm-project/compressed-tensors/blob/962473bcd33dd8e5f234b1af9b65d1aa185327dd/src/compressed_tensors/compressors/pack_quantized/helpers.py)

复查 PyTorch `.bin` 时，可按文件范围读取存储清单和张量描述。按形状、数据类型和存储引用校验权重字节，共用存储的同一张量只计一次。对于不同视图共用一段存储的情况，先确认视图的重叠关系再计数。取证只需解析张量描述。 [PyTorch 序列化格式](https://docs.pytorch.org/docs/stable/notes/serialization.html#serialized-file-format-for-torch-save)

同一版本同时提供完整原生模型、仅文本的 GGUF 转制品和单独适配器时，先用发布说明与加载入口定位当前记录对应的制品。若记录对应原生版本，统计原生权重中的语言与视觉组件，并记录 GGUF 和适配器各自的覆盖范围。发布说明引用的上游参数量需对照当前权重。 [Sorani 原生版本与 GGUF 发布说明](https://huggingface.co/SoftMaxRD/Qwen3.5-0.8B-Kurdish-Sorani/blob/ea84d062129241adee015bbd405c8a31a97c3c08/README.md#L39)

语音翻译等复合发布按推理入口核对所有实际加载的组。Index-Echo S2TT 的型号使用文本解码器档位，完整原生规模同时计入音频编码器和连接层。连接层可保留 FP32 参数，加载器的运行 dtype 按另一项事实核实。仅文本的 GGUF 记录按独立文本制品统计，视觉投影器的覆盖范围随取证记录保存。 [Index-Echo 原生加载器](https://huggingface.co/IndexTeam/Index-Echo-S2TT-2B/blob/bc45ecb31f3fcd78ec0340851fe21c71458d4a75/infer.py#L51) · [Index-Echo GGUF 说明](https://huggingface.co/IndexTeam/Index-Echo-S2TT-2B-GGUF/blob/c4e2eaa21e0138e8f08c117204418387c6360993/README.md)

对自包含的 DGQ 权重包，用同版本 `model.dgq.json` 的逻辑形状、偏移和编码，与实际权重对象大小及引擎的打包实现交叉核对。规模按完整权重包的参数统计，持久缓冲区和共享权重分别按模型实现核实。引擎只启用部分组件时，运行框架、输入输出和任务类型按实际入口填写，其他随包权重的覆盖范围保留在取证记录中。 [DGQ 权重加载](https://github.com/mmastrac/diffgemma/blob/67ec05d6268bfeaa4ac977d608e0a1fcf893acf7/src/dgq/store.rs) · [DGQ 块布局](https://github.com/mmastrac/diffgemma/blob/67ec05d6268bfeaa4ac977d608e0a1fcf893acf7/src/dgq/layout.rs)

多组件权重的发布说明可能同时列出多份适用条款。逐项检查固定版本的 `NOTICE`、权重授权文件和发布方链接。发布方明确指定组件适用的协议时，保存文件对应关系并采用匹配的组合选项。遇到新版条款和旧版文本并存，核对生效日期、适用模型和历史下载版本。 [Hima 权重组件说明](https://huggingface.co/Prahaladha/hima-asr/blob/7f7fd3034a7fed7fdd1c752e3d83251ce0a7dd7b/NOTICE)

## 按字段找证据

| 字段 | 优先检查 | 填写依据 |
| --- | --- | --- |
| 输入、输出 | 官方推理示例实际传入和返回的值，处理器、tokenizer、解码器，源码中的公开 `forward`、`generate` 或服务接口 | 顺着公开输入到预处理、模型、后处理核对端到端模态。逐个检查多模态分支。内部张量接口按实际语义记录证据，词表缺项单列 |
| 运行框架 | 对应版本的安装及运行命令、`auto_map` 对应的加载类、框架的正式集成文档 | 检查示例实际传给加载器的仓库 ID、权重文件和格式，确认指向本条记录。模型卡复用的上游示例需继续核对本版本的运行入口 |
| 规模 | 发布方参数统计、同版本完整 Safetensors 元数据、权重索引及张量形状 | 记录全量权重参数，核对分片覆盖及权重共享口径。MoE 的总参数与激活参数分别识别。只有能确认完整且未按打包格式扭曲计数时，才用张量元素数 |
| 精度、位宽 | 量化配置、制品的 dtype、GGUF 或其他权重头、制品清单 | 用发布的权重或量化规格确认。区分权重存储、运行计算 dtype 和加载时的转换请求。不同文件各自核对档位，按现有规则汇总 |
| 任务类型 | 官方发布定位、模型入口、示例的任务和输出 | 用公开定位与实际接口确认当前制品的任务，再对照词表。以示例或源码核实草稿模块等专用制品的实际职责 |
| 开放与许可 | 同版本权重仓库的许可证、模型卡授权条款及门控协议 | 核对条款适用的对象及例外。报告代码许可证和权重条款的差异，字段填写权重适用条款 |
| 主模型、变体类型 | 模型卡模型树、`base_model`、渠道来源里写明的上游变体、适配器配置、训练或量化说明、发布者声明 | 优先用模型卡上的模型树。没有模型树时，来源明确写了由哪个模型变体而来就可以。可填多条直接上游。空着表示主体，不关联自己。主体的变体类型留空。不明确时不按名字推测。写明的上游不在库内时不关联。变体类型用制品本身的训练、合并、量化或转换说明核实，和主模型分开写 |
| 发布方、渠道、链接 | 实际发布账号及其主页、发布方官网、各托管渠道上的同名仓库 | 按[发布方识别](../../../docs/spec/agent-workflow.md#三发布方识别)用账号和官网认定发布方，账号主页不当作官网。「渠道」覆盖每个实际出现过该模型的渠道：托管渠道要能打开仓库页，评测、榜单、论文入口要有该模型的页面或条目。「链接」写入能打开的地址：托管渠道写仓库页，其他入口有单独模型页时写该页。写入链接前打开该页，确认是 HTTP 200，并且页面对得上该模型。打不开的地址不入库 |

## 出具补值批次

- 模型卡、配置或制品元数据未能确定某字段时，将该模型和字段列入待查源码清单。按示例或配置指向的加载入口继续查实现，记录实际打开的仓库、提交、文件及函数，以及该处能确认的事实。多个制品复用同一段实现时，可以共用源码位置，分别核对各版本配置及实际权重。
- 固定版本源码需要授权时，继续查公开的发布说明、同一版本的仓库元数据和文件清单，以及明确引用的上游实现。结合本版本的用途、输入输出示例和上游实现确认能填写的字段。记录脚本访问结果以及实际读到的实现位置。
- 按直接量化或格式转换版本复用任务证据时，核对发布方指明的原始权重、转换入口和当前版本的主权重文件。逐项确认该任务所需的输入和输出仍由当前制品提供。文本版可复用已证实的文本任务，图像等任务沿本版本的处理器继续查。独立发布的适配器、投影器和草稿模块按自己的加载路径判断。
- 扫描 GGUF 任务时按完整分片组查证。首片只含词表、嵌入或辅助张量时，继续读同组包含主解码层的分片，把对话模板与主解码层的证据关联到同一发行版本。视觉、音频版本通过发布说明引用外置处理器时，继续核对引用文件和加载入口。
- GGUF 的运行框架按该发布包的实际装载路径填写。对拆分主干、独立专家权重或附带 `index.txt`、`dense.bin` 的包，核对发布清单、引擎加载器和伴随组件。分别确认各引擎能否读取发布包，依据完整制品确定运行框架。 [Strata 权重包实现](https://github.com/Niko1221/Strata/blob/7db50583baa0cb355bcb156cd51651260c771546/terminal/tools/strata_pack.py#L213)
- 按发布方给出的可执行加载路径填写框架。遇到专用构建，记录源码版本和所需补丁。PEFT 制品核对 `adapter_config.json`、同目录适配器权重和所需的主模型。 [PEFT 检查点格式](https://huggingface.co/docs/peft/main/en/developer_guides/checkpoint) · [Speech.cpp 制品示例](https://huggingface.co/sakasegawa/Haru-4B-GGUF/blob/fc026182f7bbfaa0400b2d44358a5e9e327b957f/README.md#use)
- 量化检查先确认实际加载的权重文件、选中的打包方式和权重张量位宽，再对照量化实现。按原始矩阵维度确认总参数量，将打包张量、分组缩放和零点分开。检查过的配置、文件头和源码位置一起随批次归档。
- 核对 ONNX 发布包时，先从同版本加载入口确认需要组合的图和可互换的量化档位。按算子输入位置区分参数与图常量。权重外置时，依据固定目录与 `TensorProto` 中的文件名、偏移、长度和形状验证每段，核对共享字节范围是否代表同一参数。 [ONNX 外置权重格式](https://onnx.ai/onnx/repo-docs/ExternalData.html) · [ONNX TensorProto](https://github.com/onnx/onnx/blob/v1.20.1/onnx/onnx.proto)
- MLX 的 `affine` 量化填 `MLX-Affine`。用各层配置和打包矩阵形状核对实际位宽，包括对全局档位的逐层覆盖。将仍以 FP16、BF16 或 FP32 存储的模型参数列入精度与位宽，缩放、量化偏置及计算用缓冲单独记录。 [Apple MLX 定长打包实现](https://github.com/ml-explore/mlx/blob/245dac1470d9179e0de202fb14455556cbe539b4/mlx/ops.cpp#L5294) · [MLX-LM 读取及量化配置](https://github.com/ml-explore/mlx-lm/blob/ab9fe474e9e2bb5ce876c519ff576d0d71f06bde/mlx_lm/utils.py#L509)
- 用通用问答示例、权重的对话模板或实际对话入口确认 `通用`。先核对模板对应的制品，以及是否另有首发专项定位。对于同一上游的直接转换，续用已核实的任务证据并逐条核对制品，确认后在当批写回。
- 发布用途或推理接口以特定领域、知识来源或指定材料的问答为主时，填写 `专项问答`。用训练目标、请求与响应格式或实际推理示例确认其问答用途。
- 衍生模型引用的上游仓库后来原地更新过权重时，「主模型」仍关联表内这个上游仓库的记录。衍生发布方指明了具体 commit 的，把这个 commit 和权重哈希记在工作记录里。
- 发布方公开了预训练、继续训练、SFT 和最终对齐等多个检查点时，沿训练说明逐段核对。用每段的发布标识、权重文件和实际训练关系定位直接上游。同一系列的模型卡概述可以和发布方的训练依赖声明交叉核对。 [Mellum 2 训练依赖](https://www.jetbrains.com/legal/docs/mellum2/training-content-summary/general-purpose-ai-model/1.0/)
- 同一仓库更新训练或拼接配方时，按当前版本的评测页、权重来源清单和加载源码核对主变更。检查旧说明是否标明只对早期权重有效。 [Decision Kai 当前版本的张量来源](https://huggingface.co/vllm-sr/Decision-1.0-Kai-0.6B/blob/ee45160abf994a9eca0e59495bd9b4bf08c1571a/TENSOR_SOURCES.json)
- 汇报剩余空值时，逐项标明源码核查状态。源码还未打开、实现路径还未定位、发布版本不可访问、已读实现仍不足以确定字段，分别记录实际状态。普通空值计数不能作为源码核查完成的依据。
- 工作记录逐项写明发布方、模型名称、查证用的 commit、字段、拟填值、证据 URL、文件或函数位置。历史补值只提交核实的字段，`source_url` 选本批该条模型的主要证据，其他来源留在工作记录。更新精度和位宽时同时核对制品档位。
- 对查不到的字段记下本轮看过的入口、实际结果和下一条线索。把源码尚未检查、来源访问受限、公开材料查尽、已证实语义但词表缺项、设计允许空白等情况写清楚。查到真实值并核对词表后补入。用工作记录维护需要扩词或审议表结构的案例。
- 用 `ingest --dry-run` 核对历史补值命中原记录，检查已有事实和上下游关系，尤其留意说明里还有没有同一字段的其它未解决问题。正式写回后回读，再跑 `audit-gaps` 比较同一范围的字段计数。
- 准备移除「限制或缺失」时，先完成可补空值和词表缺口的处理。仍适用的限制及查证证据要有可按发布方和名称查询的归档位置。核对依赖该字段的同步和展示入口，再处理字段退役。
