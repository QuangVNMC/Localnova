import re, subprocess, json, sys
path = sys.argv[1]
out = subprocess.run(['luac5.4','-l',path],capture_output=True,text=True).stdout
lines = out.splitlines()
enums = {}
cur = None
regs = {}
for ln in lines:
    m = re.search(r'LOADK\s+(\d+)\s+(\d+)\s+; "(.*)"', ln)
    if m:
        regs[int(m.group(1))] = m.group(3); continue
    m = re.search(r'LOADI\s+(\d+)\s+(-?\d+)', ln)
    if m:
        regs[int(m.group(1))] = int(m.group(2)); continue
    m = re.search(r'LOADF\s+(\d+)\s+(-?[\d.]+)', ln)
    if m:
        regs[int(m.group(1))] = float(m.group(2)); continue
    m = re.search(r'SETTABLE\s+(\d+)\s+(\d+)\s+(\d+)', ln)
    if m:
        t,k,v = (int(x) for x in m.groups())
        key = regs.get(k); val = regs.get(v)
        if isinstance(key,str) and key.startswith(('NID_','E','L','R','S','T','C','M','P','G','A','B','D','F','H','I','K','O','Q','U','V','W','X','Y','Z')):
            if cur and re.match(r'^[A-Za-z_0-9]+$', key) and isinstance(val,int):
                enums.setdefault(cur,{})[key]=val
        continue
    m = re.search(r'SETFIELD\s+\d+\s+\d+\s+; "([A-Za-z_0-9]+)" (-?\d+)', ln)
    if m:
        if cur: enums.setdefault(cur,{})[m.group(1)] = int(m.group(2))
        continue
    m = re.search(r'SETTABLE\s+\d+\s+\d+\s+\d+\s+; "(.*)" (-?\d+)', ln)
    if m:
        if cur: enums.setdefault(cur,{})[m.group(1)] = int(m.group(2))
        continue
    m = re.search(r'NEWTABLE\s+\d+\s+\d+\s+\d+', ln)
    # detect enum table start: previous lines hold name in reg1
# second pass: simpler state machine by order
cur=None; regs={}
for ln in lines:
    m = re.search(r'LOADK\s+(\d+)\s+\d+\s+; "(.*)"', ln)
    if m:
        regs[int(m.group(1))]=m.group(2)
        continue
    m = re.search(r'LOADI\s+(\d+)\s+(-?\d+)', ln)
    if m:
        regs[int(m.group(1))]=int(m.group(2)); continue
    m = re.search(r'SETTABLE\s+\d+\s+(\d+)\s+(\d+)', ln)
    if m:
        key=regs.get(int(m.group(1))); val=regs.get(int(m.group(2)))
        if isinstance(key,str) and re.match(r'^[A-Za-z][A-Za-z0-9_]*$', key) and isinstance(val,int):
            # enum table is reg2 typically; find container by name unknown; heuristic: all keys
            enums.setdefault('_all',{})[key]=val
        continue
print(json.dumps(enums.get('_all',{}),indent=0))
