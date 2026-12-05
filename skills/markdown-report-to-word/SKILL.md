---
name: markdown-report-to-word
description: 将Markdown科研报告或对话定稿的小节回排为可编辑Word，跟随参考版式，按要求保留Word原生公式或生成MathType对象，检查物理量排版、图表与实际分页。适用于科研报告回排和模板跟随，不用于擅自改写科研结论或重绘图件。
---

# Markdown科研报告回排Word

以作者明确指定的最新Markdown、Word或对话定稿为内容权威，以指定Word为版式参考。若任务是在现有 Word 上原位增改并保留修订、审稿标记或 EndNote 域，请使用 `word-native-edit`；本技能只负责从 Markdown/定稿重新生成可编辑 Word。保护源稿、原图和参考Word，输出到新的派生目录。排版验收与事实审定分别记录。

## 内容版本与公式类型

- 用户要求先在对话审定时，按[对话定稿与快照](references/regeneration.md#对话定稿与快照)确认导出时点及内容快照。
- 先区分Word原生公式（OMML）、MathType OLE、普通上下标文字和公式图片。默认保留指定格式；用户要求MathType或明确要求跟随参考中的MathType时，主公式及物理量解释中的变量均须为可编辑的 `Equation.DSMT4`，不能用OMML或图片代替。
- 公式及物理量排版阅读[学术符号与数值规范](references/scientific-notation.md)。MathType任务另读[后台转换与验收](references/mathtype.md)，使用独立隐藏Word实例，不操作用户鼠标。
- 对照输入 Markdown、转换后的原生公式与最终 Word/PDF，检查公式、正文、符号表、表格及图注中的物理量一致性、代入单位和归一化边界。记录科学疑点，保留源稿数值及物理定义。
- `convert_report.py` 默认生成 OMML，并沿用现有报告解析和审计约定。MathType 使用独立占位稿入口，勿向旧脚本传 MathType 配置。小节导出通过只覆盖实测小节。
- 仅多章长文档或明确要求出版交稿时，按需读[专著与长报告交稿](references/long-book-publishing.md)，核对分章合并、分段 PDF 或双版本验收。
- 表格或文献内公式与容器字号明显失衡且交付允许混排时，按需读[MathType 混合排版](references/mathtype.md#可选的混合排版)。
- `python scripts/ooxml_ole_guard.py <inspect-ole|audit-rels|transplant-toc|scan-blank-pages> ...` 仅用于保存前后核对 OLE 签名或包内关系、实测 Word 保存改写 OLE/VML 几何、基线或上下标签名而需[回写 TOC 缓存](references/mathtype.md#供体复用与目录保护)，或扫描大文档 PDF 空白页。脚本与 `word-native-edit/scripts/ooxml_ole_guard.py` 保持同源镜像。

## 输入与模板提取

1. 读取项目指令，核对实际主稿、图片目录、参考Word及作者已确定的排版规则。记录输入哈希，不运行旧合稿脚本覆盖新主稿。
2. 定位当前环境可用的 Python、Pandoc 与 Microsoft Word。脚本依赖 `python-docx`、`lxml`、Pillow、PyMuPDF。优先复用现有环境。
3. 运行 `scripts/inspect_template.py --reference <参考.docx> --out <样式证据.json>`，并用 `scripts/word_render.ps1 -InputDocx <参考.docx> -OutputPdf <参考.pdf> -AuditJson <参考分页.json> -ReadOnly` 只读渲染参考。检查封面、目录、正文、图注、表格、页眉页脚等不同页面类型。
4. 在任务目录写 `artifact.md`，说明各角色的实际尺寸、字体、行距、页码，以及经用户授权的差异。样式继承、主题字体与直接格式需结合渲染判断，不从字体出现频率直接推定正文样式。多个分节不应被机械合并成一个页面设置。
5. 对照既有封面或启用 `cover_from_reference` 时，按[参考封面复用](references/layout.md#参考封面复用)核对正式字段、版式与封面替换记录。

## 转换与配置

阅读 [配置与分页规则](references/layout.md)。项目路径、图号、尺寸覆盖与段落移动配置属于项目，不写入本Skill。

```text
python scripts/convert_report.py --source <主稿.md> --reference <参考.docx> --config <样式.json> --out <新运行目录> --pandoc <pandoc可执行文件>
```

- Markdown 经 Pandoc 转 HTML/MathML 后生成 AST，维护解析入口时读[输入解析](references/layout.md#输入解析)。
- `convert_report.py` 生成前执行只读数学结构预检并保存 `math_preflight.json`。其他入口先运行 `scripts/audit_scientific_notation.py <输入.md> --json-report <运行目录/math_preflight.json>`。嵌套定界符、未闭合分组等错误须修复后再生成。按上下文核对警告，并验证所用渲染器的实际解析。
- 在派生 Markdown 中修复解析错误并记录，保留公式分组、下标和式号。正式 Word 公式编号沿用作者体系。
- `reference.docx`中的样式作为起点，按角色规范化；主稿已有编号时关闭模板自动编号，避免重复编号。正文、表格和公式保持原生可编辑对象。
- 小节标题的字体、字号和字重以用户要求及对应原文为准，需覆盖时见[标题样式](references/layout.md#标题样式)。
- 按用户要求启用 `table_border_style: "three_line"`，核对[三线表版式](references/layout.md#三线表版式)及短表与表名的实际分页。
- 保存解析AST、输入哈希、结构清单、图组清单、运行参数和完整段落移动记录。图组数量应从输入识别，不硬编码。
- 图注仅概述标题加粗、分图说明常规字重等规则以用户约定为准。现有颜色、待核标签和不确定性保留；MD未保存的原Word颜色不能声称已恢复。

## 空格、单位与目录对齐

- 描述性下标/上标用正体，变量及运行索引用斜体；公式与正文中的同一物理量同步。按符号含义判断，不按下标长度或单字母一律斜体。数值位数只按用户授权调整，项目特定的“两位小数”不作为所有报告默认值。
- 图表编号后的全角空格转换为一个普通空格，检查目录、图表清单、题注、正文和表格。Word显示格式标记时的空格标记与真实缺字方框需区分；不能通过隐藏格式标记冒充修复。
- 数值与已识别的常用工程单位之间使用一个空格，类型以用户要求或参考为准。用户要求普通半角空格时，项目配置须显式写 `unit_space: "ordinary"`，生成与审计使用同一设置，并检查U+00A0/U+202F残留；不得被转换器的兼容默认值 `"nbsp"` 重新改回不间断空格。Word中的小圆圈可能是不间断空格标记，应检查实际字符，不能靠关闭格式标记处理。复合单位如`m²·K/W`、`W/(m·K)`内部不插入多余空格，保留单位符号、大小写、上标和数值。不用全局删除空白处理英文句子、文献、变量或公式。
- 关闭派生Word段落的中西文/数字自动间距与字符网格对齐，清理把西文符号交给中文字体的`eastAsia`字体提示。保留中文样式、强调、原生公式及上标对象，不能把段落压成一个纯文本run。所有文字间距替换保存到`typography_changes.json`，确认非空白字符序列不变。
- 目录、图清单、表清单采用同一个右对齐制表位和点引导符。Word制表位相对页面文字区左边缘定位，不能再减去各级目录左缩进；层级缩进只控制左边缘。更新PAGEREF后，从PDF量测各条页码末位数字的右边缘，检查全部条目而非只看单页。
- 执行`scripts/test_typography.py`验证跨run空格、复合单位、数值及上标保留。`audit_report.py`检查保存后的实际样式继承、全角空格残留、单位间距与目录页码右边缘；失败即停止交付，并打开对应页面复核。关闭格式标记后的PDF仍须检查单位实际字距。
- 修改标题或三线表转换逻辑时，按[版式回归](references/layout.md#回归场景)运行单测并用 Word 渲染样例。

## 分页与修复

发现左侧黑方块时，按[段落标记与分页](references/layout.md#段落标记与分页)区分非打印标记或实际项目符号，核对直接格式和样式继承。

1. 先以图内最小必要文字（刻度、图例、色标、单位）的最终显示大小判断尺寸，不能仅按图宽、总高度或是否塞进一页缩放。与正文、图注对照查看100%页面；优先保持已有合理尺寸，只调整实际不易辨读或字号明显过大的图，不批量重排全稿。估计文字尺寸时记录源图像素高度与最终缩放比例，不能把插值放大当作恢复原始清晰度。
2. **用显式标记区分数据表与图组表。** 含图的数据表保持独立，已完成图组不得并入下一组。
3. 保留HTML的列宽和合并关系，按Word `tblGrid`/`gridSpan`设置物理单元格宽度；不要重复处理展开后的合并单元格。长数据表重复表头，通常禁止行内拆分；仅在真实分页显示一行过高时对该行做有记录的例外处理。
4. 留白先排查多余分页、空段和 `keepNext`，再调整同一逻辑小节内的图文位置。首次说明（含 a 图引出）先于图，后续解释可在图后。`figure_positions` 移动整图与图注，`moves` 前移完整段落，均保留全文、上下文承接及移动记录。
5. 优先保留原组图；图文调序仍无法解决可读性或留白且任务允许拆分时，按[授权拆分组图](references/layout.md#授权拆分组图)逐一核对切线和分页。
6. 为相邻独立表格保留[结构分隔段](references/layout.md)，避免 Word 合表或将重复表头带入后图。检查保存后的 DOCX 与 PDF。

## 正文修改后重新生成与样稿

重新读取当前权威正文和图片、记录本轮哈希，复用项目的模板与导出入口并输出到新的运行目录。若作者已在 Word 修改而 Markdown 尚未同步，先按当前指令与文件确认内容权威。正文更新或交付修复样稿时，按[重新生成与样稿](references/regeneration.md)核对旧配置定位、版本变化和交付状态，再更新清单域并复验实际分页与内容完整性。

## 必须验证实际Word分页

```text
powershell -File scripts/word_render.ps1 -InputDocx <派生稿.docx> -OutputPdf <同目录/report.pdf> -AuditJson <同目录/word_audit.json>
python scripts/audit_report.py <运行目录> --render
```

Word脚本只操作自己打开的文档并关闭自己的自动化实例，不终止用户其他Word进程。默认更新目录页码字段、重新分页、导出PDF并保存派生稿；参考件必须使用 `-ReadOnly`。`-AuditParagraphs`可选输出全部段落页码，耗时较长。

导出无目录或图组的小节时，按实际内容检查正文、公式、对象关系和所有页面，免套整篇报告的审计通过条件。MathType 另按参考验收。缺少 LibreOffice/`soffice` 时，可使用本机 Word 导出 PDF，再用 PyMuPDF 渲染页面。记录实际使用的渲染方式。

检查 `audit.json`，内容比较排除 PAGE/PAGEREF 字段，批准的段落移动之外不得有文字差异。未拆组图的书签起止页须一致，图与图注同页；授权拆分图按[分部分规则](references/layout.md#授权拆分组图)分别验收。正文页超过可用高度三分之一的连续空白只是候选，须逐项判断；封面、目录末页和全文末页可有合理留白。

**打开并检查所有最终页面图像**，核对清晰度、表格宽度、图注、孤立标题、遮挡、裁切和乱码。XML正确、组图页码一致、PDF成功导出都不能代替视觉验收。修改后重新渲染，最终结果以最后一次检查为准。

首次建立或修改导出流程时，按[版式回归](references/layout.md#回归场景)用相同输入和配置重复验证。默认只交付用户要求的 Word，PDF、截图与核验记录留在运行目录。按需更新项目 Handoff，标明待审定内容和未完成的验证，遵守项目 Git 边界。
