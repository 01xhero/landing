/**
 * Fotografía con relieve. Por cada píxel se sigue el rayo de la cámara hasta que toca la
 * superficie; donde el rayo pasa por detrás de un objeto se usa la capa de fondo.
 */
export const FRAG_RELIEVE = /* glsl */ `
precision highp float;
uniform sampler2D uColor, uFondo, uRelieve;   // uRelieve: 1/z de la foto (r) y de lo que hay detrás (g)
uniform mat3 uGiro, uGiroPrevio;              // de la vista a los ejes de la foto
uniform vec3 uPos, uPosPrevia;
uniform vec2 uTan, uTanPrevia, uLente, uRes;
uniform float uCerca, uTiempo, uViento;
in vec2 vUv;
layout(location = 0) out vec4 oColor;
layout(location = 1) out vec4 oDatos;

vec2 foto(vec2 r, float w) { return 0.5 + 0.5 * uLente * (r * (1.0 - uPos.z * w) + uPos.xy * w); }

/** Relieve sin puentes: donde hay un salto, cada punto es de delante o de detrás, nunca intermedio. */
float cerca(vec2 r, float w) {
  ivec2 t = textureSize(uRelieve, 0);
  vec2 q = foto(r, w) * vec2(t) - 0.5;
  vec2 f = fract(q);
  ivec2 a = clamp(ivec2(floor(q)), ivec2(0), t - 1), b = min(a + 1, t - 1);
  vec4 g = vec4(texelFetch(uRelieve, a, 0).r, texelFetch(uRelieve, ivec2(b.x, a.y), 0).r, texelFetch(uRelieve, ivec2(a.x, b.y), 0).r, texelFetch(uRelieve, b, 0).r);
  vec4 p = vec4((1.0 - f.x) * (1.0 - f.y), f.x * (1.0 - f.y), (1.0 - f.x) * f.y, f.x * f.y);
  float hi = max(max(g.x, g.y), max(g.z, g.w)), lo = min(min(g.x, g.y), min(g.z, g.w));
  if (hi - lo > 0.014 + 0.07 * hi) {
    // El contorno pasa entre los cuatro vecinos en línea recta, sin escalones.
    vec4 k = step(vec4(0.5 * (hi + lo)), g);
    p *= dot(p, k) > 0.5 ? k : 1.0 - k;
    p /= max(p.x + p.y + p.z + p.w, 1e-5);
  }
  return dot(p, g);
}

/** Más allá del borde de la foto vuelve un poco sobre sus pasos. */
vec2 orilla(vec2 v) { return mix(mix(v, 0.10 * (1.0 - exp(v / 0.10)), step(v, vec2(0.0))), 1.0 - 0.10 * (1.0 - exp((1.0 - v) / 0.10)), step(1.0, v)); }

void main() {
  vec3 d = uGiro * vec3((vUv.x * 2.0 - 1.0) * uTan.x, (1.0 - vUv.y * 2.0) * uTan.y, 1.0);
  vec2 r = d.xy / d.z;
  vec2 lejos = foto(r, 0.0);
  float largo = length((foto(r, uCerca) - lejos) * uRes);
  int n = int(clamp(largo / 5.0, 4.0, 48.0));
  float paso = uCerca / float(n), a = uCerca, b = uCerca;
  for (int i = 1; i <= n; i++) {
    b = uCerca - paso * float(i);
    if (textureLod(uRelieve, foto(r, b), 0.0).r >= b) break;
    a = b;
  }
  for (int i = 0; i < 7; i++) {
    float m = 0.5 * (a + b);
    if (cerca(r, m) >= m) b = m; else a = m;
  }
  float w = b;
  // Escala con la que se ve la foto en este punto: sirve para elegir nitidez sin costuras en los bordes.
  vec2 dx = dFdx(lejos) * (1.0 - uPos.z * w), dy = dFdy(lejos) * (1.0 - uPos.z * w);
  vec3 c;
  if (cerca(r, b) - b > 0.010 + 0.05 * b) {
    // El rayo entra por el costado de un objeto: lo que se ve es el fondo.
    w = min(cerca(r, a), a);
    for (int i = 0; i < 5; i++) w = mix(w, textureLod(uRelieve, foto(r, w), 0.0).g, 0.7);
    c = textureGrad(uFondo, orilla(foto(r, w)), dx, dy).rgb;
  } else {
    vec2 uv = orilla(foto(r, w));
    c = textureGrad(uColor, uv, dx, dy).rgb;
    float verde = smoothstep(0.02, 0.12, c.g - max(c.r, c.b) * 0.97) * uViento * smoothstep(0.75, 0.30, w);
    if (verde > 0.0) {
      vec2 o = vec2(sin(uTiempo * 0.8 + uv.y * 26.0 + uv.x * 11.0), 0.45 * sin(uTiempo * 1.15 + uv.x * 23.0));
      c = mix(c, textureGrad(uColor, uv + o * 0.0014 * verde, dx, dy).rgb, verde);
    }
  }
  // Velocidad: dónde estaba este mismo punto en el fotograma anterior.
  float z = 1.0 / max(w, 1e-3);
  vec3 X = vec3(r * (z - uPos.z), z - uPos.z);
  vec3 Y = (X + uPos - uPosPrevia) * uGiroPrevio;
  vec2 antes = vec2(Y.x / uTanPrevia.x, -Y.y / uTanPrevia.y) / max(Y.z, 1e-3);
  oColor = vec4(c, 1.0);
  oDatos = vec4(clamp((vUv * 2.0 - 1.0 - antes) * 0.5, -0.25, 0.25), z, 1.0);
}`;
