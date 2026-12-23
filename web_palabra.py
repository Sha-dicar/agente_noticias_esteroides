"""«La palabra del día»: juego diario para la web (palabra.html).

Hay que adivinar una palabra de cinco letras en seis intentos. La palabra sale
de datos_estaticos/palabras.json según la fecha, así que es la misma todo el
día en cualquier dispositivo. La partida y la racha se guardan en el navegador.

Este módulo no importa web.py: es web.py quien importa este para que la huella
de JS_PALABRA entre en la política de seguridad (CSP).
"""

import json
import os

RUTA_PALABRAS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "datos_estaticos", "palabras.json")
LETRAS = 5
INTENTOS = 6
FILAS_TECLADO = ("qwertyuiop", "asdfghjklñ", "zxcvbnm")
ALFABETO = set("".join(FILAS_TECLADO))


def cargar_palabras(ruta=RUTA_PALABRAS):
    """Lista de palabras válidas (cinco letras sin tildes), o [] si falla."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except (OSError, ValueError):
        return []
    lista = datos.get("palabras") if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        return []
    return [p for p in lista
            if isinstance(p, str) and len(p) == LETRAS and set(p) <= ALFABETO]


def cuerpo(palabras_json):
    """HTML del juego. `palabras_json` ya viene escapado para <script>."""
    filas = "".join(
        '<div class="fila-letras" role="group">'
        + '<span class="letra"></span>' * LETRAS + "</div>"
        for _ in range(INTENTOS)
    )
    teclado = []
    for numero, fila in enumerate(FILAS_TECLADO):
        teclas = "".join(
            f'<button type="button" class="tecla" data-tecla="{letra}">{letra}</button>'
            for letra in fila)
        if numero == 2:
            teclas = ('<button type="button" class="tecla ancha" data-tecla="Enter">'
                      f"Probar</button>{teclas}"
                      '<button type="button" class="tecla ancha" data-tecla="Backspace" '
                      'aria-label="Borrar letra">⌫</button>')
        teclado.append(f'<div class="fila-teclas">{teclas}</div>')
    return f"""
