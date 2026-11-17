"""r6 service scalar contract; custom and discovered endpoints share a scalar contract."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).parent
LIB=ROOT/'catalog/base-15-1-r6/rootfs/usr/local/share/angelcloud/lua'

@unittest.skipUnless(shutil.which('lua'),'Lua unavailable')
class ServiceFieldTest(unittest.TestCase):
    def test_validation_and_no_field_button(self):
        prefix='package.path='+json.dumps(str(LIB/'?.lua'))+'..";"..package.path; '
        code=prefix+'''local rpc=require('angelcloud.rpc');local f={database={type='service',required=true}};
for _,v in ipairs({'db.default.internal:3306','a.b.internal:1','db-1.net-2.internal:65535','localhost:3306','db.example.com:5432','192.0.2.1:3306','[2001:db8::1]:3306','[::ffff:192.0.2.1]:3306'}) do assert(rpc.validate(f,{database=v})) end
for _,v in ipairs({'','[bad]:3306','[1:2:3]:3306','[::1%eth0]:3306','http://db.default.internal:3306','db.x.internal:0','db.x.internal:65536','db.x.internal:03306','-db.x.internal:3306','db.x.internal:3306/path',{},true}) do assert(not rpc.validate(f,{database=v})) end
assert(not rpc.validate(f,{}));f.database.required=false;assert(rpc.validate(f,{}));assert(rpc.validate(f,{database=''}));assert(rpc.validate(f,{database=rpc.json.null}));assert(rpc.validate({},{}))'''
        r=subprocess.run(['lua','-e',code],capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            desc=Path(tmp)/'descriptor.json';desc.write_text(json.dumps({'protocol':1,'operations':{'database.upgrade':{'title':'Upgrade database','fields':{},'submit_label':'Upgrade database'}}}))
            code=prefix+"package.preload['posix.unistd']=function()return{geteuid=function()return 1000 end}end;arg={'invoke'};local rpc=require('angelcloud.rpc');rpc.main({descriptor="+json.dumps(str(desc))+",invoke={['database.upgrade']=function(v) assert(next(v)==nil);return rpc.success('Upgraded')end}})"
            r=subprocess.run(['lua','-e',code],input=json.dumps({'protocol':1,'operation':'database.upgrade','values':{}}),text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(json.loads(r.stdout)['success'])
