"""Validación independiente de la web nueva: ejecuta de verdad el JavaScript
de «La palabra del día» y del botón de compartir con Node y un DOM mínimo de
mentira, y genera la web con datos maliciosos y con casos límite.

Sin red. Si no hay Node instalado, las pruebas de JavaScript se saltan.
"""

import json
import os
import re
import shutil
import subprocess
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from unittest import mock

import web
import web_palabra

AHORA = datetime(2026, 12, 21, 8, 30, tzinfo=timezone.utc)
NODE = shutil.which("node")

# DOM de mentira: solo lo que usan JS_PALABRA y JS_COMUN.
SIMULADOR = r"""
const {js, comun, casos} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const FechaReal = Date;
function nodo(){
  const clases = new Set(), oyentes = {}, atributos = {};
  return {textContent:'', children:[], atributos, style:{setProperty(){}},
    hasAttribute:k=>k in atributos,
    set className(v){clases.clear(); v.split(' ').filter(Boolean).forEach(c=>clases.add(c));},
    get className(){return [...clases].join(' ');},
    classList:{add:c=>clases.add(c), remove:(...c)=>c.forEach(x=>clases.delete(x)), contains:c=>clases.has(c)},
    setAttribute:(k,v)=>{atributos[k]=v;}, getAttribute:k=>atributos[k],
    addEventListener:(t,f)=>{oyentes[t]=f;}, lanzar:(t,ev)=>oyentes[t]&&oyentes[t](ev)};
}
// Una visita a la página: carga el script en un día concreto y pulsa teclas.
function visita(almacen, paso, palabras){
  const ids = {'datos-palabra':nodo()}, documento = nodo();
  ids['datos-palabra'].textContent = JSON.stringify(palabras);
  const filas = Array.from({length:6}, ()=>{const f=nodo(); f.children=Array.from({length:5}, nodo); return f;});
  const teclas = [...'qwertyuiopasdfghjklñzxcvbnm', 'Enter', 'Backspace'].map(k=>{
    const t=nodo(); t.setAttribute('data-tecla',k); return t;});
  documento.getElementById = id => ids[id] || (ids[id] = nodo());
  documento.querySelectorAll = s => s.startsWith('#tablero') ? filas : teclas;
  const [a,m,d] = paso.dia;
  class Fecha extends FechaReal { constructor(...x){ if(x.length){super(...x);}else{super(a,m-1,d,12);} } }
  const local = {getItem:k=>k in almacen?almacen[k]:null, setItem:(k,v)=>{almacen[k]=String(v);}};
  let compartido = null;
  const ventana = {radarCompartir:(_,t)=>{compartido=t;}};
  new Function('document','localStorage','Date','window',js)(documento,local,Fecha,ventana);
  for (const k of paso.teclas || []) {
    if (paso.pantalla) { teclas.find(t=>t.getAttribute('data-tecla')===k).lanzar('click'); }
    else { documento.lanzar('keydown',{key:k, target:{}, preventDefault(){}}); }
  }
  ids['compartir-palabra'].lanzar('click');
  return {filas:filas.map(f=>f.children.map(c=>c.className.replace('letra','').trim())),
    letras:filas.map(f=>f.children.map(c=>c.textContent).join('')),
    aviso:ids['aviso-palabra'].textContent, compartido,
    marcas:['jugadas','ganadas','racha'].map(k=>ids['p-'+k].textContent)};
}
const salida = {visitas: casos.map(c=>{const almacen={...c.almacen};
  return c.pasos.map(p=>{try{return visita(almacen,p,c.palabras);}catch(e){return {error:String(e)};}});})};
// Compartir pulsado dos veces seguidas (con setTimeout manual).
(async()=>{
  const pendientes=[], ventana={addEventListener(){}}, boton=nodo(); boton.textContent='Compartir';
  const documento=nodo(); documento.documentElement=nodo();
  documento.getElementById=()=>null; documento.querySelector=()=>null; documento.querySelectorAll=()=>[];
  new Function('document','window','navigator','setTimeout','setInterval','localStorage',comun)(
    documento, ventana, {clipboard:{writeText:()=>Promise.resolve()}}, f=>pendientes.push(f), ()=>0, {});
  for(let i=0;i<2;i++){ventana.radarCompartir({},'x',boton); await new Promise(r=>setImmediate(r));}
  pendientes.forEach(f=>f()); salida.boton=boton.textContent;
  process.stdout.write(JSON.stringify(salida));
})();
"""


