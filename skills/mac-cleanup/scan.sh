#!/bin/bash
# 电脑清理 · 补充扫描：只读，一个字节都不删。
# 量这几块：
#   家目录全貌（含隐藏文件夹）、Library 里各 app 的数据、隐藏文件夹里的大户、
#   单个大文件（含 Library 和隐藏文件夹）、疑似重复下载、网页附件文件夹（xxx_files）、
#   Claude Code 对话记录、家目录以外的空间。
# 用法：bash scan.sh [单个文件门槛，默认 1G，可写 500M]
# 沙盒里能跑；系统权限（TCC）挡住的文件夹会少算。bash 3.2 能跑。
set -u
MIN="${1:-1G}"
KEEP="$HOME/.mac-cleanup/keep.txt"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/mac-cleanup.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
TAB="$(printf '\t')"

hk () { awk -v k="${1:-0}" 'BEGIN{split("K M G T",u);s=k;i=1;while(s>=1024&&i<4){s/=1024;i++};printf("%.1f%s",s,u[i])}'; }

# keep.txt：用户说过「留着，以后别再问」的路径，一行一个绝对路径，# 开头是注释
kept () {
  [ -f "$KEEP" ] || return 1
  local k
  while IFS= read -r k || [ -n "$k" ]; do
    case "$k" in ''|\#*) continue ;; esac
    case "$1" in "$k"|"$k"/*) return 0 ;; esac
  done < "$KEEP"
  return 1
}
mark () { if kept "$1"; then printf '  ★说过留着'; fi; }

# 读「KB<TAB>路径」，打成一行一条
show_kb () {
  while IFS="$TAB" read -r kb p; do
    [ -n "$p" ] || continue
    printf '  %8s  %s%s\n' "$(hk "$kb")" "$p" "$(mark "$p")"
  done
}
# 读「512字节块数<TAB>日期<TAB>路径」（stat -f %b），打成一行一条
show_blk () {
  while IFS="$TAB" read -r blk m p; do
    [ -n "$p" ] || continue
    printf '  %8s  %s  %s%s\n' "$(hk $((blk / 2)))" "$m" "$p" "$(mark "$p")"
  done
}

echo "================ 电脑清理 · 补充扫描（只读） ================"
DV=/System/Volumes/Data; [ -d "$DV" ] || DV=/
set -- $(df -k "$DV" | awk 'NR==2{print $2, $3, $4}')
tot=$1; used=$2; avail=$3
echo "磁盘：共 $(hk "$tot")，已用 $(hk "$used")，还剩 $(hk "$avail")"
echo "（正在量家目录，要一两分钟……）"

# 一趟 du 量到第三层，后面几节都从这份里取
du -x -k -d 3 "$HOME" 2>/dev/null > "$TMP/du"
home_kb=$(awk -F"$TAB" -v h="$HOME" '$2==h{print $1}' "$TMP/du")

# at_depth <层数> [正则，匹配去掉「家目录/」之后的部分] [最小 KB]
at_depth () {
  awk -F"$TAB" -v h="$HOME/" -v d="$1" -v re="${2:-.}" -v min="${3:-0}" '
    index($2,h)==1 { r=substr($2,length(h)+1); n=gsub("/","/",r);
                     if (n==d-1 && r ~ re && $1+0>=min+0) print $1 "\t" $2 }' "$TMP/du" | sort -rn
}

echo
echo "===== 1. 家目录第一层（含隐藏文件夹），前 15 ====="
echo "  家目录合计 $(hk "${home_kb:-0}")"
at_depth 1 | head -15 | show_kb

echo
echo "===== 2. Library 里各个 app 的数据（≥500M） ====="
echo "  多半是 app 自己的数据，不是缓存。认得的见 SKILL.md「认得的大户」。"
at_depth 3 '^Library/(Containers|Group Containers|Application Support)/' 512000 | head -20 | show_kb

echo
echo "===== 3. 隐藏文件夹里的大户（≥500M） ====="
at_depth 2 '^[.]' 512000 | head -12 | show_kb

echo
echo "===== 4. 单个大文件（≥${MIN}，整个家目录，含 Library 和隐藏文件夹），前 30 ====="
echo "  格式：实际占用  最后修改日期  路径"
find "$HOME" -xdev -type f -size +"$MIN" -exec stat -f "%b${TAB}%Sm${TAB}%N" -t '%Y-%m-%d' {} + 2>/dev/null \
  | sort -rn | head -30 | show_blk

echo
echo "===== 5. 疑似重复下载（下载 / 桌面 / 文稿，两层内） ====="
echo "  名字里带 (1)、--1-、copy、副本的，拿去掉后缀的同名原件来比："
echo "    一模一样   = 单个文件，逐字节相同"
echo "    数量大小同 = 文件夹，文件数和总字节数都跟原件一样（很可能是同一份，没逐字节比）"
echo "    内容不同   = 原件在，但不一样——可能是更新的版本，要单独问"
echo "    没原件     = 找不到去掉后缀的同名东西"
# 内部标签一律用英文：macOS 自带的 awk 比较中文字符串会把不同的字当成相等
dir_sig () { find "$1" -type f -exec stat -f %z {} + 2>/dev/null | awk '{n++; s+=$1} END{print n+0, s+0}'; }
label () { case "$1" in SAME) printf '一模一样' ;; LIKE) printf '数量大小同' ;; DIFF) printf '内容不同' ;; *) printf '没原件' ;; esac; }
find "$HOME/Downloads" "$HOME/Desktop" "$HOME/Documents" -maxdepth 2 \
  \( -name '*([0-9])*' -o -name '*([0-9][0-9])*' -o -name '*--[0-9]-*' -o -name '*--[0-9][0-9]-*' \
     -o -name '* copy*' -o -name '*副本*' \) -prune -print 2>/dev/null > "$TMP/dups"
while IFS= read -r p; do
  [ -n "$p" ] || continue
  kb=$(du -sk "$p" 2>/dev/null | awk '{print $1}')
  d=$(dirname "$p"); b=$(basename "$p")
  o=$(printf '%s' "$b" | sed -E 's/ ?\([0-9]+\)//; s/--[0-9]+-//; s/ copy( [0-9]+)?//; s/的副本//; s/ ?副本( ?[0-9]+)?//')
  tag=NONE
  if [ "$o" != "$b" ] && [ -e "$d/$o" ]; then
    tag=DIFF
    if [ -f "$p" ] && [ -f "$d/$o" ]; then
      cmp -s "$p" "$d/$o" && tag=SAME
    elif [ -d "$p" ] && [ -d "$d/$o" ]; then
      [ "$(dir_sig "$p")" = "$(dir_sig "$d/$o")" ] && tag=LIKE
    fi
  fi
  printf '%s\t%s\t%s\n' "${kb:-0}" "$tag" "$p"
done < "$TMP/dups" | sort -rn > "$TMP/dups2"
if [ -s "$TMP/dups2" ]; then
  awk -F"$TAB" '{n++; s+=$1; c[$2]++; z[$2]+=$1}
    END{printf "  共 %d 个 %.1fG：一模一样 %d 个 %.1fG · 数量大小同 %d 个 %.1fG · 内容不同 %d 个 %.1fG · 没原件 %d 个 %.1fG\n",
        n, s/1048576, c["SAME"], z["SAME"]/1048576, c["LIKE"], z["LIKE"]/1048576,
        c["DIFF"], z["DIFF"]/1048576, c["NONE"], z["NONE"]/1048576}' "$TMP/dups2"
  head -25 "$TMP/dups2" | while IFS="$TAB" read -r kb tag p; do
    printf '  %8s  %s  %s%s\n' "$(hk "$kb")" "$(label "$tag")" "$p" "$(mark "$p")"
  done
else
  echo "  （没有）"
fi

echo
echo "===== 6. 网页附件文件夹（xxx_files，下载 / 桌面 / 文稿，两层内） ====="
echo "  「存储为完整网页」或 R Markdown / Quarto 导出 HTML 时，跟同名 .html 配对的附件。"
echo "  只删文件夹、留着 .html，网页打开会缺图缺样式；要删就成对删。跟第 5 节可能有重叠。"
find "$HOME/Downloads" "$HOME/Desktop" "$HOME/Documents" -maxdepth 2 -type d -name '*_files' -prune -print 2>/dev/null > "$TMP/files"
while IFS= read -r p; do
  [ -n "$p" ] || continue
  kb=$(du -sk "$p" 2>/dev/null | awk '{print $1}')
  if [ -e "${p%_files}.html" ] || [ -e "${p%_files}.htm" ]; then tag="配着.html"; else tag="没有.html"; fi
  printf '%s\t%s\t%s\n' "${kb:-0}" "$tag" "$p"
done < "$TMP/files" | sort -rn > "$TMP/files2"
if [ -s "$TMP/files2" ]; then
  awk -F"$TAB" '{n++; s+=$1} END{printf "  共 %d 个，%.1fG\n", n, s/1048576}' "$TMP/files2"
  head -15 "$TMP/files2" | while IFS="$TAB" read -r kb tag p; do
    printf '  %8s  %-8s  %s%s\n' "$(hk "$kb")" "$tag" "$p" "$(mark "$p")"
  done
else
  echo "  （没有）"
fi

CP="$HOME/.claude/projects"
if [ -d "$CP" ]; then
  echo
  echo "===== 7. Claude Code 对话记录（~/.claude/projects） ====="
  echo "  合计 $(hk "$(du -sk "$CP" 2>/dev/null | cut -f1)")；单个 ≥100M 的："
  find "$CP" -type f -name '*.jsonl' -size +100M -exec stat -f "%b${TAB}%Sm${TAB}%N" -t '%Y-%m-%d' {} + 2>/dev/null \
    | sort -rn | head -10 | show_blk
  old=$(find "$CP" -type f -name '*.jsonl' -mtime +30 -exec du -sk {} + 2>/dev/null | awk '{s+=$1} END{print s+0}')
  echo "  30 天没动过的对话记录共 $(hk "$old")"
  cpd=$(grep -o '"cleanupPeriodDays"[^,}]*' "$HOME/.claude/settings.json" 2>/dev/null)
  echo "  自动清理设置：${cpd:-没设（默认 30 天，启动时删更老的）}"
fi

echo
echo "===== 8. 家目录以外 ====="
apps_kb=$(du -sk /Applications 2>/dev/null | cut -f1)
other=$(( used - ${home_kb:-0} - ${apps_kb:-0} )); [ "$other" -lt 0 ] && other=0
echo "  已用 $(hk "$used") ≈ 家目录 $(hk "${home_kb:-0}") + 应用程序 $(hk "${apps_kb:-0}") + 其他 $(hk "$other")"
echo "  「其他」是系统、/Library、别的用户、虚拟内存、快照这些，macOS 自己管，别 sudo 去删。"
snaps=$(tmutil listlocalsnapshots / 2>/dev/null | grep -c 'com.apple')
echo "  本地快照 ${snaps:-0} 个（Time Machine / 系统更新留的，macOS 会自己清）"

if [ -f "$KEEP" ]; then
  echo
  echo "===== 你说过留着、以后别再问的（${KEEP}） ====="
  while IFS= read -r k || [ -n "$k" ]; do
    case "$k" in ''|\#*) continue ;; esac
    if [ -e "$k" ]; then printf '  %8s  %s\n' "$(hk "$(du -sk "$k" 2>/dev/null | cut -f1)")" "$k"; else echo "  （已经不在了）$k"; fi
  done < "$KEEP"
fi

echo
echo "------------------------------------------------------------"
echo "注：邮件、信息、照片这类有系统权限保护的文件夹可能少算；要真数就关沙盒再跑，"
echo "或者给终端开「系统设置 › 隐私与安全性 › 完全磁盘访问权限」。"
