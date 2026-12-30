/* Globo Cognitivo: o orb original do Jarvis (esfera de partículas), agora com ideias saltando
 * de um ponto a outro em arcos de luz, atmosfera e um anel que acende com a fala. */
window.JarvisVisuais.registrar({
  id: "globo",
  nome: "Globo Cognitivo",
  descricao: "Esfera de pontos ligados que gira e pulsa com a voz.",
  paleta: "petroleo",
  hud: false,
  enquadrar: [1.6, 1.52], seguir: 0.3,
  criar3d(f) {
    const { T, cores: c } = f, r = f.sorteio(23), N = 7200, GA = Math.PI * (3 - Math.sqrt(5));
    const pos = new Float32Array(N * 3), k = new Float32Array(N * 3), ordem = [];
    for (let i = 0; i < N; i++) ordem.push(i);
    for (let i = N - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [ordem[i], ordem[j]] = [ordem[j], ordem[i]]; }
    for (let n = 0; n < N; n++) { // embaralhado: com menos pontos (qualidade baixa) a esfera segue inteira
      const i = ordem[n], y = 1 - (i / (N - 1)) * 2, s = Math.sqrt(1 - y * y), x = Math.cos(GA * i) * s, z = Math.sin(GA * i) * s;
      pos[n * 3] = x; pos[n * 3 + 1] = y; pos[n * 3 + 2] = z;
      const ilha = f.ruido(x * 1.9 + 4, y * 1.9, z * 1.9) + 0.45 * f.ruido(x * 4.6, y * 4.6 + 9, z * 4.6);
      k[n * 3] = r(); k[n * 3 + 1] = Math.min(1, Math.max(0, ilha * 2.6 + 0.35)); k[n * 3 + 2] = r();
    }
    const uFala = f.u(0), uPen = f.u(0);
    const u = { uFala, uPen, uEsc: f.u(f.cor(c.escura)), uPri: f.u(f.cor(c.primaria)), uDes: f.u(f.cor(c.destaque)) };
    const RELEVO = `
      float relevo(vec3 d){ return (sin(d.x * 5. + uT * 1.7) * sin(d.y * 6. - uT * 1.3) * sin(d.z * 5. + uT)) * (.03 + .12 * uNivel + .035 * uPen) + uNivel * .05; }`;
    const g = new T.BufferGeometry();
    f.attr(g, "position", pos, 3); f.attr(g, "aK", k, 3);
    const casca = f.pontos(g, `
      attribute vec3 aK; uniform float uFala, uPen; uniform vec3 uEsc, uPri, uDes; varying vec3 vC; varying float vA; ${RELEVO}
      void main(){
        float h = relevo(position); vec3 p = position * (1. + h);
        float fr = smoothstep(-.9, .9, (modelViewMatrix * vec4(position, 0.)).z);
        float quente = clamp(h * 9., 0., 1.) * uFala + step(.965, aK.z) * (.5 + .5 * sin(uT * 2. + aK.x * 40.));
        vC = mix(mix(uEsc * 1.3, uPri, aK.y), uDes, clamp(quente, 0., 1.) * .85);
        vA = (.16 + .84 * aK.y) * (.14 + .86 * fr * fr) * (.85 + uNivel * .6);
        vec4 mv = modelViewMatrix * vec4(p, 1.);
        gl_PointSize = max(1.7, (.011 + .013 * aK.y) * (1. + uNivel * .5) * uPx / -mv.z);
        gl_Position = projectionMatrix * mv; }`, u);

    // núcleo de pontos
    const NN = 900, np = new Float32Array(NN * 3), nk = new Float32Array(NN);
    for (let i = 0; i < NN; i++) {
      const y = r() * 2 - 1, a = r() * 6.2832, s = Math.sqrt(1 - y * y), rr = 0.2 + r() * 0.16;
      np.set([Math.cos(a) * s * rr, y * rr, Math.sin(a) * s * rr], i * 3); nk[i] = r();
    }
    const gn = new T.BufferGeometry();
    f.attr(gn, "position", np, 3); f.attr(gn, "aF", nk, 1);
    const nucleo = f.pontos(gn, `
      attribute float aF; uniform float uFala; uniform vec3 uPri, uDes; varying vec3 vC; varying float vA;
      void main(){ vC = mix(uPri, uDes, uFala * .8 + .15 * aF); vA = .5 + .3 * sin(uT * 3. + aF * 30.);
        vec4 mv = modelViewMatrix * vec4(position * (1. + uNivel * .8 * (.5 + aF)), 1.);
        gl_PointSize = max(1.7, .015 * uPx / -mv.z); gl_Position = projectionMatrix * mv; }`, u);

    // arcos: cometas de luz ligando pontos do globo
    const NA = 44, SEG = 36, ap = new Float32Array(NA * SEG * 6), ak = new Float32Array(NA * SEG * 6);
    const A = new T.Vector3(), B = new T.Vector3(), V = new T.Vector3(), pontas = [];
    const dir = (o) => { const y = r() * 2 - 1, a = r() * 6.2832, s = Math.sqrt(1 - y * y); return o.set(Math.cos(a) * s, y, Math.sin(a) * s); };
    for (let i = 0; i < NA; i++) {
      dir(A); do dir(B); while (A.dot(B) > 0.75 || A.dot(B) < -0.35);
      pontas.push(A.x, A.y, A.z, B.x, B.y, B.z);
      const ang = A.angleTo(B), fase = r(), vel = 0.16 + r() * 0.16;
      const em = (t) => V.copy(A).multiplyScalar(Math.sin((1 - t) * ang)).addScaledVector(B, Math.sin(t * ang)).divideScalar(Math.sin(ang)).multiplyScalar(1 + Math.sin(t * Math.PI) * 0.26 * ang);
      for (let s = 0; s < SEG; s++) for (let e = 0; e < 2; e++) {
        const t = (s + e) / SEG, o = (i * SEG * 2 + s * 2 + e) * 3;
        em(t).toArray(ap, o); ak[o] = t; ak[o + 1] = fase; ak[o + 2] = vel;
      }
    }
    const ga = new T.BufferGeometry(), uAT = f.u(0), uQtd = f.u(0.4);
    f.attr(ga, "position", ap, 3); f.attr(ga, "aK", ak, 3);
    const arcos = f.linhas(ga, `
      attribute vec3 aK; uniform float uAT, uQtd; uniform vec3 uPri, uDes; varying vec3 vC; varying float vA;
      void main(){ float c = fract(uAT * aK.z + aK.y) * 1.7 - .1; float d = c - aK.x;
        float cauda = step(0., d) * exp(-d * 5.5); vC = mix(uPri, uDes, smoothstep(.5, 1., cauda));
        float fr = smoothstep(-.7, .5, (modelViewMatrix * vec4(position, 0.)).z);
        vA = (cauda * 1.25 + .05) * step(aK.y, uQtd) * (.18 + .82 * fr);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`, Object.assign({ uAT, uQtd }, u));
    const gp = new T.BufferGeometry();
    f.attr(gp, "position", pontas, 3);
    const faros = f.pontos(gp, `uniform vec3 uPri, uDes; varying vec3 vC; varying float vA; ${"uniform float uPen;"} ${RELEVO}
      void main(){ vC = mix(uPri, uDes, .45); float fr = smoothstep(-.5, .6, (modelViewMatrix * vec4(position, 0.)).z); vA = .15 + .75 * fr;
        vec4 mv = modelViewMatrix * vec4(position * (1.005 + relevo(position)), 1.); gl_PointSize = .05 * uPx / -mv.z; gl_Position = projectionMatrix * mv; }`, u);

    // atmosfera: borda que brilha
    const atm = new T.Mesh(new T.SphereGeometry(1.02, 48, 32), f.material(
      "varying float vF; void main(){ vec3 n = normalize(normalMatrix * normal); vec4 mv = modelViewMatrix * vec4(position * (1. + uNivel * .06), 1.); vF = 1. - abs(dot(n, normalize(-mv.xyz))); gl_Position = projectionMatrix * mv; }",
      f.fragBorda || `uniform float uT, uNivel, uPx, uOff; uniform vec3 uErro, uPri, uDes; uniform float uFala; varying float vF;
      void main(){ vec3 c = mix(uPri, uDes, uFala * .35); c = mix(c, uErro, uOff); gl_FragColor = vec4(c * (pow(vF, 4.) * (.38 + uNivel * .4) + .012), 1.); }`, u));

    // anéis: um fino que acende com a voz e um tracejado
    const mAnel = (traco) => f.material("varying vec2 vU; void main(){ vU = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
      `uniform float uT, uNivel, uPx, uOff, uFala; uniform vec3 uErro, uPri, uDes; varying vec2 vU;
       void main(){ float corre = pow(.5 + .5 * sin(vU.x * 6.2832 - uT * 1.2), 8.); float t = ${traco ? "step(.45, fract(vU.x * 120.)) * .4" : ".28"};
       vec3 c = mix(uPri, uDes, clamp(uFala * .7 + corre * .4, 0., 1.)); c = mix(c, uErro, uOff);
       gl_FragColor = vec4(c * .8 * (t + corre * .6 ${traco ? "* step(.45, fract(vU.x * 120.))" : ""} + uNivel * .55), 1.); }`, u);
    const a1 = new T.Mesh(new T.TorusGeometry(1.24, 0.0045, 6, 200), mAnel(false)), a2 = new T.Mesh(new T.TorusGeometry(1.31, 0.007, 6, 240), mAnel(true));
    const an1 = new T.Group(), an2 = new T.Group(); an1.add(a1); an2.add(a2);
    a1.rotation.x = 1.35; a2.rotation.x = 1.75; an1.rotation.z = 0.32; an2.rotation.z = -0.3;

    const halo = f.halo(2.1, c.primaria, 0.3), miolo = f.halo(0.75, c.primaria, 0.5), cor1 = f.cor(c.primaria), cor2 = f.cor(c.destaque);
    const bola = new T.Group(); bola.add(casca, nucleo, arcos, faros);
    const eixo = new T.Group(); eixo.rotation.x = 0.3; eixo.add(bola, an1, an2);
    f.raiz.add(halo, miolo, eixo, atm); f.cena.add(f.estrelas(260, c.primaria, 8));
    return {
      qualidade(q) { g.setDrawRange(0, Math.floor(N * q)); },
      quadro(q) {
        const { p, dt } = q;
        uFala.value = p.fal; uPen.value = p.pen;
        bola.rotation.y += dt * (0.16 + 0.1 * p.ouv + 0.7 * p.pen + 0.14 * p.fal);
        a1.rotation.z += dt * 0.25; a2.rotation.z -= dt * 0.12;
        uAT.value += dt * (1 + 2 * p.pen + p.fal * (0.5 + 2 * q.nivel));
        uQtd.value = 0.45 + 0.55 * Math.max(p.pen, p.fal);
        const esc = 1 + Math.sin(q.t * 1.5) * 0.008; bola.scale.setScalar(esc);
        halo.material.uniforms.uCor.value.copy(cor1).lerp(cor2, p.fal * 0.4);
        miolo.material.uniforms.uCor.value.copy(cor1).lerp(cor2, p.fal * 0.6);
        halo.material.uniforms.uF.value = 0.26 + q.nivel * 0.25;
        miolo.material.uniforms.uF.value = 0.36 + q.nivel * 0.4;
      },
    };
  },
});