def simular(*casos):
    """Ejecuta los casos en un solo proceso de Node y devuelve lo que se ve."""
    entrada = {"js": web_palabra.JS_PALABRA, "comun": web.JS_COMUN, "casos": casos}
    proceso = subprocess.run([NODE, "-e", SIMULADOR], input=json.dumps(entrada),
                             capture_output=True, encoding="utf-8", timeout=20)
    if proceso.returncode:
        raise AssertionError(proceso.stderr)
    return json.loads(proceso.stdout)


def teclear(*palabras):
    return [t for palabra in palabras for t in (*palabra, "Enter")]


def caso(palabra, *pasos, almacen=None):
    """Con una sola palabra en la lista, la solución es siempre esa."""
    return {"palabras": [palabra], "almacen": almacen or {}, "pasos": list(pasos)}


def dia(numero, teclas=(), **extra):
    return {"dia": [2026, 3, numero], "teclas": list(teclas), **extra}


def esperado(intento, solucion):
    """Evaluación escrita aparte, contando las letras que quedan libres."""
    libres = Counter(s for i, s in zip(intento, solucion) if i != s)
    resultado = []
    for i, s in zip(intento, solucion):
        if i == s:
            resultado.append("bien")
        elif libres[i] > 0:
            libres[i] -= 1
            resultado.append("cerca")
        else:
            resultado.append("nada")
    return resultado


@unittest.skipUnless(NODE, "hace falta Node para ejecutar el JavaScript")
class TestPalabraEnNode(unittest.TestCase):
    def test_letras_repetidas_y_enie(self):
        parejas = [("perro", "error"), ("error", "perro"), ("llama", "malla"), ("ananá", "nadar"),
                   ("sueño", "señor"), ("eeeee", "gente"), ("tente", "gente"), ("casas", "salsa")]
        visitas = simular(*(caso(s, dia(1, teclear(i))) for i, s in parejas))["visitas"]
        for (intento, solucion), (vista,) in zip(parejas, visitas):
            with self.subTest(intento=intento, solucion=solucion):
                self.assertEqual(vista["filas"][0],
                                 esperado(intento.replace("á", "a"), solucion))

    def test_teclado_fisico_y_en_pantalla(self):
        fisico, pantalla = simular(
            caso("raton", dia(1, ["R", "Á", "1", "F5", "Tab", "t", "x", "Backspace", "ó", "n", "z", "Enter"])),
            caso("señor", dia(1, teclear("señor"), pantalla=True)))["visitas"]
        self.assertEqual(fisico[0]["letras"][0], "raton")
        self.assertIn("Muy bien", fisico[0]["aviso"])
        self.assertIn("Muy bien", pantalla[0]["aviso"])

    def test_repetidas_y_cortas_no_gastan_intento(self):
        ((vista,),) = simular(caso("gente", dia(1, teclear("perro", "gen") + ["Backspace"] * 3
                                                 + teclear("perro"))))["visitas"]
        self.assertEqual(vista["filas"][1], ["puesta"] * 5)
        self.assertIn("ya la has probado", vista["aviso"])

    def test_recargar_no_cuenta_dos_veces_y_perder_corta_la_racha(self):
        fallos = teclear("aaaaa", "bbbbb", "ccccc", "ddddd", "fffff", "hhhhh")
        ((uno, otra_vez, dos, pierde),) = simular(caso(
            "gente", dia(1, teclear("gente")), dia(1, teclear("perro")),
            dia(2, teclear("perro", "gente")), dia(3, fallos)))["visitas"]
        self.assertEqual(uno["marcas"], [1, 1, 1])
        self.assertEqual(otra_vez["marcas"], [1, 1, 1])
        self.assertEqual(otra_vez["letras"][1], "")
        self.assertEqual(dos["marcas"], [2, 2, 2])
        self.assertTrue(dos["compartido"].startswith("La palabra del día 2/6\n"))
        self.assertEqual(pierde["marcas"], [3, 2, 0])
        self.assertIn("X/6", pierde["compartido"])

    def test_la_racha_caducada_no_se_ensena_como_vigente(self):
        """Tras saltarse días, la racha ya está rota aunque aún no se juegue."""
        ((_, _, vuelve),) = simular(caso("gente", dia(1, teclear("gente")),
                                         dia(2, teclear("gente")), dia(9)))["visitas"]
        self.assertEqual(vuelve["marcas"], [2, 2, 0])

    def test_anadir_palabras_al_final_no_cambia_la_de_hoy(self):
        def solucion(palabras):
            # Una fecha posterior al estreno del juego (23/12/2026).
            paso = dict(dia(1, teclear("aaaaa", "bbbbb", "ccccc", "ddddd", "fffff", "hhhhh")),
                        dia=[2027, 1, 5])
            ((vista,),) = simular({"palabras": palabras, "almacen": {}, "pasos": [paso]})["visitas"]
            return vista["aviso"]
        lista = web_palabra.cargar_palabras()
        self.assertIn("La palabra era", solucion(lista))
        self.assertEqual(solucion(lista), solucion(lista + ["nueva", "otras"]))

    def test_marcas_guardadas_como_lista_no_impiden_guardar(self):
        ((_, vuelve),) = simular(caso("gente", dia(1, teclear("gente")), dia(2),
                                      almacen={"radar-palabra-marcas": "[]"}))["visitas"]
        self.assertEqual(vuelve["marcas"], [1, 1, 1])

    def test_estado_guardado_corrupto(self):
        hoy = (datetime(2026, 3, 1) - datetime(1970, 1, 1)).days
        basura = ["", "{", "null", "3", '"x"', "[]", '{"dia":%d}' % hoy,
                  '{"dia":%d,"intentos":[1,null,"abc","<b>xx","PERRO",{}]}' % hoy,
                  '{"jugadas":"x","racha":null,"ultima":{}}']
        casos = [caso("gente", dia(1, teclear("gente")),
                      almacen={"radar-palabra": b, "radar-palabra-marcas": b}) for b in basura]
        for texto, (vista,) in zip(basura, simular(*casos)["visitas"]):
            with self.subTest(guardado=texto):
                self.assertNotIn("error", vista)
                self.assertEqual(vista["letras"][0], "gente")
                self.assertEqual(vista["marcas"], [1, 1, 1])

    def test_compartir_dos_veces_seguidas_recupera_el_texto(self):
        """El segundo clic no debe guardar «✓ Copiado» como texto original."""
        self.assertEqual(simular()["boton"], "Compartir")


