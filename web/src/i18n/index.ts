import { en } from './en.ts';
import { es, type Textos } from './es.ts';

/** Manda la URL: las páginas de `/en` llevan `<html lang="en">`. Nunca se mira el idioma del navegador. Sin documento (pruebas), español. */
export const t: Textos = globalThis.document?.documentElement.lang === 'en' ? en : es;
