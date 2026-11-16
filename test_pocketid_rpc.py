"""Pocket ID message discovery/readiness and non-executable CLI contract."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT=Path(__file__).parent
TREE=ROOT/'catalog/pocketid'
DESC=TREE/'rootfs/usr/local/share/angelcloud/pocketid/descriptor.json'
SCRIPT=TREE/'rootfs/usr/local/libexec/angelcloud-svc-rpc'
LIB=ROOT/'catalog/base-15-1-r5/rootfs/usr/local/share/angelcloud/lua'
class PocketIDMessageTest(unittest.TestCase):
    def test_manifest(self):
        manifest=json.loads((TREE/'runtime.json').read_text())
        self.assertEqual(manifest['runtime']['parent'],'base-15-1-r5')
        self.assertEqual(manifest['runtime']['rpc'],'/usr/local/libexec/angelcloud-svc-rpc')
        files={f['path']:f for f in manifest['files']}
        self.assertEqual(files[manifest['runtime']['rpc']]['mode'],'0755')
        op=json.loads(DESC.read_text())['operations']['setup.open']
        self.assertEqual(op['type'],'message');self.assertTrue(op['post_install'])
        self.assertEqual(op['link']['path'],'/setup');self.assertNotIn('fields',op)

    @unittest.skipUnless(shutil.which('lua'),'Lua unavailable')
    def test_discovery_readiness_and_no_invoke(self):
        source=SCRIPT.read_text().split('\n',1)[1].replace('/usr/local/share/angelcloud/pocketid/descriptor.json',str(DESC))
        setup='package.path='+json.dumps(str(LIB/'?.lua'))+'..";"..package.path;'
        setup+="package.preload['posix.unistd']=function() return {geteuid=function() return 1000 end} end;"
        for ready in (False,True):
            mock="package.preload['angelcloud.process']=function() return {run=function(a,input) assert(a[1]=='/usr/bin/fetch' and a[7]=='http://127.0.0.1:1411/' and input=='');return "+str(ready).lower()+" end} end;"
            for method in ('describe','inspect','read','invoke'):
                code=setup+mock+'arg={'+json.dumps(method)+'};assert(load('+json.dumps(source)+'))()'
                request=json.dumps({'protocol':1,'operation':'setup.open','values':{}})
                env=dict(os.environ,PORT='1411')
                result=subprocess.run(['lua','-e',code],input=request,text=True,capture_output=True,env=env,timeout=5)
                data=json.loads(result.stdout.splitlines()[-1])
                if method=='describe':self.assertEqual(data['operations']['setup.open']['type'],'message')
                elif method=='inspect':self.assertEqual(data['operations']['setup.open']['available'],ready)
                else:self.assertNotEqual(result.returncode,0);self.assertEqual(data['type'],'error')
