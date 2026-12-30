/* Cérebro: um globo que vira um cérebro translúcido, com pensamentos correndo por dentro. */
window.JarvisVisuais.registrar({
  id: "cerebro",
  nome: "Cérebro",
  descricao: "Globo que vira um cérebro, com sinapses acendendo.",
  paleta: "aurora",
  hud: true,
  enquadrar: [1.3, 1.12], seguir: 0.35,
  criar3d(f) {
    const { T, cores: c } = f, r = f.sorteio(7), CICLO = 16;
    const uM = f.u(0), uFala = f.u(0), uPen = f.u(0), uOuv = f.u(0), uOnda = f.u(0);
    const u = { uM, uFala, uPen, uOuv, uOnda, uCi: f.u(f.cor(c.ouvindo)), uVi: f.u(f.cor(c.pensando)), uAm: f.u(f.cor(c.falando)), uTx: f.u(f.cor(c.texto)) };
    // regiões que acendem: três focos passeando pelo cérebro
    const ATIVO = `
      uniform float uM, uFala, uPen, uOuv, uOnda;
      float ativo(vec3 p){
        vec3 a = vec3(sin(uOnda * .7) * .5, .25 + .25 * sin(uOnda * .53), cos(uOnda * .61) * .75);
        vec3 b = vec3(-sin(uOnda * .47 + 1.) * .5, .1 + .3 * cos(uOnda * .39), sin(uOnda * .57) * .75);
        vec3 t = vec3(sign(p.x) * .52, -.12, .2);                       // região da fala / audição
        float v = exp(-dot(p - a, p - a) * 9.) + exp(-dot(p - b, p - b) * 9.);
        return v * (.75 + .6 * uPen) + exp(-dot(p - t, p - t) * (9. - 4. * uNivel)) * (uFala + uOuv * .8) * (.25 + 1.6 * uNivel);
      }`;

    // superfície com dobras (malha translúcida) — cada vértice também tem a posição no globo
    function malha(geo, forma, globo) {
      const n = geo.attributes.position.count, P = geo.attributes.position, esf = new Float32Array(n * 3), cr = new Float32Array(n);
      for (let i = 0; i < n; i++) {
        const x = P.getX(i), y = P.getY(i), z = P.getZ(i), l = Math.hypot(x, y, z) || 1, q = forma(x / l, y / l, z / l);
        esf.set([(x / l) * globo, (y / l) * globo, (z / l) * globo], i * 3); P.setXYZ(i, q[0], q[1], q[2]); cr[i] = q[3];
      }
      geo.computeVertexNormals();
      f.attr(geo, "aE", esf, 3); f.attr(geo, "aL", cr, 1);
      return geo;
    }
    const matPele = f.material(`
      attribute vec3 aE; attribute float aL; uniform vec3 uCi, uVi, uAm; varying float vF, vL, vAt; varying float vFr; ${ATIVO}
      void main(){ vec3 p = mix(aE * .93, position, uM) * (1. + uNivel * .025); vec3 n = normalize(normalMatrix * mix(aE, normal, uM));
        vec4 mv = modelViewMatrix * vec4(p, 1.); float d = dot(n, normalize(-mv.xyz));
        vF = 1. - abs(d); vFr = smoothstep(-.1, .25, d); vL = mix(.6, aL, uM); vAt = ativo(position) * uM; gl_Position = projectionMatrix * mv; }`,
      `uniform float uT, uNivel, uPx, uOff, uM; uniform vec3 uErro, uCi, uVi, uAm; varying float vF, vL, vAt, vFr;
      void main(){ float borda = pow(vF, 2.6); vec3 c = mix(uCi, uVi, mix(.25, .45 + .55 * vL, uM));
        vec3 cor = c * (borda * mix(.3, .55, uM) + (.012 + .2 * vL * vL * vL) * uM) + uAm * vAt * (.015 + .42 * vL * vL * vL);
        cor = mix(cor, uErro * (borda * .5 + .06 * vL), uOff);
        gl_FragColor = vec4(cor * (.12 + .88 * vFr), 1.); }`, u);
    const pele = new T.Mesh(malha(new T.SphereGeometry(1, 168, 124), f.cerebro, 1), matPele);
    // cerebelo com as listras finas; no globo ele vira uma esferinha no centro
    const cerebelo = new T.Mesh(malha(new T.SphereGeometry(1, 72, 72), (x, y, z) => {
      const l = 0.5 + 0.5 * Math.sin(y * 26), k = 0.94 + 0.06 * l;
      return [x * 0.4 * k, -0.37 + y * 0.19 * k, -0.56 + z * 0.27 * k, l];
    }, 0.28), matPele);
    pele.frustumCulled = cerebelo.frustumCulled = false;

    const N = 6800, cer = f.pontosCerebro(N, r), esf = new Float32Array(N * 3), k = new Float32Array(N * 2);
    for (let i = 0; i < N; i++) {
      const o = i * 3, l = Math.hypot(cer.pos[o], cer.pos[o + 1], cer.pos[o + 2]);
      // direção uniforme no globo
      const y = r() * 2 - 1, a = r() * 6.2832, s = Math.sqrt(1 - y * y);
      const mix = l > 0 ? 0.35 : 0; // perto do lugar que terá no cérebro: a troca fica fluida
      let vx = Math.cos(a) * s * (1 - mix) + (cer.pos[o] / l) * mix, vy = y * (1 - mix) + (cer.pos[o + 1] / l) * mix, vz = Math.sin(a) * s * (1 - mix) + (cer.pos[o + 2] / l) * mix;
      const m = Math.hypot(vx, vy, vz) || 1; esf.set([(vx / m) * 0.95, (vy / m) * 0.95, (vz / m) * 0.95], o);
      k[i * 2] = r(); k[i * 2 + 1] = cer.luz[i];
    }
    const g = new T.BufferGeometry();
    f.attr(g, "position", cer.pos, 3); f.attr(g, "aE", esf, 3); f.attr(g, "aK", k, 2);
    const pontos = f.pontos(g, `
      attribute vec3 aE; attribute vec2 aK; uniform vec3 uCi, uVi, uAm, uTx; varying vec3 vC; varying float vA; ${ATIVO}
      void main(){ float m = clamp(uM * 1.5 - aK.x * .5, 0., 1.); m = m * m * (3. - 2. * m);
        vec3 e = aE * (1. + (.02 + uNivel * .1) * sin(uT * 2. + aK.x * 40.));
        vec3 p = mix(e, position * (1. + uNivel * .025), m) * (1. + m * (1. - m) * .5);
        float at = ativo(position) * m; float fr = smoothstep(-.8, .7, (modelViewMatrix * vec4(p, 0.)).z);
        vC = mix(mix(uCi, uTx, aK.x * .35), mix(uVi, uCi, aK.y * .4), m); vC = mix(vC, uAm, clamp(at * 1.1, 0., 1.));
        vA = mix(.65, .06 + .8 * aK.y * aK.y, m) * (.12 + .88 * fr) + at * .5 * fr;
        vec4 mv = modelViewMatrix * vec4(p, 1.); gl_PointSize = max(1.6, .0135 * (.7 + .7 * aK.x) * (1. + at * .7) * uPx / -mv.z);
        gl_Position = projectionMatrix * mv; }`, u);

    // rede interna: neurônios dentro do cérebro, com impulsos âmbar
    const NN = 620, np = new Float32Array(NN * 3);
    for (let i = 0; i < NN; i++) { const s = 0.35 + 0.6 * Math.cbrt(r()); for (let e = 0; e < 3; e++) np[i * 3 + e] = cer.pos[i * 3 + e] * s; }
    const pares = f.vizinhos(np, NN, 3, 0.34), nl = pares.length / 2, SEG = 6;
    const lp = [], lk = [];
    const pontoCurva = (a, b, t, d) => { const v = Math.sin(t * Math.PI) * 0.035; return [np[a] + (np[b] - np[a]) * t + d[0] * v, np[a + 1] + (np[b + 1] - np[a + 1]) * t + d[1] * v, np[a + 2] + (np[b + 2] - np[a + 2]) * t + d[2] * v]; };
    for (let i = 0; i < nl; i++) {
      const a = pares[i * 2] * 3, b = pares[i * 2 + 1] * 3, d = [r() * 2 - 1, r() * 2 - 1, r() * 2 - 1], fase = r(), vel = 0.25 + r() * 0.4;
      for (let s = 0; s < SEG; s++) for (let e = 0; e < 2; e++) { const t = (s + e) / SEG; lp.push(...pontoCurva(a, b, t, d)); lk.push(t, fase, vel); }
    }
    const gl = new T.BufferGeometry(), uPT = f.u(0), uQtd = f.u(0.4), ui = Object.assign({ uPT, uQtd }, u);
    f.attr(gl, "position", lp, 3); f.attr(gl, "aK", lk, 3);
    const linhas = f.linhas(gl, `
      attribute vec3 aK; uniform float uPT, uQtd; uniform vec3 uVi, uAm; varying vec3 vC; varying float vA; uniform float uM;
      void main(){ float d = fract(uPT * aK.z + aK.y) * 1.8 - aK.x; float luz = step(0., d) * exp(-d * 4.) * step(aK.y, uQtd);
        vC = mix(uVi, uAm, luz); vA = smoothstep(.6, 1., uM) * (.12 + luz * 1.1);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`, ui);
    const gn = new T.BufferGeometry(); f.attr(gn, "position", np, 3);
    const nos = f.pontos(gn, `uniform vec3 uVi, uAm; varying vec3 vC; varying float vA; ${ATIVO}
      void main(){ float at = ativo(position); vC = mix(uVi, uAm, clamp(at, 0., 1.)); vA = smoothstep(.6, 1., uM) * (.35 + at);
        vec4 mv = modelViewMatrix * vec4(position, 1.); gl_PointSize = (.026 + .03 * min(at, 1.)) * uPx / -mv.z; gl_Position = projectionMatrix * mv; }`, u);

    const halo = f.halo(1.9, c.pensando, 0.3), quente = f.halo(1.1, c.falando, 0), frio = f.cor(c.ouvindo), viol = f.cor(c.pensando);
    const eixo = new T.Group(); eixo.add(linhas, nos, cerebelo, pele, pontos);
    f.raiz.add(halo, quente, eixo); f.cena.add(f.estrelas(300, c.texto2, 4));
    let ciclo = 0.05, segura = 0, rot = 0.9;
    return {
      qualidade(q) { g.setDrawRange(0, Math.floor(N * q)); },
      quadro(q) {
        const { p, dt } = q, e = f.easeInOut;
        ciclo = (ciclo + dt / CICLO) % 1;
        segura = f.suave(segura, p.pen > 0.4 || p.fal > 0.4 ? 1 : 0, q.dtReal, 1.5);
        const auto = ciclo < 0.18 ? 0 : ciclo < 0.32 ? e((ciclo - 0.18) / 0.14) : ciclo < 0.88 ? 1 : 1 - e((ciclo - 0.88) / 0.12);
        const m = auto + (1 - auto) * segura;
        uM.value = m; uFala.value = p.fal; uPen.value = p.pen; uOuv.value = p.ouv;
        uOnda.value += dt * (1 + 1.8 * p.pen);
        rot += dt * (0.24 + 0.35 * p.pen); eixo.rotation.set(0.14, rot, 0);
        uPT.value += dt * (1 + 1.8 * p.pen + p.fal * (0.4 + 2 * q.nivel));
        uQtd.value = 0.4 + 0.6 * p.pen + 0.5 * p.fal * (0.4 + q.nivel);
        halo.material.uniforms.uCor.value.copy(frio).lerp(viol, m); halo.material.uniforms.uF.value = 0.24 + q.nivel * 0.2;
        quente.material.uniforms.uF.value = p.fal * (0.03 + 0.2 * q.nivel);
      },
    };
  },
});
