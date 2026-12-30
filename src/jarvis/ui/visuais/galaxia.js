/* Galáxia Neural: galáxia de 3 braços que se fecha num cérebro e volta a ser galáxia. */
window.JarvisVisuais.registrar({
  id: "galaxia",
  nome: "Galáxia Neural",
  descricao: "Galáxia de pontos que se fecha num cérebro, nas cores de 2026.",
  paleta: "nuvem",
  hud: true,
  enquadrar: [1.42, 1.3], seguir: 0.28,
  criar3d(f) {
    const { T, cores: c } = f, r = f.sorteio(11), CICLO = 15;
    const N = 11000;
    const gal = new Float32Array(N * 3), k = new Float32Array(N * 4), cor = new Float32Array(N * 3);
    const cer = f.pontosCerebro(N, r);
    const escura = f.cor(c.escura), prim = f.cor(c.primaria), clara = f.cor(c.clara), nuvem = f.cor(c.destaque), tmp = new T.Color();
    const gauss = () => (r() + r() + r() - 1.5) / 1.5;
    for (let i = 0; i < N; i++) {
      const bojo = r() < 0.2;
      let rr, ang, y;
      if (bojo) { rr = Math.pow(r(), 1.6) * 0.34; ang = r() * 6.2832; y = gauss() * 0.13 * (1 - rr * 2); }
      else {
        rr = 0.1 + Math.pow(r(), 0.85) * 1.12;
        const solto = r() < 0.34 ? 1.25 : 0.36;
        ang = (i % 3) * 2.0944 + Math.log(rr / 0.1) * 2.35 + gauss() * solto;
        y = gauss() * 0.05;
      }
      gal[i * 3] = Math.cos(ang) * rr; gal[i * 3 + 1] = y; gal[i * 3 + 2] = -Math.sin(ang) * rr;
      k[i * 4] = r(); k[i * 4 + 1] = Math.pow(r(), 5) * 1.5 + 0.55; k[i * 4 + 2] = cer.luz[i]; k[i * 4 + 3] = rr;
      const u = rr / 1.3;
      if (u < 0.3) tmp.copy(nuvem).lerp(clara, u / 0.3); else tmp.copy(clara).lerp(prim, Math.min(1, (u - 0.3) * 2.2));
      if (r() < 0.18) tmp.lerp(escura, 0.7);
      if (r() < 0.05) tmp.copy(nuvem);
      cor[i * 3] = tmp.r; cor[i * 3 + 1] = tmp.g; cor[i * 3 + 2] = tmp.b;
    }
    const uM = f.u(0), uGiro = f.u(0), uFala = f.u(0), uOuv = f.u(0);
    const u = { uM, uGiro, uFala, uOuv, uFrio: f.u(prim), uLuz: f.u(nuvem), uClara: f.u(clara) };

    const g = new T.BufferGeometry();
    f.attr(g, "position", gal, 3); f.attr(g, "aB", cer.pos, 3); f.attr(g, "aK", k, 4); f.attr(g, "aC", cor, 3);
    const pontos = f.pontos(g, `
      attribute vec3 aB, aC; attribute vec4 aK;
      uniform float uM, uGiro, uFala, uOuv; uniform vec3 uFrio, uLuz, uClara;
      varying vec3 vC; varying float vA;
      void main(){
        float m = clamp(uM * 1.6 - aK.x * .6, 0., 1.); m = m * m * (3. - 2. * m);
        float voo = m * (1. - m) * 4.;
        // galáxia: gira inteira e faz ondas com o microfone
        float a = uGiro + voo * 1.3; float s = sin(a), co = cos(a);
        vec3 gp = position;
        gp.y += sin(aK.w * 13. - uT * 6.) * uNivel * .09 * smoothstep(.1, .5, aK.w) + sin(uT * .7 + aK.x * 40.) * .008;
        gp.xz *= 1. + uNivel * .06;
        gp = vec3(gp.x * co + gp.z * s, gp.y, gp.z * co - gp.x * s);
        vec3 b = aB * (1. + uNivel * .035 * sin(aK.x * 30. + uT * 5.));
        vec3 pos = mix(gp, b, m) + normalize(aB + .001) * voo * .16;
        float onda = smoothstep(.75, 1., sin(aB.z * 3.2 + aB.y * 2. - uT * 2.6));
        vec3 cb = mix(uFrio * .55, uClara, aK.z * .85);
        cb = mix(cb, uLuz, (onda * .55 + uNivel * .4) * aK.z);
        vC = mix(aC, cb, m);
        float pisca = .72 + .28 * sin(uT * (1. + aK.x * 2.) + aK.x * 60.);
        float anel = exp(-pow((aK.w - fract(uT * .45) * 1.5) * 7., 2.)) * uNivel * uOuv;
        vA = mix(.62 * pisca + anel * 1.2, (.1 + 1.05 * aK.z * aK.z) * (.85 + .15 * pisca) * (1. + uNivel * .5), m) * (1. - .4 * uOff);
        vec4 mv = modelViewMatrix * vec4(pos, 1.);
        // no cérebro, os pontos de trás escurecem para dar volume
        float frente = smoothstep(-.75, .65, (modelViewMatrix * vec4(pos, 0.)).z);
        vA *= mix(1., .1 + 1.05 * frente, m);
        gl_PointSize = max(1.7, mix(.0165, .0195, m) * aK.y * (1. + uNivel * .35) * uPx / -mv.z);
        gl_Position = projectionMatrix * mv;
      }`, u);

    // nuvens de gás ao longo dos braços
    const NG = 84, gp = new Float32Array(NG * 3), gk = new Float32Array(NG * 2);
    for (let i = 0; i < NG; i++) {
      const rr = 0.12 + r() * 1.0, a = (i % 3) * 2.0944 + Math.log(rr / 0.1) * 2.35 + gauss() * 0.3;
      gp[i * 3] = Math.cos(a) * rr; gp[i * 3 + 1] = gauss() * 0.03; gp[i * 3 + 2] = -Math.sin(a) * rr;
      gk[i * 2] = 0.34 + r() * 0.34; gk[i * 2 + 1] = r();
    }
    const gg = new T.BufferGeometry();
    f.attr(gg, "position", gp, 3); f.attr(gg, "aK", gk, 2);
    const gas = f.pontos(gg, `
      attribute vec2 aK; uniform float uM, uGiro; uniform vec3 uFrio, uClara; varying vec3 vC; varying float vA;
      void main(){ float s = sin(uGiro), co = cos(uGiro);
        vec3 q = vec3(position.x * co + position.z * s, position.y, position.z * co - position.x * s) * (1. - uM * .45);
        vC = mix(uFrio, uClara, aK.y * .4); vA = (.052 + uNivel * .03) * (1. - uM * .85);
        vec4 mv = modelViewMatrix * vec4(q, 1.); gl_PointSize = aK.x * uPx / -mv.z; gl_Position = projectionMatrix * mv; }`, u);
    gas.renderOrder = -2;

    // sinapses e impulsos (aparecem com o cérebro)
    const NS = 1500, pares = f.vizinhos(cer.pos, NS, 3, 0.17), nl = pares.length / 2;
    const lp = new Float32Array(nl * 6), lk = new Float32Array(nl * 2);
    for (let i = 0; i < nl; i++) {
      const fase = r();
      for (let e = 0; e < 2; e++) {
        const o = pares[i * 2 + e] * 3;
        lp.set(cer.pos.subarray(o, o + 3), i * 6 + e * 3); lk[i * 2 + e] = fase;
      }
    }
    const gl = new T.BufferGeometry();
    f.attr(gl, "position", lp, 3); f.attr(gl, "aF", lk, 1);
    const linhas = f.linhas(gl, `
      attribute float aF; uniform float uM, uFala; uniform vec3 uFrio, uClara; varying vec3 vC; varying float vA;
      void main(){ float acesa = pow(.5 + .5 * sin(uT * 1.7 + aF * 6.28), 6.);
        vC = mix(uFrio, uClara, acesa); float fr = smoothstep(-.8, .6, (modelViewMatrix * vec4(position, 0.)).z);
        vA = smoothstep(.65, 1., uM) * (.13 + .4 * acesa + uFala * uNivel * .3) * (.2 + .8 * fr);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`, u);
    const NP = 170, pa = new Float32Array(NP * 3), pb = new Float32Array(NP * 3), pk = new Float32Array(NP * 2);
    for (let i = 0; i < NP; i++) {
      const l = Math.floor(r() * nl) * 6;
      pa.set(lp.subarray(l, l + 3), i * 3); pb.set(lp.subarray(l + 3, l + 6), i * 3);
      pk[i * 2] = r(); pk[i * 2 + 1] = 0.6 + r() * 1.2;
    }
    const gi = new T.BufferGeometry();
    f.attr(gi, "position", pa, 3); f.attr(gi, "aB", pb, 3); f.attr(gi, "aK", pk, 2);
    const uPT = f.u(0), uQtd = f.u(0.4);
    const impulsos = f.pontos(gi, `
      attribute vec3 aB; attribute vec2 aK; uniform float uM, uPT, uQtd; uniform vec3 uLuz; varying vec3 vC; varying float vA;
      void main(){ float t = fract(uPT * aK.y + aK.x); vC = uLuz; vA = sin(t * 3.1416) * smoothstep(.65, 1., uM) * step(aK.x, uQtd);
        vec4 mv = modelViewMatrix * vec4(mix(position, aB, t), 1.);
        gl_PointSize = .06 * (1. + uNivel * .7) * uPx / -mv.z; gl_Position = projectionMatrix * mv; }`, Object.assign({ uPT, uQtd }, u));

    const halo = f.halo(1.75, c.escura, 0.5), nucleo = f.halo(0.62, c.clara, 0.7);
    const eixo = new T.Group();
    eixo.add(gas, pontos, linhas, impulsos, nucleo);
    f.raiz.add(halo, eixo); f.cena.add(f.estrelas(420, c.clara, 3));

    let ciclo = 0.02, fechar = 0, giro = 0, rot = 0.5;
    return {
      qualidade(q) { g.setDrawRange(0, Math.floor(N * q)); gg.setDrawRange(0, Math.floor(NG * (q < 0.5 ? 0.4 : q))); },
      quadro(q) {
        const { p, dt } = q;
        ciclo = (ciclo + (dt / CICLO) * (1 - 0.6 * p.ouv)) % 1;
        fechar = f.suave(fechar, p.pen > 0.4 || p.fal > 0.4 ? 1 : 0, q.dtReal, 1.3);
        const e = f.easeInOut, mc = ciclo < 0.4 ? 0 : ciclo < 0.55 ? e((ciclo - 0.4) / 0.15) : ciclo < 0.85 ? 1 : 1 - e((ciclo - 0.85) / 0.15);
        const auto = mc * (1 - p.ouv), m = auto + (1 - auto) * fechar;
        uM.value = m; uFala.value = p.fal; uOuv.value = p.ouv;
        giro += dt * (0.16 + 0.12 * p.ouv + 0.3 * p.pen); uGiro.value = giro;
        rot += dt * (0.22 + 0.4 * p.pen);
        uPT.value += dt * (0.5 + 1.3 * p.pen + p.fal * (0.3 + q.nivel * 1.6));
        uQtd.value = 0.35 + 0.65 * p.pen + p.fal * (0.2 + 0.45 * q.nivel);
        eixo.rotation.x = 0.92 * (1 - m) + 0.16 * m; eixo.rotation.z = -0.2 * (1 - m);
        eixo.rotation.y = rot * m;
        nucleo.material.uniforms.uF.value = (0.5 + q.nivel * 0.5) * (1 - m) + (0.04 + q.nivel * 0.3) * m;
        halo.material.uniforms.uF.value = 0.42 + q.nivel * 0.35;
      },
    };
  },
});
