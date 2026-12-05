# EndNote原生流程

## 文献身份与记录

- 失效REF先追溯历史原稿中的同名书签和参考文献段落，不根据主题猜编号。
- 先只读查用户库，再核对出版社/Crossref与必要全文。区别在线年份和卷期年份、首末页与文章号、文章总页数与引用页码。
- 检查Traveling Library时兼顾`w:instrText`、嵌套`EN.CITE.DATA`以及`w:fldChar/w:fldData`中编码的数据；只搜可读域代码未找到作者，不能据此判定文献缺失。读取编码内容用于核验，不手工改造payload。记录号属于具体库，同一DOI在不同库可能有不同记录号，必须连同库身份核对。
- 一个域的指令可能被Word拆到多个`instrText`节点。比较域代码时按begin/separate/end边界拼接完整指令，并对`fldData`解码比较；只统计单个以`ADDIN EN.`开头的节点会把正常分段误报为引用丢失或变化。
- 无DOI论文保留可追溯的作者、题名、学校、年份和类型，注明独立核验程度；不编造DOI。
- RIS按正确类型生成，经EndNote自身Direct Export或原生导入写入。禁止写数据库。导入后重新查实际record number，不从顺序推算。
- 实验用独立库或关闭后的完整副本，主库保持原状。已有试验授权不需要每步重复确认。

## 插入与排版

1. 探测Word、EndNote/CWYW并枚举已安装ens。未知样式会弹窗，不猜名称；中文格式不因脚本默认IEEE而被替换。
2. 建立位置ID、单篇/合并引用、准确记录号映射。
3. 重建已有引用时先用CWYW `ENUnformatCitations`，再映射临时引用。不要手工制造EN.CITE payload或编辑Traveling Library冒充原生插入。
4. CWYW `ENFormatBibliography` 生成带真实记录的引用域和书目；再次更新须稳定。
5. 元数据修正在试验库通过EndNote原生路径完成，再生成书目。只改可见文献表会被下次更新覆盖。

若主稿原输出样式未安装，不因工具默认值把整篇换成IEEE或Numbered。需要局部原生引用时，可先检查能否复用已核验的完整引用域；如使用隔离donor经CWYW生成后导入，必须核对真实文献身份、主稿预期编号、原位标记以及参考文献表对应项。donor二次更新稳定只验证donor，不能宣称主稿全文CWYW重排已通过；未执行的全文刷新和跨库身份风险单独记录。禁止手工修改donor的编号结果或Traveling Library来凑目标编号。

## 分节、隐藏引用与计数

- 真实Word分节符加“每节生成书目”样式，产生 `ADDIN EN.SECTION.REFLIST`。从安装的样式中枚举并试用适用的分节书目样式，刷新后复核各节书目。
- 文献表放各节末尾。若原稿全文末尾分列两节而要求自动更新，先说明位置差异并确定选择，不擅自合并编号。
- 分节字段不能套用“必须恰好一个EN.REFLIST”校验。检查字段类型、节归属、重启编号、条目身份和数量。
- 原未定位引用条目可用官方bibliography-only语法 `{Author, Year #record@@hidden}` 保留，不代表它已支持正文某个论断；记录此类清单。
- 合并引用为 `{Author, Year #record; Author, Year #record}`。相邻临时引用可能被EndNote合并成一个字段，因此同时核对字段数、Cite记录数、可见位置和隐藏条目，不能假定临时组数等于最终域数。
- 中文作者与无DOI学位论文可由原生CWYW处理，先验证实际记录；无DOI不等于身份未核对。
- 删除修订中的引用单独统计。EN.CITE.DATA是嵌套数据，不能重复计为一处引用。

## 验收与依据

- 在Word读取引用的可见结果、节号、记录号和题名/DOI，核对链接目标。
- 隐藏项应为原生 `Cite Hidden="1"` 且结果为空，不能用白字或隐藏字体伪装。
- 二次更新后编号、条目顺序及身份稳定，无临时标记/引用报错。图表公式SEQ/REF另行更新。
- 分节文献表边界的空段落若继承标题样式，会出现空标题编号；只清除这些段落的标题/列表格式，保留跨段落EndNote域的起止标记。
- 中文模板可能同时设置按字符和按磅的缩进。只改`FirstLineIndent`未必清除继承的字符首行缩进；显式检查`CharacterUnitFirstLineIndent`、`CharacterUnitLeftIndent`及`EndNote Bibliography`样式，并以重开后CWYW实际返回的缩进和PDF为准。
- 官方语法：https://docs.endnote.com/docs/endnote/2025/v1/windows/en/content/09word/components_ofatempcite.htm
- 原生字段：https://docs.endnote.com/docs/endnote/2025/v1/windows/en/content/09word/field_codes.htm
