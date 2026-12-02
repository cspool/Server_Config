# >>> 开发容器快捷入口 (仅宿主机) >>>
if [ ! -f /.dockerenv ] && ! grep -qE 'docker|containerd|kubepods' /proc/1/cgroup 2>/dev/null; then

  # 列出开发容器
  dls() { docker ps --format '{{.Names}}\t{{.Status}}' | grep -vE 'paper-analysis|beyond' | column -t; }

  # 进容器普通 shell:  dsh MLX_chipyard_dev
  dsh() { [ -n "$1" ] || { echo "用法: dsh <容器>"; dls; return 1; }; docker exec -it "$1" bash -l; }

  # 进容器 tmux：优先同名会话，其次同名组最近活跃的会话，否则新建。
  dtm() {
    [ -n "$1" ] || { echo "用法: dtm <容器> [会话名, 默认 work]"; dls; return 1; }
    # docker exec 不继承宿主机 locale，显式启用 UTF-8，避免中文变成下划线。
    docker exec -it "$1" bash -c '
      session=$1
      if tmux has-session -t "=$session" 2>/dev/null; then
        exec tmux -u attach-session -t "=$session"
      fi
      target= newest=-1
      while IFS="|" read -r group activity id; do
        if [[ $group == "$session" ]] && (( activity > newest )); then
          target=$id
          newest=$activity
        fi
      done < <(tmux list-sessions -F "#{session_group}|#{session_activity}|#{session_id}" 2>/dev/null)
      if [[ -n $target ]]; then
        exec tmux -u attach-session -t "$target"
      fi
      exec tmux -u new-session -A -s "$session"
    ' bash "${2:-work}"
  }

  # work 由 Host 入口统一创建/接回 tmux，并在进入前同步 Orca。
  work() { "$HOME/.local/bin/work" "$@"; }
  work1() { work 1 "$@"; }
  work2() { work 2 "$@"; }
  work3() { work 3 "$@"; }
  work4() { work 4 "$@"; }

  # 看容器里有哪些 tmux 会话:  dtl GPDPU_dev
  dtl() { [ -n "$1" ] || { echo "用法: dtl <容器>"; return 1; }; docker exec "$1" tmux ls 2>/dev/null || echo "无 tmux 会话"; }
fi
# <<< 开发容器快捷入口 <<<
