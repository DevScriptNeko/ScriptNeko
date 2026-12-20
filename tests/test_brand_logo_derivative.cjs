/* Render the actual vectors, preserving the white cat and every interior pixel. */
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {test}=require('node:test');
const {chromium}=require('@playwright/test');

test('the transparent brand derivative removes only the exterior at full and half resolution',async()=>{
 const root=path.resolve(__dirname,'..');
 const original=fs.readFileSync(path.join(root,'appearance/neko/logo.svg'),'utf8');
 const derived=fs.readFileSync(path.join(root,'appearance/neko/logo-transparent.svg'),'utf8');
 const sourcePaths=original.match(/<path\b[^<>]*\/>/g);
 assert.equal(sourcePaths.length,31);
 const outside=sourcePaths[2].match(/\bd="([^"]*)"/)[1];
 const contours=outside.split(/(?<=Z)\s+(?=M)/);
 assert.equal(contours.length,2);
 const boundary='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 966"><path d="'+contours[1]+'" transform="translate(0,0)" fill="white"/></svg>';
 const exterior='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 966">'+sourcePaths[2]+'</svg>';
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage();
  await page.route('**/*',route=>route.abort());
  const results=[];
  for(const [width,height] of [[1000,966],[500,483]]){
   const result=await page.evaluate(async({original,derived,boundary,exterior,width,height,save})=>{
    async function render(svg){
     const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));
     try{
      const image=new Image();image.src=url;await image.decode();
      const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
      const context=canvas.getContext('2d',{willReadFrequently:true});
      context.drawImage(image,0,0,width,height);
      return {pixels:context.getImageData(0,0,width,height).data,
              png:save?canvas.toDataURL('image/png').split(',')[1]:null};
     }finally{URL.revokeObjectURL(url);}
    }
    const before=await render(original),after=await render(derived),mask=await render(boundary),outerPaint=await render(exterior);
    const counts={width,height,interior:0,whiteInterior:0,exterior:0,originalExteriorWhite:0,partialEdge:0,
                  interiorChanges:0,removedOuterAntialiasPixels:0,alphaChangesAgainstContour:0,exteriorLeaks:0};
    for(let i=0;i<mask.pixels.length;i+=4){
     const coverage=mask.pixels[i+3];
     if(after.pixels[i+3]!==coverage)counts.alphaChangesAgainstContour++;
     // A filled compound exterior can antialias a pixel even where the
     // separately rasterized hole rounds to full coverage. Only that original
     // exterior contribution is removed; compare every uncontaminated interior.
     if(coverage===255&&outerPaint.pixels[i+3]===0){
      counts.interior++;
      if(before.pixels[i]>=235&&before.pixels[i+1]>=235&&before.pixels[i+2]>=235)counts.whiteInterior++;
      if(before.pixels.slice(i,i+4).some((channel,j)=>channel!==after.pixels[i+j]))counts.interiorChanges++;
     }else if(coverage===0){
      counts.exterior++;
      if(before.pixels[i]>=250&&before.pixels[i+1]>=250&&before.pixels[i+2]>=250&&before.pixels[i+3]===255)counts.originalExteriorWhite++;
      if(after.pixels[i+3]!==0)counts.exteriorLeaks++;
     }else if(coverage<255)counts.partialEdge++;
     else counts.removedOuterAntialiasPixels++;
    }
    return {counts,before:before.png,after:after.png,mask:mask.png};
   },{original,derived,boundary,exterior,width,height,save:Boolean(process.env.SCRIPTNEKO_BRAND_PROOF_DIR)&&width===1000});
   const c=result.counts;
   assert.equal(c.interiorChanges,0,'Every interior pixel untouched by the removed exterior paint must match');
   assert.equal(c.alphaChangesAgainstContour,0,'Alpha must be exactly the original rounded contour coverage');
   assert.equal(c.exteriorLeaks,0,'No original outer white or hidden purple canvas may remain');
   assert.equal(c.originalExteriorWhite,c.exterior,'The removed exterior must come from the original opaque white region');
   assert(c.whiteInterior>width*height*.1,'The original white cat/decoration must remain present');
   assert(c.exterior>width*height*.1,'The exterior must become transparent');
   assert(c.partialEdge>0,'Curve antialiasing must remain present');
   results.push(c);
   if(result.before){
    const destination=path.resolve(process.env.SCRIPTNEKO_BRAND_PROOF_DIR);
    fs.mkdirSync(destination,{recursive:true});
    for(const key of ['before','after','mask'])fs.writeFileSync(path.join(destination,key+'.png'),Buffer.from(result[key],'base64'));
   }
  }
  if(process.env.SCRIPTNEKO_BRAND_PROOF_DIR){
   const destination=path.resolve(process.env.SCRIPTNEKO_BRAND_PROOF_DIR);
   fs.writeFileSync(path.join(destination,'PIXEL-COUNTS.json'),JSON.stringify(results,null,2)+'\n');
   await page.setViewportSize({width:1000,height:580});
   await page.setContent('<style>body{margin:0;background:#151426;color:#eee;font:16px sans-serif;display:flex;gap:20px;padding:20px}figure{margin:0;width:470px}figcaption{padding:12px 0}div{height:460px;background:repeating-conic-gradient(#444 0 25%,#292939 0 50%) 0/28px 28px;display:grid;place-items:center}img{width:450px;max-height:450px;object-fit:contain}</style><figure><figcaption>Original SVG (unchanged)</figcaption><div><img id="before"></div></figure><figure><figcaption>Display derivative (exterior transparent)</figcaption><div><img id="after"></div></figure>');
   await page.locator('#before').evaluate((img,svg)=>{img.src='data:image/svg+xml;base64,'+btoa(svg);},original);
   await page.locator('#after').evaluate((img,svg)=>{img.src='data:image/svg+xml;base64,'+btoa(svg);},derived);
   await page.evaluate(()=>Promise.all([...document.images].map(img=>img.decode())));
   await page.screenshot({path:path.join(destination,'comparison.png')});
  }
 }finally{await browser.close();}
});

