/* Leitura óptica (OMR) da Folha de Resposta — sem bibliotecas externas (Canvas + JS puro).
 *
 * 1) Binariza a imagem com limiar adaptativo (média local, resiste a sombra e luz desigual);
 * 2) acha as 4 marcas fiduciais (quadrados pretos de 4,5 mm nos cantos da grade de 100 questões);
 * 3) calcula a homografia grade(mm) -> foto (corrige perspectiva e inclinação);
 * 4) mede o preenchimento de cada bolinha (A-E) das questões da prova e classifica
 *    marcada / em dúvida / vazia, normalizando pelo preto das marcas e pelo branco das bolinhas vazias.
 *
 * Geometria medida na folha impressa (provas/_estilo_impressao.html: .fr-grade-moldura com 184 mm fixos),
 * em mm, com origem no CENTRO da marca superior esquerda. Se o CSS da grade mudar, meça de novo.
 */
(function (global) {
    'use strict';

    var G = {
        largura: 179.502, altura: 112.694,      // distância entre os centros das marcas
        marca: 4.5,                              // lado da marca fiducial
        x0: 14.585, passoBloco: 34.719, passoAlt: 4.56,
        y0: 10.584, passoLinha: 4.5476, passoFileira: 54.595,
        bolha: 3.3
    };
    var LETRAS = 'ABCDE';

    function centroBolha(n, alt) {
        var i = n - 1, fileira = Math.floor(i / 50), bloco = Math.floor((i % 50) / 10), linha = i % 10;
        return [G.x0 + bloco * G.passoBloco + alt * G.passoAlt, G.y0 + fileira * G.passoFileira + linha * G.passoLinha];
    }

    /* ---------- imagem ---------- */
    function cinza(imageData) {
        // Mínimo dos canais: caneta azul (R e G baixos) fica tão escura quanto a preta; papel branco segue claro.
        var d = imageData.data, n = imageData.width * imageData.height, g = new Uint8ClampedArray(n);
        for (var i = 0, j = 0; i < n; i++, j += 4) {
            var r = d[j], gg = d[j + 1], b = d[j + 2];
            g[i] = r < gg ? (r < b ? r : b) : (gg < b ? gg : b);
        }
        return g;
    }

    function integral(g, w, h) {
        var I = new Float64Array((w + 1) * (h + 1));
        for (var y = 1; y <= h; y++) {
            var soma = 0, o = y * (w + 1), oa = (y - 1) * (w + 1), og = (y - 1) * w;
            for (var x = 1; x <= w; x++) { soma += g[og + x - 1]; I[o + x] = I[oa + x] + soma; }
        }
        return I;
    }

    function binarizar(g, w, h) {
        // Bradley-Roth: escuro se o pixel estiver 22% abaixo da média da janela vizinha.
        var I = integral(g, w, h), s = Math.max(15, Math.round(Math.max(w, h) / 28)) | 1, r = s >> 1;
        var bin = new Uint8Array(w * h);
        for (var y = 0; y < h; y++) {
            var y1 = Math.max(0, y - r), y2 = Math.min(h - 1, y + r);
            for (var x = 0; x < w; x++) {
                var x1 = Math.max(0, x - r), x2 = Math.min(w - 1, x + r);
                var area = (x2 - x1 + 1) * (y2 - y1 + 1);
                var soma = I[(y2 + 1) * (w + 1) + x2 + 1] - I[y1 * (w + 1) + x2 + 1] - I[(y2 + 1) * (w + 1) + x1] + I[y1 * (w + 1) + x1];
                if (g[y * w + x] * area < soma * 0.78 && g[y * w + x] < 170) bin[y * w + x] = 1;
            }
        }
        return bin;
    }

    /* ---------- componentes conexos -> candidatas a marca fiducial ---------- */
    function candidatas(bin, w, h) {
        var rot = new Int32Array(w * h), pilha = new Int32Array(w * h), lista = [], id = 0;
        var minLado = Math.max(5, Math.min(w, h) / 160), maxLado = Math.min(w, h) / 9;
        for (var p = 0; p < w * h; p++) {
            if (!bin[p] || rot[p]) continue;
            id++;
            var topo = 0, area = 0, sx = 0, sy = 0, xmin = w, xmax = 0, ymin = h, ymax = 0;
            pilha[topo++] = p; rot[p] = id;
            while (topo) {
                var q = pilha[--topo], qx = q % w, qy = (q - qx) / w;
                area++; sx += qx; sy += qy;
                if (qx < xmin) xmin = qx; if (qx > xmax) xmax = qx; if (qy < ymin) ymin = qy; if (qy > ymax) ymax = qy;
                if (qx > 0 && bin[q - 1] && !rot[q - 1]) { rot[q - 1] = id; pilha[topo++] = q - 1; }
                if (qx < w - 1 && bin[q + 1] && !rot[q + 1]) { rot[q + 1] = id; pilha[topo++] = q + 1; }
                if (qy > 0 && bin[q - w] && !rot[q - w]) { rot[q - w] = id; pilha[topo++] = q - w; }
                if (qy < h - 1 && bin[q + w] && !rot[q + w]) { rot[q + w] = id; pilha[topo++] = q + w; }
            }
            var bw = xmax - xmin + 1, bh = ymax - ymin + 1;
            if (bw < minLado || bh < minLado || bw > maxLado || bh > maxLado) continue;
            var asp = bw / bh, preench = area / (bw * bh);
            if (asp < 0.5 || asp > 2 || preench < 0.55) continue;
            // Sólida: o miolo (disco de 30% do lado) é todo escuro. Letras em negrito e o QR Code falham aqui.
            var cx = sx / area, cy = sy / area, lado = Math.sqrt(area), rr = lado * 0.3, cheios = 0, amostras = 0;
            for (var oy = -2; oy <= 2; oy++) for (var ox = -2; ox <= 2; ox++) {
                if (ox * ox + oy * oy > 4) continue;
                var px = Math.round(cx + ox * rr / 2), py = Math.round(cy + oy * rr / 2);
                amostras++; if (px >= 0 && py >= 0 && px < w && py < h && rot[py * w + px] === id) cheios++;
            }
            if (cheios < amostras * 0.9) continue;
            lista.push({ x: cx, y: cy, area: area, lado: lado, preench: preench });
        }
        return lista;
    }

    /* ---------- homografia (4 pontos) ---------- */
    function resolver(A, b) {
        var n = b.length, i, j, k;
        for (i = 0; i < n; i++) {
            var piv = i;
            for (j = i + 1; j < n; j++) if (Math.abs(A[j][i]) > Math.abs(A[piv][i])) piv = j;
            if (Math.abs(A[piv][i]) < 1e-12) return null;
            var t = A[i]; A[i] = A[piv]; A[piv] = t; t = b[i]; b[i] = b[piv]; b[piv] = t;
            for (j = i + 1; j < n; j++) {
                var f = A[j][i] / A[i][i];
                for (k = i; k < n; k++) A[j][k] -= f * A[i][k];
                b[j] -= f * b[i];
            }
        }
        var x = new Array(n);
        for (i = n - 1; i >= 0; i--) {
            var s = b[i];
            for (k = i + 1; k < n; k++) s -= A[i][k] * x[k];
            x[i] = s / A[i][i];
        }
        return x;
    }

    function homografia(de, para) {
        var A = [], b = [];
        for (var i = 0; i < 4; i++) {
            var X = de[i][0], Y = de[i][1], u = para[i][0], v = para[i][1];
            A.push([X, Y, 1, 0, 0, 0, -u * X, -u * Y]); b.push(u);
            A.push([0, 0, 0, X, Y, 1, -v * X, -v * Y]); b.push(v);
        }
        var h = resolver(A, b);
        return h ? h.concat([1]) : null;
    }

    function aplicar(H, x, y) {
        var d = H[6] * x + H[7] * y + H[8];
        return [(H[0] * x + H[1] * y + H[2]) / d, (H[3] * x + H[4] * y + H[5]) / d];
    }

    var CANTOS_MM = [[0, 0], [G.largura, 0], [0, G.altura], [G.largura, G.altura]];   // tl, tr, bl, br
    var PARA_DENTRO = [[1, 1], [-1, 1], [1, -1], [-1, -1]];

    /* Pior contraste entre o miolo de cada marca e o papel logo ao lado, para dentro da grade
       (faixa branca da moldura): baixo = a combinação não é a das marcas. */
    function contrasteMarcas(g, w, h, H) {
        var pior = 255;
        for (var i = 0; i < 4; i++) {
            var c = CANTOS_MM[i], s = PARA_DENTRO[i];
            var miolo = mediaCirculo(g, w, h, H, c[0], c[1], G.marca * 0.25);
            var papel = (mediaCirculo(g, w, h, H, c[0] + s[0] * 3.6, c[1], 0.6) +
                         mediaCirculo(g, w, h, H, c[0], c[1] + s[1] * 3.4, 0.6) +
                         mediaCirculo(g, w, h, H, c[0] + s[0] * 2.9, c[1] + s[1] * 2.9, 0.6)) / 3;
            pior = Math.min(pior, papel - miolo);
        }
        return pior;
    }

    function cruzado(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }

    /* Escolhe as 4 marcas: para cada canto, as candidatas mais "extremas"; testa as combinações e fica com a
       maior grade coerente (convexa, proporção 179,5 x 112,7 mm, marcas do tamanho esperado). */
    function escolherMarcas(lista, g, w, h, dica) {
        if (lista.length < 4) return null;
        var conjuntos = [];
        if (dica) {
            // Modo câmera: para cada canto do guia, as 5 candidatas mais próximas (ordem dos cantos já conhecida)
            var perto = dica.map(function (alvo) {
                return lista.slice().sort(function (a, b) {
                    return Math.hypot(a.x - alvo[0], a.y - alvo[1]) - Math.hypot(b.x - alvo[0], b.y - alvo[1]);
                }).slice(0, 5);
            });
            perto[0].forEach(function (a) { perto[1].forEach(function (b) { perto[2].forEach(function (c) { perto[3].forEach(function (d) {
                conjuntos.push([a, b, c, d]);
            }); }); }); });
        } else {
            // Foto livre: as marcas são os maiores quadrados sólidos da folha (bolinhas cheias têm ~65% do lado)
            var ord = lista.slice().sort(function (a, b) { return b.lado - a.lado; });
            var ref = ord[3].lado;
            ord = ord.filter(function (c) { return c.lado >= ref * 0.72; }).slice(0, 14);
            for (var i1 = 0; i1 < ord.length; i1++) for (var i2 = i1 + 1; i2 < ord.length; i2++)
                for (var i3 = i2 + 1; i3 < ord.length; i3++) for (var i4 = i3 + 1; i4 < ord.length; i4++) {
                    // cantos pela geometria: tl = menor x+y, br = maior x+y; tr/bl pelo x-y
                    var q = [ord[i1], ord[i2], ord[i3], ord[i4]].sort(function (a, b) { return (a.x + a.y) - (b.x + b.y); });
                    var meio = [q[1], q[2]].sort(function (a, b) { return (b.x - b.y) - (a.x - a.y); });
                    conjuntos.push([q[0], meio[0], meio[1], q[3]]);
                }
        }
        var melhor = null;
        conjuntos.forEach(function (cj) {
            var a = cj[0], b = cj[1], c = cj[2], d = cj[3];
            var pts = [[a.x, a.y], [b.x, b.y], [c.x, c.y], [d.x, d.y]];
            // convexo, na ordem tl -> tr -> br -> bl
            var anel = [pts[0], pts[1], pts[3], pts[2]], sinal = 0, ok = true;
            for (var i = 0; i < 4 && ok; i++) {
                var z = cruzado(anel[i], anel[(i + 1) % 4], anel[(i + 2) % 4]);
                if (Math.abs(z) < 1) ok = false; else if (!sinal) sinal = Math.sign(z); else if (Math.sign(z) !== sinal) ok = false;
            }
            if (!ok || sinal < 0) return;
            var topo = Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]);
            var base = Math.hypot(pts[3][0] - pts[2][0], pts[3][1] - pts[2][1]);
            var esq = Math.hypot(pts[2][0] - pts[0][0], pts[2][1] - pts[0][1]);
            var dir = Math.hypot(pts[3][0] - pts[1][0], pts[3][1] - pts[1][1]);
            if (topo / base > 1.6 || base / topo > 1.6 || esq / dir > 1.6 || dir / esq > 1.6) return;
            var prop = ((topo + base) / 2) / ((esq + dir) / 2), esperado = G.largura / G.altura;
            if (prop < esperado * 0.72 || prop > esperado * 1.38) return;
            // tamanho das marcas coerente com a escala da grade
            var mmPx = ((topo + base) / 2) / G.largura, ladoEsp = G.marca * mmPx;
            var lados = [a.lado, b.lado, c.lado, d.lado];
            for (var k = 0; k < 4; k++) if (lados[k] < ladoEsp * 0.55 || lados[k] > ladoEsp * 1.7) return;
            var H = homografia(CANTOS_MM, pts);
            if (!H) return;
            var contraste = contrasteMarcas(g, w, h, H);
            if (contraste < 45) return;
            var area = Math.abs(cruzado(pts[0], pts[1], pts[3])) / 2 + Math.abs(cruzado(pts[0], pts[3], pts[2])) / 2;
            var nota = contraste * Math.sqrt(area);
            if (!melhor || nota > melhor.nota) melhor = { nota: nota, pts: pts, mmPx: mmPx, H: H };
        });
        return melhor;
    }

    /* ---------- amostragem ---------- */
    function valorEm(g, w, h, x, y) {
        var xi = Math.floor(x), yi = Math.floor(y);
        if (xi < 0 || yi < 0 || xi >= w - 1 || yi >= h - 1) return 255;
        var fx = x - xi, fy = y - yi, o = yi * w + xi;
        return g[o] * (1 - fx) * (1 - fy) + g[o + 1] * fx * (1 - fy) + g[o + w] * (1 - fx) * fy + g[o + w + 1] * fx * fy;
    }

    function mediaCirculo(g, w, h, H, cx, cy, raio) {
        var soma = 0, n = 0, passo = raio / 3;
        for (var dy = -raio; dy <= raio + 1e-9; dy += passo) {
            for (var dx = -raio; dx <= raio + 1e-9; dx += passo) {
                if (dx * dx + dy * dy > raio * raio) continue;
                var p = aplicar(H, cx + dx, cy + dy);
                soma += valorEm(g, w, h, p[0], p[1]); n++;
            }
        }
        return soma / n;
    }

    function percentil(v, p) {
        var o = v.slice().sort(function (a, b) { return a - b; });
        return o[Math.min(o.length - 1, Math.max(0, Math.round((o.length - 1) * p)))];
    }

    /* ---------- API ---------- */
    /**
     * ler(imageData, opcoes) -> resultado
     *   opcoes.total: nº de questões da prova (1..100); opcoes.alternativas: [nº de alternativas por questão]
     *   opcoes.dica: 4 pontos [x,y] esperados das marcas (tl,tr,bl,br) no modo câmera (opcional)
     *   opcoes.soMarcas: true = só localiza as marcas (pré-visualização ao vivo, rápido)
     */
    function ler(imageData, opcoes) {
        opcoes = opcoes || {};
        var w = imageData.width, h = imageData.height, g = cinza(imageData);
        var bin = binarizar(g, w, h);
        var marcas = escolherMarcas(candidatas(bin, w, h), g, w, h, opcoes.dica);
        if (!marcas) return { ok: false, erro: 'marcas' };
        var H = marcas.H;
        if (opcoes.soMarcas) return { ok: true, marcas: marcas.pts, mmPx: marcas.mmPx };

        var total = Math.max(1, Math.min(100, opcoes.total || 100));
        // Preto de referência: miolo das 4 marcas
        var preto = CANTOS_MM.map(function (c) { return mediaCirculo(g, w, h, H, c[0], c[1], G.marca * 0.28); })
            .reduce(function (a, b) { return a + b; }, 0) / 4;
        var raio = G.bolha * 0.30, brutos = [], todos = [];
        // Mede as 100 linhas: as que passam do total da prova ficam vazias e dão o melhor branco de referência
        for (var n = 1; n <= 100; n++) {
            var linha = [];
            for (var a = 0; a < 5; a++) {
                var c = centroBolha(n, a), v = mediaCirculo(g, w, h, H, c[0], c[1], raio);
                linha.push(v); todos.push(v);
            }
            brutos.push(linha);
        }
        // Branco de referência: bolinhas vazias são a maioria (no máximo 1-2 marcadas por linha)
        var branco = Math.max(percentil(todos, 0.75), preto + 40);
        var faixa = branco - preto;
        var questoes = brutos.slice(0, total).map(function (linha, i) {
            var nAlt = (opcoes.alternativas && opcoes.alternativas[i]) || 5;
            var notas = linha.map(function (v) { return Math.max(0, Math.min(1, (branco - v) / faixa)); });
            var marcadas = [], duvida = false;
            notas.forEach(function (s, k) {
                if (s >= 0.42) marcadas.push(k);
                else if (s >= 0.24) duvida = true;
            });
            // Só uma bolinha "fraca" e as outras limpas: conta como marcada, mas pede conferência
            if (!marcadas.length && duvida) {
                var max = Math.max.apply(null, notas), idx = notas.indexOf(max);
                var outras = notas.filter(function (s, k) { return k !== idx; });
                if (Math.max.apply(null, outras) < 0.15) marcadas.push(idx);
            }
            if (marcadas.some(function (k) { return k >= nAlt; })) duvida = true;   // marcou letra que não existe
            return { n: i + 1, marcadas: marcadas, letras: marcadas.map(function (k) { return LETRAS[k]; }).join(''),
                     notas: notas.map(function (s) { return Math.round(s * 100) / 100; }), duvida: duvida };
        });
        return { ok: true, marcas: marcas.pts, H: H, mmPx: marcas.mmPx, questoes: questoes,
                 contraste: Math.round(faixa) };
    }

    /* Desenha o resultado sobre a foto (conferência visual): círculo em cada bolinha lida. */
    function desenhar(ctx, resultado, cores) {
        if (!resultado || !resultado.ok || !resultado.H) return;
        var H = resultado.H, mm = resultado.mmPx;
        ctx.lineWidth = Math.max(2, mm * 0.45);
        resultado.marcas.forEach(function (p) {
            ctx.strokeStyle = '#22c55e'; ctx.beginPath(); ctx.arc(p[0], p[1], G.marca * mm * 0.9, 0, 7); ctx.stroke();
        });
        resultado.questoes.forEach(function (q) {
            var cor = (cores && cores[q.n]) || null;
            for (var a = 0; a < 5; a++) {
                var c = centroBolha(q.n, a), p = aplicar(H, c[0], c[1]);
                var marcada = q.marcadas.indexOf(a) >= 0;
                if (!marcada && !(cor && cor.gabarito === a)) continue;
                ctx.strokeStyle = marcada ? (cor ? cor.marcada : '#2563eb') : '#16a34a';
                ctx.setLineDash(marcada ? [] : [mm * 0.6, mm * 0.5]);
                ctx.beginPath(); ctx.arc(p[0], p[1], G.bolha * mm * 0.75, 0, 7); ctx.stroke();
            }
        });
        ctx.setLineDash([]);
    }

    global.LeitorOMR = { ler: ler, desenhar: desenhar, geometria: G, centroBolha: centroBolha, aplicar: aplicar };
})(window);
