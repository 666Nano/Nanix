// Viaje por el PC: las piezas empiezan apagadas, Nanix las escanea y se encienden.
import * as T from './three.module.min.js';

const lerp = (a, b, t) => a + (b - a) * t;
const cl = x => Math.max(0, Math.min(1, x));
const ss = (a, b, x) => { x = cl((x - a) / (b - a)); return x * x * (3 - 2 * x); };

export function crear(seccion, lienzo, alCambiar) {
  const movil = matchMedia('(max-width:860px)').matches;
  const quieto = matchMedia('(prefers-reduced-motion:reduce)').matches;
  const r = new T.WebGLRenderer({ canvas: lienzo, antialias: !movil, powerPreference: 'high-performance' });
  r.setPixelRatio(Math.min(devicePixelRatio, movil ? 1.5 : 2));
  r.toneMapping = T.ACESFilmicToneMapping;
  r.toneMappingExposure = 1.25;
  const FONDO = new T.Color('#050205');
  const s = new T.Scene();
  s.background = FONDO;
  const lejos = movil ? 1.75 : 1;
  s.fog = new T.Fog(FONDO, 15 * lejos, 38 * lejos);
  const cam = new T.PerspectiveCamera(38, 1, .1, 80);

  // Reflejos: un estudio sencillo de paneles de luz
  const est = new T.Scene(), panel = (x, y, z, w, h, i, c = '#ffffff') => {
    const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(i), side: T.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); est.add(m);
  };
  panel(0, 9, 0, 9, 3, 5); panel(-9, 3, 1, 5, 6, 3.2); panel(8, 5, -6, 5, 3, 2.4, '#ffd9df'); panel(0, 3, 10, 12, 1.2, 2);
  for (let i = 0; i < 6; i++) { const a = i * Math.PI / 3 + .3; panel(Math.cos(a) * 9, 1.4 + (i % 2) * 1.6, Math.sin(a) * 9, 1.6, 3.4, i % 2 ? 1.5 : .8); }
  const pm = new T.PMREMGenerator(r);
  s.environment = pm.fromScene(est, .03).texture;

  s.add(new T.HemisphereLight('#8a8a9a', '#120308', .5));
  const sol = new T.DirectionalLight('#ffffff', 1.5); sol.position.set(-6, 12, 5); s.add(sol);
  const roja = new T.PointLight('#ff1236', 0, 14, 1.6); s.add(roja);

  const G = {}, piezas = [];
  const mat = (c, metal, rug) => new T.MeshStandardMaterial({ color: c, metalness: metal, roughness: rug });
  function caja(g, w, h, d, m, x = 0, y = 0, z = 0) {
    const b = new T.Mesh(new T.BoxGeometry(w, h, d), m); b.position.set(x, y, z); g.add(b); return b;
  }
  function losa(g, w, d, h, rad, m, y) {          // caja con esquinas redondeadas y bisel
    const f = new T.Shape(), a = w / 2, b = d / 2;
    f.moveTo(-a + rad, -b); f.lineTo(a - rad, -b); f.quadraticCurveTo(a, -b, a, -b + rad); f.lineTo(a, b - rad); f.quadraticCurveTo(a, b, a - rad, b);
    f.lineTo(-a + rad, b); f.quadraticCurveTo(-a, b, -a, b - rad); f.lineTo(-a, -b + rad); f.quadraticCurveTo(-a, -b, -a + rad, -b);
    const e = new T.Mesh(new T.ExtrudeGeometry(f, { depth: h, bevelSize: .05, bevelThickness: .05, bevelSegments: 3, curveSegments: 8 }), m);
    e.rotation.x = -Math.PI / 2; e.position.y = y; g.add(e); return e;
  }
  function rotulo(w, h, dibuja, px = 512) {
    const c = document.createElement('canvas'); c.width = px; c.height = Math.round(px * h / w);
    dibuja(c.getContext('2d'), c.width, c.height);
    const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8;
    const m = new T.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 });
    const p = new T.Mesh(new T.PlaneGeometry(w, h), m); p.rotation.x = -Math.PI / 2; return p;
  }
  const rombo = (x, W, H, tam, texto) => {
    x.translate(W / 2, H * (texto ? .42 : .5)); x.fillStyle = '#fff';
    x.save(); x.rotate(Math.PI / 4); x.beginPath(); x.roundRect(-tam, -tam, tam * 2, tam * 2, tam * .4); x.lineWidth = tam * .16; x.strokeStyle = '#fff'; x.stroke(); x.restore();
    const k = tam / 26; x.beginPath(); x.moveTo(-13 * k, 17 * k); x.lineTo(-13 * k, -17 * k); x.lineTo(13 * k, 17 * k); x.lineTo(13 * k, -17 * k);
    x.lineWidth = 8 * k; x.lineCap = x.lineJoin = 'round'; x.stroke();
    if (texto) { x.font = '800 ' + tam * .5 + 'px Inter,sans-serif'; x.textAlign = 'center'; x.fillText(texto, 0, tam * 2.35); }
  };
  // Cada pieza guarda los materiales que se encienden
  function pieza(nombre, x, z, luces) { const g = new T.Group(); g.position.set(x, 0, z); s.add(g); G[nombre] = g; const p = { g, luces, lit: 0, giro: [] }; piezas.push(p); return p; }
  const encendible = (c, metal, rug, fuerza, oscuro) => { const m = mat(c, metal, rug); m.emissive = new T.Color('#ff064a'); m.emissiveIntensity = 0; m.userData = { fuerza, c0: new T.Color(oscuro || c), c1: new T.Color(c === '#ff3355' ? '#5a0010' : c) }; m.color.set(oscuro || c); return m; };

  // ---- CPU
  {
    const m1 = encendible('#e2e4ec', 1, .26, .035, '#8d8f98'), m2 = encendible('#ff3355', .3, .4, 1.05, '#3a3a42');
    const p = pieza('cpu', 0, 0, [m1, m2]);
    losa(p.g, 4.3, 4.3, .16, .16, mat('#1a1a20', .6, .5), .05);
    losa(p.g, 3.7, 3.7, .1, .1, m2, .22);
    losa(p.g, 3.35, 3.35, .12, .1, mat('#15151a', .3, .6), .34);
    losa(p.g, 2.6, 2.6, .26, .22, m1, .5);
    for (let i = 0; i < 4; i++) { const o = new T.Group(); o.rotation.y = i * Math.PI / 2; caja(o, 1.1, .16, .5, m1, 0, .55, 1.5); p.g.add(o); }
    const n = rotulo(2.3, 2.3, (x, W, H) => rombo(x, W, H, 96, 'NANIX')); n.position.y = .825; n.material.color.set('#26262c'); p.g.add(n); p.rot = n;
    caja(p.g, .09, .09, 4.4, mat('#b9bac2', 1, .3), 2.35, .3, 0);
  }
  // ---- RAM
  {
    const m1 = encendible('#565662', .75, .46, .02, '#44444d'), m2 = encendible('#ff3355', .1, .35, 1.05, '#4a4a52');
    const p = pieza('ram', 6.2, -.4, [m1, m2]), oro = mat('#c99b3f', 1, .35), pcb = mat('#0c0c10', .3, .6);
    for (let i = 0; i < 4; i++) {
      const x = (i - 1.5) * .72;
      caja(p.g, .34, .26, 5.5, mat('#121216', .2, .7), x, .13, 0);
      caja(p.g, .07, 1.5, 5, pcb, x, 1.0, 0); caja(p.g, .09, .12, 4.8, oro, x, .32, 0);
      caja(p.g, .24, 1.05, 5.05, m1, x, 1.12, 0);
      for (let k = -2; k <= 2; k++) caja(p.g, .26, .5, .5, m1, x, 1.5, k);
      caja(p.g, .16, .16, 4.9, m2, x, 1.78, 0);
      if (i === 0) {
        const n = rotulo(2.6, .7, (c, W, H) => { c.fillStyle = '#fff'; c.font = 'italic 800 ' + H * .72 + 'px "Exo 2",Inter,sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText('NANIX', W / 2, H / 2); });
        n.rotation.set(0, -Math.PI / 2, 0); n.position.set(x - .14, 1.12, 0); p.g.add(n);
      }
      for (const e of [-1, 1]) caja(p.g, .32, .55, .22, mat('#8a8b93', .9, .35), x, .42, e * 2.72);
    }
  }
  // ---- Gráfica
  {
    const m1 = encendible('#34343d', .8, .32, .02), m2 = encendible('#ff3355', .1, .35, 1.05, '#4a4a52'), aspas = encendible('#4b4b55', .5, .4, .1);
    const p = pieza('gpu', 1.2, 7.4, [m1, m2, aspas]);
    p.g.position.y = .5;
    losa(p.g, 8.4, 3.5, .1, .1, mat('#0d0d11', .4, .6), .1);
    for (let i = 0; i < (movil ? 26 : 44); i++) caja(p.g, .05, .62, 3.2, mat('#6d6e77', 1, .4), -4 + i * 8 / (movil ? 25 : 43), .62, 0);
    // carcasa con tres huecos
    const f = new T.Shape(), a = 4.25, b = 1.8;
    f.moveTo(-a, -b + .5); f.lineTo(-a + .5, -b); f.lineTo(a - .9, -b); f.lineTo(a, -b + .9); f.lineTo(a, b - .5); f.lineTo(a - .5, b); f.lineTo(-a + .9, b); f.lineTo(-a, b - .9); f.closePath();
    for (const x of [-2.72, 0, 2.72]) { const h = new T.Path(); h.absarc(x, 0, 1.22, 0, Math.PI * 2, true); f.holes.push(h); }
    const c = new T.Mesh(new T.ExtrudeGeometry(f, { depth: .34, bevelSize: .05, bevelThickness: .05, bevelSegments: 2, curveSegments: movil ? 24 : 44 }), m1);
    c.rotation.x = -Math.PI / 2; c.position.y = 1; p.g.add(c);
    for (const x of [-2.72, 0, 2.72]) {
      const an = new T.Mesh(new T.TorusGeometry(1.24, .045, 8, movil ? 40 : 72), m2); an.rotation.x = Math.PI / 2; an.position.set(x, 1.4, 0); p.g.add(an);
      const v = new T.Group(); v.position.set(x, 1.2, 0); p.g.add(v); p.giro.push(v);
      const cubo = new T.Mesh(new T.CylinderGeometry(.34, .38, .24, 28), m1); v.add(cubo);
      const l = new T.Shape(); l.moveTo(.3, -.12); l.quadraticCurveTo(.8, -.34, 1.15, -.16); l.lineTo(1.12, .24); l.quadraticCurveTo(.7, .1, .3, .14); l.closePath();
      const lg = new T.ExtrudeGeometry(l, { depth: .03, bevelEnabled: false });
      for (let i = 0; i < 9; i++) { const q = new T.Group(); q.rotation.y = i * Math.PI * 2 / 9; const w = new T.Mesh(lg, aspas); w.rotation.x = -Math.PI / 2 + .42; q.add(w); v.add(q); }
      const n = rotulo(.46, .46, (x, W, H) => rombo(x, W, H, 58), 256); n.position.y = .125; v.add(n);
    }
    caja(p.g, .1, 1.5, 3.7, mat('#a7a8b0', 1, .3), -4.4, .8, 0);
    caja(p.g, 6.2, .07, .1, m2, 0, 1.2, 1.86);
  }
  // ---- SSD
  {
    const m1 = encendible('#3a3a44', .85, .34, .02), m2 = encendible('#ff3355', .1, .35, 1.05, '#4a4a52');
    const p = pieza('ssd', -6, 3.2, [m1, m2]);
    caja(p.g, 1.6, .08, 5.4, mat('#0c0c10', .3, .6), 0, .22, 0);
    caja(p.g, 1.7, .3, .35, mat('#17171c', .3, .6), 0, .2, -2.8);
    losa(p.g, 1.6, 4.6, .22, .12, m1, .32);
    for (let i = 0; i < 11; i++) caja(p.g, 1.3, .1, .13, m1, 0, .62, -1.9 + i * .22);
    caja(p.g, .07, .06, 4.2, m2, .62, .62, 0); caja(p.g, .07, .06, 4.2, m2, -.62, .62, 0);
    const n = rotulo(1.1, 1.5, (x, W, H) => { x.translate(W / 2, H / 2); x.fillStyle = '#fff'; x.textAlign = 'center'; x.font = '800 150px Inter,sans-serif'; x.fillText('SSD', 0, 0); x.font = '600 58px Inter,sans-serif'; x.fillText('NANIX', 0, 90); });
    n.position.set(0, .62, 1.45); p.g.add(n);
  }

  // ---- Placa con pistas. Se iluminan alrededor de cada pieza ya escaneada
  const N = movil ? 1024 : 2048, lado = 44, pis = document.createElement('canvas'); pis.width = pis.height = N;
  {
    const x = pis.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, N, N);
    let sem = 7; const az = () => (sem = (sem * 16807) % 2147483647) / 2147483647;
    const u = N / lado, X = v => (v + lado / 2) * u; x.lineCap = 'round'; x.lineJoin = 'round';
    const haz = (ax, az0, bx, bz, n) => { for (let i = 0; i < n; i++) { const o = (i - n / 2) * .2, k = Math.min(Math.abs(bx - ax), Math.abs(bz - az0)) * .5; x.beginPath(); x.moveTo(X(ax), X(az0 + o)); const mx = ax + (bx - ax) * .4; x.lineTo(X(mx), X(az0 + o)); x.lineTo(X(mx + Math.sign(bx - ax) * k), X(bz + o)); x.lineTo(X(bx), X(bz + o)); x.lineWidth = u * .045; x.strokeStyle = 'rgba(255,255,255,' + (.45 + az() * .5) + ')'; x.stroke(); } };
    haz(2, 0, 5, -.4, 14); haz(-2, 1, -5.4, 3, 9); haz(-1, 2, 1.5, 6, 10); haz(8, 2, 16, 6, 9); haz(-7, 5, -17, 9, 8); haz(3, -2, 13, -8, 10); haz(-2, -1.6, -13, -7, 12); haz(5, 9, 17, 13, 8); haz(-3, 9, -14, 14, 9);
    for (let i = 0; i < (movil ? 90 : 190); i++) { let a = (az() - .5) * 42, b = (az() - .5) * 42; x.beginPath(); x.moveTo(X(a), X(b)); for (let k = 0; k < 3; k++) { const d = Math.floor(az() * 8) * Math.PI / 4, l = 1 + az() * 3; a += Math.cos(d) * l; b += Math.sin(d) * l; x.lineTo(X(a), X(b)); } x.lineWidth = u * .035; x.strokeStyle = 'rgba(255,255,255,.28)'; x.stroke(); x.beginPath(); x.arc(X(a), X(b), u * .09, 0, 7); x.stroke(); }
  }
  const tp = new T.CanvasTexture(pis); tp.anisotropy = 8;
  const placa = new T.ShaderMaterial({
    uniforms: { t: { value: tp }, c: { value: piezas.map(p => new T.Vector3(p.g.position.x, p.g.position.z, 0)) }, onda: { value: new T.Vector4(0, 0, -1, 0) }, lej: { value: lejos }, fondo: { value: FONDO }, ojo: { value: new T.Vector3() } },
    vertexShader: 'varying vec2 u;varying vec3 w;void main(){u=uv;w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}',
    fragmentShader: `uniform sampler2D t;uniform vec3 c[4];uniform vec4 onda;uniform float lej;uniform vec3 fondo;uniform vec3 ojo;varying vec2 u;varying vec3 w;
    void main(){float p=texture2D(t,vec2(u.x,1.-u.y)).r;vec3 col=vec3(.0045,.0028,.004)+p*vec3(.055,.055,.065);
    for(int i=0;i<4;i++){float d=distance(w.xz,c[i].xy);float r=c[i].z*9.;float e=smoothstep(r,r-3.5,d)*c[i].z;col+=vec3(1.,.018,.06)*(p*.8*e*exp(-d*.16)+.035*e*exp(-d*.4));}
    float o=distance(w.xz,onda.xy);float a=exp(-pow((o-onda.z)*2.6,2.))*onda.w;col+=vec3(1.,.022,.075)*a*(.2+p*1.6);
    float f=smoothstep(13.*lej,34.*lej,distance(w,ojo));gl_FragColor=vec4(mix(col,fondo*.2,f),1.);
    #include <colorspace_fragment>
    }`
  });
  const suelo = new T.Mesh(new T.PlaneGeometry(lado, lado), placa); suelo.rotation.x = -Math.PI / 2; s.add(suelo);

  // Condensadores y chips pequeños
  {
    const pos = [], ch = []; let sem = 91; const az = () => (sem = (sem * 16807) % 2147483647) / 2147483647;
    for (const [x, z] of [[-3.1, -3.4], [-2.2, -3.4], [-1.3, -3.4], [-.4, -3.4], [.5, -3.4], [1.4, -3.4], [-3.6, -1.6], [-3.6, -.6], [-3.6, .5], [9.3, 3.6], [9.3, 4.6], [-8.4, 1], [-8.4, 2.1]]) pos.push([x, z]);
    const libre = (x, z) => !(Math.abs(x) < 3.2 && Math.abs(z) < 3) && !(Math.abs(x - 6.2) < 2.2 && Math.abs(z + .4) < 3.4) && !(Math.abs(x - 1.2) < 5.2 && Math.abs(z - 7.4) < 2.7) && !(Math.abs(x + 6) < 1.6 && Math.abs(z - 3.2) < 3.4);
    for (let i = 0; i < (movil ? 90 : 220); i++) { const x = (az() - .5) * 36, z = (az() - .5) * 36; if (libre(x, z)) ch.push([x, z, .15 + az() * .4, .12 + az() * .5, az() > .5]); }
    const cuerpo = new T.InstancedMesh(new T.CylinderGeometry(.33, .33, .8, 24), mat('#9b9ca6', 1, .28), pos.length), base = new T.InstancedMesh(new T.CylinderGeometry(.36, .36, .14, 24), mat('#111116', .3, .6), pos.length);
    const M = new T.Matrix4(); pos.forEach(([x, z], i) => { cuerpo.setMatrixAt(i, M.makeTranslation(x, .5, z)); base.setMatrixAt(i, M.makeTranslation(x, .08, z)); }); s.add(cuerpo, base);
    const o = new T.Object3D(), chips = new T.InstancedMesh(new T.BoxGeometry(1, 1, 1), mat('#3b3b44', .7, .4), ch.length);
    ch.forEach(([x, z, a, b, v], i) => { o.position.set(x, .08, z); o.scale.set(v ? a : b, .16, v ? b : a); o.updateMatrix(); chips.setMatrixAt(i, o.matrix); }); s.add(chips);
  }

  // ---- Recorrido de la cámara: [avance, posición, objetivo]
  const V = (x, y, z) => new T.Vector3(x, y, z), k = movil ? 1.42 : 1;
  const cerca = (o, d) => o.clone().add(d.clone().multiplyScalar(k));
  const cpu = V(0, .5, 0), ram = V(6.2, .9, -.4), gpu = V(1.2, 1.3, 7.4), ssd = V(-6, .4, 3.2), todo = V(movil ? 0 : .4, 0, movil ? 1 : 3);
  const R = [
    [0, cerca(todo, V(-3, 17, 15)), todo], [.12, cerca(cpu, V(-5.4, 5.2, 6.6)), cpu], [.24, cerca(cpu, V(-3.4, 4.6, 6.4)), cpu],
    [.34, cerca(ram, V(-6, 4.2, 5.2)), ram], [.44, cerca(ram, V(-6.4, 3.6, 3.6)), ram],
    [.55, cerca(gpu, V(-4.6, 6.2, 8.2).multiplyScalar(movil ? 1.3 : 1)), gpu], [.66, cerca(gpu, V(-2.4, 6.6, 8.4).multiplyScalar(movil ? 1.34 : 1)), gpu],
    [.76, cerca(ssd, V(-4.6, 4.2, 5.4)), ssd], [.86, cerca(ssd, V(-3.2, 4.4, 6)), ssd], [1, cerca(todo, V(2.5, 16, 16)), todo]
  ];
  const ESC = [[.14, .21], [.345, .415], [.565, .635], [.765, .83]];   // cuándo se escanea cada pieza
  let p = 0, meta = 0, visible = false, girar = 0, antes = 0, estado = '', desp = 0;

  function medir() {
    const w = lienzo.clientWidth, h = lienzo.clientHeight; if (!w || !h) return;
    r.setSize(w, h, false); cam.aspect = w / h; cam.fov = w / h < .8 ? 46 : 38; cam.updateProjectionMatrix();
  }
  function leer() { const b = seccion.getBoundingClientRect(); meta = cl(-b.top / (b.height - innerHeight)); }
  const A = V(0, 0, 0), B = V(0, 0, 0);
  function pintar(ms) {
    const dt = Math.min(.05, (ms - antes) / 1000 || .016); antes = ms;
    p = quieto ? meta : p + (meta - p) * (1 - Math.exp(-dt * 7));
    let i = 0; while (i < R.length - 2 && p > R[i + 1][0]) i++;
    const f = ss(R[i][0], R[i + 1][0], p);
    A.lerpVectors(R[i][1], R[i + 1][1], f); B.lerpVectors(R[i][2], R[i + 1][2], f);
    // en ordenador la pieza queda a la derecha del texto; en móvil, arriba
    const parada = ss(.05, .12, p) * (1 - ss(.88, .97, p)), W = lienzo.clientWidth, H = lienzo.clientHeight;
    desp = parada; if (movil) cam.setViewOffset(W, H, 0, H * .16 * parada, W, H); else cam.setViewOffset(W, H, -W * .17 * parada, 0, W, H);
    cam.position.copy(A); cam.lookAt(B);
    placa.uniforms.ojo.value.copy(cam.position);
    let on = placa.uniforms.onda.value; on.w = 0;
    let luz = 0;
    piezas.forEach((q, j) => {
      const [a, b] = ESC[j], t = cl((p - a) / (b - a)); q.lit = ss(.45, 1, t);
      placa.uniforms.c.value[j].z = q.lit;
      q.luces.forEach(m => { m.emissiveIntensity = m.userData.fuerza * q.lit; m.color.lerpColors(m.userData.c0, m.userData.c1, q.lit); });
      if (q.rot) q.rot.material.color.set('#26262c').lerp(new T.Color('#e0082f'), q.lit);
      if (t > 0 && t < 1) on.set(q.g.position.x, q.g.position.z, t * 9, Math.sin(t * Math.PI));
      const d = B.distanceTo(V(q.g.position.x, .5, q.g.position.z)); if (d < 2.5) { luz = q.lit * (1 - d / 2.5); roja.position.set(q.g.position.x - 1.5, 3.2, q.g.position.z + 2.2); }
      if (!quieto) q.giro.forEach(v => v.rotation.y -= dt * (.4 + q.lit * 9));
    });
    roja.intensity = luz * 14;
    r.render(s, cam);
    const n = p < .115 ? -1 : p < .3 ? 0 : p < .5 ? 1 : p < .71 ? 2 : p < .9 ? 3 : 4, e = n + ':' + (n >= 0 && n < 4 ? +(piezas[n].lit > .6) : 0);
    if (e !== estado) { estado = e; alCambiar(n, n >= 0 && n < 4 && piezas[n].lit > .6); }
  }
  function bucle(ms) { if (!visible) return; leer(); pintar(ms); requestAnimationFrame(bucle); }
  new IntersectionObserver(e => { const v = e[0].isIntersecting; if (v && !visible) { visible = true; antes = performance.now(); requestAnimationFrame(bucle); } else if (!v) visible = false; }, { rootMargin: '10%' }).observe(seccion);
  addEventListener('resize', medir); medir(); leer(); p = meta; pintar(performance.now());
  return { medir };
}
