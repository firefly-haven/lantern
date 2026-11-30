import json, os, sys, base64
CAD_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CAD_DIR)
import fmcp
fmcp.init()

VERIFY = '''import adsk.core, adsk.fusion
def run(_c):
    app=adsk.core.Application.get(); des=adsk.fusion.Design.cast(app.activeProduct); r=des.rootComponent
    tl=des.timeline; bad=[tl.item(i).name for i in range(tl.count) if tl.item(i).healthState!=0 and not tl.item(i).isGroup]
    print('timeline',tl.count,'unhealthy',bad)
    nsk=[s.name for s in r.sketches if not s.isFullyConstrained]; print('underconstrained sketches',len(nsk))
    for b in r.bRepBodies:
        x=b.boundingBox; print('B',b.name,[round(v*10,2) for v in (x.minPoint.x,x.minPoint.y,x.minPoint.z,x.maxPoint.x,x.maxPoint.y,x.maxPoint.z)],'vol',round(b.volume*1000,1))
    col=adsk.core.ObjectCollection.create()
    for b in r.bRepBodies: col.add(b)
    ii=des.createInterferenceInput(col); ii.areCoincidentFacesIncluded=False
    res=des.analyzeInterference(ii)
    print('interferences',res.count)
    for i in res: print('  I',i.entityOne.name,'<->',i.entityTwo.name,round(i.interferenceBody.volume*1000,3),'mm3')
'''
CLEAR = '''import adsk.core, adsk.fusion
def run(_c):
    d=adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct); tl=d.timeline
    tl.markerPosition=0; tl.deleteAllAfterMarker()
    ps=[p for p in d.userParameters]
    for p in reversed(ps): p.deleteMe()
    print('cleared', tl.count, d.userParameters.count)
'''

def ex(script, ro=False):
    o = {'script': script}
    if ro: o['readOnly'] = True
    return fmcp.call('fusion_mcp_execute', {'featureType': 'script', 'object': o})

def shot(path, eye, target=(0, 10, 40)):
    s = f'''import adsk.core, adsk.fusion
def run(_c):
    app=adsk.core.Application.get(); vp=app.activeViewport; cam=vp.camera
    cam.eye=adsk.core.Point3D.create({eye[0]/10},{eye[1]/10},{eye[2]/10}); cam.target=adsk.core.Point3D.create({target[0]/10},{target[1]/10},{target[2]/10})
    cam.upVector=adsk.core.Vector3D.create(0,0,1); cam.isSmoothTransition=False; vp.camera=cam; vp.fit(); vp.refresh()
'''
    ex(s)
    r = fmcp.rpc('tools/call', {'name': 'fusion_mcp_read', 'arguments': {'queryType': 'screenshot', 'direction': 'current', 'width': 1400, 'height': 1100, 'transparentBackground': False}})
    for c in r['result']['content']:
        if 'data' in c:
            open(path, 'wb').write(base64.b64decode(c['data'])); return path
    print(json.dumps(r)[:500])

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'clear': print(ex(CLEAR))
    elif cmd == 'build':
        src = open(os.path.join(CAD_DIR, 'flib.py')).read() + '\n' + open(sys.argv[2]).read()
        print(ex(src))
    elif cmd == 'verify': print(json.loads(ex(VERIFY, True))['message'])
    elif cmd == 'shots':
        for name, eye in (('iso_front', (400, 500, 300)), ('iso_rear', (-400, -500, 250)), ('side', (600, 0, 40)), ('front', (0, 600, 40))):
            print(shot(os.path.join(CAD_DIR, f'{name}.png'), eye))
