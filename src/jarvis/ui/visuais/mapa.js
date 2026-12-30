/* Mapa Mental: núcleo JARVIS com 7 ramos vivos que acendem conforme o que ele faz. */
window.JarvisVisuais.registrar({
  id: "mapa",
  nome: "Mapa Mental",
  descricao: "Núcleo com ramos vivos que acendem conforme o que o Jarvis faz.",
  paleta: "aurora",
  hud: true,
  enquadrar: [4.5, 2.95], seguir: 0.16,
  criar3d(f) {
    const { T, cores: c } = f, r = f.sorteio(42), FONTE = 'Bahnschrift, "Segoe UI", sans-serif';
    const RAMOS = [
      ["Voz", "ouvindo", ["microfone", "anti-eco", "voz natural"], "mic"],
      ["Cérebro", "pensando", ["Gemini Live", "persona", "contexto"], "mente"],
      ["Ferramentas", "falando", ["ações", "apps", "data e hora"], "raio"],
      ["Arquivos", "falando", ["criar pasta", "mover", "Lixeira"], "pasta"],
      ["Web", "ouvindo", ["abrir site", "pesquisar"], "web"],
      ["Segurança", "erro", ["PathGuard", "clique Sim/Não", "nunca sobrescreve"], "escudo"],
      ["Memória", "pensando", ["conversa", "turnos"], "chip"],
    ];
    const I = { voz: 0, cerebro: 1, ferramentas: 2, arquivos: 3, web: 4, memoria: 6 };
    const n = RAMOS.length, uAt = f.u(new Float32Array(n)), uFT = f.u(0), uCor = f.u(RAMOS.map((x) => { const k = f.cor(c[x[1]]); return new T.Vector3(k.r, k.g, k.b); }));
    const u = { uAt, uFT, uCor };

    // ---- texturas desenhadas uma vez (textos e ícones)
    function textura(w, h, desenha) {
      const cv = document.createElement("canvas"); cv.width = w; cv.height = h;
      desenha(cv.getContext("2d"), w, h);
      const t = new T.CanvasTexture(cv); t.anisotropy = 4; return t;
    }
    const sprites = [];
    function sprite(tex, w, h, x, y, z, ordem, cor) {
      const m = new T.SpriteMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false });
      const s = new T.Sprite(m); s.scale.set(w, h, 1); s.position.set(x, y, z); s.renderOrder = ordem;
      s.userData.cor = f.cor(cor || "#FFFFFF"); sprites.push(s); return s;
    }
    function rotulo(texto, alt, cor, peso, x, y, z, alinh) {
      const px = 56, fonte = `${peso} ${px}px ${FONTE}`, m = document.createElement("canvas").getContext("2d"); m.font = fonte;
      const w = Math.ceil(m.measureText(texto).width) + 28, h = 84;
      const t = textura(w, h, (g) => { g.font = fonte; g.textBaseline = "middle"; g.shadowColor = c.fundo; g.shadowBlur = 12; g.fillStyle = "#FFF"; g.fillText(texto, 14, h / 2); g.fillText(texto, 14, h / 2); });
      const s = sprite(t, (alt * w) / h, alt, x, y, z, 6, cor);
      s.center.set(alinh === "esq" ? 0 : alinh === "dir" ? 1 : 0.5, 0.5); return s;
    }
    const icones = {
      mic(g) { g.roundRect(-13, -36, 26, 44, 13); g.moveTo(-24, -4); g.arc(0, -4, 24, Math.PI, 0, true); g.moveTo(0, 20); g.lineTo(0, 34); g.moveTo(-14, 34); g.lineTo(14, 34); },
      mente(g) { g.moveTo(0, -30); g.bezierCurveTo(-14, -42, -34, -28, -29, -12); g.bezierCurveTo(-42, 0, -34, 20, -22, 20); g.bezierCurveTo(-18, 36, 0, 34, 0, 24); g.lineTo(0, -30); g.bezierCurveTo(14, -42, 34, -28, 29, -12); g.bezierCurveTo(42, 0, 34, 20, 22, 20); g.bezierCurveTo(18, 36, 0, 34, 0, 24); g.moveTo(-14, -8); g.quadraticCurveTo(-10, 4, -20, 6); g.moveTo(14, -8); g.quadraticCurveTo(10, 4, 20, 6); },
      raio(g) { g.moveTo(8, -36); g.lineTo(-20, 6); g.lineTo(0, 6); g.lineTo(-8, 36); g.lineTo(20, -8); g.lineTo(0, -8); g.closePath(); },
      pasta(g) { g.moveTo(-32, 24); g.lineTo(-32, -22); g.lineTo(-10, -22); g.lineTo(-2, -12); g.lineTo(32, -12); g.lineTo(32, 24); g.closePath(); g.moveTo(-32, -2); g.lineTo(32, -2); },
      web(g) { g.arc(0, 0, 32, 0, 6.2832); g.moveTo(14, 0); g.ellipse(0, 0, 14, 32, 0, 0, 6.2832); g.moveTo(-32, 0); g.lineTo(32, 0); },
      escudo(g) { g.moveTo(0, -36); g.lineTo(28, -24); g.quadraticCurveTo(30, 18, 0, 36); g.quadraticCurveTo(-30, 18, -28, -24); g.closePath(); g.moveTo(-12, 0); g.lineTo(-3, 10); g.lineTo(14, -10); },
      chip(g) { g.roundRect(-22, -22, 44, 44, 7); g.roundRect(-9, -9, 18, 18, 3); for (const p of [-11, 11]) { g.moveTo(p, -22); g.lineTo(p, -35); g.moveTo(p, 22); g.lineTo(p, 35); g.moveTo(-22, p); g.lineTo(-35, p); g.moveTo(22, p); g.lineTo(35, p); } },
    };
    function no(corHex, icone) {
      return textura(256, 256, (g) => {
        g.translate(128, 128);
        const fundo = g.createRadialGradient(0, -30, 10, 0, 0, 100); fundo.addColorStop(0, "#1B2650"); fundo.addColorStop(1, c.superficie);
        g.fillStyle = fundo; g.beginPath(); g.arc(0, 0, 96, 0, 6.2832); g.fill();
        g.strokeStyle = corHex; g.lineWidth = 7; g.beginPath(); g.arc(0, 0, 96, 0, 6.2832); g.stroke();
        g.globalAlpha = 0.35; g.lineWidth = 3; g.beginPath(); g.arc(0, 0, 80, 0, 6.2832); g.stroke(); g.globalAlpha = 1;
        g.scale(1.25, 1.25); g.lineWidth = 5.5; g.lineCap = g.lineJoin = "round"; g.strokeStyle = "#FFFFFF"; g.beginPath(); icones[icone](g); g.stroke();
      });
    }

    // ---- ramos: fitas de luz (tubos finos) numa geometria só
    const pos = [], att = [], idx = [];
    function tubo(curva, raio, ramo, tipo, seg) {
      const g = new T.TubeGeometry(curva, seg, raio, 5, false), base = pos.length / 3, P = g.attributes.position, U = g.attributes.uv, fase = r(), vel = 0.35 + r() * 0.25;
      for (let i = 0; i < P.count; i++) { pos.push(P.getX(i), P.getY(i), P.getZ(i)); att.push(U.getX(i), ramo, fase, tipo + vel); }
      for (const i of g.index.array) idx.push(base + i);
      g.dispose();
    }
    const nos = [], gPts = [], kPts = [], grupo = new T.Group();
    RAMOS.forEach(([nome, chave, folhas, icone], b) => {
      const a = Math.PI / 2 - (b * 2 * Math.PI) / n, z = Math.sin(b * 2.4) * 0.35;
      const P1 = new T.Vector3(Math.cos(a) * 1.75, Math.sin(a) * 1.55, z), P0 = new T.Vector3(Math.cos(a) * 0.62, Math.sin(a) * 0.62, 0);
      const curva = (A, B, dobra) => { const m = A.clone().lerp(B, 0.5); m.x -= (B.y - A.y) * dobra; m.y += (B.x - A.x) * dobra; m.z += 0.12; return new T.QuadraticBezierCurve3(A, m, B); };
      tubo(curva(P0, P1, 0.2), 0.017, b, 0, 26);
      folhas.forEach((texto, l) => {
        const la = a - (l - (folhas.length - 1) / 2) * 0.31, F = new T.Vector3(Math.cos(la) * 2.75, Math.sin(la) * 2.5, z + (r() - 0.5) * 0.5);
        tubo(curva(P1, F, -0.12), 0.0085, b, 1, 16);
        gPts.push(F.x, F.y, F.z); kPts.push(b, r(), 0.13);
        const cx = Math.cos(la), al = cx > 0.2 ? "esq" : cx < -0.2 ? "dir" : "meio";
        grupo.add(rotulo(texto, 0.21, c.texto2, 500, F.x + (al === "esq" ? 0.09 : al === "dir" ? -0.09 : 0), F.y + (al === "meio" ? Math.sign(Math.sin(la)) * 0.17 : 0), F.z, al));
      });
      const s = sprite(no(c[chave], icone), 0.56, 0.56, P1.x, P1.y, P1.z, 4), t = rotulo(nome, 0.25, c.texto, 700, P1.x, P1.y - 0.4, P1.z, "meio");
      grupo.add(s, t); nos.push(s);
      gPts.push(P1.x, P1.y, P1.z); kPts.push(b, r(), 1.15);
    });
    const gT = new T.BufferGeometry(); f.attr(gT, "position", pos, 3); f.attr(gT, "aK", att, 4); gT.setIndex(idx);
    const RA = `uniform float uAt[${n}]; uniform vec3 uCor[${n}]; uniform float uFT;`;
    const ramos = new T.Mesh(gT, f.material(`attribute vec4 aK; ${RA} varying vec3 vC; varying float vA, vU, vAt; varying vec2 vF;
      void main(){ int i = int(aK.y + .5); vC = uCor[i]; vAt = uAt[i]; vU = aK.x; vF = vec2(aK.z, fract(aK.w)); vA = aK.w >= 1. ? .75 : 1.;
        vec3 p = position + normal * 0.; gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.); }`,
      `uniform float uT, uNivel, uPx, uOff, uFT; uniform vec3 uErro; varying vec3 vC; varying float vA, vU, vAt; varying vec2 vF;
      float cometa(float f){ float d = fract(uFT * vF.y + vF.x + f) * 1.5 - vU; return step(0., d) * exp(-d * 7.); }
      void main(){ float luz = cometa(0.) * (.55 + .45 * vAt) + (cometa(.33) + cometa(.66)) * vAt; vec3 c = mix(vC, uErro, uOff);
        gl_FragColor = vec4((c * (.26 + .4 * vAt) + (c * .7 + .3) * luz * (1. - .7 * uOff)) * vA, 1.); }`, u));
    ramos.frustumCulled = false;

    const gL = new T.BufferGeometry(); f.attr(gL, "position", gPts, 3); f.attr(gL, "aK", kPts, 3);
    const luzes = f.pontos(gL, `attribute vec3 aK; ${RA} varying vec3 vC; varying float vA;
      void main(){ int i = int(aK.x + .5); float at = uAt[i]; vC = uCor[i]; float grande = step(1., aK.z);
        vA = mix(.65 + .35 * sin(uT * 2. + aK.y * 30.), .16 + at * (.5 + uNivel * .3), grande);
        vec4 mv = modelViewMatrix * vec4(position, 1.); gl_PointSize = aK.z * (1. + at * mix(.5, .25, grande)) * uPx / -mv.z; gl_Position = projectionMatrix * mv; }`, u);

    // ---- núcleo: esfera de pontos, coroa que dança com a voz e o nome
    const uEst = f.u(f.cor(c.pensando)), un = { uEst, uTx: f.u(f.cor(c.texto)) };
    const NN = 1500, np = new Float32Array(NN * 3), nk = new Float32Array(NN);
    for (let i = 0; i < NN; i++) { const y = 1 - (i / (NN - 1)) * 2, s = Math.sqrt(1 - y * y), a = i * 2.39996; np.set([Math.cos(a) * s, y, Math.sin(a) * s], i * 3); nk[i] = r(); }
    const gN = new T.BufferGeometry(); f.attr(gN, "position", np, 3); f.attr(gN, "aF", nk, 1);
    const nucleo = f.pontos(gN, `attribute float aF; uniform vec3 uEst, uTx; varying vec3 vC; varying float vA;
      void main(){ float h = sin(position.x * 5. + uT * 2.) * sin(position.y * 6. - uT * 1.7) * sin(position.z * 5. + uT); float fr = smoothstep(-.9, .9, (modelViewMatrix * vec4(position, 0.)).z);
        vC = mix(uEst, uTx, aF * .4); vA = (.1 + .6 * fr) * (.6 + .4 * aF); vec4 mv = modelViewMatrix * vec4(position * (.52 + h * (.012 + .09 * uNivel)), 1.);
        gl_PointSize = max(1.6, .02 * uPx / -mv.z); gl_Position = projectionMatrix * mv; }`, un);
    const NB = 150, bp = [], bk = [];
    for (let i = 0; i < NB; i++) for (let e = 0; e < 2; e++) { bp.push(Math.cos((i / NB) * 6.2832), Math.sin((i / NB) * 6.2832), 0); bk.push(i / NB, e); }
    const gB = new T.BufferGeometry(); f.attr(gB, "position", bp, 3); f.attr(gB, "aK", bk, 2);
    const coroa = f.linhas(gB, `attribute vec2 aK; uniform vec3 uEst, uTx; varying vec3 vC; varying float vA;
      void main(){ float a = abs(aK.x - .5) * 2.; float o = .5 + .5 * sin(a * 24. + uT * 7.) * sin(a * 10. - uT * 4.); vC = mix(uEst, uTx, aK.y * .5); vA = .55;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position * (.61 + aK.y * (.018 + uNivel * .2 * o)), 1.); }`, un);
    // órbitas finas
    const op = []; for (const R of [1.12, 2.08]) for (let i = 0; i < 160; i++) { if (R < 1.5 && i % 2) continue; for (let e = 0; e < 2; e++) { const a = ((i + e) / 160) * 6.2832; op.push(Math.cos(a) * R, Math.sin(a) * R * 0.92, -0.3); } }
    const gO = new T.BufferGeometry(); f.attr(gO, "position", op, 3);
    const orbitas = f.linhas(gO, "uniform vec3 uEst; varying vec3 vC; varying float vA; void main(){ vC = uEst; vA = .13; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }", un);
    const escuro = sprite(textura(128, 128, (g) => { const d = g.createRadialGradient(64, 64, 0, 64, 64, 64); d.addColorStop(0, "rgba(5,7,15,.92)"); d.addColorStop(0.55, "rgba(5,7,15,.7)"); d.addColorStop(1, "rgba(5,7,15,0)"); g.fillStyle = d; g.fillRect(0, 0, 128, 128); }), 1.15, 0.5, 0, 0, 0.5, 5);
    const nome = rotulo("J A R V I S", 0.27, c.texto, 800, 0, 0, 0.5, "meio");
    const halo = f.halo(1.7, c.pensando, 0.6);
    f.raiz.add(orbitas, halo, ramos, luzes, nucleo, coroa, grupo, escuro, nome); f.cena.add(f.estrelas(420, c.texto2, 9));
    f.cena.children[f.cena.children.length - 1].scale.set(2.4, 2.4, 1);

    const ev = new Float32Array(n), at = uAt.value, corErro = f.cor(c.erro), alvoCor = f.cor(c.pensando), cs = { ouv: f.cor(c.ouvindo), pen: f.cor(c.pensando), fal: f.cor(c.falando) };
    return {
      evento(e) {
        const s = String((e && e.nome) || "").toLowerCase();
        ev[/arquivo|pasta|mover|copiar|renomear|lixeira|file|folder|move|copy|rename|trash/.test(s) ? I.arquivos : /site|pesquis|navegador|web/.test(s) ? I.web : I.ferramentas] = 3;
      },
      quadro(q) {
        const { p, dt } = q;
        for (let i = 0; i < n; i++) {
          let alvo = 0.14 * (0.5 + 0.5 * Math.sin(q.t * 0.6 - i * 0.9));
          if (i === I.voz) alvo = Math.max(alvo, (p.ouv + p.fal) * (0.75 + q.nivel * 0.3));
          if (i === I.cerebro) alvo = Math.max(alvo, p.pen);
          if (i === I.memoria) alvo = Math.max(alvo, p.fal * 0.8, p.pen * 0.6);
          if (ev[i] > 0) { ev[i] -= q.dtReal; alvo = 1; }
          at[i] = f.suave(at[i], alvo * (1 - p.off), q.dtReal, 5);
          nos[i].scale.setScalar(0.56 * (1 + 0.16 * at[i] + (i === I.voz ? q.nivel * 0.12 : 0)));
        }
        uFT.value += dt * (0.7 + 0.5 * p.ouv + 1.6 * p.pen + p.fal * (0.5 + q.nivel));
        alvoCor.copy(p.ouv > 0.5 ? cs.ouv : p.fal > 0.5 ? cs.fal : cs.pen);
        uEst.value.lerp(alvoCor, Math.min(1, q.dtReal * 4)); halo.material.uniforms.uCor.value.copy(uEst.value);
        halo.material.uniforms.uF.value = 0.42 + q.nivel * 0.45;
        nucleo.rotation.y += dt * (0.4 + p.pen); coroa.rotation.z += dt * 0.15; orbitas.rotation.z += dt * 0.04;
        grupo.position.z = ramos.position.z = luzes.position.z = Math.sin(q.t * 0.5) * 0.04;
        f.raiz.rotation.y += Math.sin(q.t * 0.35) * 0.09; f.raiz.rotation.x += Math.cos(q.t * 0.28) * 0.05;
        for (const s of sprites) s.material.color.copy(s.userData.cor).lerp(corErro, p.off * 0.6);
      },
    };
  },
});
