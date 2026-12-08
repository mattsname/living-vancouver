import * as THREE from 'three';
import { COMMON_FRAG, COMMON_VERT, U } from './env.ts';

const V_BODY = /* glsl */ `
attribute vec4 inst; varying vec3 vW; varying vec3 vN; varying float vR; varying float vY; varying vec3 vLp; varying float vSp; uniform float uKeep,uLeaf;
float hh(vec3 p){return fract(sin(dot(p,vec3(12.9898,78.233,37.719)))*43758.5453);}
// Species index 0 is a tree the city does not list, found in the LiDAR canopy: a park fir or
// something behind a house. Those keep the old guess from position; the rest are named.
bool conif(float sp,float r){ return sp<.5 ? r>.86 : (sp==7.||sp==16.||sp==19.||sp==24.); }
void main(){
  vec4 I=inst*32767.; float r=hh(I.xyz*.01);
  // height in tenths of a metre in the low ten bits, species index above them
  float raw=floor(I.w+.5), sp=floor(raw/1024.); float H=(raw-sp*1024.)*.1; vSp=sp;
  vec3 p=position; float rad=min(H*(.30+.14*r),6.4); bool con=conif(sp,r); if(!con) rad*=mix(.84,1.,uLeaf); vR=r; vY=position.y;
  if(con){ float t=clamp((p.y-.12)/.88,0.,1.); p.xz*=mix(1.25,.18,t)*.62; rad*=.85; H*=1.08; }
  else { float w=.82+.36*hh(position*3.1+I.xyz*.01); p.xz*=w; p.y*=.92+.16*hh(position+I.zxy*.013); }
  float a=r*40.; p.xz=mat2(cos(a),-sin(a),sin(a),cos(a))*p.xz; vec3 q=vec3(p.x*rad,p.y*H,p.z*rad); q.x+=sin(uTime*1.3+I.x*.02+I.z*.013)*.02*H*p.y*p.y; vLp=position;
  if(hh(I.zyx*.017)>uKeep) q*=0.;
  vec4 w=modelMatrix*vec4(I.xyz*.0625+q,1.); vW=w.xyz; vN=normalize(vec3(p.x/max(rad*.4,.1),(position.y-.55)*1.6,p.z/max(rad*.4,.1)));
  gl_Position=projectionMatrix*viewMatrix*w; }`;
