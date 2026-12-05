# 统一文献全文获取流程

1. 提取 URL、DOI、本地目录、队列表以及下载、书目信息或阅读意图。先检查目录是否同时包含 `download_queue.tsv` 和 `cnki_link_audit.tsv`。
2. 知网队列或知网页面交给 `$cnki-live-session-pdf-downloader`。先用已授权会话处理一条，核验文件头与结果表。
3. ScienceDirect、IEEE 等受支持的出版社页面如需用当前授权浏览器会话保存 PDF，交给 `$sciencedirect-live-session-fetcher`。查看其当前支持范围，先单条探测。
4. DOI、确切题名、PMID 或开放全文入口交给 `$nature-downloader` 选择获取方式。只有主题词时，先检索并确认文献身份。只需元数据或题录时，核对并交付用户需要的字段与格式即可。
5. 已有 PDF、HTML 或正文，按用户要求精读、翻译或制作中英对照。若只有标识符或链接，先取得并核验作者授权、开放或机构许可的全文。
6. 记录实际结果。区分已验证的下载、已查到的元数据或链接、访问受限，以及需要补充身份的文献。