class Revisor(HTMLParser):
    """Apunta ids repetidos, manejadores on…, y enlaces que no sean http(s)."""

    def __init__(self):
        super().__init__()
        self.ids, self.malos = Counter(), []

    def handle_starttag(self, etiqueta, atributos):
        for nombre, valor in atributos:
            if nombre == "id":
                self.ids[valor] += 1
            if nombre.startswith("on"):
                self.malos.append((etiqueta, nombre))
            if nombre in ("href", "src") and re.match(r"\s*(javascript|data:text)", valor or "", re.I):
                self.malos.append((etiqueta, valor))
            if etiqueta == "script" and nombre == "src":
                self.malos.append((etiqueta, valor))


class TestPaginasHostiles(unittest.TestCase):
    def test_ids_unicos_y_solo_nuestros_scripts(self):
        malo = "\"><img src=x onerror=alert(1)></script><!--<script>alert(1)</script>' onclick=x"
        codificado = "&lt;script&gt;alert(1)&lt;/script&gt;"
        noticias = [
            {"titulo": t, "enlace": e, "fuente": malo, "descripcion": codificado, "imagen": i,
             "fecha": AHORA.timestamp()}
            for t in (malo, codificado, None, "X" * 1500)
            for e, i in (("javascript:alert(1)", "data:text/html,x"), (None, None),
                         ('https://x.es/"onclick="x', "https://x.es/f.jpg"), ("https://x.es/1", None))]
        secciones = [{"id": malo, "titulo": malo, "texto": malo + '<a href="javascript:x">y</a>',
                      "encuestas": [{"pregunta": malo, "opciones": [malo, "b"], "correcta": 0}]}]
        registro = {"noticias": [{"titulo": n["titulo"], "fuente": malo, "categoria": malo,
                                  "clave_enlace": n["enlace"],
                                  "visto": (AHORA - timedelta(days=k)).isoformat()}
                                 for k, n in enumerate(noticias)]}
        paginas = {}
        radar = {"categorias": [{"id": "c", "titulo": malo, "noticias": noticias}]}
        with mock.patch("web._escribir", lambda r, c: paginas.update({os.path.basename(r): c})), \
                mock.patch("web.os.makedirs"):
            web.generar_sitio("publico", radar, secciones, registro, ahora=AHORA)
        for nombre in (n for n in paginas if n.endswith(".html")):
            with self.subTest(pagina=nombre):
                revisor = Revisor()
                revisor.feed(paginas[nombre])
                self.assertEqual([i for i, n in revisor.ids.items() if n > 1], [])
                self.assertEqual(revisor.malos, [])
                # Todo script ejecutable de la página tiene su huella en la CSP.
                for codigo in re.findall(r"<script>(.*?)</script>", paginas[nombre], re.S):
                    self.assertIn(web.hash_csp(codigo), web.CSP)


if __name__ == "__main__":
    unittest.main()
