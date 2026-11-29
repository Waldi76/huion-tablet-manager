#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
import os, pwd, sys
uid=int(sys.argv[1]); kind=sys.argv[2]
if uid<=0 or kind not in ('buttons','strips'):raise SystemExit(2)
user=pwd.getpwuid(uid)
root='/opt/huion-tablet-manager'
script,config={'buttons':('huion-button-backend.py','buttons.json'),'strips':('huion-strip-backend.py','strips.json')}[kind]
os.environ['HUION_CONFIG_UID']=str(uid)
os.execv('/usr/bin/python3',['/usr/bin/python3','-E','-s','-u',root+'/'+script,user.pw_dir+'/.config/huion-tablet-manager/'+config])
