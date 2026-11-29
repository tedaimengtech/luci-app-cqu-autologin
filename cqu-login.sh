#!/bin/sh
# One-shot CQU campus network login for Linux/OpenWrt.

set +x
set +a
unset username password

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

cancel() {
    printf '\n已取消登录。\n' >&2
    exit 130
}

terminal_settings() {
    if [ "$password_input" = busybox-stty ]; then
        busybox stty "$@"
    else
        stty "$@"
    fi
}

restore_terminal() {
    terminal_settings "$tty_state" 2>/dev/null
}

has_silent_read() (
    # Probe with a real input line so EOF is not mistaken for an unsupported option.
    IFS= read -r -s -p '' probe <<'EOF'
probe
EOF
)

# Write a curl config entry without exposing its value in curl's arguments.
curl_field() {
    printf 'data-urlencode = "%s=' "$1"
    printf '%s' "$2" | sed 's/[\\"]/\\&/g'
    printf '"\n'
}

# Encode bytes, including non-ASCII credentials, without external utilities.
wget_field() (
    LC_ALL=C
    export LC_ALL
    value=$2
    printf '%s=' "$1"
    while [ -n "$value" ]; do
        rest=${value#?}
        byte=${value%"$rest"}
        printf '%%%02X' "'$byte"
        value=$rest
    done
    printf '&'
)

request_fields() {
    "$1" callback dr1004
    "$1" login_method 1
    "$1" user_account ",0,$username"
    "$1" user_password "$password"
    "$1" wlan_user_ip "$ipv4"
    "$1" wlan_user_ipv6 ''
    "$1" wlan_user_mac "$mac"
    "$1" wlan_ac_ip ''
    "$1" wlan_ac_name ''
    "$1" term_ua "$ua"
    "$1" term_type 1
    "$1" jsVersion 4.2.2
    "$1" terminal_type 1
    "$1" v "$(awk 'BEGIN { srand(); print int(1000 + rand() * 9001) }')"
    "$1" lang zh-cn
}

wget_request() (
    unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
    set -- -q -T 15 -O - -U "$ua" '--header=Accept: */*' \
        '--header=Referer: http://login.cqu.edu.cn/'
    if printf '%s\n' "$wget_help" | grep -q -e '^[[:space:]]*-4[[:space:],]'; then
        set -- "$@" -4
    fi
    if printf '%s\n' "$wget_help" | grep -q -e '--no-proxy'; then
        set -- "$@" --no-proxy
    fi
    if [ "$wget_bind" = yes ]; then
        set -- "$@" "--bind-address=$ipv4"
    fi
    query=$(request_fields wget_field)
    wget "$@" "$url?${query%&}"
)

[ -t 0 ] || fail '请在交互式终端中运行。'
for tool in ip awk sed grep tr; do
    command -v "$tool" >/dev/null 2>&1 || fail "缺少命令：$tool"
done
if command -v curl >/dev/null 2>&1; then
    client=curl
elif command -v wget >/dev/null 2>&1; then
    client=wget
    wget_help=$(wget --help 2>&1) || :
    wget_bind=no
    if printf '%s\n' "$wget_help" | grep -q -e '--bind-address'; then
        wget_bind=yes
    else
        printf '%s\n' '当前 wget 无法绑定网卡：所选网卡仅用于填写 IPv4 和 MAC，实际连接走系统路由。' >&2
    fi
    printf '%s\n' 'wget 登录时，包含凭据的 URL 可能短暂出现在本机进程列表中。' >&2
else
    fail '缺少 HTTP 客户端：需要 curl 或 wget。'
fi

if tty_state=$(stty -g 2>/dev/null); then
    password_input=stty
elif tty_state=$(busybox stty -g 2>/dev/null); then
    password_input=busybox-stty
elif has_silent_read 2>/dev/null; then
    password_input=silent-read
else
    fail '当前终端无法隐藏密码输入（需要 stty 或支持 read -s 的 Shell）。'
fi

addresses=$(ip -o -4 addr show up scope global) || fail '无法读取网卡 IPv4 地址。'
choices=$(
    printf '%s\n' "$addresses" | awk '$3 == "inet" {
        sub(/@.*/, "", $2)
        sub(/\/.*/, "", $4)
        if ($2 != "lo" && !seen[$2]++) print $2, $4
    }' | while read -r device ipv4; do
        [ -r "/sys/class/net/$device/address" ] || continue
        IFS= read -r mac < "/sys/class/net/$device/address" || continue
        mac=$(printf '%s' "$mac" | sed 's/://g')
        case "$mac" in *[!0-9a-fA-F]*|000000000000) continue ;; esac
        [ "${#mac}" -eq 12 ] || continue
        printf '%s %s %s\n' "$device" "$ipv4" "$mac"
    done
)
[ -n "$choices" ] || fail '未找到具有 IPv4 和 MAC 地址的已启用网卡，请先连接校园网。'

