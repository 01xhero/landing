export const VERT_PLANO = /* glsl */ `
precision highp float;
in vec3 position;
out vec2 vUv;
void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

/** Obturador, revelado y grano. */
export const FRAG_FINAL = /* glsl */ `
precision highp float;
uniform sampler2D tColor, tDatos;
uniform vec2 uRes;
uniform float uObturador, uTiempo, uRevelado, uGrano;
uniform int uMuestras;
uniform vec4 uVelo;            // centro, radio y fuerza de la penumbra tras los textos
in vec2 vUv;
out vec4 oFinal;
float ruido(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
float azar(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * 0.1031);
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
vec3 lee(vec2 p) {
  vec4 c = textureLod(tColor, p, 0.0);
  for (int l = 2; l < 8 && c.a < 0.6; l++) c += textureLod(tColor, p, float(l)) * (1.0 - c.a);
  return c.rgb / max(c.a, 1e-3);
}
void main() {
  vec2 v = texture(tDatos, vUv).xy * uObturador;
  float largo = length(v * uRes);
  vec3 c;
  if (largo > 1.5 && uMuestras > 1) {
    v *= min(1.0, 0.09 * uRes.x / largo);
    float n = ruido(gl_FragCoord.xy + fract(uTiempo) * 61.0) - 0.5;
    vec3 s = vec3(0.0);
    for (int i = 0; i < uMuestras; i++) {
      vec3 t = lee(vUv + v * ((float(i) + 0.5 + n) / float(uMuestras) - 0.5));
      s += t * t;
    }
    c = sqrt(s / float(uMuestras));
  } else c = lee(vUv);

  // Halo suave de las zonas luminosas, tomado de los niveles bajos de la propia imagen.
  vec3 halo = (textureLod(tColor, vUv, 5.0).rgb + textureLod(tColor, vUv, 6.5).rgb) * 0.5;
  c += max(halo - 0.55, 0.0) * 0.30;

  // Revelado: la madera generada viene muy anaranjada; se contiene y se abre la sombra.
  float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
  float naranja = clamp((c.r - c.b) * 1.4, 0.0, 1.0);
  c = mix(c, mix(vec3(l), c, 0.80), naranja);
  c = mix(c, c * c * (3.0 - 2.0 * c), 0.22);
  c += vec3(-0.004, 0.004, 0.012) * (1.0 - smoothstep(0.0, 0.45, l));

  vec2 q = vUv - 0.5;
  c *= 1.0 - dot(q, q) * 0.42;
  if (uVelo.w > 0.0) {
    vec2 e = (vUv - uVelo.xy) * vec2(uRes.x / uRes.y, 1.0) / uVelo.z;
    c *= 1.0 - uVelo.w * exp(-dot(e, e) * 1.6);
  }
  // Grano de película: azar puro, cambia en cada fotograma y se nota menos en las luces.
  vec2 g = gl_FragCoord.xy + fract(uTiempo * 7.13) * vec2(211.0, 97.0);
  c += (azar(g) + azar(g + 17.3) - 1.0) * uGrano * (1.0 - 0.6 * l);
  oFinal = vec4(c * uRevelado, 1.0);
}`;

/** Paso entre dos imágenes que ya coinciden: el final de un vídeo y la primera toma. */
export const FRAG_ENLACE = /* glsl */ `
precision highp float;
uniform sampler2D tA, tB, tDA, tDB;
uniform float uMezcla;
in vec2 vUv;
layout(location = 0) out vec4 oColor;
layout(location = 1) out vec4 oDatos;
void main() {
  vec4 a = textureLod(tA, vUv, 0.0), b = textureLod(tB, vUv, 0.0);
  oColor = sqrt(mix(a * a, b * b, uMezcla));
  oDatos = mix(texture(tDA, vUv), texture(tDB, vUv), uMezcla);
}`;
