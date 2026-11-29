#!/usr/bin/env python3
"""Interactive, one-shot CQU campus network login for Linux."""

import argparse
import getpass
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import warnings
from urllib.parse import urlencode

LOGIN_URL = 'http://login.cqu.edu.cn:801/eportal/portal/login'
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36')


def interfaces():
    result = subprocess.run(['ip', '-j', '-4', 'addr', 'show', 'up', 'scope', 'global'],
                            check=True, stdout=subprocess.PIPE, text=True)
    for link in json.loads(result.stdout):
        if {'LOOPBACK', 'NO-CARRIER'}.intersection(link.get('flags', [])):
            continue
        addr = next((addr for addr in link.get('addr_info', [])
                     if addr.get('family') == 'inet' and addr.get('scope') == 'global'), None)
        if not addr:
            continue
        name = link['ifname']
        try:
            mac = (Path('/sys/class/net') / name / 'address').read_text().strip()
        except OSError:
            continue  # The interface may have disappeared since running ip.
        if re.fullmatch(r'(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', mac) and mac != '00:00:00:00:00:00':
            yield name, addr['local'], mac.replace(':', '')


def select_interface(choices):
    print('请选择登录用的网卡：')
    for index, (name, ipv4, _) in enumerate(choices, 1):
        print(f'  {index}. {name} ({ipv4})')
    while True:
        value = input('网卡编号 [1]：').strip()
        if not value:
            return choices[0]
        try:
            index = int(value)
        except ValueError:
            index = 0
        if 1 <= index <= len(choices):
            return choices[index - 1]
        print('无效编号，请重新输入。')


def debug_log(enabled, message):
    if enabled:
        print(f'[debug] {message}', file=sys.stderr, flush=True)


def login(device, username, password, debug=False):
    name, ipv4, mac = device
    callback = 'dr1004'
    query = urlencode({
        'callback': callback, 'login_method': '1',
        'user_account': ',0,' + username, 'user_password': password,
        'wlan_user_ip': ipv4, 'wlan_user_ipv6': '', 'wlan_user_mac': mac,
        'wlan_ac_ip': '', 'wlan_ac_name': '', 'term_ua': USER_AGENT,
        'term_type': '1', 'jsVersion': '4.2.2', 'terminal_type': '1',
        'v': random.randint(1000, 10000), 'lang': 'zh-cn',
    })
    debug_log(debug, f'所选网卡={name} IPv4={ipv4} MAC={mac}')
    debug_log(debug, f'认证地址={LOGIN_URL}（仅 IPv4，不使用代理）')
    args = ['curl', '-q', '--config', '-', '--noproxy', '*', '--ipv4',
            '--silent', '--fail', '--connect-timeout', '8', '--max-time', '15',
            '--interface', 'if!' + name, '-A', USER_AGENT, '-H', 'Accept: */*',
            '-H', 'Referer: http://login.cqu.edu.cn/']
    if debug:
        # Never print verbose traces: the request URL contains credentials.
        args += ['--write-out', '%{stderr}[debug] HTTP=%{http_code} '
                 '本地IP=%{local_ip} 对端IP=%{remote_ip} DNS耗时=%{time_namelookup}s '
                 '连接耗时=%{time_connect}s 总耗时=%{time_total}s\n']
    # Pass the credential-bearing URL on stdin, not via argv or a disk file.
    response = subprocess.run(
        args,
        input=f'url = "{LOGIN_URL}?{query}"\n', stdout=subprocess.PIPE,
        text=True, encoding='utf-8', errors='replace',
    )
    debug_log(debug, f'curl 退出码={response.returncode}')
    if response.returncode == 6:
        debug_log(debug, f'可运行 getent ahostsv4 login.cqu.edu.cn 检查系统解析；'
                  f'若使用 systemd-resolved，可运行 resolvectl status {name} 检查该网卡的 DNS。')
        raise RuntimeError('无法解析认证域名 login.cqu.edu.cn（curl 退出码 6），请检查校园网 DNS。')
    if response.returncode == 45:
        raise RuntimeError(f'无法绑定网卡 {name}，请检查网卡状态及系统权限。')
    if response.returncode:
        raise RuntimeError(f'无法完成认证请求（curl 退出码 {response.returncode}），请检查校园网连接。')

    body = response.stdout.strip()
    jsonp = re.fullmatch(r'dr1004\s*\((.*)\)\s*;?', body, re.DOTALL)
    try:
        result = json.loads(jsonp.group(1) if jsonp else body)
    except ValueError:
        result = None
    if not isinstance(result, dict) or str(result.get('result')) not in ('0', '1'):
        raise RuntimeError('未收到可识别的认证结果。')
    return str(result['result']) == '1'


def main():
    parser = argparse.ArgumentParser(description='重庆大学校园网命令行一键登录')
    parser.add_argument('--debug', action='store_true', help='显示网络诊断，不输出账号或密码')
    args = parser.parse_args()
    try:
        if not sys.stdin.isatty():
            raise RuntimeError('请在交互式终端中运行。')
        for command in ('ip', 'curl'):
            if not shutil.which(command):
                raise RuntimeError(f'缺少依赖：{command}。')
        try:
            choices = list(interfaces())
        except (subprocess.CalledProcessError, ValueError):
            raise RuntimeError('无法读取网卡信息，请检查 iproute2 是否支持 JSON 输出。') from None
        if not choices:
            raise RuntimeError('没有找到已启用且具有 IPv4 和 MAC 地址的网卡，请先连接校园网并获取 IPv4 地址。')
        device = select_interface(choices)
        username = input('校园网账号：').strip()
        if not username:
            raise RuntimeError('账号不能为空。')
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('校园网密码（不回显）：')
        if not password:
            raise RuntimeError('密码不能为空。')
        if not login(device, username, password, debug=args.debug):
            raise RuntimeError('认证服务器未确认登录成功，请检查账号密码或是否已在线。')
        print(f'认证服务器确认登录成功（{device[0]}）。')
        return 0
    except (KeyboardInterrupt, EOFError):
        print('\n已取消登录。', file=sys.stderr)
        return 130
    except getpass.GetPassWarning:
        print('无法关闭密码回显，已取消登录。', file=sys.stderr)
    except (RuntimeError, OSError) as exc:
        print(exc, file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
