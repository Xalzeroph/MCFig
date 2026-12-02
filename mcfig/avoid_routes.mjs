import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
const base=path.join(process.argv[2],'node_modules','libavoid-js','dist');
const {AvoidLib}=await import(pathToFileURL(path.join(base,'index-node.mjs')));
await AvoidLib.load();
const Avoid=AvoidLib.getInstance();
const spec=JSON.parse(fs.readFileSync(0,'utf8'));
const router=new Avoid.Router(Avoid.RouterFlag.OrthogonalRouting);
router.setRoutingParameter(Avoid.RoutingParameter.shapeBufferDistance,spec.clearance);
const shapes=new Map();
for(const [id,r] of Object.entries(spec.rectangles)){
    shapes.set(id,router.addShape({x:r[0],y:r[1],width:r[2],height:r[3]}));
}
const endpoints=(id,port,classId)=>{
    const shape=shapes.get(id);
    const [x,y,side]=port;
    shape.addPin({classId,x,y,directions:Avoid.ConnDirFlag['ConnDir'+side]});
    return {shape,pin:classId};
};
const conns=spec.edges.map((e,i)=>router.addConnector(endpoints(e.source,e.sourcePort,2*i+1),endpoints(e.target,e.targetPort,2*i+2)));
router.processTransaction();
const routes=conns.map(c=>c.displayRoute().map(p=>[p.x,p.y]));
router.delete();
process.stdout.write(JSON.stringify(routes));
