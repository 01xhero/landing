/**
 * Dos fotogramas seguidos de la película. Unos mapas pequeños dicen a dónde se mueve cada punto en
 * el siguiente y en el anterior, y a qué distancia está: con ellos se dibuja cualquier momento
 * intermedio, así que por despacio que se avance no hay saltos ni imágenes dobles.
 *
 * Los mapas de dieciséis fotogramas van juntos en un pliego de grises: una columna por fotograma y
 * cinco filas (movimiento x, y al siguiente; x, y al anterior; distancia inversa).
 */
export const FRAG_PELICULA = /* glsl */ `
precision highp float;
uniform sampler2D uA, uB, uMapaA, uMapaB, tRelevo;
uniform vec2 uColumna;            // columna de A y de B en su pliego
uniform vec3 uPliego;             // columnas del pliego y medio punto de un mapa
uniform vec3 uTendencia[4];       // movimiento general: de A al siguiente (x, y) y de B al anterior
uniform vec4 uResto[2];           // mínimo y alcance de lo que se aparta de él
uniform vec4 uCerca;              // mínimo y alcance de la distancia inversa en A y en B
uniform mat3 uVista;              // de la pantalla a la imagen
uniform vec3 uParalaje;           // lo que se aparta la cabeza, y distancia inversa que se queda quieta
uniform float uT, uHueco;         // momento entre A y B, y cuántos fotogramas los separan
uniform vec2 uExposicion;         // lo que se mueve la imagen mientras el obturador está abierto
uniform vec2 uCristal[4];         // esquinas de la ventana por la que se ve la escena siguiente
uniform float uRelevo;
in vec2 vUv;
layout(location = 0) out vec4 oColor;
layout(location = 1) out vec4 oDatos;

float lee(sampler2D m, float columna, float fila, vec2 p) {
  p = clamp(p, uPliego.yz, 1.0 - uPliego.yz);
  return texture(m, vec2((columna + p.x) / uPliego.x, (fila + p.y) / 5.0)).r;
}
vec2 sigue(vec2 p) {
  vec3 h = vec3(p, 1.0);
  return vec2(dot(uTendencia[0], h), dot(uTendencia[1], h)) + uResto[0].xy + uResto[0].zw * vec2(lee(uMapaA, uColumna.x, 0.0, p), lee(uMapaA, uColumna.x, 1.0, p));
}
vec2 viene(vec2 p) {
  vec3 h = vec3(p, 1.0);
  return vec2(dot(uTendencia[2], h), dot(uTendencia[3], h)) + uResto[1].xy + uResto[1].zw * vec2(lee(uMapaB, uColumna.y, 2.0, p), lee(uMapaB, uColumna.y, 3.0, p));
}
float cerca(vec2 p) {
  return mix(uCerca.x + uCerca.y * lee(uMapaA, uColumna.x, 4.0, p), uCerca.z + uCerca.w * lee(uMapaB, uColumna.y, 4.0, p), uT);
}
float dentro(vec2 p) { vec2 d = min(p, 1.0 - p); return smoothstep(-0.002, 0.004, min(d.x, d.y)); }

void main() {
  vec3 h = uVista * vec3(vUv.x, 1.0 - vUv.y, 1.0);
  vec2 q0 = h.xy / h.z, q = q0;
  for (int i = 0; i < 2; i++) q = q0 + uParalaje.xy * (cerca(q) - uParalaje.z);
  vec2 a = q, b = q;
  if (uT > 0.0) for (int i = 0; i < 3; i++) {
    a = q - uT * uHueco * sigue(a);
    b = q - (1.0 - uT) * uHueco * viene(b);
  }
  // Donde los dos fotogramas no dicen lo mismo (algo se descubre), manda el más próximo.
  vec2 va = sigue(a), vb = viene(b);
  float acuerdo = 1.0 - smoothstep(0.004, 0.014, length(va + vb));
  float m = mix(smoothstep(0.38, 0.62, uT), uT, acuerdo);
  float fa = dentro(a) * (1.0 - m) + 1e-4, fb = dentro(b) * m + 1e-4;
  m = uT > 0.0 ? fb / (fa + fb) : 0.0;
  vec3 ca = texture(uA, clamp(a, 0.0, 1.0)).rgb, cb = texture(uB, clamp(b, 0.0, 1.0)).rgb;
  vec3 c = sqrt(mix(ca * ca, cb * cb, m));
  if (uRelevo > 0.0) {
    float d = 1.0;
    for (int i = 0; i < 4; i++) {
      vec2 o = uCristal[i], l = uCristal[(i + 1) % 4] - o;
      d = min(d, dot(q - o, normalize(vec2(-l.y, l.x))));
    }
    c = mix(c, texture(tRelevo, vUv).rgb, smoothstep(0.0, 0.0016, d) * uRelevo);
  }
  oColor = vec4(c, 1.0);
  vec2 v = mix(va, -vb, m) * uExposicion;
  oDatos = vec4(v.x, -v.y, 1.0 / max(cerca(q), 0.02), 1.0);
}`;
