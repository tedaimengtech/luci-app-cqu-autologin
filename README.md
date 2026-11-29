# luci-app-cqu-autologin

重庆大学校园网自动登录插件，适用于 OpenWrt。可在 LuCI 中配置校园网账号、网络接口和连通性检测参数。

- IPv4 连续检测失败时，自动重新登录校园网。
- IPv4 正常但 IPv6 连续检测失败时，仅重启指定的 IPv6 接口。
- 支持后台运行，运行日志可在 OpenWrt 系统日志中查看。
- 独立脚本 `./cqu-login.sh` 可交互选择网卡并临时登录，支持 `curl` 或 `wget`，无需安装 LuCI 插件或 Python。
