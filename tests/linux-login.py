#!/usr/bin/env python3
"""Run from the repository root: python3 tests/linux-login.py."""

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import runpy
import subprocess
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'cqu-login.py'))
device = ('enp2s0', '192.0.2.10', '001122334455')


class LinuxLoginTests(unittest.TestCase):
    def test_list_and_select_interfaces(self):
        ip_output = [
            {'ifname': 'lo', 'flags': ['LOOPBACK']},
            {'ifname': device[0], 'addr_info': [
                {'family': 'inet', 'scope': 'global', 'local': device[1]},
            ]},
            {'ifname': 'wlan0', 'addr_info': []},
        ]
        with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, json.dumps(ip_output))), \
                patch.object(Path, 'read_text', autospec=True, return_value='00:11:22:33:44:55\n') as read_mac:
            self.assertEqual(list(cli['interfaces']()), [device])
            read_mac.assert_called_once_with(Path('/sys/class/net/enp2s0/address'))
        with patch('builtins.input', side_effect=['abc', '0', '2']), patch('builtins.print'):
            self.assertEqual(cli['select_interface']([('eth0', '192.0.2.11', ''), device]), device)

    def test_login_encoding_and_device_binding(self):
        username, password = 'test@域', ' #/+%&"=\\ '
        with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'dr1004({"result":1});')) as run:
            self.assertTrue(cli['login'](device, username, password))
        args = run.call_args.args[0]
        self.assertIn('if!enp2s0', args)
        self.assertNotIn(password, ' '.join(args))
        url = run.call_args.kwargs['input'].split('"')[1]
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params['user_account'], [',0,' + username])
        self.assertEqual(params['user_password'], [password])
        self.assertEqual(params['wlan_user_ip'], [device[1]])
        self.assertEqual(params['wlan_user_mac'], [device[2]])

    def test_debug_dns_failure_does_not_log_credentials(self):
        logs = io.StringIO()
        response = subprocess.CompletedProcess([], 6, '')
        with patch('subprocess.run', return_value=response) as run, redirect_stderr(logs):
            with self.assertRaisesRegex(RuntimeError, '无法解析认证域名'):
                cli['login'](device, 'private-account', 'private-password', debug=True)
        output = logs.getvalue()
        self.assertIn('curl 退出码=6', output)
        self.assertIn('getent ahostsv4 login.cqu.edu.cn', output)
        self.assertIn('--write-out', run.call_args.args[0])
        self.assertNotIn('private-account', output)
        self.assertNotIn('private-password', output)
        self.assertNotIn('user_password=', output)

    def test_failed_login(self):
        cases = [(0, 'dr1004({"result":0,"msg":"not successful"});', None),
                 (0, '<html>portal</html>', '未收到可识别'),
                 (45, '', '无法绑定网卡'), (28, '', 'curl 退出码 28')]
        for code, body, error in cases:
            with self.subTest(code=code, body=body), patch(
                'subprocess.run', return_value=subprocess.CompletedProcess([], code, body)
            ):
                if error:
                    with self.assertRaisesRegex(RuntimeError, error):
                        cli['login'](device, 'user', 'password')
                else:
                    self.assertFalse(cli['login'](device, 'user', 'password'))


if __name__ == '__main__':
    unittest.main()
