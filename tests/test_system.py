"""Testes de integração HTTP, executáveis sem dependências externas."""
import base64, email, json, os, re, sqlite3, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor, HTTPRedirectHandler
from urllib.error import HTTPError
from http.cookiejar import CookieJar
from socket import socket
ROOT=Path(__file__).resolve().parents[1]
class Client:
    def __init__(self,base): self.base=base; self.opener=build_opener(HTTPCookieProcessor(CookieJar()))
    def call(self,path,data=None):
        headers={'X-Requested-With':'AchadosPerdidos','Content-Type':'application/json'} if data is not None else {}
        req=Request(self.base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
        try: r=self.opener.open(req,timeout=10)
        except HTTPError as e: r=e
        with r:
            body=r.read(); return r.status,json.loads(body) if r.headers.get_content_type()=='application/json' else body
class System(unittest.TestCase):
    def test_full_flow(self):
        with tempfile.TemporaryDirectory() as temp:
            with socket() as s: s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
            base=f'http://127.0.0.1:{port}'; env={**os.environ,'DATA_DIR':temp,'PORT':str(port),'HOST':'127.0.0.1','APP_URL':base,'DEV_MAILBOX':'1','COOKIE_SECURE':'0','SMTP_HOST':''}
            subprocess.run([sys.executable,'server.py','init'],cwd=ROOT,env=env,check=True,capture_output=True)
            subprocess.run([sys.executable,'server.py','create-staff'],cwd=ROOT,env=env,input='Equipe teste\ngestao@example.test\nSenhaTeste123\nSenhaTeste123\n',text=True,check=True,capture_output=True)
            server=subprocess.Popen([sys.executable,'server.py'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                a,b,c=Client(base),Client(base),Client(base)
                for _ in range(50):
                    try: a.call('/'); break
                    except OSError: time.sleep(.1)
                self.assertEqual(a.call('/api/me')[0],401)
                self.assertEqual(a.call('/home.html')[0],200) # redireciona para login
                for client,addr in [(b,'aluno1@example.test'),(c,'aluno2@example.test')]:
                    self.assertEqual(client.call('/api/register',{'name':'Aluno Teste','email':addr,'class_name':'3B','password':'SenhaTeste123','confirm':'SenhaTeste123','role':'staff'})[0],201)
                    self.assertEqual(client.call('/api/login',{'email':addr,'password':'SenhaTeste123'})[0],200)
                    self.assertEqual(client.call('/api/me')[1]['role'],'student')
                self.assertEqual(b.call('/api/login',{'email':'aluno1@example.test','password':'SenhaTeste123','role':'staff'})[0],403)
                self.assertEqual(a.call('/api/login',{'email':'gestao@example.test','password':'errada'})[0],401)
                self.assertEqual(a.call('/api/login',{'email':'gestao@example.test','password':'SenhaTeste123','role':'staff'})[0],200)
                photo='data:image/png;base64,'+base64.b64encode((ROOT/'public/imagens/camera azul.png').read_bytes()).decode()
                item={'name':'Garrafa teste','category':'Outros','location':'Biblioteca','description':'Teste','found_at':datetime.now(timezone.utc).isoformat(),'photo':photo}
                self.assertEqual(b.call('/api/items',item)[0],403)
                self.assertEqual(a.call('/api/items',{**item,'photo':'data:image/svg+xml;base64,PHN2Zz4='})[0],400)
                code,result=a.call('/api/items',item); self.assertEqual(code,201); iid=result['id']; path=f'/api/items/{iid}'
                self.assertEqual(b.call('/api/items')[1][0]['name'],item['name']); self.assertEqual(b.call(path+'/photo')[0],200)
                self.assertTrue(b.call(path+'/favorite',{})[1]['favorite']); self.assertFalse(c.call(path)[1]['favorite'])
                code,result=b.call(path+'/claim',{'proof':'Possui uma marca no fundo'}); self.assertEqual(code,201); rid=result['id']
                self.assertEqual(b.call(path+'/claim',{'proof':'Pedido repetido para teste'})[0],409)
                code,result=c.call(path+'/claim',{'proof':'Outra descrição de teste'}); self.assertEqual(code,201); rid2=result['id']
                self.assertEqual(len(b.call('/api/requests')[1]),1); self.assertEqual(len(a.call('/api/requests')[1]),2)
                self.assertEqual(b.call(f'/api/requests/{rid}/decision',{'action':'approved'})[0],403)
                self.assertEqual(a.call(f'/api/requests/{rid}/decision',{'action':'approved'})[0],200)
                self.assertEqual(a.call(f'/api/requests/{rid2}/decision',{'action':'approved'})[0],409)
                self.assertEqual(c.call('/api/requests')[1][0]['status'],'denied'); self.assertEqual(b.call(path)[1]['status'],'reserved')
                self.assertEqual(a.call(f'/api/requests/{rid}/decision',{'action':'delivered'})[0],200)
                self.assertEqual(b.call('/api/items')[1],[]); self.assertEqual(b.call('/api/requests')[1][0]['status'],'delivered')
                self.assertEqual(a.call('/api/me')[1]['recovered'],1); self.assertEqual(b.call('/api/me')[1]['recovered'],1)
                self.assertGreater(len(b.call('/api/notifications')[1]),0); self.assertEqual(b.call('/api/notifications/read',{})[0],200); self.assertEqual(b.call('/api/me')[1]['unread'],0)
                self.assertEqual(b.call('/api/profile',{'name':'Aluno Atualizado','class_name':'3C','avatar':photo})[0],200); self.assertEqual(b.call('/api/avatar')[0],200)
                self.assertEqual(b.call('/api/forgot',{'email':'aluno1@example.test'})[0],200)
                msg=email.message_from_bytes(next((Path(temp)/'mailbox').glob('*.eml')).read_bytes()); content=msg.get_payload(decode=True).decode(); token=re.search(r'token=([\w-]+)',content)[1]
                self.assertEqual(b.call('/api/reset',{'token':token,'password':'NovaSenha123','confirm':'NovaSenha123'})[0],200)
                self.assertEqual(b.call('/api/me')[0],401); self.assertEqual(b.call('/api/reset',{'token':token,'password':'OutraSenha123','confirm':'OutraSenha123'})[0],400)
                self.assertEqual(b.call('/api/login',{'email':'aluno1@example.test','password':'SenhaTeste123'})[0],401)
                self.assertEqual(b.call('/api/login',{'email':'aluno1@example.test','password':'NovaSenha123'})[0],200)
                self.assertEqual(b.call('/api/logout',{})[0],200); self.assertEqual(b.call('/api/me')[0],401)
                # Reinicia o processo; registros continuam no banco.
                server.terminate(); server.wait(timeout=5); server=subprocess.Popen([sys.executable,'server.py'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for _ in range(50):
                    try: a.call('/'); break
                    except OSError: time.sleep(.1)
                self.assertEqual(a.call('/api/items')[1][0]['status'],'delivered')
                with sqlite3.connect(Path(temp)/'achados.sqlite3') as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok'); self.assertNotIn('NovaSenha123',db.execute("SELECT password_hash FROM users WHERE email='aluno1@example.test'").fetchone()[0])
            finally: server.terminate(); server.wait(timeout=5)
if __name__=='__main__': unittest.main(verbosity=2)
