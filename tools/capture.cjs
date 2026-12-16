// Capture the composed Three.js scene after loading, terrain correction and instancing.
// Usage: node tools/capture.cjs [campus.hsu]   CHROME can point to a Chromium binary.
'use strict';
const fs = require('node:fs');
const path = require('node:path');

const {chromium} = (() => {
  try { return require('playwright'); }
  catch { return require('D:/dsh work region/node_modules/playwright-core'); }
})();

async function collect(){
  const {scene, campus, views, ground} = window.captureCampus;
  scene.updateMatrixWorld(true);
  const bytes = [], geometries = [], materials = [], images = [], objects = [], groups = [];
  const ids = new Map();
  let offset = 8;
  function stash(array){
    const view = new Uint8Array(array.buffer,array.byteOffset,array.byteLength);
    bytes.push(view);
    const data = [offset,view.byteLength]; offset += view.byteLength;
    return data;
  }
  function once(source,arr,make){
    if(!source)return null;
    if(!ids.has(source)){ const id=arr.length; ids.set(source,id); arr.push(make(source)); }
    return ids.get(source);
  }
  function attr(a,n){
    if(!a)return null;
    const v = new Float32Array(n*a.count);
    for(let i=0;i<a.count;i++){
      v[n*i]=a.getX(i); v[n*i+1]=a.getY(i);
      if(n>2)v[n*i+2]=a.getZ(i);
    }
    return stash(v);
  }
  function mesh(g){
    const {position,normal,uv,color}=g.attributes;
    const start=g.drawRange.start, count=Math.min(g.drawRange.count,(g.index?.count??position.count)-start);
    const index = new Uint32Array(count);
    for(let i=0;i<count;i++)index[i]=g.index?g.index.getX(i+start):i+start;
    return {p:attr(position,3),n:attr(normal,3),uv:attr(uv,2),rgb:attr(color,3),idx:stash(index),type:g.type};
  }
  function texture(tex){
    const src=tex.image, c=document.createElement('canvas');
    c.width=src.width; c.height=src.height;
    if(!c.width||!c.height)throw new Error('Texture without image '+tex.name);
    const ctx=c.getContext('2d');ctx.drawImage(src,0,0);
    const data=atob(c.toDataURL('image/png').split(',')[1]);
    const png=stash(Uint8Array.from(data,ch=>ch.charCodeAt(0)));
    tex.updateMatrix();
    return {png,transform:tex.matrix.toArray(),flip:tex.flipY,repeat:[tex.wrapS,tex.wrapT],size:[c.width,c.height]};
  }
  function material(m){
    const linear=c=>c?c.toArray().slice(0,3):[1,1,1];
    return {name:m.name, type:m.type,color:linear(m.color),rough:m.roughness??.7,metal:m.metalness??0,
      opacity:m.opacity, alphaTest:m.alphaTest, transparent:m.transparent,vertexColors:m.vertexColors,
      emission:m.emissive?linear(m.emissive).map(f=>f*m.emissiveIntensity):[0,0,0],
      texture:once(m.map,images,texture)};
  }
  function include(o,group){
    const g=o.geometry, m=o.material;
    if(!g.attributes.position || m.visible===false||m.opacity<.005)return;
    if(Array.isArray(m))throw new Error('Split multi-material geometry first: '+o.name);
    const M=o.matrixWorld.elements;
    const row={name:o.name, group, geom:once(g,geometries,mesh),mat:once(m,materials,material),world:M.slice(),
      bounds:null, count:o.isInstancedMesh?o.count:1};
    if(o.isInstancedMesh){
      row.inst=stash(o.instanceMatrix.array.subarray(0,o.count*16));
      if(o.instanceColor)row.tint=attr(o.instanceColor,3);
    }
    objects.push(row);
  }
  campus.traverseVisible(o=>{
    if(!o.isMesh)return;
    const ancestors=[];
    for(let a=o;a&&a!==campus;a=a.parent)if(a.name)ancestors.unshift(a);
    const names=ancestors.map(a=>a.name);
    if(names.some(x=>x.includes('规划示意')))return;
    let group;
    if(names[0]==='率水校区')group=[names[1],names[2]||names[1],...names.slice(3)];
    else if(names[0]==='720云实景精修建筑群')group=['建筑精修',...names.slice(1)];
    else group=names;
    include(o,group);
  });
  // Wh() places some world-space text signs directly in the scene.
  for(const o of scene.children)if(o.isMesh&&o.visible&&o.material.isMeshBasicMaterial&&o.material.map&&o.geometry.type==='PlaneGeometry'){
    include(o,['标识','立面文字']);
  }
  const header={format:1,unit:'m',axis:'Y_UP',geometries,materials,images,objects,views};
  // Send bounded chunks to avoid materialising all arrays as JSON.
  let accum = new Uint8Array(1024*1024), filled=0;
  async function flush(){
    let str='';
    for(let i=0;i<filled;i+=16384)str+=String.fromCharCode(...accum.subarray(i,Math.min(i+16384,filled)));
    await window.captureChunk(btoa(str));filled=0;
  }
  for(const part of bytes){
    let from=0;
    while(from<part.length){
      const n=Math.min(part.length-from,accum.length-filled);
      accum.set(part.subarray(from,from+n),filled);from+=n;filled+=n;
      if(filled===accum.length)await flush();
    }
  }
  if(filled)await flush();
  return header;
}

async function run(){
  const dest=path.resolve(process.argv[2]||'campus.hsu');
  const source=path.resolve(process.env.SRC||'index.html');
  const html=fs.readFileSync(source,'utf8');
  const hook='document.dispatchEvent(new Event("campus-rendered"))';
  if(!html.includes(hook))throw new Error('Missing campus-rendered event');
  const file='http://localhost/index.html';
  const browser=await chromium.launch({executablePath:process.env.CHROME||undefined,args:['--enable-unsafe-swiftshader']});
  const fd=fs.openSync(dest+'.part','w');
  try{
    const page=await browser.newPage({viewport:{width:640,height:400},reducedMotion:'reduce'});
    page.on('pageerror',err=>console.error(err.message));
    await page.route('**/*',route=>route.request().isNavigationRequest()?
      route.fulfill({status:200,contentType:'text/html; charset=utf-8',body:html.replace(hook,
        'window.captureCampus={scene:J1,campus:Qt,views:photoViews,ground},'+hook)}):route.abort());
    fs.writeSync(fd,'HSUMESH1');
    await page.exposeFunction('captureChunk',base64=>{fs.writeSync(fd,Buffer.from(base64,'base64'))});
    await page.goto(file+'?render=1&wx=clear&time=790');
    await page.waitForFunction(()=>window.captureCampus,null,{timeout:120000});
    const meta=await page.evaluate(collect);
    meta.sourceSHA256=require('node:crypto').createHash('sha256').update(html).digest('hex');
    const manifest=Buffer.from(JSON.stringify(meta),'utf8');
    fs.writeSync(fd,manifest);
    const end=Buffer.alloc(4);end.writeUInt32LE(manifest.length);
    fs.writeSync(fd,end);
    console.log({meshes:meta.objects.length,materials:meta.materials.length,images:meta.images.length,
      instances:meta.objects.reduce((n,o)=>n+o.count,0)});
  }finally{fs.closeSync(fd);await browser.close()}
  fs.renameSync(dest+'.part',dest);
}
run().catch(e=>{console.error(e);process.exitCode=1});
