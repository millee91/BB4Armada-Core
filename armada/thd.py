#!/usr/bin/env python3
import argparse,json,os,tempfile,time,urllib.request,urllib.error,subprocess,shutil,sys
from pathlib import Path
BASE='https://thehuntersdream.com'
ROOT=Path(__file__).resolve().parent
PRIVATE=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'bb-armada'
ACCOUNT=PRIVATE/'thd-account.json'
def call(endpoint,body):
    req=urllib.request.Request(BASE+endpoint,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'},method='POST')
    try:
        with urllib.request.urlopen(req,timeout=15) as res: reply=json.load(res)
    except urllib.error.HTTPError as error:
        raise SystemExit(f'THD HTTP error {error.code}') from None
    if not isinstance(reply,dict) or reply.get('ResKind')!=0: raise SystemExit('THD refused the request')
    return reply
def write_private(path,value):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.thd-')
    try:
        with os.fdopen(fd,'w') as f: json.dump(value,f)
        os.chmod(name,0o600); os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)
def login(gui=False):
    start=call('/auth/device/start',{'DeviceName':'bbport Armada ARM64'})
    print('Open https://thehuntersdream.com/link and sign in with Discord.')
    print('Device code:',start['UserCode'],flush=True)
    if gui:
        if not shutil.which('zenity'):
            raise SystemExit('Install zenity for graphical THD sign-in, or run thd.py login')
        subprocess.Popen(['xdg-open', BASE+'/link']) if shutil.which('xdg-open') else None
        result=subprocess.run(['zenity','--info','--title=Bloodborne Online','--text=Sign in with Discord at '+BASE+'/link\\nDevice code: '+str(start['UserCode'])+'\\nPress OK after linking.'])
        if result.returncode: raise SystemExit('THD sign-in cancelled')
    interval=max(1,int(start.get('Interval') or 5))
    end=time.monotonic()+int(start.get('ExpiresIn') or 600)
    while time.monotonic()<end:
        time.sleep(interval)
        reply=call('/auth/device/poll',{'DeviceCode':start['DeviceCode']})
        status=reply.get('Status')
        if status=='approved':
            if not reply.get('OnlineId') or not reply.get('Token'): raise SystemExit('No account returned')
            write_private(ACCOUNT,{'id':reply['OnlineId'],'token':reply['Token']})
            print('THD account linked:',reply['OnlineId']); return
        if status=='slow_down': interval+=5
        if status in ('denied','expired'): break
    raise SystemExit('Sign-in expired or denied; retry login')

# Both backends are compiled into the pinned upstream ARM64 libbbnet20.so.
# SuperMedo's published Linux client uses these shadNet and game endpoints.
SUPER_BASE='https://game.supermedo.com'
SUPER_SHADNET='np.supermedo.com:31313'
SUPER_WEBAPI='http://np.supermedo.com:31315'
SUPER_ACCOUNT=PRIVATE/'supermedo-account.json'
SERVER_FILE=PRIVATE/'online-server'
MODE_FILE=PRIVATE/'online-mode'
SUPER_UPNP_FILE=PRIVATE/'supermedo-upnp'

def saved_server():
    value=os.environ.get('BB_ONLINE_SERVER','')
    if not value and SERVER_FILE.is_file():
        value=SERVER_FILE.read_text().strip()
    return value if value in ('thd','supermedo') else 'thd'

def store_preference(path,value):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.online-')
    try:
        with os.fdopen(fd,'w') as f: f.write(value+'\n')
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)

def read_super_account():
    result=json.loads(SUPER_ACCOUNT.read_text())
    npid=result.get('id','')
    password=result.get('password','')
    if not isinstance(npid,str) or not npid.strip() or '@' in npid or not isinstance(password,str) or not password:
        raise ValueError('Enter your SuperMedo Online ID (not email) and password.')
    return {'id':npid.strip(),'password':password}

def save_super_account(npid,password):
    npid=npid.strip()
    if not npid or '@' in npid or not password:
        raise ValueError('Enter your SuperMedo Online ID (not email) and password.')
    write_private(SUPER_ACCOUNT,{'id':npid,'password':password})