<section class="cabecera">
<h1>La palabra del día</h1>
<p class="fecha">Cinco letras, seis intentos y una palabra nueva cada día.</p>
</section>
<div class="juego juego-palabra">
<p class="leyenda"><span class="letra bien">A</span> en su sitio
<span class="letra cerca">B</span> está, pero en otro sitio
<span class="letra nada">C</span> no está</p>
<div id="tablero" class="tablero">{filas}</div>
<p class="saltar" id="voz-palabra" aria-live="polite"></p>
<p class="mensaje" id="aviso-palabra" role="status" aria-live="polite"></p>
<p class="centrado"><button type="button" class="boton oculto" id="compartir-palabra">📤 Compartir resultado</button></p>
<div id="teclado" class="teclado" role="group" aria-label="Teclado">{''.join(teclado)}</div>
<div class="marcador">
<div>Jugadas<b id="p-jugadas">0</b></div>
<div>Ganadas<b id="p-ganadas">0</b></div>
<div>Racha<b id="p-racha">0</b></div>
</div>
<p class="meta centrado">Las tildes no cuentan y vale cualquier combinación de cinco letras.</p>
</div>
<script type="application/json" id="datos-palabra">{palabras_json}</script>
"""


JS_PALABRA = """
(function(){
  var lista=JSON.parse(document.getElementById('datos-palabra').textContent||'[]');
  var aviso=document.getElementById('aviso-palabra');
  var filas=document.querySelectorAll('#tablero .fila-letras');
  var teclas=document.querySelectorAll('#teclado .tecla');
  var compartir=document.getElementById('compartir-palabra');
  if(!lista.length){aviso.textContent='Hoy no hay palabra disponible.';return;}
  // Número de día según el calendario de quien juega (no según las horas UTC).
  var h=new Date(), dia=Math.floor(Date.UTC(h.getFullYear(),h.getMonth(),h.getDate())/864e5);
  // Se cuenta desde el estreno: así añadir palabras al final de la lista no
  // cambia las ya previstas (hasta dar la primera vuelta completa).
  var pasados=dia-Date.UTC(2026,11,23)/864e5, n=lista.length;
  var solucion=lista[((pasados%n)+n)%n], LETRAS=solucion.length, MAX=filas.length;
  var escrita='', partida=leerPartida(), marcas=leerMarcas();
  var acabada=false;

  function guardado(clave){try{var d=JSON.parse(localStorage.getItem(clave)||'null');
    return d&&typeof d==='object'&&!Array.isArray(d)?d:{};}catch(e){return {};}}
  function guardar(clave,d){try{localStorage.setItem(clave,JSON.stringify(d));}catch(e){}}
  // Solo vale la partida de hoy y con la forma esperada.
  function leerPartida(){
    var d=guardado('radar-palabra');
    if(d.dia!==dia||!Array.isArray(d.intentos)){return [];}
    return d.intentos.filter(function(p){return typeof p==='string'&&/^[a-zñ]+$/.test(p)&&p.length===LETRAS;}).slice(0,MAX);
  }
  function leerMarcas(){
    var d=guardado('radar-palabra-marcas');
    ['jugadas','ganadas','racha','ultima'].forEach(function(k){if(typeof d[k]!=='number'){d[k]=0;}});
    // Si ayer no se ganó, la racha ya está rota aunque no se haya jugado hoy.
    if(d.ultima<dia-1){d.racha=0;}
    return d;
  }
  // Primero las que están en su sitio; después, las descolocadas, gastando
  // cada letra una sola vez (si no, una repetida se marcaría de más).
  function evaluar(p){
    var sol=solucion.split(''), res=[], i, j;
    for(i=0;i<LETRAS;i++){if(p[i]===sol[i]){res[i]='bien';sol[i]=null;}}
    for(i=0;i<LETRAS;i++){if(!res[i]){j=sol.indexOf(p[i]);
      if(j!==-1){res[i]='cerca';sol[j]=null;}else{res[i]='nada';}}}
    return res;
  }
  var DICE={bien:'en su sitio',cerca:'en otro sitio',nada:'no está'};
  function pintar(){
    var mejor={}, orden={nada:1,cerca:2,bien:3};
    filas.forEach(function(fila,n){
      var p=n<partida.length?partida[n]:(n===partida.length&&!acabada?escrita:'');
      var res=n<partida.length?evaluar(p):null, dicho=[];
      Array.prototype.forEach.call(fila.children,function(c,i){
        c.textContent=p[i]||'';
        c.className='letra'+(res?' '+res[i]:(p[i]?' puesta':''));
        if(res){dicho.push(p[i]+' '+DICE[res[i]]);
          if(!mejor[p[i]]||orden[res[i]]>orden[mejor[p[i]]]){mejor[p[i]]=res[i];}}
      });
      fila.setAttribute('aria-label','Intento '+(n+1)+': '+(dicho.join(', ')||p||'vacío'));
    });
    teclas.forEach(function(t){var k=t.getAttribute('data-tecla');
      t.classList.remove('bien','cerca','nada');
      if(mejor[k]){t.classList.add(mejor[k]); t.setAttribute('aria-label',k+', '+DICE[mejor[k]]);}});
    ['jugadas','ganadas','racha'].forEach(function(k){
      document.getElementById('p-'+k).textContent=marcas[k];});
  }
  function comprobarFinal(nueva){
    var ganada=partida[partida.length-1]===solucion;
    acabada=ganada||partida.length>=MAX;
    if(!acabada){return;}
    if(nueva&&marcas.ultima!==dia){
      marcas.jugadas++;
      if(ganada){marcas.ganadas++;marcas.racha=marcas.ultima===dia-1?marcas.racha+1:1;}
      else{marcas.racha=0;}
      marcas.ultima=dia; guardar('radar-palabra-marcas',marcas);
    }
    aviso.textContent=(ganada?'🎉 ¡Muy bien! Era «':'La palabra era «')+solucion+'». Mañana, otra.';
    compartir.classList.remove('oculto');
  }
  function pulsar(k){
    if(acabada){return;}
    if(k==='Backspace'){escrita=escrita.slice(0,-1);}
    else if(k==='Enter'){
      if(escrita.length<LETRAS){aviso.textContent='Faltan letras.';return;}
      if(partida.indexOf(escrita)!==-1){aviso.textContent='Esa ya la has probado.';return;}
      partida.push(escrita); escrita=''; aviso.textContent='';
      guardar('radar-palabra',{dia:dia,intentos:partida}); comprobarFinal(true);
      // Para lectores de pantalla: los colores no se oyen.
      var ultima=partida[partida.length-1], res=evaluar(ultima);
      document.getElementById('voz-palabra').textContent=ultima.split('').map(function(l,i){
        return l+' '+DICE[res[i]];}).join(', ');
    }else if(escrita.length<LETRAS){escrita+=k; aviso.textContent='';}
    pintar();
  }
  teclas.forEach(function(t){
    // Sin esto la tecla se queda con el foco y un Intro posterior del teclado
    // físico repetiría su letra en vez de probar la palabra.
    t.addEventListener('mousedown',function(ev){ev.preventDefault();});
    t.addEventListener('click',function(){pulsar(t.getAttribute('data-tecla'));});
  });
  document.addEventListener('keydown',function(ev){
    if(ev.ctrlKey||ev.metaKey||ev.altKey){return;}
    var k=ev.key;
    if(k==='Enter'){if(ev.target.closest&&ev.target.closest('a,button')){return;}}
    else if(k!=='Backspace'){
      k=k.toLowerCase();
      if(k!=='ñ'){k=k.normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');}
      if(!/^[a-zñ]$/.test(k)){return;}
    }
    ev.preventDefault(); pulsar(k);
  });
  compartir.addEventListener('click',function(){
    var ganada=partida[partida.length-1]===solucion;
    var texto='La palabra del día '+(ganada?partida.length:'X')+'/'+MAX+'\\n'+partida.map(function(p){
      return evaluar(p).map(function(r){return {bien:'🟩',cerca:'🟨',nada:'⬜'}[r];}).join('');}).join('\\n');
    window.radarCompartir({text:texto},texto,compartir);
  });
  // Una pestaña abierta desde ayer se pone al día al volver a ella.
  document.addEventListener('visibilitychange',function(){
    var a=new Date();
    if(!document.hidden&&Math.floor(Date.UTC(a.getFullYear(),a.getMonth(),a.getDate())/864e5)!==dia){
      location.reload();}
  });
  comprobarFinal(false); pintar();
})();
"""
