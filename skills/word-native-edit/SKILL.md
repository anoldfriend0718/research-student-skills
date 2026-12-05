---
name: word-native-edit
description: 在现有Word副本中直接增改科研、技术或课程文档，保留原位字体颜色、高亮等审稿标记；按要求开启原生修订并保留文字及MathType/OMML公式替换痕迹，规范MathType符号表并核查实际字体、字号和内部颜色，维护编号、交叉引用和原生EndNote文献；支持后台验收。不用于先转Markdown再重建整篇文档。
---

# Word原生编辑与引用维护

直接编辑用户指定的DOCX工作副本，交付可继续编辑、可更新编号和文献域的Word。正文内容、数学关系和文献身份需要有来源；外观正确不能替代原生域及回读验证。

## 确定范围

- 分清原稿、学生补充、工作副本和最终文件。已有继续编辑副本的授权时直接执行；首次改动保留备份。
- 以本轮实际磁盘稿建立哈希与修订基线；用户在Word中另行保存后，不沿用上轮交付哈希强行回退。Markdown、Word和图件各自记录同步截点；只改Word时明确哪些文字尚未回写Markdown。
- 清点章节、公式图表、书签、REF/SEQ、EndNote、MathType/OMML、修订和图片。用 `scripts/audit_docx.py` 留下主文档结构基线；其范围与修订计数限制见[内容与编号](references/content-and-numbering.md)。页眉页脚等部件需额外检查，脚本结果不代替Word更新验收。
- 将新增内容与上下文符号、单位、工况和编号对应。标定结果不能说成独立验证；用户暂不处理的问题保持原样。
- 并行工作划定不同副本和工作目录，由一个整合者从已验证的最新副本接续，不能同时修改同一DOCX再覆盖。

- 按教学日历更新往年大作业、课程通知等模板时，读[课程模板年度更新](references/content-and-numbering.md#课程模板年度更新)：按字段区分本学期安排、课程大纲要求和仍沿用的旧模板内容。

## 编辑路径

- 默认保留原位字体颜色、高亮、底纹及其审稿标记含义；返修稿或存在分色标记时，读[审稿标记与格式继承](references/reviewer-markup.md)，按原位置逐片段继承，不统一为黑字、不清除高亮、不猜颜色对应的审稿人。新旧公式对象和编号也需保留各自所在位置的标记。
- 用户明确说“修订模式”“保留修改痕迹”“打开修订”或“Track Changes”时，先读[修订模式与公式替换](references/tracked-revisions.md)，在工作副本开启原生修订后再编辑，交付时保持未接受状态；仅说“修订论文/修改意见”不自动等于要求开启Track Changes。已有修订仍须保留。
- 用限定范围的OOXML修改或隐藏Word COM。不要为方便替换而重写整段，丢掉OLE、域、修订、书签或格式。
- 修订模式下，直接改OOXML或MathType嵌入二进制不会自动生成Word修订；优先通过Word记录准确范围的删除与插入。MathType按原生对象替换记录旧式与新式，不承诺OLE内部逐符号红线。
- MathType沿用原生OLE，优先完整复制学生附件中的公式；新建公式用已验证SDK/现有公式技能。OMML保持OMML，不降为图片。
- 用户偏好MathType、询问希腊/拉丁变量外观或要求新罗马字体时，读[公式、符号表与字体验收](references/math-fonts.md)：优先按其偏好处理完整变量，分别核对拉丁字体、数学符号字体、字号基线及对象内部颜色；用 `scripts/audit_fonts.py` 配合Word导出PDF核查实际字体。原有OMML仅在用户授权转换时改为真正MathType对象。
- 检查子图编号、Eq./Fig.引用或全文学术格式时，读[学术文字与语义排版](references/academic-typography.md)。先在段落上下文识别标签、变量、单位和材料缩写，再映射到run；禁止按孤立run中的单字母批量套用变量斜体。
- 调整符号表中公式与解释的对齐时，读[符号表对齐与分页](references/nomenclature-tables.md)。优先处理单元格垂直对齐、段落间距及分页，不用空格/空行凑位置，不因单元格错位就重建或缩放MathType对象；保护单元格结束标记并实际验证接受修订后的表结构。
- 增改、公式及图表编号读 [内容与编号](references/content-and-numbering.md)；文献身份、插入与分节文献表读 [EndNote流程](references/endnote-native.md)。
- 用户要求不抢鼠标时读 [后台运行](references/background-windows.md)：隐藏Word或独立桌面，agent-desktop仅默认语义操作。不能自动回退到前台、真实键鼠或剪贴板。
- `python scripts/ooxml_ole_guard.py <inspect-ole|audit-rels|transplant-toc|scan-blank-pages> ...` 仅在保存前后核对 OLE 签名或包内关系、实测 Word 保存改写对象几何等属性而需回写 TOC 缓存，或需扫描大文档 PDF 空白页时使用。脚本与 `markdown-report-to-word/scripts/ooxml_ole_guard.py` 保持同源镜像。对象与目录操作见[对象签名与目录缓存](references/math-fonts.md#对象复用与目录缓存)。
- 勘误横跨多个 run 时，按需读[跨-run 精确勘误](references/academic-typography.md#跨-run-精确勘误)，核对命中数与格式边界。
- 多章长文档或明确要求出版交稿时，按需读[大文档隔离分页](references/background-windows.md#大文档隔离分页)，核对 Word 进程归属与分段 PDF。

## 验收

1. 核对限定差异、源文件哈希、图片/OLE二进制、未改正文及修订。
   有审稿标记时，检查目标位置修改前后的有效颜色、高亮/底纹及其来源样式；段内混合标记须逐片段核对，不能以全篇颜色计数相同代替验收。
   要求修订模式时，另验文字和公式修改均有原生修订、作者及位置可核对；公式在独立验收副本中检查接受/拒绝后分别保留新式/恢复旧式，不能仅凭修订计数验收。
2. 用Word打开并更新受影响的SEQ/REF；文献由CWYW生成，保存关闭后重开，检查编号、书签目标和引用身份。
3. 实际执行第二次更新，核对编号、文献数量和顺序稳定。图表公式域与EndNote域分别验收。
4. 导出PDF，查看变化页和分页边界：公式裁切、右侧编号、孤立题注、文献分节。与已看基线像素一致的页面可复用检查。
5. 交付一个主副本和简短结果，保留映射、来源与审计。未验证项或原稿问题如实说明。
   当前内容正确与修订可完整回退分别判定。叠加旧格式修订的恢复检查失败时保留失败结果与原基线，只将派生件标为有已知限制的审阅副本；先做代表性小样，不反复重跑全文尝试碰运气。

## 相关技能边界

需要新增引用时，通过已安装的 EndNote Word 插件完成 Cite While You Write（CWYW），并按[原生引文流程](references/endnote-native.md)校验文献身份、样式和字段。

按 Markdown 或定稿重新生成可编辑 Word 时，使用 `markdown-report-to-word`。现有 Word 的局部修改、修订、审稿标记和 EndNote 域维护由本技能处理。
