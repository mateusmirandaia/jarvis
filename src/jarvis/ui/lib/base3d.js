/* Base 3D do Jarvis: um renderizador WebGL só, usado pelo visual atual e pelas prévias.
 * Cuida de: qualidade automática, movimento reduzido, estados suavizados, mouse e cores.
 * Cada visual (visuais/<id>.js) só monta a própria cena:
 *   criar3d(f) -> { quadro(q), qualidade?(frac), evento?(e) }
 * O orb.html roda este arquivo (depois do three.min.js) só quando um visual 3D vai aparecer.
 */
(function () {
  "use strict";
  const T = window.THREE;
  T.ColorManagement.enabled = false; // as cores da paleta saem na tela exatamente como são

  // pr = teto de pixels por ponto da tela; frac = fração das partículas;
  // passo = tempo mínimo entre quadros em ms (30 = teto de 30 quadros por segundo)
  const NIVEIS = [
    { nome: "mínima", pr: 0.5, frac: 0.25, passo: 30 }, // sobra processador para a voz
    { nome: "baixa", pr: 0.85, frac: 0.4, passo: 9.5 },
    { nome: "média", pr: 1.15, frac: 0.7, passo: 9.5 },
    { nome: "alta", pr: 1.6, frac: 1, passo: 9.5 },
  ];

  // Sem placa de vídeo que preste, o processador desenha tudo: já começa na qualidade mínima.
  function semPlacaDeVideo() {
    const g = document.createElement("canvas").getContext("webgl2");
    if (!g) return false;
    const e = g.getExtension("WEBGL_debug_renderer_info");
    const nome = e ? String(g.getParameter(e.UNMASKED_RENDERER_WEBGL)) : "";
    const solta = g.getExtension("WEBGL_lose_context");
    if (solta) solta.loseContext();
    return /swiftshader|basic render|llvmpipe|software/i.test(nome);
  }
  // peso suavizado de cada estado (em espera = todos em 0)
  const PESOS = { listening: "ouv", thinking: "pen", speaking: "fal", offline: "off" };

  const GLSL = `
    uniform float uT, uNivel, uPx, uOff; uniform vec3 uErro;
    vec3 tom(vec3 c){ float l = max(c.r, max(c.g, c.b)); return mix(c, uErro * (.2 + .7 * l), uOff); }
    float acaso(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
  `;
  const FRAG_PONTO = GLSL + `
    varying vec3 vC; varying float vA;
    void main(){
      float d = length(gl_PointCoord - .5) * 2.;
      if (d > 1.) discard;
      float a = pow(1. - d, 2.) * .75 + smoothstep(.55, .1, d) * .6;
      gl_FragColor = vec4(tom(vC) * a * vA, 1.);
    }`;
  const FRAG_LINHA = GLSL + `
    varying vec3 vC; varying float vA;
    void main(){ gl_FragColor = vec4(tom(vC) * vA, 1.); }`;

  // ---------------------------------------------------------------- utilidades
  function sorteio(semente) {
    let s = semente >>> 0 || 1;
    return () => (s = (s * 16807) % 2147483647) / 2147483647;
  }
  const suave = (a, b, dt, taxa) => a + (b - a) * (1 - Math.exp(-dt * taxa));
  const easeInOut = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);

  // ruído 3D suave (só para montar a geometria, uma vez)
  function hash(x, y, z) {
    let h = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(z, 2147483629 | 0);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }
  function ruido(x, y, z) {
    const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
    let u = x - xi, v = y - yi, w = z - zi;
    u = u * u * (3 - 2 * u); v = v * v * (3 - 2 * v); w = w * w * (3 - 2 * w);
    const m = (a, b, k) => a + (b - a) * k;
    return m(
      m(m(hash(xi, yi, zi), hash(xi + 1, yi, zi), u), m(hash(xi, yi + 1, zi), hash(xi + 1, yi + 1, zi), u), v),
      m(m(hash(xi, yi, zi + 1), hash(xi + 1, yi, zi + 1), u), m(hash(xi, yi + 1, zi + 1), hash(xi + 1, yi + 1, zi + 1), u), v),
      w) * 2 - 1;
  }

  /* Superfície do cérebro na direção (dx,dy,dz): y para cima, z para a frente.
   * Devolve [x, y, z, crista] — crista 1 = topo da dobra, 0 = fundo do sulco. */
  function cerebro(dx, dy, dz) {
    const lado = dx < 0 ? -1 : 1, ax = Math.abs(dx);
    let x = ax * 0.7 * (1 - 0.16 * Math.max(0, dz)), y = dy * 0.68, z = dz * 0.96;
    if (y < 0) y *= 0.8;
    y += 0.05 * (1 - dz * dz); // topo mais alto no meio
    const g = (a, b, s) => Math.exp(-((a - b) * (a - b)) / s);
    const temporal = g(dz, 0.22, 0.16) * g(dy, -0.55, 0.12) * g(ax, 0.75, 0.16);
    x += temporal * 0.05; y -= temporal * 0.17; z += temporal * 0.08;
    // dobras: linhas sinuosas de um ruído distorcido por outro ruído
    const w1 = ruido(x * 2.6 + 11, y * 2.6, z * 2.6 + lado * 5), w2 = ruido(x * 2.6, y * 2.6 + 31, z * 2.6 - lado * 7);
    const n = ruido(x * 3.3 + w1 * 0.9, y * 3.3 + w2 * 0.9, z * 3.3 + w1 * 0.7);
    const crista = Math.pow(0.5 + 0.5 * Math.sin(n * 15), 0.7);
    const fissura = Math.exp(-Math.pow(ax / 0.13, 2));
    const s = 1 - 0.1 * (1 - crista) - 0.2 * fissura * (dy > -0.5 ? 1 : 0);
    return [lado * (x * s + 0.018), y * s + 0.08, z * s, crista * (1 - fissura * 0.8)];
  }

  // n pontos na forma do cérebro (hemisférios + cerebelo + tronco): {pos, luz}
  function pontosCerebro(n, rnd) {
    const pos = new Float32Array(n * 3), luz = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const parte = rnd();
      let p, tent = 0;
      if (parte < 0.085) {
        const a = rnd() * 6.2832, u = rnd() * 2 - 1, s = Math.sqrt(1 - u * u);
        const faixa = 0.5 + 0.5 * Math.sin(u * 26);
        const r = 0.94 + 0.06 * faixa;
        p = [Math.cos(a) * s * 0.4 * r, -0.37 + u * 0.19 * r, -0.56 + Math.sin(a) * s * 0.27 * r, faixa];
      } else if (parte < 0.1) {
        const u = rnd(), a = rnd() * 6.2832, r = 0.1 - u * 0.035;
        p = [Math.cos(a) * r, -0.36 - u * 0.42, -0.3 - u * 0.1 + Math.sin(a) * r, 0.4];
      } else {
        do {
          const u = rnd() * 2 - 1, a = rnd() * 6.2832, s = Math.sqrt(1 - u * u);
          p = cerebro(Math.cos(a) * s, u, Math.sin(a) * s);
        } while (rnd() > 0.03 + p[3] * p[3] * 0.97 && ++tent < 14); // menos pontos no fundo dos sulcos
      }
      pos[i * 3] = p[0]; pos[i * 3 + 1] = p[1]; pos[i * 3 + 2] = p[2];
      luz[i] = p[3];
    }
    return { pos, luz };
  }

  // liga cada um dos primeiros n pontos aos k vizinhos mais próximos: pares [i, j, ...]
  function vizinhos(pos, n, k, distMax) {
    const pares = [], vistos = new Set(), d2max = distMax * distMax;
    for (let i = 0; i < n; i++) {
      const perto = [];
      for (let j = 0; j < n; j++) {
        if (j === i) continue;
        const dx = pos[i * 3] - pos[j * 3], dy = pos[i * 3 + 1] - pos[j * 3 + 1], dz = pos[i * 3 + 2] - pos[j * 3 + 2];
        const d = dx * dx + dy * dy + dz * dz;
        if (d > d2max || (perto.length === k && d >= perto[k - 1][0])) continue;
        perto.push([d, j]);
        perto.sort((a, b) => a[0] - b[0]);
        if (perto.length > k) perto.pop();
      }
      for (const [, j] of perto) {
        const ch = i < j ? i * n + j : j * n + i;
        if (!vistos.has(ch)) { vistos.add(ch); pares.push(i, j); }
      }
    }
    return pares;
  }

  // ---------------------------------------------------------------- palco
  function criarPalco(canvas) {
    const fraco = semPlacaDeVideo();
    const render = new T.WebGLRenderer({ canvas, antialias: !fraco, alpha: false, powerPreference: "default" });
    render.outputColorSpace = T.LinearSRGBColorSpace;
    let erroShader = null;
    render.debug.onShaderError = (gl, programa, vs, fs) => {
      erroShader = new Error("shader: " + (gl.getShaderInfoLog(vs) || gl.getShaderInfoLog(fs) || gl.getProgramInfoLog(programa)));
    };
    const camera = new T.PerspectiveCamera(32, 1, 0.1, 60), TAN = Math.tan((camera.fov * Math.PI) / 360);
    const comum = {
      uT: { value: 0 }, uNivel: { value: 0 }, uPx: { value: 500 }, uOff: { value: 0 },
      uErro: { value: new T.Color("#FF5C7A") },
    };
    // janela inteira e, dentro dela, a área onde o visual fica centralizado
    const tela = { w: 1, h: 1, x: 0, y: 0, aw: 1, ah: 1, previa: false };
    let principal = null, reduzido = false, manual = null, perdido = false;
    let nivelQ = fraco ? 0 : (navigator.hardwareConcurrency || 4) <= 4 ? 2 : 3;
    const mouse = { x: 0, y: 0, sx: 0, sy: 0 };
    // espera: segundos ignorados na medição (abrir o app ou trocar de visual engasga um pouco)
    const med = { t: 0, n: 0, ruins: 0, fps: 0, espera: 2 };
    canvas.addEventListener("webglcontextlost", () => { perdido = true; });
    canvas.addEventListener("webglcontextrestored", () => { perdido = false; med.espera = 2; });

    const f = {
      T, comum, sorteio, suave, easeInOut, ruido, cerebro, pontosCerebro, vizinhos,
      cor: (hex) => new T.Color(hex),
      u: (v) => ({ value: v }),
      attr: (g, nome, dados, n) => g.setAttribute(nome, new T.BufferAttribute(dados instanceof Float32Array ? dados : new Float32Array(dados), n)),
      material(vs, fs, uniforms, extra) {
        return new T.ShaderMaterial(Object.assign({
          vertexShader: GLSL + vs, fragmentShader: fs, uniforms: Object.assign({}, comum, uniforms),
          transparent: true, depthWrite: false, depthTest: false, blending: T.AdditiveBlending,
        }, extra));
      },
      pontos(g, vs, uniforms) { const o = new T.Points(g, f.material(vs, FRAG_PONTO, uniforms)); o.frustumCulled = false; return o; },
      linhas(g, vs, uniforms) { const o = new T.LineSegments(g, f.material(vs, FRAG_LINHA, uniforms)); o.frustumCulled = false; return o; },
      // brilho redondo atrás de tudo, sempre de frente para a câmera
      halo(raio, cor, forca) {
        const m = f.material(
          "varying vec2 vU; void main(){ vU = uv * 2. - 1.; vec4 c = modelViewMatrix * vec4(0., 0., 0., 1.); c.xy += position.xy * length(modelMatrix[0].xyz); gl_Position = projectionMatrix * c; }",
          GLSL + "uniform vec3 uCor; uniform float uF; varying vec2 vU; void main(){ float d = length(vU); float a = pow(max(0., 1. - d), 2.4) * uF; vec3 c = tom(uCor) * a; gl_FragColor = vec4(c + (acaso(gl_FragCoord.xy) - .5) / 255. * step(.002, a), 1.); }",
          { uCor: { value: new T.Color(cor) }, uF: { value: forca } });
        const o = new T.Mesh(new T.PlaneGeometry(raio * 2, raio * 2), m);
        o.frustumCulled = false; o.renderOrder = -5;
        return o;
      },
      // poeira de estrelas ao fundo
      estrelas(n, cor, semente) {
        const r = sorteio(semente || 5), pos = new Float32Array(n * 3), k = new Float32Array(n * 2);
        for (let i = 0; i < n; i++) {
          pos[i * 3] = (r() - 0.5) * 16; pos[i * 3 + 1] = (r() - 0.5) * 9; pos[i * 3 + 2] = -3 - r() * 5;
          k[i * 2] = r() * 6.28; k[i * 2 + 1] = 0.3 + r() * r() * 0.9;
        }
        const g = new T.BufferGeometry();
        f.attr(g, "position", pos, 3); f.attr(g, "aK", k, 2);
        const o = f.pontos(g, "attribute vec2 aK; uniform vec3 uCor; varying vec3 vC; varying float vA; void main(){ vC = uCor; vA = aK.y * (.35 + .25 * sin(uT * .8 + aK.x)); vec4 mv = modelViewMatrix * vec4(position, 1.); gl_PointSize = max(1.6, (.018 + .022 * aK.y) * uPx / -mv.z); gl_Position = projectionMatrix * mv; }", { uCor: { value: new T.Color(cor) } });
        o.renderOrder = -6;
        return o;
      },
    };

    const nivelAtual = () => (manual == null ? nivelQ : manual);
    function medidas() {
      const teto = tela.previa && nivelAtual() > 0 ? 1.25 : NIVEIS[nivelAtual()].pr;
      render.setPixelRatio(Math.min(window.devicePixelRatio || 1, teto));
      render.setSize(tela.w, tela.h, false);
      camera.aspect = tela.aw / tela.ah;
      camera.setViewOffset(tela.aw, tela.ah, -tela.x, -tela.y, tela.w, tela.h);
      comum.uPx.value = (tela.ah * render.getPixelRatio()) / 2 / TAN;
    }
    function aplicarQualidade() {
      if (principal && principal.inst.qualidade) principal.inst.qualidade(NIVEIS[nivelAtual()].frac);
      medidas();
    }
    // dois períodos seguidos de 1 s abaixo de 45 quadros por segundo: desce um nível
    function medir(dt) {
      if (dt > 0.25) return;
      if (med.espera > 0) { med.espera -= dt; return; }
      med.t += dt; med.n++;
      if (med.t < 1) return;
      med.fps = med.n / med.t; med.t = med.n = 0;
      med.ruins = med.fps < 45 ? med.ruins + 1 : 0;
      if (manual == null && med.ruins >= 2 && nivelQ > 0) { nivelQ--; med.ruins = 0; aplicarQualidade(); }
    }
    function recomecarMedida() { med.t = med.n = med.ruins = 0; med.espera = 2; }

    return {
      get fps() { return med.fps; },
      get qualidade() { return NIVEIS[nivelAtual()].nome; },
      get passo() { return NIVEIS[nivelAtual()].passo; },
      get perdido() { return perdido; },
      get memoria() { return { geometrias: render.info.memory.geometries, texturas: render.info.memory.textures, programas: render.info.programs.length }; },
      // null volta ao automático
      fixarQualidade(i) { manual = i; recomecarMedida(); aplicarQualidade(); },
      reduzir(v) { reduzido = !!v; },
      mouse(x, y) { mouse.x = x; mouse.y = y; },
      tamanho(w, h, area, previa) {
        const chave = [w, h, area && [area.x, area.y, area.w, area.h], previa, window.devicePixelRatio].join();
        if (chave === tela.chave) return; // mudar o tamanho apaga o quadro: só quando mudou mesmo
        tela.chave = chave;
        tela.w = Math.max(1, w); tela.h = Math.max(1, h); tela.previa = !!previa;
        tela.x = area ? area.x : 0; tela.y = area ? area.y : 0;
        tela.aw = area ? area.w : tela.w; tela.ah = area ? area.h : tela.h;
        recomecarMedida(); medidas();
      },
      criarCena(def, cores, previa) {
        const cena = new T.Scene(), raiz = new T.Group();
        cena.add(raiz);
        const c = {
          cena, raiz, previa: !!previa, tempo: 0, nivel: 0, p: { ouv: 0, pen: 0, fal: 0, off: 0 },
          fundo: new T.Color(cores.fundo), erro: new T.Color(cores.erro),
          enq: def.enquadrar || [1.3, 1.3], seguir: def.seguir == null ? 0.25 : def.seguir, inst: null,
        };
        c.inst = def.criar3d(Object.assign({}, f, { cena, raiz, camera, cores }));
        if (previa) { if (c.inst.qualidade) c.inst.qualidade(NIVEIS[Math.min(1, nivelAtual())].frac); } else { principal = c; recomecarMedida(); aplicarQualidade(); }
        return c;
      },
      descartar(c) {
        c.cena.traverse((o) => {
          if (o.geometry) o.geometry.dispose();
          if (o.material) { if (o.material.map) o.material.map.dispose(); o.material.dispose(); }
        });
        if (principal === c) principal = null;
      },
      evento(c, e) { if (c.inst.evento) c.inst.evento(e); },
      quadro(c, dtReal, estado, nivel) {
        if (!c.previa) medir(dtReal);
        const p = c.p, dt = Math.min(dtReal, 0.1), k = reduzido ? 0.22 : 1;
        for (const e in PESOS) p[PESOS[e]] = suave(p[PESOS[e]], estado === e ? 1 : 0, dt, 3);
        c.nivel = suave(c.nivel, nivel, dt, nivel > c.nivel ? 18 : 8);
        c.tempo += dt * k * (1 - 0.85 * p.off);
        comum.uT.value = c.tempo;
        comum.uNivel.value = c.nivel * (reduzido ? 0.45 : 1) * (1 - p.off);
        comum.uOff.value = p.off;
        comum.uErro.value.copy(c.erro);
        const alvo = reduzido || c.previa ? 0 : 1;
        mouse.sx = suave(mouse.sx, mouse.x * alvo, dt, 3); mouse.sy = suave(mouse.sy, mouse.y * alvo, dt, 3);
        c.raiz.rotation.y = mouse.sx * c.seguir; c.raiz.rotation.x = mouse.sy * c.seguir * 0.7;
        c.inst.quadro({ t: c.tempo, dt: dt * k * (1 - 0.85 * p.off), dtReal: dt, estado, nivel: comum.uNivel.value, p, reduzido });
        camera.position.set(0, 0, Math.max(c.enq[1], c.enq[0] / camera.aspect) / TAN);
        render.setClearColor(c.fundo, 1);
        render.render(c.cena, camera);
        if (erroShader) { const erro = erroShader; erroShader = null; throw erro; }
      },
    };
  }

  window.Jarvis3D = { criarPalco, palco: null };
})();
