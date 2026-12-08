"""Servidor HTTP + SQLite. Sem dependências externas (Python 3.10+)."""
import argparse, base64, binascii, getpass, hashlib, hmac, json, mimetypes, os, re, secrets, smtplib, sqlite3, ssl, time, traceback
from datetime import datetime, timezone
from contextlib import closing
from email.message import EmailMessage
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, unquote




ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / 'public'
# .env é opcional; variáveis do sistema têm precedência.
if (ROOT / '.env').exists():
    for line in (ROOT / '.env').read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k,v=line.split('=',1); os.environ.setdefault(k.strip(),v.strip())
DATA = Path(os.environ.get('DATA_DIR', str(ROOT/'data'))).resolve()
DB = DATA / 'achados.sqlite3'
HOST=os.environ.get('HOST','127.0.0.1'); PORT=int(os.environ.get('PORT','8000'))
BASE=os.environ.get('APP_URL',f'http://localhost:{PORT}').rstrip('/')
SECURE=os.environ.get('COOKIE_SECURE','1' if BASE.startswith('https://') else '0')=='1'
CATEGORIES=['Material escolar','Eletrônicos','Documentos','Roupas','Acessórios','Outros']
SESSION_AGE=7*24*3600
MAX_IMAGE=4*1024*1024

class Problem(Exception):
    def __init__(self,status,msg): self.status,self.msg=status,msg

def connect():
    c=sqlite3.connect(DB, timeout=10); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); return c

def init():
    DATA.mkdir(parents=True,exist_ok=True,mode=0o700)
    with closing(connect()) as c, c:
        c.execute('PRAGMA journal_mode=WAL'); c.executescript((ROOT/'schema.sql').read_text(encoding='utf-8'))

def hash_token(token): return hashlib.sha256(token.encode()).hexdigest()
def hash_password(p):
    salt=secrets.token_bytes(16); digest=hashlib.pbkdf2_hmac('sha256',p.encode(),salt,600_000)
    return salt.hex()+':'+digest.hex()
def verify_password(p, stored):
    try:
        salt,digest=stored.split(':'); return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),600_000).hex(),digest)
    except (ValueError,AttributeError): return False

def require_text(data,key,maxlen=200,minimum=1):
    v=data.get(key,'')
    if not isinstance(v,str) or not minimum<=len(v.strip())<=maxlen: raise Problem(400,f'Preencha corretamente: {key}.')
    return v.strip()
def email_value(data):
    v=require_text(data,'email',254).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v): raise Problem(400,'Informe um e-mail válido.')
    return v

def password_value(data):
    p=data.get('password'); confirm=data.get('confirm')
    if not isinstance(p,str) or not 8<=len(p)<=128: raise Problem(400,'Use uma senha de 8 a 128 caracteres.')
    if p!=confirm: raise Problem(400,'As senhas não coincidem.')
    return p

