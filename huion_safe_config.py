# SPDX-License-Identifier: GPL-3.0-only
"""Bounded user-owned configuration and unprivileged IPC operations."""
import os, stat, pwd, socket
from contextlib import contextmanager
from functools import lru_cache

@lru_cache(maxsize=1)
def account(uid):
    user=pwd.getpwuid(uid)
    return user.pw_gid, tuple(os.getgrouplist(user.pw_name,user.pw_gid))

@contextmanager
def user_credentials():
    uid=int(os.environ.get('HUION_CONFIG_UID',os.getuid()))
    if uid==os.geteuid():
        yield
        return
    if uid<=0 or os.geteuid()!=0:raise ValueError('Invalid configuration UID')
    old=os.geteuid(); gid=os.getegid(); groups=os.getgroups(); target_gid,target_groups=account(uid)
    try:
        os.setgroups(target_groups)
        os.setegid(target_gid);os.seteuid(uid)
        yield
    finally:
        os.seteuid(old);os.setegid(gid);os.setgroups(groups)

def read_text(path):
    with user_credentials():
        fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            st=os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid():raise ValueError('Configuration must be a user-owned regular file')
            data=f.read(1024*1024+1)
            if len(data)>1024*1024:raise ValueError('Configuration too large')
            return data.decode('utf-8')

def user_stat(path):
    with user_credentials():return path.lstat()

def exists(path):
    try:user_stat(path);return True
    except OSError:return False

def send_user(path,message):
    with user_credentials():
        st=path.lstat()
        if not stat.S_ISSOCK(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode & 0o077:raise PermissionError('Invalid session socket')
        with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as s:
            s.setblocking(False);s.sendto(message,str(path))
