/* Esfera Holográfica: refeita do zero. De fora para dentro: anéis de giroscópio, coroa que
 * dança com a voz, grade de linhas, malha geodésica, casca de pontos, filamentos e o núcleo. */
window.JarvisVisuais.registrar({
  id: "esfera",
  nome: "Esfera Holográfica",
  descricao: "Esfera de luz em camadas, com anéis que reagem à voz.",
  paleta: "aurora",
  hud: true,
  enquadrar: [1.62, 1.56], seguir: 0.4,
  criar3d(f) {
    const { T, cores: c } = f, r = f.sorteio(77), PI2 = Math.PI * 2;
    const uFala = f.u(0), uPen = f.u(0), uOuv = f.u(0), uAc = f.u(f.cor(c.falando));
    const u = { uFala, uPen, uOuv, uAc, uOu: f.u(f.cor("#FFE3A3")), uAm: f.u(f.cor(c.falando)), uCi: f.u(f.cor(c.ouvindo)) };
    const VAR = "uniform float uFala, uPen, uOuv; uniform vec3 uAc, uOu, uAm, uCi; varying vec3 vC; varying float vA;";
    const FRENTE = "float frente(vec3 p){ return smoothstep(-.95, .9, (modelViewMatrix * vec4(p, 0.)).z); }";
    // faixa de luz que varre a esfera de cima a baixo
    const VARRE = "float varre(float y){ float d = y - (1. - 2. * fract(uT * .16)) * 1.15; return exp(-d * d * 90.) + .35 * exp(-max(0., d) * 5.) * step(0., d); }";

    // 1. grade de meridianos e paralelos
    const lp = [], SEG = 96;
    const arco = (fn) => { for (let s = 0; s < SEG; s++) lp.push(...fn((s / SEG) * PI2), ...fn(((s + 1) / SEG) * PI2)); };
    for (let m = 0; m < 12; m++) { const a = (m / 12) * Math.PI; arco((t) => [Math.cos(a) * Math.cos(t), Math.sin(t), Math.sin(a) * Math.cos(t)]); }
    for (let l = 1; l < 12; l++) { const la = (l / 12 - 0.5) * Math.PI, R = Math.cos(la), y = Math.sin(la); arco((t) => [Math.cos(t) * R, y, Math.sin(t) * R]); }
    const gG = new T.BufferGeometry(); f.attr(gG, "position", lp, 3);
    const grade = f.linhas(gG, `${VAR}${FRENTE}${VARRE}
      void main(){ float v = varre(position.y); vC = mix(uAm, uOu, clamp(v, 0., 1.)); vA = (.1 + .16 * frente(position) + v * .55 + uNivel * .12) * (.25 + .75 * frente(position));
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position * (1. + uNivel * .03), 1.); }`, u);

    // 2. malha geodésica por dentro, que se deforma com a voz
    const gW = new T.WireframeGeometry(new T.IcosahedronGeometry(0.8, 5));
    const malha = f.linhas(gW, `${VAR}${FRENTE}
      void main(){ vec3 d = normalize(position); float h = sin(d.x * 6. + uT * 2.) * sin(d.y * 7. - uT * 1.6) * sin(d.z * 6. + uT * 1.2);
        vec3 p = d * (.8 + h * (.03 + .16 * uNivel)); vC = mix(uAc, uOu, clamp(h * 2. + .2, 0., 1.));
        vA = (.05 + .2 * max(0., h) + .12 * uNivel) * (.2 + .8 * frente(d)); gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.); }`, u);

    // 3. casca de pontos
    const N = 5200, pp = new Float32Array(N * 3), pk = new Float32Array(N * 2);
    for (let i = 0; i < N; i++) {
      const y = r() * 2 - 1, a = r() * PI2, s = Math.sqrt(1 - y * y), fora = r() < 0.12, R = fora ? 1.03 + r() * r() * 0.3 : 0.97 + r() * 0.04;
      pp.set([Math.cos(a) * s * R, y * R, Math.sin(a) * s * R], i * 3); pk[i * 2] = r(); pk[i * 2 + 1] = fora ? 0.5 : 1;
    }
    const gP = new T.BufferGeometry(); f.attr(gP, "position", pp, 3); f.attr(gP, "aK", pk, 2);
    const pontos = f.pontos(gP, `attribute vec2 aK; ${VAR}${FRENTE}${VARRE}
      void main(){ float v = varre(position.y), fr = frente(position); float faisca = pow(.5 + .5 * sin(uT * (1.5 + aK.x * 2.) + aK.x * 90.), 12.);
        vC = mix(uAm, uOu, clamp(v + faisca + aK.x * .3, 0., 1.)); vC = mix(vC, uAc, .35 * step(.7, aK.x));
        vA = (.2 + .3 * aK.x + faisca * .6 + v * .5 + uNivel * .35) * (.15 + .85 * fr) * aK.y;
        vec3 p = position * (1. + uNivel * .1 * aK.x * (1.6 - aK.y));
        vec4 mv = modelViewMatrix * vec4(p, 1.); gl_PointSize = max(1.6, (.011 + .012 * faisca + .006 * v) * uPx / -mv.z); gl_Position = projectionMatrix * mv; }`, u);

    // 4. filamentos de energia do núcleo até a casca
    const fp = [], fk = [], NF = 46, SF = 22, d = new T.Vector3(), e1 = new T.Vector3(), e2 = new T.Vector3();
    for (let i = 0; i < NF; i++) {
      d.set(r() * 2 - 1, r() * 2 - 1, r() * 2 - 1).normalize(); e1.set(r() - 0.5, r() - 0.5, r() - 0.5).cross(d).normalize(); e2.crossVectors(d, e1);
      const s1 = r() * 9, s2 = r() * 9, fase = r(), pt = (t) => {
        const R = 0.2 + t * 0.76, w = Math.sin(t * Math.PI) * 0.11, x = f.ruido(t * 4 + s1, i, 0) * w * 2, y = f.ruido(t * 4 + s2, i, 5) * w * 2;
        return [d.x * R + e1.x * x + e2.x * y, d.y * R + e1.y * x + e2.y * y, d.z * R + e1.z * x + e2.z * y];
      };
      for (let s = 0; s < SF; s++) { fp.push(...pt(s / SF), ...pt((s + 1) / SF)); fk.push(s / SF, fase, (s + 1) / SF, fase); }
    }
    const gF = new T.BufferGeometry(), uFT = f.u(0); f.attr(gF, "position", fp, 3); f.attr(gF, "aK", fk, 2);
    const filam = f.linhas(gF, `attribute vec2 aK; uniform float uFT; ${VAR}
      void main(){ float ciclo = fract(uFT * (.35 + aK.y * .3) + aK.y * 7.); float x = ciclo * 1.6 - aK.x; float luz = step(0., x) * exp(-x * 4.5);
        vC = mix(uAc, uOu, luz); vA = luz * (.55 + uNivel * .9) + .025; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`, Object.assign({ uFT }, u));

    // 5. núcleo: bolinha de pontos densa
    const NN = 1300, np = new Float32Array(NN * 3), nk = new Float32Array(NN);
    for (let i = 0; i < NN; i++) { const y = 1 - (i / (NN - 1)) * 2, s = Math.sqrt(1 - y * y), a = i * 2.39996; np.set([Math.cos(a) * s, y, Math.sin(a) * s], i * 3); nk[i] = r(); }
    const gN = new T.BufferGeometry(); f.attr(gN, "position", np, 3); f.attr(gN, "aF", nk, 1);
    const nucleo = f.pontos(gN, `attribute float aF; ${VAR}${FRENTE}
      void main(){ float h = sin(position.x * 5. + uT * 3.) * sin(position.y * 5. - uT * 2.) * sin(position.z * 5. + uT * 2.);
        vec3 p = position * (.17 + .012 * sin(uT * 1.8) + uNivel * (.07 + .09 * h + .03 * aF)); vC = mix(uAc, uOu, .35 + .65 * aF);
        vA = .22 + .6 * frente(position); vec4 mv = modelViewMatrix * vec4(p, 1.); gl_PointSize = max(1.6, .012 * uPx / -mv.z); gl_Position = projectionMatrix * mv; }`, u);

    // 6. coroa: barrinhas ao redor que sobem com a voz
    const NB = 200, bp = [], bk = [];
    for (let i = 0; i < NB; i++) for (let e = 0; e < 2; e++) { bp.push(Math.cos((i / NB) * PI2), Math.sin((i / NB) * PI2), 0); bk.push(i / NB, e); }
    const gB = new T.BufferGeometry(); f.attr(gB, "position", bp, 3); f.attr(gB, "aK", bk, 2);
    const coroa = f.linhas(gB, `attribute vec2 aK; ${VAR}
      void main(){ float a = abs(aK.x - .5) * 2.; float onda = .5 + .5 * sin(a * 26. + uT * 7.) * sin(a * 11. - uT * 4.6);
        float alt = .012 + uNivel * .2 * onda * (.4 + .6 * a); vC = mix(uAc, uOu, aK.y * .6); vA = .28 + .5 * uNivel - .12 * aK.y;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position * (1.17 + aK.y * alt), 1.); }`, u);

    // 7. anéis de giroscópio (chatos, com riscos e trechos cheios)
    const anel = (raio, larg, corte, forca) => {
      const m = f.material("varying vec2 vP; void main(){ vP = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }",
        `uniform float uT, uNivel, uPx, uOff; uniform vec3 uErro, uAm, uOu, uAc; varying vec2 vP;
        void main(){ float a = atan(vP.y, vP.x) / 6.28318 + .5, q = (length(vP) - ${(raio).toFixed(3)}) / ${larg.toFixed(3)};
          float aa = mix(${corte}, .42, clamp(fwidth(q) * 1.6 - .25, 0., 1.)); float brilho = pow(.5 + .5 * sin(a * 6.28318 - uT * .9), 6.); vec3 c = mix(uAm, uOu, brilho); c = mix(c, uErro, uOff);
          gl_FragColor = vec4(c * aa * (${forca.toFixed(2)} + brilho * .6 + uNivel * .4), 1.); }`, u, { side: T.DoubleSide });
      return new T.Mesh(new T.RingGeometry(raio, raio + larg, 180, 1), m);
    };
    const borda = "(smoothstep(.0, .06, q) * smoothstep(.16, .1, q) + smoothstep(.84, .9, q) * smoothstep(1., .94, q))";
    const an = [
      anel(1.3, 0.05, `${borda} + step(.62, fract(a * 180.)) * step(.3, q) * step(q, .7) * .7`, 0.3),
      anel(1.4, 0.022, "step(.12, fract(a * 6.)) * .9", 0.28),
      anel(1.47, 0.045, `step(.5, fract(a * 3.)) * (${borda} + .12) + step(.9, fract(a * 72.)) * .8`, 0.26),
    ];
    const suportes = an.map((o) => { const s = new T.Group(); s.add(o); return s; });
    suportes[0].rotation.set(1.25, 0.2, 0); suportes[1].rotation.set(-1.0, 0.62, 0); suportes[2].rotation.set(1.5, -0.5, 0);

    const halo = f.halo(2.2, c.falando, 0.25), miolo = f.halo(0.85, "#FFE3A3", 0.7);
    const bola = new T.Group(); bola.rotation.z = 0.28; bola.add(grade, pontos);
    f.raiz.add(halo, miolo, bola, malha, filam, nucleo, coroa, ...suportes); f.cena.add(f.estrelas(260, c.falando, 6));
    const cAm = f.cor(c.falando), cCi = f.cor(c.ouvindo), cVi = f.cor(c.pensando);
    return {
      qualidade(q) { gP.setDrawRange(0, Math.floor(N * q)); malha.visible = q > 0.5; },
      quadro(q) {
        const { p, dt } = q, v = 1 + 2.2 * p.pen + 0.5 * p.fal + q.nivel;
        uFala.value = p.fal; uPen.value = p.pen; uOuv.value = p.ouv;
        uAc.value.copy(cAm).lerp(cCi, p.ouv * 0.85).lerp(cVi, p.pen * 0.85);
        bola.rotation.y += dt * 0.18 * v; malha.rotation.y -= dt * 0.13 * v; malha.rotation.x += dt * 0.07 * v;
        nucleo.rotation.y += dt * 0.6 * v; filam.rotation.y += dt * 0.1 * v; filam.rotation.z += dt * 0.05 * v;
        uFT.value += dt * (1 + p.pen + 1.5 * q.nivel);
        an[0].rotation.z += dt * 0.2 * v; an[1].rotation.z -= dt * 0.32 * v; an[2].rotation.z += dt * 0.12 * v;
        suportes[0].rotation.x = 1.25 + Math.sin(q.t * 0.3) * 0.12; suportes[1].rotation.y = 0.62 + Math.sin(q.t * 0.23) * 0.2; suportes[2].rotation.x = 1.5 + Math.sin(q.t * 0.19 + 1) * 0.15;
        halo.material.uniforms.uF.value = 0.2 + q.nivel * 0.25;
        miolo.material.uniforms.uF.value = 0.42 + q.nivel * 0.55;
        miolo.material.uniforms.uCor.value.set("#FFE3A3").lerp(uAc.value, 0.35);
      },
    };
  },
});
