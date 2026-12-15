/** Dónde deja la tubería cada fichero dentro de `collacion-publico`. */
export const RUTAS = {
  'estado.json': 'estado.json',
  'ciudad.json': 'oro/ciudad.json',
  'barrios.json': 'oro/barrios.json',
  'meta.json': 'oro/meta.json',
} as const;

export type Fichero = keyof typeof RUTAS;