test('the mascot keeps the original vectors and white pixels while removing the purple tile',async()=>{
 const root=path.resolve(__dirname,'..');
 const original=fs.readFileSync(path.join(root,'appearance/neko/logo.svg'),'utf8');
 const mascot=fs.readFileSync(path.join(root,'appearance/neko/logo-mascot.svg'),'utf8');
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage();
  await page.route('**/*',route=>route.abort());
  const results=[];
  for(const [width,height] of [[1000,966],[500,483]]){
   const result=await page.evaluate(async({original,mascot,width,height,save})=>{
    const document=new DOMParser().parseFromString(original,'image/svg+xml');
    const paths=[...document.documentElement.children];
    paths[2].remove();paths[0].remove();
    const expected=new XMLSerializer().serializeToString(document);
    async function render(svg){
     const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));
     try{
      const image=new Image();image.src=url;await image.decode();
      const canvas=window.document.createElement('canvas');canvas.width=width;canvas.height=height;
      const context=canvas.getContext('2d',{willReadFrequently:true});context.drawImage(image,0,0,width,height);
      return {pixels:context.getImageData(0,0,width,height).data,png:save?canvas.toDataURL('image/png').split(',')[1]:null};
     }finally{URL.revokeObjectURL(url);}
    }
    const before=await render(original),after=await render(mascot),reference=await render(expected);
    const counts={width,height,referencePixelChanges:0,opaqueInterior:0,opaqueInteriorChanges:0,
                  maxFormerBackgroundChannelDelta:0,
                  whiteOpaqueInterior:0,whiteOpaqueChanges:0,nonzeroAlpha:0,
                  alphaBBox:[width,height,0,0],clearedTileSamples:[]};
    for(let i=0;i<after.pixels.length;i+=4){
     const pixel=after.pixels.slice(i,i+4),x=(i/4)%width,y=Math.floor(i/4/width);
     if(pixel.some((value,j)=>value!==reference.pixels[i+j]))counts.referencePixelChanges++;
     if(pixel[3]>0){
      counts.nonzeroAlpha++;
      counts.alphaBBox=[Math.min(counts.alphaBBox[0],x),Math.min(counts.alphaBBox[1],y),
                        Math.max(counts.alphaBBox[2],x+1),Math.max(counts.alphaBBox[3],y+1)];
     }
     // Removing an underlying tile can change a quantized antialias composite
     // by one channel unit even when output alpha rounds to 255. The isolated
     // original-vector RGBA reference above must still match every pixel exactly.
     if(pixel[3]===255){
      counts.opaqueInterior++;
      const changed=pixel.some((value,j)=>value!==before.pixels[i+j]);
      if(changed){
       counts.opaqueInteriorChanges++;
       counts.maxFormerBackgroundChannelDelta=Math.max(counts.maxFormerBackgroundChannelDelta,
        ...[0,1,2].map(j=>Math.abs(pixel[j]-before.pixels[i+j])));
      }
      if(pixel[0]>=235&&pixel[1]>=235&&pixel[2]>=235){
       counts.whiteOpaqueInterior++;
       if(changed)counts.whiteOpaqueChanges++;
      }
     }
    }
    for(const [sx,sy] of [[500,70],[80,483],[920,483],[500,900]]){
     const x=Math.floor(sx*width/1000),y=Math.floor(sy*height/966),i=(y*width+x)*4;
     counts.clearedTileSamples.push({x,y,before:[...before.pixels.slice(i,i+4)],after:[...after.pixels.slice(i,i+4)]});
    }
    return {counts,png:after.png};
   },{original,mascot,width,height,save:Boolean(process.env.SCRIPTNEKO_MASCOT_PROOF_DIR)&&width===1000});
   const c=result.counts;
   assert.equal(c.referencePixelChanges,0,'Every mascot RGBA pixel must match the original isolated interior vectors');
   assert(c.maxFormerBackgroundChannelDelta<=1,'Only one-unit removed-background antialias quantization may differ from the original tile composite');
   assert.equal(c.whiteOpaqueChanges,0,'Original opaque white must remain white');
   assert(c.whiteOpaqueInterior>width*height*.1,'The white mascot must remain present');
   assert(c.nonzeroAlpha<width*height*.6,'No full-canvas or rounded tile background may remain');
   for(const sample of c.clearedTileSamples){
    assert.deepEqual(sample.before,[103,58,251,255],'Controlled sample starts on the original purple tile');
    assert.equal(sample.after[3],0,'The original purple tile must be transparent in the mascot derivative');
   }
   results.push(c);
   if(result.png){
    const destination=path.resolve(process.env.SCRIPTNEKO_MASCOT_PROOF_DIR);
    fs.mkdirSync(destination,{recursive:true});
    fs.writeFileSync(path.join(destination,'mascot-proof.png'),Buffer.from(result.png,'base64'));
   }
  }
  if(process.env.SCRIPTNEKO_MASCOT_PROOF_DIR){
   const destination=path.resolve(process.env.SCRIPTNEKO_MASCOT_PROOF_DIR);
   fs.writeFileSync(path.join(destination,'MASCOT-PIXELS.json'),JSON.stringify(results,null,2)+'\n');
  }
 }finally{await browser.close();}
});
