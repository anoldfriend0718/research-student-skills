---
name: cl001-lan-workflow-student
description: 从 WS-002 Linux 宿主经局域网上传算例到 CL-001 学生个人目录，提交或查询 Slurm 作业，并将选定结果回传工作站。适用于课题组学生使用自己的获准账户；不办理开账号、账号清理或网络配置。
---

# WS-002 与 CL-001 算例工作流（学生版）

## 选择执行端

- **在 WS-002 Linux 宿主**执行随包工具 [cl001.sh](scripts/cl001.sh)。Windows 和 Podman 桌面可通过各自已配置的 SSH 入口发命令到 WS-002 宿主。算例和结果文件在两台 Linux 机器之间传输。文件现只在 Windows 或容器里时，先识别所在运行面和宿主可用路径，明确首次移交的路径和大小。
- 使用**自己的**两端账户。工具默认使用宿主 SSH 别名 `cl001`，也可通过 `CL001_SSH_HOST` 指向本人已配置的别名。先核实 `ssh -G` 的目标、用户、密钥与 `ProxyJump`/`ProxyCommand`；集群端点应为管理员确认的局域网地址，账户应与本人一致。
- 运行 `preflight` 核对两端主机、集群账户、`SSH_CONNECTION` 和双向 IPv4 选路。工具要求宿主直连局域网，默认网口为 `eno2`；遇到已获准的不同网口时，用 `CL001_LAN_DEVICE` 显式指定。若选路、免交互认证或主机指纹核对失败，先说明观察结果并停在传输前。维护 SSH 配置、交换机及账户由管理员另行处理。

## 按用户交办的阶段执行

在 WS-002 宿主使用 `bash ~/.codex/skills/cl001-lan-workflow-student/scripts/cl001.sh 子命令`。以下 `cl001.sh` 表示这个入口。

| 子命令 | 用法与结果 |
| --- | --- |
| `preflight` | 只读检查直连、依赖和分区。 |
| `stage CASE INPUT_DIR` | 上传指定算例目录到集群自己的 `~/cl001-cases/CASE/`。`CASE` 用英文字母、数字、点、下划线或连字符，开头为字母或数字。上传在独立临时目录进行，成功后才启用，已有算例目录保留。 |
| `check CASE [SCRIPT]` | 使用 `sbatch --test-only` 检查调度条件，默认脚本为 `job.slurm`。 |
| `submit CASE [SCRIPT]` | 调用 `sbatch --parsable`，记录 Job ID。只在用户授权本次提交后执行。一个 `CASE` 对应一次提交，确认独立重跑时使用新 `CASE`。 |
| `status JOB_ID` | 查 `squeue` 和 `sacct`。确认 `COMPLETED`、退出码 `0:0` 及预期结果日志；`squeue` 空表或 Job ID 本身不代表成功完成。 |
| `fetch CASE DEST_DIR RESULT [...]` | 仅从集群回传列出的文件或目录，参数 `RESULT` 为算例目录内相对路径。目标为 WS-002 宿主上的新目录，保留相对路径。 |

示例顺序为 `stage demo /path/to/prepared-case` → `check demo` → `submit demo` → `status JOB_ID` → `fetch demo /path/to/new-output results/log.txt`。占位路径和 Job ID 换成实际值。

## 提交、回传与异常处理

- 提交前核对输入格式、依赖文件、求解器与许可证、分区、核数、内存、最长运行时间和输出路径。本地文件是 Fluent 的 `.dat` 时，核对配套算例及 journal 是否齐备；COMSOL 等求解器沿用自己的受验模板。示例资源参数和历史队列状态不作为当前依据。大型正式算例按用户授意做预检或小算例，初次诊断可用明确标注的合成输入。
- 上传仅包含用户指定的准备目录。正式数据传输前，核对源目录大小、两端空间及可能的重名。重要输入和交付文件按需独立计算两端 SHA-256。校验与 SCP/rsync 传输耗时分别记录，实测速度注明大小、方向、网口与压缩状态。
- 若提交中途断线或没有回读到 Job ID，先查已写入的作业收据以及本人作业的时间、名称和 `WorkDir`。对应关系仍不明时保留现场；同一个算例不能盲目重提。结果回传只选作业已经写完的产物。
- 汇报实际传输路径、Job ID、状态、节点、文件位置及核验结果。普通学生只看本人账号可见的信息；账号开通、回收、目录共享权限及代提交另按管理员和本次任务授权办理。
