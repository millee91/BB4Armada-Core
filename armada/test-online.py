#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline regression checks for the two online backends."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import thd

class OnlineTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.data=self.root/'data'
        module=self.root/'app/bin/gpu/libbbnet20.so'
        module.parent.mkdir(parents=True)
        module.touch()
        (self.root/'release-tag.txt').write_text('bloodborne-armada-test\n')
        p=patch.multiple(thd, ROOT=self.root, ACCOUNT=self.root/'thd-account.json',
            SUPER_ACCOUNT=self.root/'supermedo-account.json',
            SERVER_FILE=self.root/'online-server', SUPER_UPNP_FILE=self.root/'supermedo-upnp')
        p.start()
        self.addCleanup(p.stop)

    def test_server_preference(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(thd.saved_server(),'thd')
            thd.store_preference(thd.SERVER_FILE,'supermedo')
            self.assertEqual(thd.saved_server(),'supermedo')

    def test_isolate_servers_and_own_identity(self):
        env=thd.launch_environment('supermedo',self.root,self.data,
            {'id':'test','password':'dummy'},{'BB_THD_TOKEN':'other','BB_CLIENT_VERSION':'other','SHADPS4_P2P_RELAY':'other'})
        self.assertEqual(env['BB_CLIENT_VERSION'],'BB4Armada/bloodborne-armada-test')
        self.assertEqual(env['BB_NET_BACKEND'],'shadnet')
        self.assertEqual(env['SHADPS4_P2P_RELAY'],'off')
        self.assertNotIn('BB_THD_TOKEN',env)
        self.assertEqual(json.loads(Path(env['SHADPS4_HTTP_HOST_OVERRIDES_JSON']).read_text())['https://ss4.scej-network.jp:20443'],thd.SUPER_BASE)
        env=thd.launch_environment('thd',self.root,self.data,{'id':'test','token':'dummy'},env)
        self.assertEqual(env['BB_NET_BACKEND'],'thd')
        self.assertNotIn('BB_SHADNET_PASSWORD',env)
        self.assertNotIn('BB_CLIENT_VERSION',env)

    def test_supermedo_without_thd_account(self):
        with patch.dict(os.environ,{'BB_ONLINE_SERVER':'supermedo'},clear=True), \
             patch.object(thd,'super_login',return_value=True) as login, \
             patch.object(thd,'read_super_account',return_value={'id':'test','password':'dummy'}), \
             patch.object(thd.os,'execve') as execute:
            thd.play(gui=True)
            login.assert_called_once_with(True)
            self.assertEqual(execute.call_args.args[2]['BB_NET_BACKEND'],'shadnet')

    def test_thd_first_gui_launch_offline(self):
        with patch.dict(os.environ,{},clear=True), patch.object(thd.os,'execve') as execute:
            thd.play(['--online','--vela'],gui=True)
            self.assertEqual(execute.call_args.args[2]['BB_ONLINE'],'0')
            self.assertEqual(execute.call_args.args[1][-2:],['--vela','--offline'])

if __name__=='__main__':
    unittest.main()
