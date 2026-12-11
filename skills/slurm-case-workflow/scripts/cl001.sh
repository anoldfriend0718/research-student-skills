#!/usr/bin/env bash
set -euo pipefail
umask 077

cluster=${CL001_SSH_HOST:-}
lan_device=${CL001_LAN_DEVICE:-}
root=cl001-cases
ssh_options=(-o BatchMode=yes -o ConnectTimeout=8 -o ForwardAgent=no -o StrictHostKeyChecking=yes -o ProxyJump=none -o ProxyCommand=none)
rsync_shell="ssh ${ssh_options[*]}"

usage() {
    cat <<'HELP'
在 Linux 工作站宿主设置 CL001_SSH_HOST 和 CL001_LAN_DEVICE 后运行
  cl001.sh preflight
  cl001.sh stage CASE INPUT_DIR
  cl001.sh check CASE [SCRIPT]
  cl001.sh submit CASE [SCRIPT]
  cl001.sh status JOB_ID
  cl001.sh fetch CASE DEST_DIR RESULT [RESULT ...]
HELP
}

fail() { printf '%s\n' "$*" >&2; exit 2; }

remote() {
    local command='bash -s --' arg
    for arg in "$@"; do
        command+=" '"${arg//\'/\'\\\'\'}"'"
    done
    ssh "${ssh_options[@]}" "$cluster" "$command"
}

case_id() { [[ $1 =~ ^[[:alnum:]][[:alnum:]._-]{0,63}$ ]] || fail "无效的 CASE $1"; }

verify_route() {
    [[ -n $cluster ]] || fail '请先设置 CL001_SSH_HOST 为已有的集群 SSH 别名'
    [[ -n $lan_device ]] || fail '请先设置 CL001_LAN_DEVICE 为工作站局域网网口'
    [[ $cluster =~ ^[[:alnum:]][[:alnum:]._-]*$ ]] || fail 'CL001_SSH_HOST 必须是已有的 SSH 别名'
    local host route
    host=$(ssh "${ssh_options[@]}" -G "$cluster" 2>/dev/null | awk '$1 == "hostname" {print $2}')
    [[ $host =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail 'SSH 别名需解析为已确认的集群 IPv4 地址'
    route=$(ip -4 route get "$host")
    [[ " $route " == *" dev $lan_device "* && " $route " != *' via '* ]] || fail "集群路径未命中直连局域网口 $lan_device，实测 $route"
    printf '%s\n' "$route"
}

checked_path() {
    case "/$1/" in
        *//*|*/../*|*/./*) fail "需要算例内的规范相对路径 $1" ;;
    esac
    [[ $1 != *$'\n'* && $1 != *$'\r'* && $1 != .cl001-* ]] || fail "无效路径 $1"
}

action=${1:-help}
if (($#)); then shift; fi
case "$action" in
    preflight|stage|check|submit|status|fetch) verify_route ;;
esac
case "$action" in
    help|-h|--help) usage ;;
    preflight)
        (($# == 0)) || fail 'preflight 不接受路径参数'
        command -v rsync >/dev/null
        printf 'WS host=%s account=%s\n' "$(hostname -s)" "$(id -un)"
        remote <<'REMOTE'
set -euo pipefail
printf 'CL host=%s account=%s home=%s\n' "$(hostname -s)" "$(id -un)" "$HOME"
printf 'SSH_CONNECTION=%s\n' "$SSH_CONNECTION"
ip -4 route get "${SSH_CONNECTION%% *}"
command -v rsync flock sbatch squeue sacct sinfo
sinfo -h -o '%P|%a|%l|%D|%t'
REMOTE
        ;;
    stage)
        (($# == 2)) || fail '用法 stage CASE INPUT_DIR'
        case_id "$1"
        case_name=$1
        [[ -d $2 && ! -L $2 ]] || fail '输入必须是实际目录'
        src=$(realpath -e -- "$2")
        [[ $src != / && $src != "$HOME" ]] || fail '请选择专用算例目录'
        invalid=$(find "$src" \( ! -type f ! -type d -o -name '.cl001-*' \) -print -quit)
        [[ -z $invalid ]] || fail "输入包含链接、特殊文件或保留名称 $invalid"
        incoming=$(remote "$root" "$case_name" <<'REMOTE'
set -euo pipefail
umask 077
cd "$HOME"
[[ ! -L $1 ]]
mkdir -p -- "$1"
[[ ! -e $1/$2 && ! -L $1/$2 ]] || { echo '已存在同名算例，请使用其他 CASE' >&2; exit 2; }
mktemp -d -- "$1/.$2.incoming.XXXXXXXX"
REMOTE
)
        [[ $incoming == "$root/.$case_name.incoming."???????? && $incoming != *$'\n'* ]] || fail '集群未回报有效的暂存路径'
        printf '集群暂存目录 ~/%s\n' "$incoming"
        rsync -rt -s --info=stats1 -e "$rsync_shell" -- "$src/" "$cluster:$incoming/"
        remote "$root" "$case_name" "$incoming" <<'REMOTE'
set -euo pipefail
cd "$HOME"
mv -T --no-clobber -- "$3" "$1/$2"
[[ ! -d $3 ]] || { echo '算例目录被并发创建，暂存目录已保留' >&2; exit 2; }
printf 'case_dir=%s/%s/%s\n' "$HOME" "$1" "$2"
REMOTE
        ;;
    check|submit)
        (($# >= 1 && $# <= 2)) || fail "用法 $action CASE [SCRIPT]"
        case_id "$1"
        batch=${2:-job.slurm}
        checked_path "$batch"
        remote "$root" "$1" "$batch" "$action" <<'REMOTE'
set -euo pipefail
umask 077
dir="$HOME/$1/$2"
batch=$(realpath -e -- "$dir/$3")
[[ $batch == "$dir/"* && -f $batch ]]
if [[ $4 == check ]]; then
    sbatch --test-only --chdir="$dir" "$batch"
    exit
fi
cd "$dir"
(
    flock -x 9
    if [[ -s .cl001-job-id ]]; then
        printf 'existing_job_id=%s\n' "$(cat .cl001-job-id)"
        exit 0
    fi
    [[ ! -e .cl001-submitted ]] || { echo '发现未确认的提交，先核查 Slurm 作业与 WorkDir' >&2; exit 2; }
    (set -o noclobber; date -Iseconds > .cl001-submitted)
    job=$(sbatch --parsable --chdir="$dir" "$batch")
    [[ $job =~ ^[0-9]+(\;[[:alnum:]._-]+)?$ ]] || { printf '无法解析作业回执 %s\n' "$job" >&2; exit 2; }
    job=${job%%;*}
    printf '%s\n' "$job" > .cl001-job-id
    printf 'submitted_job_id=%s\n' "$job"
) 9>.cl001-submit.lock
REMOTE
        ;;
    status)
        (($# == 1)) && [[ $1 =~ ^[0-9]+$ ]] || fail '用法 status JOB_ID'
        remote "$1" <<'REMOTE'
set -u
printf '%s\n' '--- squeue ---'
squeue -h -j "$1" -o '%i|%P|%T|%R' || true
printf '%s\n' '--- sacct ---'
sacct -X -nP -j "$1" -o JobID,Partition,State,ExitCode,Elapsed,NodeList
REMOTE
        ;;
    fetch)
        (($# >= 3)) || fail '用法 fetch CASE DEST_DIR RESULT [RESULT ...]'
        case_id "$1"
        case_name=$1
        dst=$2
        shift 2
        sources=()
        for item in "$@"; do
            checked_path "$item"
            sources+=("$cluster:$root/$case_name/./$item")
        done
        remote "$root" "$case_name" "$@" <<'REMOTE'
set -euo pipefail
dir="$HOME/$1/$2"
shift 2
for item in "$@"; do
    path=$(realpath -e -- "$dir/$item")
    [[ $path == "$dir/$item" && ( -d $path || -f $path ) ]]
    [[ -z $(find "$path" \( ! -type f ! -type d \) -print -quit) ]]
done
REMOTE
        mkdir -- "$dst"
        rsync -rtsR --info=stats1 -e "$rsync_shell" -- "${sources[@]}" "$dst/"
        printf 'result_dir=%s\n' "$(realpath -e -- "$dst")"
        ;;
    *) usage >&2; fail "未知子命令 $action" ;;
esac