def photo_value(v):
    if not isinstance(v,str): raise Problem(400,'Selecione uma foto.')
    m=re.fullmatch(r'data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=]+)',v)
    if not m: raise Problem(400,'Use uma imagem JPG, PNG ou WebP.')
    try: raw=base64.b64decode(m[2],validate=True)
    except binascii.Error: raise Problem(400,'Imagem inválida.')
    typ=m[1]
    valid=(typ=='image/jpeg' and raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9')) or (typ=='image/png' and raw.startswith(b'\x89PNG\r\n\x1a\n') and raw.endswith(b'IEND\xaeB`\x82')) or (typ=='image/webp' and raw[:4]==b'RIFF' and raw[8:12]==b'WEBP')
    if not valid or len(raw)>MAX_IMAGE: raise Problem(400,'Imagem inválida ou maior que 4 MB.')
    return raw,typ

def rate(c,key,limit,seconds):
    now=int(time.time()); c.execute('DELETE FROM rate_limits WHERE expires<=?',(now,))
    c.execute('INSERT INTO rate_limits VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1',(key,now+seconds))
    count=c.execute('SELECT count FROM rate_limits WHERE key=?',(key,)).fetchone()[0]; c.commit()
    if count>limit: raise Problem(429,'Muitas tentativas. Tente novamente mais tarde.')

def send_reset(email,token):
    url=f'{BASE}/novasenha.html?token={token}'
    msg=EmailMessage(); msg['Subject']='Achados & Perdidos — Recuperação de senha'; msg['To']=email; msg['From']=os.environ.get('SMTP_FROM','achados@localhost')
    msg.set_content(f'Olá! Para redefinir sua senha, acesse:\n{url}\n\nO link vale por 30 minutos e só pode ser usado uma vez. Se não solicitou, ignore esta mensagem.')
    host=os.environ.get('SMTP_HOST')
    if host:
        mode=os.environ.get('SMTP_MODE','starttls'); port=int(os.environ.get('SMTP_PORT','465' if mode=='ssl' else '587'))
        ctx=ssl.create_default_context()
        if mode=='ssl': smtp=smtplib.SMTP_SSL(host,port,timeout=15,context=ctx)
        else: smtp=smtplib.SMTP(host,port,timeout=15)
        with smtp:
            if mode=='starttls': smtp.starttls(context=ctx)
            if os.environ.get('SMTP_USER'): smtp.login(os.environ['SMTP_USER'],os.environ.get('SMTP_PASSWORD',''))
            smtp.send_message(msg)
    elif os.environ.get('DEV_MAILBOX')=='1':
        out=DATA/'mailbox'; out.mkdir(exist_ok=True,mode=0o700)
        p=out/(secrets.token_hex(12)+'.eml'); p.write_bytes(msg.as_bytes()); p.chmod(0o600); print('E-mail de teste gravado em',p.name,flush=True)
    else: raise RuntimeError('Configure SMTP_HOST ou DEV_MAILBOX=1 para testes locais.')

ITEM_FIELDS='i.id,i.name,i.category,i.location,i.description,i.found_at,i.pickup,i.status,i.created_at'
REQUEST_FIELDS='r.id,r.item_id,r.user_id,r.proof,r.status,r.created_at,r.updated_at,i.name AS item_name,i.location,i.pickup,u.name AS user_name,u.class_name'
def rows(cursor): return [dict(r) for r in cursor.fetchall()]
def item_data(row):
    d=dict(row); d['photo_url']=f"/api/items/{d['id']}/photo"; return d

def notify(c,user,msg,req=None): c.execute('INSERT INTO notifications(user_id,message,request_id) VALUES(?,?,?)',(user,msg,req))

def user_data(c,u):
    d={k:u[k] for k in ('id','name','email','class_name','role')}; d['avatar_url']=f'/api/avatar?v={int(time.time())}' if u['has_avatar'] else None
    if u['role']=='staff':
        d['registered']=c.execute('SELECT count(*) FROM items WHERE created_by=?',(u['id'],)).fetchone()[0]
        d['recovered']=c.execute("SELECT count(*) FROM items WHERE created_by=? AND status='delivered'",(u['id'],)).fetchone()[0]
    else: d['registered']=0; d['recovered']=c.execute("SELECT count(*) FROM requests WHERE user_id=? AND status='delivered'",(u['id'],)).fetchone()[0]
    d['unread']=c.execute('SELECT count(*) FROM notifications WHERE user_id=? AND read_at IS NULL',(u['id'],)).fetchone()[0]; return d

class Handler(BaseHTTPRequestHandler):
    timeout=20
    def log_message(self,fmt,*args):
        # Não registrar query strings (podem conter tokens de recuperação).
        print(f'{self.client_address[0]} {self.command} {urlsplit(self.path).path}',flush=True)
    def headers_common(self):
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header('Cache-Control','no-store')
        if SECURE: self.send_header('Strict-Transport-Security','max-age=31536000')
    def output(self,status,body,ctype='application/json; charset=utf-8',cookie=None):
        self.send_response(status); self.headers_common(); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(body)))
        if cookie is not None: self.send_header('Set-Cookie',cookie)
        self.end_headers(); self.wfile.write(body)
    def json(self,obj,status=200,cookie=None): self.output(status,json.dumps(obj,ensure_ascii=False).encode(),'application/json; charset=utf-8',cookie)
    def redirect(self,path):
        self.send_response(303); self.headers_common(); self.send_header('Location',path); self.send_header('Content-Length','0'); self.end_headers()
    def token(self):
        try:
            jar=SimpleCookie(self.headers.get('Cookie','')); return jar['ap_session'].value if 'ap_session' in jar else ''
        except Exception: return ''
    def cookie(self,token='',age=0): return f'ap_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}'+('; Secure' if SECURE else '')
    def user(self,c):
        token=self.token()
        if not token or len(token)>200: return None
        return c.execute('SELECT u.id,u.name,u.email,u.class_name,u.role,u.avatar IS NOT NULL AS has_avatar FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token_hash=? AND s.expires>?',(hash_token(token),int(time.time()))).fetchone()
    def require_user(self,c,staff=False):
        u=self.user(c)
        if not u: raise Problem(401,'Entre na sua conta para continuar.')
        if staff and u['role']!='staff': raise Problem(403,'Acesso restrito aos servidores da escola.')
        return u
    def body(self):
        if self.headers.get('X-Requested-With')!='AchadosPerdidos': raise Problem(403,'Requisição não autorizada.')
        origin=self.headers.get('Origin'); allowed={BASE,f'http://localhost:{PORT}',f'http://127.0.0.1:{PORT}'}
        if origin and origin not in allowed: raise Problem(403,'Origem não autorizada.')
        if self.headers.get('Content-Type','').split(';')[0]!='application/json': raise Problem(415,'Formato não aceito.')
        try: n=int(self.headers.get('Content-Length','0'))
        except ValueError: raise Problem(400,'Requisição inválida.')
        if n<=0 or n>6*1024*1024: raise Problem(413,'Requisição muito grande ou vazia.')
        try: data=json.loads(self.rfile.read(n))
        except (ValueError,UnicodeError): raise Problem(400,'Dados inválidos.')
        if not isinstance(data,dict): raise Problem(400,'Dados inválidos.')
        return data
    def do_GET(self): self.dispatch('GET')
    def do_POST(self): self.dispatch('POST')
    def dispatch(self,method):
        try:
            path=unquote(urlsplit(self.path).path)
            with closing(connect()) as c, c:
                if path.startswith('/api/'):
                    self.api(c,method,path,self.body() if method=='POST' else {})
                elif method=='GET': self.static(c,path)
                else: raise Problem(405,'Método não permitido.')
        except Problem as e: self.json({'error':e.msg},e.status)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception:
            traceback.print_exc(); self.json({'error':'Não foi possível concluir a operação. Tente novamente.'},500)
    def static(self,c,path):
        aliases={'/':'/index.html','/Início.html':'/index.html','/In#U00edcio.html':'/index.html','/homegestao.html':'/home.html','/itensgestao.html':'/itens.html','/solicitacoesgestao.html':'/solicitacoes.html','/perfilgestao.html':'/perfil.html','/suporte.html':'/ajudaesuporte.html'}
        if path in aliases: path=aliases[path]
        public_pages={'/index.html','/login.html','/logingestao.html','/criarconta.html','/esquecisenha.html','/novasenha.html','/termos.html'}
        if path.endswith('.html') and path not in public_pages:
            u=self.user(c)
            if not u: return self.redirect('/login.html')
            if path=='/registrar.html' and u['role']!='staff': return self.redirect('/home.html')
        if any(part.startswith('.') for part in path.split('/') if part): raise Problem(404,'Página não encontrada.')
        target=(PUBLIC/path.lstrip('/')).resolve()
        if not target.is_relative_to(PUBLIC) or not target.is_file(): raise Problem(404,'Página não encontrada.')
        self.output(200,target.read_bytes(),mimetypes.guess_type(target)[0] or 'application/octet-stream')
    def api(self,c,method,path,d):
        ip=self.client_address[0]
        if method=='POST' and path=='/api/register':
            rate(c,'register:'+ip,20,3600); name=require_text(d,'name',120,2); email=email_value(d); turma=require_text(d,'class_name',50); pw=password_value(d)
            domains={x.strip().lower() for x in os.environ.get('STUDENT_EMAIL_DOMAINS','').split(',') if x.strip()}
            if domains and email.rsplit('@',1)[1] not in domains: raise Problem(400,'Use o e-mail institucional autorizado pela escola.')
            try: c.execute("INSERT INTO users(name,email,class_name,role,password_hash) VALUES(?,?,?,'student',?)",(name,email,turma,hash_password(pw))); c.commit()
            except sqlite3.IntegrityError: raise Problem(409,'Não foi possível cadastrar este e-mail. Se já possui conta, recupere sua senha.')
            return self.json({'ok':True},201)
        if method=='POST' and path=='/api/login':
            email=email_value(d); rate(c,'login-ip:'+ip,40,900); rate(c,'login-email:'+hash_token(email),12,900)
            pw=d.get('password',''); u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
            if not isinstance(pw,str) or len(pw)>128: raise Problem(401,'E-mail ou senha inválidos.')
            dummy='00'*16+':'+'00'*32
            valid=verify_password(pw,u['password_hash'] if u else dummy)
            if not u or not valid: raise Problem(401,'E-mail ou senha inválidos.')
            if d.get('role')=='staff' and u['role']!='staff': raise Problem(403,'Esta conta não pertence à gestão. Entre como estudante.')
            token=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<=? OR token_hash=?',(int(time.time()),hash_token(self.token())))
            c.execute('INSERT INTO sessions VALUES(?,?,?)',(hash_token(token),u['id'],int(time.time())+SESSION_AGE)); c.commit()
            return self.json({'ok':True,'role':u['role']},cookie=self.cookie(token,SESSION_AGE))
        if method=='POST' and path=='/api/forgot':
            email=email_value(d); rate(c,'forgot-ip:'+ip,20,3600); rate(c,'forgot-email:'+hash_token(email),4,3600)
            if not os.environ.get('SMTP_HOST') and os.environ.get('DEV_MAILBOX')!='1': raise Problem(503,'Recuperação por e-mail ainda não configurada. Procure a gestão.')
            u=c.execute('SELECT id,email FROM users WHERE email=?',(email,)).fetchone()
            if u:
                token=secrets.token_urlsafe(32); c.execute('DELETE FROM password_resets WHERE user_id=? OR expires<=?',(u['id'],int(time.time())))
                c.execute('INSERT INTO password_resets VALUES(?,?,?)',(hash_token(token),u['id'],int(time.time())+1800)); c.commit()
                try: send_reset(u['email'],token)
                except Exception: print('Falha no envio SMTP; confira a configuração.',flush=True)
            return self.json({'message':'Se o e-mail estiver cadastrado, você receberá um link para redefinir a senha.'})
        if method=='POST' and path=='/api/reset':
            rate(c,'reset:'+ip,25,3600); token=require_text(d,'token',200); pw=password_value(d); digest=hash_password(pw)
            c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT user_id FROM password_resets WHERE token_hash=? AND expires>?',(hash_token(token),int(time.time()))).fetchone()
            if not r: raise Problem(400,'Link inválido ou expirado. Solicite uma nova recuperação.')
            uid=r['user_id']; c.execute('UPDATE users SET password_hash=? WHERE id=?',(digest,uid)); c.execute('DELETE FROM password_resets WHERE user_id=?',(uid,)); c.execute('DELETE FROM sessions WHERE user_id=?',(uid,)); c.commit()
            return self.json({'ok':True},cookie=self.cookie())
        if method=='POST' and path=='/api/logout':
            c.execute('DELETE FROM sessions WHERE token_hash=?',(hash_token(self.token()),)); c.commit(); return self.json({'ok':True},cookie=self.cookie())
        u=self.require_user(c); uid=u['id']; staff=u['role']=='staff'
        if method=='GET' and path=='/api/me': return self.json(user_data(c,u))
        if method=='GET' and path=='/api/avatar':
            a=c.execute('SELECT avatar,avatar_type FROM users WHERE id=?',(uid,)).fetchone()
            if not a['avatar']: raise Problem(404,'Sem foto.')
            return self.output(200,a['avatar'],a['avatar_type'])
        if method=='POST' and path=='/api/profile':
            name=require_text(d,'name',120,2); turma=require_text(d,'class_name',50,0 if staff else 1)
            c.execute('UPDATE users SET name=?,class_name=? WHERE id=?',(name,turma,uid))
            if d.get('avatar'):
                photo,typ=photo_value(d['avatar']); c.execute('UPDATE users SET avatar=?,avatar_type=? WHERE id=?',(photo,typ,uid))
            c.commit(); return self.json({'ok':True})
        if method=='GET' and path=='/api/items':
            result=rows(c.execute(f'SELECT {ITEM_FIELDS}, EXISTS(SELECT 1 FROM favorites f WHERE f.item_id=i.id AND f.user_id=?) AS favorite FROM items i '+('' if staff else "WHERE i.status!='delivered' ")+'ORDER BY i.created_at DESC,i.id DESC',(uid,)))
            return self.json([item_data(r) for r in result])
        if method=='POST' and path=='/api/items':
            self.require_user(c,True); name=require_text(d,'name',120); cat=require_text(d,'category',60); loc=require_text(d,'location',180); desc=require_text(d,'description',2000,0); photo,typ=photo_value(d.get('photo'))
            if cat not in CATEGORIES: raise Problem(400,'Categoria inválida.')
            found=require_text(d,'found_at',40)
            try:
                dt=datetime.fromisoformat(found)
                if dt.tzinfo is None: raise ValueError()
                dt=dt.astimezone(timezone.utc)
                if dt.timestamp()>time.time()+300: raise ValueError()
            except ValueError: raise Problem(400,'Informe uma data e hora válidas, não futuras.')
            pickup=os.environ.get('PICKUP_LOCATION','Secretaria da escola')
            item=c.execute('INSERT INTO items(name,category,location,description,found_at,pickup,photo,photo_type,created_by) VALUES(?,?,?,?,?,?,?,?,?)',(name,cat,loc,desc,dt.isoformat(),pickup,photo,typ,uid)).lastrowid; c.commit(); return self.json({'id':item},201)
        m=re.fullmatch(r'/api/items/(\d+)(?:/(photo|favorite|claim))?',path)
        if m:
            iid=int(m[1]); action=m[2]; item=c.execute('SELECT id,status,name FROM items WHERE id=?',(iid,)).fetchone()
            if not item: raise Problem(404,'Item não encontrado.')
            if not staff and item['status']=='delivered' and not c.execute('SELECT 1 FROM requests WHERE item_id=? AND user_id=?',(iid,uid)).fetchone(): raise Problem(404,'Item não encontrado.')
            if method=='GET' and action=='photo':
                p=c.execute('SELECT photo,photo_type FROM items WHERE id=?',(iid,)).fetchone(); return self.output(200,p['photo'],p['photo_type'])
            if method=='GET' and not action:
                row=c.execute(f'SELECT {ITEM_FIELDS}, EXISTS(SELECT 1 FROM favorites f WHERE f.item_id=i.id AND f.user_id=?) AS favorite FROM items i WHERE i.id=?',(uid,iid)).fetchone(); out=item_data(row); req=c.execute('SELECT id,status FROM requests WHERE item_id=? AND user_id=? ORDER BY id DESC LIMIT 1',(iid,uid)).fetchone(); out['my_request']=dict(req) if req else None; return self.json(out)
            if method=='POST' and action=='favorite':
                c.execute('BEGIN IMMEDIATE'); old=c.execute('SELECT 1 FROM favorites WHERE user_id=? AND item_id=?',(uid,iid)).fetchone()
                if old: c.execute('DELETE FROM favorites WHERE user_id=? AND item_id=?',(uid,iid))
                else: c.execute('INSERT INTO favorites VALUES(?,?)',(uid,iid))
                c.commit(); return self.json({'favorite':not bool(old)})
            if method=='POST' and action=='claim':
                if staff: raise Problem(403,'Use uma conta de estudante para solicitar retirada.')
                proof=require_text(d,'proof',1500,10); c.execute('BEGIN IMMEDIATE'); status=c.execute('SELECT status FROM items WHERE id=?',(iid,)).fetchone()[0]
                if status!='available': raise Problem(409,'Este item não está disponível para novas solicitações.')
                try: rid=c.execute('INSERT INTO requests(item_id,user_id,proof) VALUES(?,?,?)',(iid,uid,proof)).lastrowid
                except sqlite3.IntegrityError: raise Problem(409,'Você já possui uma solicitação ativa para este item.')
                notify(c,uid,'Sua solicitação foi enviada para análise.',rid)
                for admin in c.execute("SELECT id FROM users WHERE role='staff'").fetchall(): notify(c,admin['id'],f'Nova solicitação para {item["name"]}.',rid)
                c.commit(); return self.json({'id':rid},201)
        if method=='GET' and path=='/api/requests':
            r=rows(c.execute(f'SELECT {REQUEST_FIELDS} FROM requests r JOIN items i ON i.id=r.item_id JOIN users u ON u.id=r.user_id '+('' if staff else 'WHERE r.user_id=? ')+'ORDER BY r.updated_at DESC,r.id DESC',() if staff else (uid,)))
            for x in r: x['photo_url']=f"/api/items/{x['item_id']}/photo"
            return self.json(r)
        m=re.fullmatch(r'/api/requests/(\d+)/decision',path)
        if method=='POST' and m:
            self.require_user(c,True); rid=int(m[1]); action=d.get('action'); c.execute('BEGIN IMMEDIATE')
            r=c.execute('SELECT r.*,i.status AS item_status,i.name FROM requests r JOIN items i ON i.id=r.item_id WHERE r.id=?',(rid,)).fetchone()
            if not r: raise Problem(404,'Solicitação não encontrada.')
            old=r['status']; iid=r['item_id']
            if action=='approved' and old=='pending' and r['item_status']=='available':
                c.execute("UPDATE items SET status='reserved' WHERE id=?",(iid,)); others=c.execute("SELECT id,user_id FROM requests WHERE item_id=? AND id!=? AND status='pending'",(iid,rid)).fetchall()
                for other in others:
                    c.execute("UPDATE requests SET status='denied',updated_at=CURRENT_TIMESTAMP,decided_by=? WHERE id=?",(uid,other['id'])); notify(c,other['user_id'],f'Solicitação de {r["name"]} negada: item reservado para outro pedido.',other['id'])
                msg=f'Solicitação de {r["name"]} aprovada. Procure o local de retirada.'
            elif action=='denied' and old=='pending': msg=f'Solicitação de {r["name"]} negada.'
            elif action=='delivered' and old=='approved' and r['item_status']=='reserved':
                c.execute("UPDATE items SET status='delivered' WHERE id=?",(iid,)); msg=f'Entrega de {r["name"]} confirmada.'
            elif action=='denied' and old=='approved' and r['item_status']=='reserved':
                c.execute("UPDATE items SET status='available' WHERE id=?",(iid,)); msg=f'A aprovação de {r["name"]} foi cancelada pela gestão.'
            else: raise Problem(409,'Essa mudança de status não é permitida.')
            c.execute('UPDATE requests SET status=?,updated_at=CURRENT_TIMESTAMP,decided_by=? WHERE id=?',(action,uid,rid)); notify(c,r['user_id'],msg,rid); c.commit(); return self.json({'ok':True})
        if method=='GET' and path=='/api/notifications': return self.json(rows(c.execute('SELECT id,message,request_id,read_at,created_at FROM notifications WHERE user_id=? ORDER BY id DESC',(uid,))))
        if method=='POST' and path=='/api/notifications/read':
            c.execute('UPDATE notifications SET read_at=CURRENT_TIMESTAMP WHERE user_id=? AND read_at IS NULL',(uid,)); c.commit(); return self.json({'ok':True})
        raise Problem(404,'Operação não encontrada.')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Achados & Perdidos da Escola'); parser.add_argument('command',nargs='?',default='run',choices=['run','init','create-staff']); args=parser.parse_args(); init()
    if args.command=='create-staff':
        name=input('Nome do servidor: ').strip(); email=input('E-mail: ').strip().lower(); pw=getpass.getpass('Senha (mínimo 8 caracteres): '); confirm=getpass.getpass('Confirme a senha: ')
        try:
            require_text({'name':name},'name',120,2); email_value({'email':email}); password_value({'password':pw,'confirm':confirm})
            with closing(connect()) as c, c: c.execute("INSERT INTO users(name,email,role,password_hash) VALUES(?,?,'staff',?)",(name,email,hash_password(pw)))
            print('Servidor cadastrado com sucesso.')
        except Problem as e: raise SystemExit(e.msg)
        except sqlite3.IntegrityError: raise SystemExit('E-mail já cadastrado.')
    elif args.command=='run':
        print(f'Achados & Perdidos: {BASE} (escutando {HOST}:{PORT})',flush=True)
        try: ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
        except KeyboardInterrupt: pass
    else: print('Banco inicializado:',DB)
