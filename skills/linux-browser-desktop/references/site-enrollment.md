# 站点登记与恢复

## 站点配置

在已登录的同一个浏览器观察实际稳定入口和成功 UI。以下是结构示例，不是可直接沿用的认证域或成功证据：

```json
{
  "id": "example_portal",
  "url": "https://portal.example.edu/home",
  "authenticated_all": ["当前申请", "退出"],
  "institution_pattern": "Example University",
  "auto_recover": true,
  "trusted_login_hosts": ["sso.example.edu"],
  "evidence": "本次可见页面快照或截图的来源位置"
}
```

`authenticated_all` 要求全部模式命中；`authenticated_any` 为任一模式。选区分登录与公开页面的标志，避免“欢迎”“首页”等公开通用词。机构标志只说明机构身份可见，不证明任意文章有订阅。站点规则不能包含密码、cookie、token、个人证件号或支付信息。

`trusted_login_hosts` 默认空，不自动提交。可填确切主机；以点开头的后缀仅在用户已授权整个机构域且实际认证流有依据时使用。陌生出版商认证、机构选择、邮箱验证码等先观察再决定，不从学校场景自动套用。

```bash
python3 scripts/register_site.py --config /ABS/runtime/config.json --site /ABS/observed-site.json --receipt /ABS/new-enrollment-receipt.json
```

站点不存在才新增；替换同 ID 明确加 `--replace`。脚本验证结构、正则、稳定 URL、认证域，备份旧配置并做 CAS。守护下次周期加载新配置；需立即只读复查时，对已核 PID 的本守护进程发送 `SIGUSR1`，不重启浏览器。

## 普通 Allow 登记

当前脚本只支持已观察的 Chrome “Allow remote debugging?” 原生对话框。首次启用时先通过 Linux 原生截图观察完整窗口；不要拿网页内仿制按钮作为授权弹窗。

用现有 Linux 桌面技能捕获已识别的 Chrome 窗口，再用 `scripts/enroll_allow.py` 从这张截图生成精确模板。输入裁剪坐标和实际按钮中心必须来自这次图像观察。模板需同时覆盖浏览器内容区之外的原生区域和标题正文；主题、DPI、版本改变时失配并停止自动点击。Pillow 仅用于生成模板，守护运行无需它。

运行配置显式填写：

```json
{"normal_allow":{"enabled":true,"template":"normal-allow-template.json","chrome_executable":"/ABS/observed/chrome/executable"}}
```

默认禁用；没有本次观察与用户授权就不启用。网站“允许多个下载”等其他提示不受此模板覆盖，需要独立观察与实现，不能泛化点击 Allow。绝不绕过验证码、安全桌面或系统权限。

## 有限上游入口恢复

`url`使用实际成功的稳定落地页。可选`fallback_entries`最多两项，每项包含`id`、`portal_url`、`link_name`、`destination_hosts`，以及可选`activate_text`、`refresh`。守护仅在自有后台标签访问门户，读取当前真实链接并在同标签正常导航，保留上游Referer；不会从截图猜代理地址，也不会在每轮新开弹窗。503/502、入口跳转与认证状态分开；可见502 iframe也算网关失败，不能把外层200当成功。

实际人工验证会停止备用路径尝试。备用入口恢复成功不等于自动重登成功；仍保留原认证恢复预算，按第二次正常访问与明确过期证据验收。Javascript卡片或必须前台交互的WebVPN路径先人工协作实测并记录，不自动当作后台守护可执行路径。

本任务新建的检索/中转页确认用途完成后关闭；需要人工验证的页按用户决定保留或关闭。不得清理其他任务的页面。守护标签被关闭后应只重建一个自有后台标签，不复用已关闭对象或不断生成空白页。
