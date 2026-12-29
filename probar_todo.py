"""
Pruebas automáticas de Nanix.

Para cada ajuste: lo lee, lo cambia, comprueba en Windows que de verdad ha cambiado,
lo deja como estaba y comprueba que ha vuelto EXACTAMENTE al valor de antes.
Al final escribe un informe (informe-pruebas.txt) en el Escritorio.

Uso (consola como administrador, dentro de la carpeta de Nanix):
    python probar_todo.py
Opciones:
    --sin-red   no prueba los ajustes que reinician la tarjeta de red ni el cambio de DNS
    --si        empieza sin pedir confirmación
"""
import os
import sys
import time
import inspect
import platform
import traceback
import importlib.util

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

AQUI = os.path.dirname(os.path.abspath(__file__))
LINEAS = []


def decir(texto=""):
    print(texto)
    LINEAS.append(texto)


def cargar_nanix():
    spec = importlib.util.spec_from_file_location("nanix_main", os.path.join(AQUI, "main.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def corto(ex):
    return ("%s: %s" % (type(ex).__name__, ex))[:300]


# ---------------------------------------------------------------- fotos del estado
def foto(nx, t):
    """Estado 'crudo' de un ajuste, para comparar antes y después."""
    if t["tipo"] == "registro":
        f = []
        for v in t["valores"]:
            existe, dato, _ = nx.reg_info(v["hive"], v["ruta"], v["nombre"])
            f.append((v["nombre"], bool(existe), dato if existe else None))
        if t.get("servicio"):
            try:
                f.append(("servicio:" + t["servicio"],
                          (nx.powershell("(Get-Service -Name '%s').Status" % t["servicio"], 20)[1] or "").strip()))
            except Exception:
                pass
        return f
    if t["tipo"] == "plan":
        return (nx.plan_activo()[0], sorted(g for g, _, _ in nx.planes_energia()))
    if t["tipo"] == "energia_adaptador":
        return nx.energia_adaptador(nx.adaptador_activo())
    if t["tipo"] == "adaptador_prop":
        return nx.props_adaptador(nx.adaptador_activo(), t["claves"])
    return nx.estado_ajuste(t)


def antes_manual(nx, t):
    """Copia de seguridad propia (por si aplicar_ajuste falla a medias)."""
    if t["tipo"] != "registro":
        return None
    antes = []
    for v in t["valores"]:
        existe, dato, tipo = nx.reg_info(v["hive"], v["ruta"], v["nombre"])
        antes.append({"hive": v["hive"], "ruta": v["ruta"], "nombre": v["nombre"], "existia": existe,
                      "dato": dato, "tipo": tipo})
    return antes


# ---------------------------------------------------------------- prueba de un ajuste
def probar_ajuste(nx, t):
    r = {"id": t["id"], "titulo": t["titulo"], "aplicar": None, "revertir": None, "notas": []}
    t0 = time.time()
    try:
        inicial = nx.estado_ajuste(t)
        snap = foto(nx, t)
    except Exception as ex:
        r["aplicar"] = False
        r["notas"].append("No se pudo leer el estado inicial: " + corto(ex))
        return r
    objetivo = not inicial
    respaldo = antes_manual(nx, t)
    antes = None
    try:
        antes = nx.aplicar_ajuste(t, objetivo)
        r["aplicar"] = (nx.estado_ajuste(t) == objetivo)
        if not r["aplicar"]:
            r["notas"].append("Windows no refleja el cambio (estado leído: %s, esperado: %s)" % (nx.estado_ajuste(t), objetivo))
    except Exception as ex:
        r["aplicar"] = False
        r["notas"].append("Al aplicar: " + corto(ex))
    # dejar siempre como estaba
    try:
        usado = antes if antes is not None else respaldo
        nx.revertir_ajuste(t, usado)
    except Exception as ex:
        r["revertir"] = False
        r["notas"].append("Al revertir: " + corto(ex))
    else:
        try:
            ok_estado = nx.estado_ajuste(t) == inicial
            ok_foto = foto(nx, t) == snap
            r["revertir"] = bool(ok_estado and ok_foto)
            if not ok_estado:
                r["notas"].append("Tras revertir el estado no coincide con el inicial")
            elif not ok_foto:
                r["notas"].append("Tras revertir quedan diferencias: antes=%s después=%s" % (snap, foto(nx, t)))
        except Exception as ex:
            r["revertir"] = False
            r["notas"].append("Al comprobar la reversión: " + corto(ex))
    r["seg"] = round(time.time() - t0, 1)
    return r


# ---------------------------------------------------------------- pruebas de otras partes
def probar_inicio(nx):
    """Activa/desactiva un programa de inicio normal y una tarea programada, y lo deja como estaba."""
    api = nx.Api()
    out = []
    try:
        lista = nx.listar_inicio(con_extras=False)
    except Exception as ex:
        return [("Programas de inicio: leer la lista", False, corto(ex))]
    elegidos = []
    for tipo in ("reg", "tarea"):
        for e in lista:
            if e["tipo"] == tipo and not e["protegido"]:
                elegidos.append(e)
                break
    if not elegidos:
        out.append(("Programas de inicio: no hay ninguno que se pueda probar", None, ""))
    for e in elegidos:
        nombre = "Programas de inicio (%s): %s" % ("tarea" if e["tipo"] != "reg" else "normal", e["nombre"])
        inicial = e["activo"]
        ok, nota = False, ""
        try:
            api._poner_estado_inicio(e, not inicial)
            tras = {x["id"]: x for x in nx.listar_inicio(con_extras=False)}[e["id"]]["activo"]
            ok = (tras == (not inicial))
            if not ok:
                nota = "No cambió"
        except Exception as ex:
            nota = corto(ex)
        finally:
            try:
                api._poner_estado_inicio(e, inicial)
                vuelta = {x["id"]: x for x in nx.listar_inicio(con_extras=False)}[e["id"]]["activo"]
                if vuelta != inicial:
                    ok = False
                    nota += " | No volvió al estado inicial"
            except Exception as ex:
                ok = False
                nota += " | Al restaurar: " + corto(ex)
        out.append((nombre, ok, nota))
    return out


def probar_dns(nx):
    out = []
    ad = nx.adaptador_activo()
    if not ad:
        return [("DNS: no hay adaptador de red activo", None, "")]
    orig = nx.leer_dns(ad)
    for clave in ("cloudflare", "google", "quad9"):
        ok, nota = False, ""
        try:
            nx.poner_dns(ad, nx.DNS_OPCIONES[clave]["servidores"])
            tras = nx.leer_dns(ad)
            ok = (tras["opcion"] == clave)
            if not ok:
                nota = "Quedó en: %s" % tras
        except Exception as ex:
            nota = corto(ex)
        out.append(("DNS %s" % nx.DNS_OPCIONES[clave]["nombre"], ok, nota))
    try:
        nx.poner_dns(ad, orig["servidores"] if orig["estatico"] else [])
        final = nx.leer_dns(ad)
        ok = (final["opcion"] == orig["opcion"] and final["estatico"] == orig["estatico"])
        out.append(("DNS: volver a como estaba (%s)" % orig["opcion"], ok, "" if ok else "Quedó en: %s" % final))
    except Exception as ex:
        out.append(("DNS: volver a como estaba", False, corto(ex)))
    return out


def probar_lecturas(nx):
    """Llama a todas las funciones de solo lectura y mira que respondan sin errores."""
    api = nx.Api()
    nombres = ["info_estatica", "lectura", "estado_restauracion", "restauracion_completa", "diagnostico", "drivers",
               "limpieza_discos", "inicio_listar", "rendimiento_listar", "privacidad_listar", "red_estado",
               "debloat_listar", "cambios_listar", "ajustes_leer", "comunidad_enlaces"]
    out = []
    for n in nombres:
        f = getattr(api, n, None)
        if f is None:
            out.append(("Lectura: %s" % n, False, "No existe"))
            continue
        t0 = time.time()
        try:
            res = f()
            ok = True
            nota = ""
            if isinstance(res, dict) and res.get("ok") is False:
                ok = False
                nota = str(res.get("mensaje", ""))[:200]
            out.append(("Lectura: %s (%.1f s)" % (n, time.time() - t0), ok, nota))
        except Exception as ex:
            out.append(("Lectura: %s" % n, False, corto(ex)))
    try:
        d = api.limpieza_discos()
        if d:
            res = api.limpieza_escanear(d[0]["unidad"])
            ok = not (isinstance(res, dict) and res.get("ok") is False)
            out.append(("Lectura: limpieza_escanear (solo mide)", ok, "" if ok else str(res.get("mensaje", ""))[:200]))
    except Exception as ex:
        out.append(("Lectura: limpieza_escanear", False, corto(ex)))
    return out


# ---------------------------------------------------------------- programa principal
def ejecutar_pruebas(nx, sin_red=False, preguntar=True, escritorio=None):
    inicio = time.time()
    decir("=" * 64)
    decir("NANIX · informe de pruebas automáticas")
    decir("=" * 64)
    decir("Fecha: " + time.strftime("%Y-%m-%d %H:%M:%S"))
    decir("Windows: %s (versión %s)" % (platform.platform(), platform.version()))
    decir("Python: %s" % sys.version.split()[0])
    decir("Administrador: %s" % ("sí" if nx.es_admin() else "NO"))
    decir("")
    if not nx.es_admin():
        decir("Hace falta abrir la consola como administrador. Cierra esta ventana y vuelve a abrirla con")
        decir("clic derecho > Ejecutar como administrador.")
        return None

    if preguntar:
        print("\nVoy a cambiar cada ajuste de Nanix durante unos segundos y dejarlo como estaba.")
        print("Antes crearé un punto de restauración. No uses el PC mientras tanto.")
        if not sin_red:
            print("La conexión a internet se cortará unos segundos varias veces.")
        input("Pulsa Enter para empezar (o cierra la ventana para cancelar)... ")

    api = nx.Api()
    decir("Creando punto de restauración de seguridad...")
    punto = api.crear_punto("Nanix: antes de las pruebas automáticas")
    if not punto.get("ok"):
        decir("NO se pudo crear el punto de restauración, así que no se ha tocado nada.")
        decir("Motivo: %s" % punto.get("mensaje"))
        return None
    decir("Punto de restauración creado y comprobado.")
    decir("")

    tablas = [("Rendimiento", nx.AJUSTES), ("Privacidad", nx.AJUSTES_PRIV), ("Red", nx.AJUSTES_RED)]
    resultados = []
    for area, tabla in tablas:
        decir("--- Ajustes de %s ---" % area)
        for t in tabla:
            if sin_red and t["tipo"] in ("energia_adaptador", "adaptador_prop"):
                decir("  [omitido] %s (reinicia la tarjeta de red)" % t["titulo"])
                continue
            if sys.getwindowsversion().build < t.get("min_build", 0):
                decir("  [omitido] %s (no existe en esta versión de Windows)" % t["titulo"])
                continue
            if t["tipo"] == "adaptador_prop" and not nx.props_adaptador(nx.adaptador_activo(), t["claves"]):
                decir("  [omitido] %s (esta tarjeta de red no tiene este ajuste; Nanix lo oculta)" % t["titulo"])
                continue
            r = probar_ajuste(nx, t)
            r["area"] = area
            resultados.append(r)
            estado = "BIEN " if (r["aplicar"] and r["revertir"]) else "FALLA"
            decir("  [%s] %s  (aplicar: %s · revertir: %s · %ss)" % (
                estado, t["titulo"], "ok" if r["aplicar"] else "no", "ok" if r["revertir"] else "no", r.get("seg", "?")))
            for n in r["notas"]:
                decir("          · " + n)
        decir("")

    extra = []
    decir("--- Programas de inicio ---")
    extra += probar_inicio(nx)
    decir("")
    if not sin_red:
        decir("--- DNS ---")
        try:
            extra += probar_dns(nx)
        except Exception as ex:
            extra.append(("DNS", False, corto(ex)))
        decir("")
    decir("--- Lecturas (solo mirar) ---")
    extra += probar_lecturas(nx)
    for nombre, ok, nota in extra:
        marca = "BIEN " if ok else ("OMIT " if ok is None else "FALLA")
        decir("  [%s] %s%s" % (marca, nombre, ("  · " + nota) if nota else ""))
    decir("")

    # resumen
    bien = sum(1 for r in resultados if r["aplicar"] and r["revertir"])
    mal = [r for r in resultados if not (r["aplicar"] and r["revertir"])]
    extra_mal = [e for e in extra if e[1] is False]
    decir("=" * 64)
    decir("RESUMEN")
    decir("Ajustes probados: %d · bien: %d · con fallos: %d" % (len(resultados), bien, len(mal)))
    decir("Otras pruebas con fallos: %d" % len(extra_mal))
    if mal:
        decir("Ajustes con fallos:")
        for r in mal:
            decir("  - %s: %s" % (r["titulo"], " | ".join(r["notas"]) or "sin detalle"))
    for nombre, _, nota in extra_mal:
        decir("  - %s: %s" % (nombre, nota))
    decir("Duración: %.0f segundos" % (time.time() - inicio))
    decir("=" * 64)

    # cola del registro de Nanix
    try:
        ruta = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Nanix", "registro.txt")
        if os.path.exists(ruta):
            with open(ruta, encoding="utf-8", errors="replace") as f:
                cola = f.read().splitlines()[-40:]
            decir("")
            decir("Últimas líneas de registro.txt:")
            for l in cola:
                decir("  " + l)
    except Exception:
        pass

    destino = escritorio or os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(destino):
        destino = AQUI
    ruta_inf = os.path.join(destino, "informe-pruebas.txt")
    with open(ruta_inf, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(LINEAS) + "\n")
    print("\nInforme guardado en: %s" % ruta_inf)
    return ruta_inf


def main():
    args = sys.argv[1:]
    nx = cargar_nanix()
    ruta = ejecutar_pruebas(nx, sin_red="--sin-red" in args, preguntar="--si" not in args)
    try:
        if ruta and os.name == "nt":
            os.startfile(ruta)
    except Exception:
        pass
    try:
        input("\nPulsa Enter para cerrar... ")
    except Exception:
        pass


if __name__ == "__main__":
    main()
