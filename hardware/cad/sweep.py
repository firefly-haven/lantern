import json, os, sys
CAD_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CAD_DIR)
import fx

SWEEP = r'''import adsk.core, adsk.fusion, math
def run(_c):
    app=adsk.core.Application.get(); des=adsk.fusion.Design.cast(app.activeProduct); r=des.rootComponent
    up=des.userParameters
    g=lambda n: up.itemByName(n).value  # cm
    lens_x=g('lens_x'); lens_z=g('lens_z'); srv_z=g('srv_z'); horn=g('horn_r'); ptop=g('ptop')
    B={b.name:b for b in r.bRepBodies}
    tl=des.timeline; start=tl.count
    for a in (-28,-24,-20,-10,10,20,24,28):
        ar=math.radians(a)
        x_t=(ptop+0.375-lens_z)*math.tan(ar)          # cap pin x at jaw height
        phi=math.asin(max(-1,min(1,x_t/horn)))
        def mv(names, m):
            col=adsk.core.ObjectCollection.create()
            for n in names: col.add(B[n])
            mi=r.features.moveFeatures.createInput2(col); mi.defineAsFreeMove(m); r.features.moveFeatures.add(mi)
        # ring rotation about the lens axis (+Y): tab + cap
        m=adsk.core.Matrix3D.create(); m.setToRotation(ar, adsk.core.Vector3D.create(0,1,0), adsk.core.Point3D.create(lens_x,0,lens_z))
        mv(['Dell M110 focus tab (ref)','Focus Tab Cap'], m)
        m=adsk.core.Matrix3D.create(); m.translation=adsk.core.Vector3D.create(x_t,0,0)
        mv(['Focus Carriage'], m)
        m=adsk.core.Matrix3D.create(); m.setToRotation(phi, adsk.core.Vector3D.create(0,1,0), adsk.core.Point3D.create(lens_x,0,srv_z))
        mv(['SG90 horn + M2 pin (ref)'], m)
        col=adsk.core.ObjectCollection.create()
        for b in r.bRepBodies: col.add(b)
        ii=des.createInterferenceInput(col); ii.areCoincidentFacesIncluded=False
        res=des.analyzeInterference(ii)
        hits=[(i.entityOne.name,i.entityTwo.name,round(i.interferenceBody.volume*1000,2)) for i in res]
        # engagement: cap pin x-extent at jaw band vs jaw faces
        cb=B['Focus Tab Cap'].boundingBox
        print(f'alpha {a:+d} servo {math.degrees(phi):+.1f} carriage dx {x_t*10:+.2f} mm interferences {hits}')
        tl.markerPosition=start; tl.deleteAllAfterMarker()
'''

if __name__ == '__main__':
    print(json.loads(fx.ex(SWEEP))['message'])