trap cancel HUP INT TERM
printf '请选择登录用的网卡：\n'
printf '%s\n' "$choices" | awk '{ printf "  %d. %s (%s)\n", NR, $1, $2 }'
while :; do
    printf '网卡编号 [1]：' >&2
    IFS= read -r choice || cancel
    choice=${choice:-1}
    case "$choice" in
        *[!0-9]*) ;;
        *)
            selected=$(printf '%s\n' "$choices" | awk -v n="$choice" 'NR == n { print; exit }')
            [ -z "$selected" ] || break
            ;;
    esac
    printf '无效编号，请重新输入。\n' >&2
done
read -r device ipv4 mac <<EOF
$selected
EOF

printf '校园网账号：' >&2
IFS= read -r username || cancel
[ -n "$username" ] || fail '账号不能为空。'
printf '请确认已接入重庆大学校园网；认证使用 HTTP，凭据不会加密。\n' >&2
if [ "$password_input" = silent-read ]; then
    IFS= read -r -s -p '校园网密码（不回显）：' password || cancel
else
    trap restore_terminal 0
    terminal_settings -echo || fail '无法关闭密码回显，已取消登录。'
    printf '校园网密码（不回显）：' >&2
    IFS= read -r password || cancel
    restore_terminal || fail '无法恢复终端设置。'
    trap - 0
fi
printf '\n' >&2
[ -n "$password" ] || fail '密码不能为空。'

url='http://login.cqu.edu.cn:801/eportal/portal/login'
ua='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36'
printf '正在登录（所选网卡：%s，IPv4：%s）…\n' "$device" "$ipv4"
status=0
if [ "$client" = curl ]; then
    response=$(
        request_fields curl_field | curl -q --config - --get --url "$url" \
            --noproxy '*' --ipv4 --interface "if!$device" --silent --fail \
            --connect-timeout 8 --max-time 15 -A "$ua" \
            -H 'Accept: */*' -H 'Referer: http://login.cqu.edu.cn/'
    ) || status=$?
else
    # Some wget implementations include the URL in error messages.
    response=$(wget_request 2>/dev/null) || status=$?
fi
unset username password
case "$client:$status" in
    *:0) ;;
    curl:6) fail '无法解析 login.cqu.edu.cn，请检查校园网 DNS。' ;;
    curl:45) fail "无法绑定网卡 $device，请检查网卡状态和权限。" ;;
    *) fail "认证请求失败（$client 退出码 $status），请检查校园网连接和 DNS。" ;;
esac

result=$(printf '%s' "$response" | tr -d '\r\n')
if printf '%s\n' "$result" | grep -Eq '[{,][[:space:]]*"result"[[:space:]]*:[[:space:]]*(1|"1")[[:space:]]*[,}]'; then
    printf '登录成功（%s）。\n' "$device"
elif printf '%s\n' "$result" | grep -Eq '[{,][[:space:]]*"result"[[:space:]]*:[[:space:]]*(0|"0")[[:space:]]*[,}]'; then
    fail '认证未通过，请检查账号、密码或是否已在线。'
else
    fail '未收到可识别的认证结果，请确认已接入校园网。'
fi