const FRAG = COMMON_FRAG + /* glsl */ `
uniform float uA2C; varying vec3 vW; varying vec3 vN; varying float vR; varying float vY; varying vec3 vLp; varying float vSp;
bool conifF(float sp,float r){ return sp<.5 ? r>.86 : (sp==7.||sp==16.||sp==19.||sp==24.); }
// What each genus actually turns. Indices follow SPECIES in tools/bake/bake.py.
vec3 autumnOf(float sp,float r3){
  if(sp==1.) return mix(vec3(.72,.22,.06),vec3(.80,.42,.05),r3);                  // maple
  if(sp==13.) return mix(vec3(.74,.16,.05),vec3(.82,.38,.06),r3);                 // persian ironwood
  if(sp==21.) return mix(vec3(.60,.12,.18),vec3(.76,.30,.08),r3);                 // sweetgum
  if(sp==8.) return mix(vec3(.55,.33,.10),vec3(.70,.45,.14),r3);                  // beech, copper
  if(sp==17.) return mix(vec3(.84,.56,.26),vec3(.90,.70,.38),r3);                 // katsura, apricot
  if(sp==14.) return mix(vec3(.60,.16,.22),vec3(.68,.28,.24),r3);                 // dogwood
  if(sp==2.||sp==10.) return mix(vec3(.72,.34,.12),vec3(.78,.48,.14),r3);         // cherry, crabapple
  if(sp==3.||sp==15.||sp==18.) return mix(vec3(.46,.31,.13),vec3(.58,.40,.16),r3);// oak, chestnut, plane
  if(sp==4.||sp==5.||sp==6.||sp==12.||sp==20.||sp==22.||sp==23.)
    return mix(vec3(.78,.62,.10),vec3(.86,.74,.16),r3);                           // ash, hornbeam, linden, elm, locust, birch, poplar
  return r3<.28?vec3(.62,.20,.07):r3<.55?vec3(.70,.40,.08):r3<.78?vec3(.66,.52,.12):vec3(.42,.30,.12);
}
// Vancouver in April is 29,808 cherries and not much else, so blossom is worth naming.
vec3 springOf(float sp,float r3){
  if(sp==2.) return mix(vec3(.95,.72,.78),vec3(1.,.86,.90),r3);                   // cherry
  if(sp==10.||sp==11.) return mix(vec3(.94,.80,.80),vec3(1.,.94,.92),r3);         // crabapple, hawthorn
  if(sp==9.) return mix(vec3(.92,.84,.90),vec3(.98,.94,.96),r3);                  // magnolia
  if(sp==14.) return mix(vec3(.94,.94,.88),vec3(1.,1.,.96),r3);                   // dogwood bracts
  return mix(vec3(.42,.50,.20),vec3(.82,.55,.60),step(.9,r3));
}
void main(){
  bool con=conifF(vSp,vR); float r2=fract(vR*13.7), r3=fract(vR*31.3); vec3 N=normalize(vN); float bare=con?0.:1.-uLeaf;
  float alpha=1.;
  if(bare>.02){
    ${'' /* winter: limbs and twigs up close, a faint haze of branches from afar */}
    float px=length(dFdx(vW)), ang=atan(vLp.x,vLp.z), crown=smoothstep(.14,.36,vLp.y);
    float l1=abs(fract(ang*3.5+vR*9.)-.5), reach=.62+.6*h11(floor(ang*3.5+vR*9.)+vR*31.);
    float limb=smoothstep(.17,.06,l1)*step(vLp.y,reach), l2=abs(fract(ang*9.3+vR*3.+vLp.y*1.7)-.5), twig=smoothstep(.22,.08,l2)*.55*smoothstep(.3,.62,vLp.y);
    float a=mix(max(limb,twig)*.9+.05,.2,smoothstep(.05,.28,px)); alpha=mix(1.,a,bare*crown);
    if(alpha<.1||(uA2C<.5&&alpha<fract(52.9829*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715)))))) discard;
  }
  vec3 g=mix(vec3(.115,.170,.070),vec3(.185,.225,.095),r2); if(con) g=mix(vec3(.060,.112,.072),vec3(.092,.140,.084),r2);
  vec3 fall=autumnOf(vSp,r3); vec3 spr=springOf(vSp,r3);
  // a cherry or a magnolia is mostly flower in spring, where a maple is merely a bit greener
  float bloom=(vSp==2.||vSp==9.||vSp==10.||vSp==11.||vSp==14.)?.88:.6;
  if(!con){ g=mix(g,fall,uAutumn*smoothstep(0.,.35,uAutumn+.35-r2*.5)); g=mix(g,spr,uSpring*bloom); g=mix(g,mix(vec3(.20,.17,.15),vec3(.27,.23,.20),r2),bare); }
  float ao=mix(.42,1.,smoothstep(.05,.85,vY)); vec3 alb=mix(g,vec3(.86,.89,.93),uSnow*smoothstep(.1,.8,N.y)*(con?.75:.5)); alb*=.9+.2*h21(floor(vLp.xy*9.)+vR*77.);
  vec3 c=lit(alb,N,vW,ao); float back=pow(max(dot(normalize(vW-cameraPosition),uSunDir),0.),3.); c+=g*uSunCol*back*.35*(1.-bare);
  c+=vec3(1.,.72,.42)*alb*uLamps*.10*(1.-vY);
  if(uXray>.01) c=mix(c,c*.25,uXray);
  gl_FragColor=vec4(fog(c,vW,cameraPosition),alpha);
}`;
export const treeUniforms = { uKeep: { value: 1 }, uA2C: { value: 1 } };
export const treeMaterial = new THREE.ShaderMaterial({ uniforms: { ...U, ...treeUniforms }, vertexShader: COMMON_VERT + V_BODY, fragmentShader: FRAG, alphaToCoverage: true });
export const treeDepth = new THREE.ShaderMaterial({
  uniforms: { ...U, ...treeUniforms }, vertexShader: COMMON_VERT + V_BODY,
  // the same conifer test as the colour pass, so a bare winter crown casts the same thin shadow
  fragmentShader: 'precision highp float; uniform float uLeaf; varying vec3 vLp; varying float vR; varying float vSp; void main(){ bool con = vSp<.5 ? vR>.86 : (vSp==7.||vSp==16.||vSp==19.||vSp==24.); if(!con&&vLp.y>.2&&fract(52.9829*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))<(1.-uLeaf)*.72) discard; }', colorWrite: false,
});
export function treeGeometry(detail: number): THREE.BufferGeometry {
  const g = new THREE.IcosahedronGeometry(detail ? 0.62 : 0.68, detail), p = g.getAttribute('position') as THREE.BufferAttribute;
  for (let i = 0; i < p.count; i++) { const y = p.getY(i); p.setXYZ(i, p.getX(i) * 1.55, 0.58 + y * 0.68, p.getZ(i) * 1.55); }
  const t = new THREE.CylinderGeometry(0.07, 0.11, 0.34, 5, 1, true).toNonIndexed(); t.translate(0, 0.1, 0);
  if (!detail) return new THREE.BufferGeometry().setAttribute('position', p);
  const a = p.array as Float32Array, b = t.getAttribute('position').array as Float32Array, out = new Float32Array(a.length + b.length); out.set(a); out.set(b, a.length);
  const r = new THREE.BufferGeometry(); r.setAttribute('position', new THREE.BufferAttribute(out, 3)); return r;
}

export const lampMaterial = new THREE.ShaderMaterial({
  uniforms: { ...U }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  vertexShader: COMMON_VERT + `uniform float uPx; varying float vA; void main(){ vec4 w=modelMatrix*vec4(position.xyz,1.); w.y+=7.5; vec4 mv=viewMatrix*w; gl_Position=projectionMatrix*mv; float s=2.4/(uPx*-mv.z); gl_PointSize=clamp(s,1.6,22.); vA=min(1.,s/1.6); }`,
  fragmentShader: `precision highp float; uniform float uLamps; varying float vA; void main(){ vec2 p=gl_PointCoord*2.-1.; float d=dot(p,p); if(d>1.) discard; gl_FragColor=vec4(vec3(1.,.70,.40)*(exp(-d*5.)*1.2+exp(-d*28.)*3.2)*uLamps*vA,1.); }`,
});