def safe_ui_env():
    return {k:v for k,v in os.environ.items() if k not in
            ('BB_THD_TOKEN','BB_SHADNET_PASSWORD','BB_SHADNET_TOKEN','BB_UPDATE_TOKEN')}

def gui_run(args,**kwargs):
    return subprocess.run(['zenity',*args],env=safe_ui_env(),**kwargs)

def open_super_page(url):
    from urllib.parse import urlsplit
    parts=urlsplit(url)
    if parts.scheme!='https' or parts.hostname not in ('game.supermedo.com','supermedo.com','discord.com','discordapp.com') or parts.username or parts.password:
        raise ValueError('Unexpected sign-in URL; refusing to open it.')
    if shutil.which('xdg-open'):
        subprocess.Popen(['xdg-open',url],env=safe_ui_env(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    else:
        print('Open '+url,flush=True)

def super_discord(gui=False):
    from urllib.parse import urlencode
    def request(path,data=None):
        req=urllib.request.Request(SUPER_BASE+path,data=data,method='POST' if data is not None else 'GET')
        with urllib.request.urlopen(req,timeout=15) as result:
            return json.load(result)
    started=request('/auth/start',b'')
    open_super_page(started['url'])
    if gui:
        result=gui_run(['--info','--title=SuperMedo Discord sign-in','--text=Complete sign-in in your browser, then press OK. Cancel to leave the account unchanged.'])
        if result.returncode: return False
    deadline=time.monotonic()+600
    query=urlencode({'session':started['session']})
    while time.monotonic()<deadline:
        reply=request('/auth/poll?'+query)
        status=reply.get('status')
        if status=='done':
            save_super_account(reply['npid'],reply['password'])
            return True
        if status in ('failed','expired'):
            raise ValueError('SuperMedo sign-in failed or expired; try again.')
        time.sleep(2)
    raise ValueError('SuperMedo sign-in timed out.')

def super_login(gui=False):
    if gui:
        result=gui_run(['--list','--title=SuperMedo account','--column=Action',
                        'Sign in with Discord','Enter Online ID and password','Open registration page','Cancel'],
                       capture_output=True,text=True)
        if result.returncode: return False
        action=result.stdout.strip()
        if action=='Sign in with Discord': return super_discord(gui=True)
        if action=='Open registration page':
            open_super_page(SUPER_BASE+'/account/register')
            return False
        if action!='Enter Online ID and password': return False
        result=gui_run(['--forms','--title=SuperMedo account',
                        '--text=Use a unique SuperMedo password, not your Discord or other account password. shadNet sign-in uses its own TCP protocol.',
                        '--separator=\n','--add-entry=Online ID','--add-password=Password'],
                       capture_output=True,text=True)
        if result.returncode: return False
        fields=result.stdout.rstrip('\n').split('\n',1)
        if len(fields)!=2: raise ValueError('Missing Online ID or password.')
        save_super_account(*fields)
        return True
    from getpass import getpass
    choice=input('SuperMedo login: [d] Discord / [p] Online ID and password: ').strip().lower()
    if choice=='d': return super_discord()
    if choice!='p': return False
    print('Use a password unique to this server.')
    save_super_account(input('Online ID: '),getpass('Password: '))
    return True

def client_version(root):
    stamp=root/'release-tag.txt'
    version=stamp.read_text().strip() if stamp.is_file() else 'development'
    if not version or not all(c.isascii() and (c.isalnum() or c in '.-_') for c in version):
        version='development'
    return 'BB4Armada/'+version

def launch_environment(server,root,data,account,base_env=None):
    """Use exactly one backend and keep accounts isolated; don't modify saves."""
    env=dict(os.environ if base_env is None else base_env)
    for name in ('BB_THD_TOKEN','BB_THD_ONLINE_ID','BB_THD_AUTH','BB_THD_SERVER',
                 'BB_THD_RULESET','BB_THD_VERIFY_TLS','BB_SHADNET_NPID',
                 'BB_SHADNET_PASSWORD','BB_SHADNET_TOKEN','BB_SHADNET_SERVER',
                 'BB_SHADNET_WEBAPI','BB_COMMUNITY_SERVER','BB_NET_BACKEND','BB_CLIENT_VERSION',
                 'SHADPS4_P2P_RELAY','BB_NET_BANNER_FILE','BB_NET_STATUS_FILE','BB_UPNP',
                 'SHADPS4_HTTP_HOST_OVERRIDES_JSON'):
        env.pop(name,None)
    module=root/'app/bin/gpu/libbbnet20.so'
    if not module.is_file(): raise SystemExit('Missing online module')
    data.mkdir(parents=True,exist_ok=True)
    env.update(BB_THD_LAUNCHED='1',BB_ONLINE='1',BB_ONLINE_SERVER=server,
               BB_NET_MODULE=str(module),BB_NET_GEN='20',BB_BBSC='0',BB_MODS_ENABLED='0')
    if server=='supermedo':
        # The Android upstream's shadNet path is selected when the backend isn't THD.
        # Keep the native client's own version; don't impersonate another port.
        overrides=data/'supermedo-host-overrides.json'
        write_private(overrides,{'https://ss4.scej-network.jp:20443':SUPER_BASE,
                       'https://bb-playlog-prod.s3.amazonaws.com:443':SUPER_BASE+':18671',
                       'https://bb-playlog-test.s3.amazonaws.com:443':SUPER_BASE+':18671'})
        env.update(BB_NET_BACKEND='shadnet',BB_COMMUNITY_SERVER=SUPER_BASE,
                   BB_CLIENT_VERSION=client_version(root),
                   BB_SHADNET_SERVER=SUPER_SHADNET,BB_SHADNET_WEBAPI=SUPER_WEBAPI,
                   BB_SHADNET_NPID=account['id'],BB_SHADNET_PASSWORD=account['password'],BB_USER_NAME=account['id'],
                   BB_NET_STATUS_FILE=str(data/'supermedo-status.txt'),
                   BB_NET_BANNER_FILE=str(data/'supermedo-banner.txt'))
        upnp=SUPER_UPNP_FILE.read_text().strip() if SUPER_UPNP_FILE.is_file() else '0'
        env.setdefault('BB_UPNP','1' if upnp=='1' else '0')
        # The bundled relay is from BBSC's Seamless Hunt; SuperMedo's relay is not verified compatible.
        env.setdefault('SHADPS4_P2P_RELAY','off')
    else:
        overrides=data/'thd-host-overrides.json'
        write_private(overrides,{'*.scej-network.jp':BASE,
                     'bb-playlog-prod.s3.amazonaws.com':BASE+':18671',
                     'bb-playlog-test.s3.amazonaws.com':BASE+':18671'})
        env.update(BB_NET_BACKEND='thd',BB_THD_SERVER=BASE+':18671',
                   BB_THD_AUTH=BASE,BB_THD_VERIFY_TLS='1',
                   BB_THD_ONLINE_ID=account['id'],BB_THD_TOKEN=account['token'],
                   BB_THD_RULESET='vanilla',BB_NET_STATUS_FILE=str(data/'thd-status.txt'))
    env['SHADPS4_HTTP_HOST_OVERRIDES_JSON']=str(overrides)
    # The Android library accepts an explicit CA bundle; use the Linux system trust store.
    import ssl
    ca=ssl.get_default_verify_paths().cafile
    if ca and Path(ca).is_file(): env.setdefault('BB_CA_BUNDLE',ca)
    (data/('supermedo-status.txt' if server=='supermedo' else 'thd-status.txt')).unlink(missing_ok=True)
    if server=='supermedo': (data/'supermedo-banner.txt').unlink(missing_ok=True)
    return env

def play(args=(), gui=False):
    server=saved_server()
    if server=='supermedo':
        if not SUPER_ACCOUNT.is_file() and not super_login(gui):
            raise SystemExit('SuperMedo sign-in cancelled; choose Offline or The Hunter’s Dream to continue.')
        account=read_super_account()
    else:
        if not ACCOUNT.is_file():
            if gui:
                # Preserve the existing first-launch experience: the in-game
                # account manager is available even when no THD account exists.
                env=dict(os.environ,BB_ONLINE='0',BB_THD_LAUNCHED='1')
                args=[a for a in args if a not in ('--online','--offline')]
                os.execve(str(ROOT/'bloodborne.sh'),[str(ROOT/'bloodborne.sh'),*args,'--offline'],env)
                return
            login(gui=gui)
        account=json.loads(ACCOUNT.read_text())
    data=Path(os.environ.get('BB_DATA_DIR',ROOT/'data'))
    env=launch_environment(server,ROOT,data,account)
    print('Online backend: '+server,flush=True)
    os.execve(str(ROOT/'bloodborne.sh'),[str(ROOT/'bloodborne.sh'),*args],env)

def menu():
    # Ignore an inherited one-off command-line server override in this settings process.
    os.environ.pop('BB_ONLINE_SERVER',None)
    if not shutil.which('zenity'): raise SystemExit('Zenity required')
    while True:
        server=saved_server()
        account_path=SUPER_ACCOUNT if server=='supermedo' else ACCOUNT
        try: account=json.loads(account_path.read_text()) if account_path.is_file() else {}
        except (OSError,ValueError): account={}
        mode=MODE_FILE.read_text().strip() if MODE_FILE.is_file() else '1'
        upnp=SUPER_UPNP_FILE.read_text().strip() if SUPER_UPNP_FILE.is_file() else '0'
        result=gui_run(['--list','--title=Bloodborne Online',
                        '--text=Server: '+('SuperMedo' if server=='supermedo' else "The Hunter's Dream")
                            +' | Account: '+str(account.get('id','Not linked'))
                            +' | Next launch: '+('Online' if mode=='1' else 'Offline')
                            +(' | UPnP: '+('On' if upnp=='1' else 'Off') if server=='supermedo' else ''),
                        '--column=Action',"Choose The Hunter's Dream",'Choose SuperMedo Server',
                        'Sign in / change account','Enable online','Play offline',
                        *(['Toggle UPnP (SuperMedo)'] if server=='supermedo' else []),'Sign out','Close'],
                        capture_output=True,text=True)
        if result.returncode or result.stdout.strip()=='Close': return
        action=result.stdout.strip()
        try:
            if action in ("Choose The Hunter's Dream",'Choose SuperMedo Server'):
                store_preference(SERVER_FILE,'supermedo' if action=='Choose SuperMedo Server' else 'thd')
            elif action=='Sign in / change account':
                if server=='supermedo': super_login(gui=True)
                else: login(gui=True)
            elif action=='Toggle UPnP (SuperMedo)':
                store_preference(SUPER_UPNP_FILE,'0' if upnp=='1' else '1')
            elif action=='Sign out': account_path.unlink(missing_ok=True)
            elif action in ('Enable online','Play offline'):
                store_preference(MODE_FILE,'1' if action=='Enable online' else '0')
        except (SystemExit,OSError,ValueError,KeyError):
            gui_run(['--error','--no-markup','--text=Online settings or sign-in failed. Check your connection and account, then retry.'])

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['login','play','logout','menu','select-server']); p.add_argument('server',nargs='?',choices=['thd','supermedo']); a,rest=p.parse_known_args()
    gui=bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
    if a.action=='select-server':
        if not a.server: p.error('select-server requires thd or supermedo')
        store_preference(SERVER_FILE,a.server)
        print('Online server selected: '+a.server)
        # When selected in-game, link now rather than hiding a first-run prompt
        # behind the next Steam launch. Cancellation leaves the preference saved.
        if a.server=='supermedo' and gui and not SUPER_ACCOUNT.is_file():
            super_login(gui=True)
    elif a.action=='menu': menu()
    elif a.action=='login':
        if saved_server()=='supermedo': super_login(gui)
        else: login(gui=gui)
    elif a.action=='play': play(rest,gui)
    else:
        (SUPER_ACCOUNT if saved_server()=='supermedo' else ACCOUNT).unlink(missing_ok=True)
        print('Local account removed')
