"""Nanix v0.1 - Paso 1: ventana con la pantalla de Inicio y datos reales."""
import ctypes
import json
import os
import re
import subprocess
import sys
import time

import psutil
import webview

BASE = os.path.dirname(os.path.abspath(__file__))
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ejecutar(comando, tiempo=15):
    """Ejecuta un comando y devuelve su texto; si falla, devuelve ''."""
    try:
        r = subprocess.run(
            comando, capture_output=True, text=True, errors="replace",
            timeout=tiempo, creationflags=SIN_VENTANA,
        )
        return r.stdout.strip()
    except Exception:
        return ""


PS_INFO = (
    "$c=Get-CimInstance Win32_Processor | Select-Object -First 1;"
    "$g=@(Get-CimInstance Win32_VideoController | ForEach-Object {$_.Name});"
    "$m=Get-CimInstance Win32_PhysicalMemory | Select-Object -First 1;"
    "@{cpu=$c.Name;nucleos=$c.NumberOfCores;hilos=$c.NumberOfLogicalProcessors;"
    "gpus=$g;ram_mhz=$m.ConfiguredClockSpeed} | ConvertTo-Json -Compress"
)


def elegir_gpu(nombres):
    """Prefiere la gráfica dedicada (NVIDIA/AMD) sobre la integrada."""
    validas = [n for n in nombres if n and "basic" not in n.lower()]
    for clave in ("nvidia", "radeon rx", "radeon pro", "arc"):
        for n in validas:
            if clave in n.lower():
                return n
    return validas[0] if validas else None


def es_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def pedir_admin():
    """Si no somos administrador, vuelve a abrir Nanix pidiendo permiso (aviso de Windows)."""
    if os.name != "nt" or es_admin():
        return
    params = "" if getattr(sys, "frozen", False) else '"%s"' % os.path.abspath(sys.argv[0])
    try:
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, BASE, 1)
    except Exception:
        return
    if int(r) > 32:   # el usuario aceptó: la copia con permisos ya está abierta
        sys.exit(0)


def powershell(codigo, tiempo=30):
    """Ejecuta PowerShell. Devuelve (código_de_salida, salida, errores)."""
    cabecera = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ErrorActionPreference='Stop';"
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", cabecera + codigo],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=tiempo, creationflags=SIN_VENTANA,
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "Windows tardó demasiado en responder."
    except Exception as e:
        return -1, "", str(e)


PS_PUNTOS = (
    "$p=@(Get-ComputerRestorePoint | Sort-Object SequenceNumber -Descending | "
    "Select-Object -First 8 SequenceNumber,Description,"
    "@{n='Fecha';e={[Management.ManagementDateTimeConverter]::ToDateTime($_.CreationTime).ToString('yyyy-MM-dd HH:mm:ss')}});"
    "ConvertTo-Json -InputObject $p -Compress"
)

PS_PROTECCION = (
    "$k='HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore';"
    "$v=(Get-ItemProperty -Path $k -Name RPSessionInterval -ErrorAction SilentlyContinue).RPSessionInterval;"
    "if($v -eq 1 -or $v -eq 2){'1'}else{'0'}"
)

PS_PUNTOS_TODOS = PS_PUNTOS.replace("-First 8", "-First 30")

PS_ESPACIO = (
    "try{$d=$env:SystemDrive;"
    "$v=(Get-CimInstance Win32_Volume | Where-Object { $_.DriveLetter -eq $d } | Select-Object -First 1).DeviceID;"
    "$s=Get-CimInstance Win32_ShadowStorage | Where-Object { $_.Volume.DeviceID -eq $v } | Select-Object -First 1;"
    "if($s){ConvertTo-Json -InputObject @{usado=[string]$s.UsedSpace;maximo=[string]$s.MaxSpace} -Compress}else{'{}'}"
    "}catch{'{}'}"
)


def lista_json(texto):
    try:
        datos = json.loads(texto) if texto else []
    except Exception:
        return []
    return datos if isinstance(datos, list) else [datos]


# ---------- Diagnóstico (solo lee, no cambia nada) ----------
GB = 1073741824

PS_SISTEMA = (
    "$o=Get-CimInstance Win32_OperatingSystem;"
    "$m=Get-CimInstance Win32_PhysicalMemory | Select-Object -First 1;"
    "$t=switch($m.SMBIOSMemoryType){24{'DDR3'}26{'DDR4'}34{'DDR5'}default{''}};"
    "@{windows=$o.Caption;build=$o.BuildNumber;ram_tipo=$t} | ConvertTo-Json -Compress"
)

PS_DISCO_C = (
    "try{$p=Get-Partition -DriveLetter ($env:SystemDrive.TrimEnd(':'));"
    "$n=[string]$p.DiskNumber;"
    "$d=Get-PhysicalDisk | Where-Object {[string]$_.DeviceId -eq $n} | Select-Object -First 1;"
    "@{tipo=[string]$d.MediaType;bus=[string]$d.BusType} | ConvertTo-Json -Compress}catch{'{}'}"
)

# Apps preinstaladas que casi nadie usa (lista prudente; se amplía en la pantalla Debloat)
APPS_BLOAT = [
    "Microsoft.BingNews", "Microsoft.BingWeather", "Microsoft.BingSearch", "Microsoft.GetHelp",
    "Microsoft.Getstarted", "Microsoft.MicrosoftOfficeHub", "Microsoft.MicrosoftSolitaireCollection",
    "Microsoft.People", "Microsoft.WindowsFeedbackHub", "Microsoft.YourPhone", "Microsoft.ZuneMusic",
    "Microsoft.ZuneVideo", "Microsoft.MixedReality.Portal", "Microsoft.SkypeApp",
    "Microsoft.PowerAutomateDesktop", "Microsoft.WindowsMaps", "Clipchamp.Clipchamp",
    "MicrosoftTeams", "Microsoft.Todos", "Microsoft.549981C3F5F10",
]
PS_BLOAT = (
    "$n=@(%s);"
    "$r=@(Get-AppxPackage | Where-Object { $n -contains $_.Name } | Select-Object -ExpandProperty Name -Unique);"
    "ConvertTo-Json -InputObject $r -Compress"
) % ",".join("'%s'" % a for a in APPS_BLOAT)


def tamano_carpeta(ruta, limite_seg=12):
    """Suma lo que ocupa una carpeta. Devuelve (bytes, completo)."""
    import time
    fin = time.time() + limite_seg
    total = 0
    pila = [ruta]
    while pila:
        if time.time() > fin:
            return total, False
        actual = pila.pop()
        try:
            with os.scandir(actual) as it:
                for e in it:
                    try:
                        if e.is_symlink():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            pila.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total, True


def medir_temporales():
    """Tamaño de las carpetas temporales del usuario y de Windows."""
    rutas = []
    for r in (os.environ.get("TEMP"), os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "Temp")):
        if r and os.path.isdir(r) and os.path.normcase(r) not in [os.path.normcase(x) for x in rutas]:
            rutas.append(r)
    total, completo = 0, True
    for r in rutas:
        t, c = tamano_carpeta(r, 10)
        total += t
        completo = completo and c
    return total, completo


def _valores_registro(raiz, ruta):
    """Lee todos los valores de una clave del registro. Devuelve {nombre: dato}."""
    import winreg
    salida = {}
    try:
        with winreg.OpenKey(raiz, ruta) as k:
            i = 0
            while True:
                try:
                    nombre, dato, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                salida[nombre] = dato
                i += 1
    except OSError:
        pass
    return salida


def contar_inicio():
    """Cuenta los programas que arrancan con Windows y siguen activados."""
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion"
    fuentes = [
        (winreg.HKEY_CURRENT_USER, base + r"\Run", base + r"\Explorer\StartupApproved\Run"),
        (winreg.HKEY_LOCAL_MACHINE, base + r"\Run", base + r"\Explorer\StartupApproved\Run"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
         base + r"\Explorer\StartupApproved\Run32"),
    ]
    activos = 0
    for raiz, ruta, aprobado in fuentes:
        apr = _valores_registro(raiz, aprobado)
        for nombre in _valores_registro(raiz, ruta):
            dato = apr.get(nombre)
            desactivado = isinstance(dato, (bytes, bytearray)) and len(dato) > 0 and dato[0] % 2 == 1
            if not desactivado:
                activos += 1
    carpetas = [
        (os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup"),
         winreg.HKEY_CURRENT_USER),
        (os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs\StartUp"),
         winreg.HKEY_LOCAL_MACHINE),
    ]
    for carpeta, raiz in carpetas:
        apr = _valores_registro(raiz, base + r"\Explorer\StartupApproved\StartupFolder")
        try:
            for f in os.listdir(carpeta):
                if f.lower() == "desktop.ini":
                    continue
                dato = apr.get(f)
                desactivado = isinstance(dato, (bytes, bytearray)) and len(dato) > 0 and dato[0] % 2 == 1
                if not desactivado:
                    activos += 1
        except OSError:
            pass
    return activos


def leer_telemetria():
    """Nivel de telemetría fijado por directiva (0-3), o None si Windows usa el suyo."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Windows\DataCollection") as k:
            return int(winreg.QueryValueEx(k, "AllowTelemetry")[0])
    except (OSError, ValueError):
        return None


def tam_ram_comercial(total_bytes):
    gb = total_bytes / GB
    for t in (4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256):
        if t >= gb:
            return t
    return round(gb)


def tam_texto(b):
    return "%.1f GB" % (b / GB) if b >= GB else "%d MB" % round(b / 1048576)


def construir_checks(d):
    """Convierte los datos medidos en la lista de resultados. d es un diccionario."""
    c = []
    t = d.get("temporales")
    if t is not None:
        aprox = "" if d.get("temporales_completo", True) else "al menos "
        if t >= GB:
            c.append({"nivel": "aviso", "riesgo": "bajo", "accion": ["Limpiar", "limpieza"],
                      "titulo": "%s%s de archivos temporales" % (aprox, tam_texto(t)),
                      "detalle": "Caché de Windows y de apps. Se pueden borrar sin perder datos."})
        else:
            c.append({"nivel": "ok", "titulo": "Archivos temporales bajo control",
                      "detalle": "Ocupan %s%s." % (aprox, tam_texto(t))})
    n = d.get("inicio")
    if n is not None:
        if n > 8:
            c.append({"nivel": "aviso", "riesgo": "bajo", "accion": ["Revisar", "programas"],
                      "titulo": "%d programas se inician con Windows" % n,
                      "detalle": "Algunos ralentizan el arranque. Tú eliges cuáles desactivar."})
        else:
            c.append({"nivel": "ok", "titulo": "%d programas se inician con Windows" % n,
                      "detalle": "Es una cantidad razonable."})
    tel = d.get("telemetria", "?")
    if tel != "?":
        if tel is None or tel > 1:
            c.append({"nivel": "aviso", "riesgo": "medio", "accion": ["Ver", "privacidad"],
                      "titulo": "Telemetría de Windows sin limitar",
                      "detalle": "Envía datos de uso a Microsoft. Se puede bajar al mínimo que permite tu edición."})
        else:
            c.append({"nivel": "ok", "titulo": "Telemetría de Windows al mínimo permitido",
                      "detalle": "Ya está reducida."})
    b = d.get("bloat")
    if b is not None:
        if b > 0:
            c.append({"nivel": "aviso", "riesgo": "medio", "accion": ["Ver", "debloat"],
                      "titulo": "%d apps preinstaladas detectadas" % b,
                      "detalle": "Apps que casi nadie usa. Se pueden quitar una a una."})
        else:
            c.append({"nivel": "ok", "titulo": "Sin apps preinstaladas de la lista",
                      "detalle": "No se ha encontrado ninguna de las más habituales."})
    p = d.get("proteccion")
    if p is True:
        c.append({"nivel": "ok", "titulo": "Protección del sistema activada",
                  "detalle": "Nanix podrá crear el punto de restauración antes de cada cambio."})
    elif p is False:
        c.append({"nivel": "aviso", "riesgo": None, "accion": ["Activar", "restauracion"],
                  "titulo": "Protección del sistema desactivada",
                  "detalle": "Sin ella Nanix no puede crear puntos de restauración, y no aplicará cambios."})
    libre, total = d.get("disco_libre"), d.get("disco_total")
    if libre is not None and total:
        if libre / total < 0.10:
            c.append({"nivel": "aviso", "riesgo": None, "accion": ["Limpiar", "limpieza"],
                      "titulo": "Poco espacio libre en el disco C:",
                      "detalle": "Quedan %s libres. Conviene liberar espacio." % tam_texto(libre)})
        else:
            c.append({"nivel": "ok", "titulo": "Espacio libre suficiente en C:",
                      "detalle": "Quedan %s libres." % tam_texto(libre)})
    g = d.get("gpu_temp")
    if g is not None:
        if g >= 80:
            c.append({"nivel": "aviso", "riesgo": None, "accion": None,
                      "titulo": "La GPU está caliente (%d °C)" % g,
                      "detalle": "Revisa la ventilación de la caja y los ventiladores de la gráfica."})
        else:
            c.append({"nivel": "ok", "titulo": "Temperatura de la GPU normal",
                      "detalle": "%d °C, dentro del rango seguro. La temperatura de la CPU llegará más adelante." % g})
    return c


def puntuar(checks, d):
    """Nota orientativa de 0 a 100. Cada problema resta unos puntos."""
    nota = 100
    t = d.get("temporales") or 0
    if t >= 5 * GB:
        nota -= 8
    elif t >= GB:
        nota -= 4
    n = d.get("inicio") or 0
    if n > 14:
        nota -= 8
    elif n > 8:
        nota -= 4
    if d.get("telemetria", 0) is None or (d.get("telemetria") or 0) > 1:
        nota -= 5
    b = d.get("bloat") or 0
    if b >= 6:
        nota -= 6
    elif b > 0:
        nota -= 3
    if d.get("proteccion") is False:
        nota -= 15
    libre, total = d.get("disco_libre"), d.get("disco_total")
    if libre is not None and total and libre / total < 0.10:
        nota -= 12
    if (d.get("gpu_temp") or 0) >= 80:
        nota -= 10
    return max(0, min(100, nota))


def etiqueta_nota(n):
    if n >= 90:
        return "Excelente"
    if n >= 75:
        return "Bueno"
    if n >= 55:
        return "Mejorable"
    return "Necesita atención"


def texto_informe(r):
    """Informe en texto plano a partir del resultado del diagnóstico."""
    s = r["sistema"]
    l = ["NANIX - Informe de diagnóstico", "Fecha: " + r["fecha"], "",
         "Estado general: %d de 100 (%s)" % (r["nota"], r["etiqueta"]), "",
         "SISTEMA",
         "  Sistema:    " + s["windows"], "  Procesador: " + s["cpu"], "  Gráfica:    " + s["gpu"],
         "  Memoria:    " + s["ram"], "  Disco C:    " + s["disco"], "", "RESULTADOS"]
    for c in r["checks"]:
        l.append("  [%s] %s" % ("OK" if c["nivel"] == "ok" else "MEJORAR", c["titulo"]))
        l.append("        " + c["detalle"])
    l += ["", "Nanix solo ha leído datos de tu PC; no se ha cambiado nada."]
    return "\r\n".join(l) + "\r\n"


# ---------- Drivers (solo lee; las webs se abren desde una lista cerrada) ----------
PS_DRIVERS = (
    "$d=@(Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceName } | ForEach-Object {"
    "@{clase=$_.DeviceClass;nombre=$_.DeviceName;fab=$_.Manufacturer;prov=$_.DriverProviderName;"
    "inf=$_.InfName;ver=$_.DriverVersion;fecha=$(if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}else{''})}});"
    "$b=Get-CimInstance Win32_BaseBoard | Select-Object -First 1;"
    "ConvertTo-Json -Depth 4 -Compress -InputObject @{drivers=$d;placa=@{fab=$b.Manufacturer;modelo=$b.Product}}"
)

# Solo se abren estas direcciones. La pantalla pide una clave, nunca una dirección.
# Enlaces de la comunidad. Pon aquí la invitación de Discord y la web de GitHub cuando existan.
COMUNIDAD = {
    "discord": "https://discord.gg/hdn3SGBmka",
    "github": "https://github.com/666Nano/Nanix/issues",
}

WEBS = {
    "nvidia": ("NVIDIA", "https://www.nvidia.com/es-es/drivers/"),
    "amd": ("AMD", "https://www.amd.com/es/support/download/drivers.html"),
    "intel": ("Intel", "https://www.intel.com/content/www/us/en/download-center/home.html"),
    "realtek": ("Realtek", "https://www.realtek.com/Download"),
    "asus": ("ASUS", "https://www.asus.com/support/"),
    "msi": ("MSI", "https://www.msi.com/support"),
    "gigabyte": ("Gigabyte", "https://www.gigabyte.com/Support"),
    "asrock": ("ASRock", "https://www.asrock.com/support/index.asp"),
}

_RE_VIRTUAL = r"virtual|vpn|tap-|miniport|hyper-v|vethernet|loopback|tunnel|wan |ndis|vmware|virtualbox|npcap|pseudo|remote|parsec|indirect|basic display"
_RE_WIFI = r"wi-?fi|wireless|wlan|802\.11"
_RE_CHIPSET = r"psp|smbus|gpio|pci|chipset|management engine|serial io|i2c|uart|platform security"


def clave_web(texto):
    """Adivina el fabricante (clave de WEBS) a partir de un texto, o None."""
    import re
    t = (texto or "").lower()
    for patron, clave in (
        (r"nvidia", "nvidia"), (r"advanced micro|\bamd\b|radeon", "amd"), (r"intel", "intel"),
        (r"realtek", "realtek"), (r"asus", "asus"), (r"micro-star|\bmsi\b", "msi"),
        (r"gigabyte", "gigabyte"), (r"asrock", "asrock"),
    ):
        if re.search(patron, t):
            return clave
    return None


def clasificar_drivers(datos, hoy=None):
    """Elige los drivers que importan y calcula su estado por la fecha. datos = salida de PS_DRIVERS."""
    import re
    from datetime import date
    hoy = hoy or date.today()
    lista = datos.get("drivers") or []
    if isinstance(lista, dict):
        lista = [lista]
    pl = datos.get("placa") or {}
    placa_clave = clave_web("%s %s" % (pl.get("fab") or "", pl.get("modelo") or ""))
    placa_txt = ("%s %s" % ((pl.get("fab") or "").strip(), (pl.get("modelo") or "").strip())).strip()

    def fecha_de(x):
        try:
            return date.fromisoformat(x.get("fecha") or "")
        except ValueError:
            return None

    def es_windows(x):
        # Windows guarda los drivers de los fabricantes como oemNN.inf. Los que trae él de serie
        # tienen nombres como usbxhci.inf. Es la pista más fiable (el campo "fabricante" no lo es).
        inf = (x.get("inf") or "").strip().lower()
        if inf:
            return not inf.startswith("oem")
        fab = (x.get("fab") or x.get("prov") or "").strip().lower()
        return "microsoft" in fab or fab.startswith("(standard") or fab.startswith("(generic")

    def de_clase(clase):
        return [x for x in lista if (x.get("clase") or "").upper() == clase]

    def sin(x, patron):
        return not re.search(patron, x.get("nombre") or "", re.I)

    def con(x, patron):
        return bool(re.search(patron, x.get("nombre") or "", re.I))

    filas = []

    def anadir(tipo, x, clave=None):
        f = fecha_de(x)
        if es_windows(x):
            estado = "windows"
        elif f is None:
            estado = "sindato"
        else:
            estado = "revisar" if (hoy - f).days > 365 else "aldia"
        clave = clave or clave_web("%s %s" % (x.get("fab") or "", x.get("nombre") or "")) or placa_clave
        if tipo == "Controlador USB":
            clave = None  # lo gestiona Windows
        web = {"clave": clave, "texto": "Web de " + WEBS[clave][0]} if clave else None
        filas.append({"tipo": tipo, "nombre": x.get("nombre") or "", "version": x.get("ver") or "—",
                      "fecha": f.isoformat() if f else "", "estado": estado, "web": web})

    graficas = [x for x in de_clase("DISPLAY") if sin(x, _RE_VIRTUAL)]
    graficas.sort(key=lambda x: 0 if con(x, "nvidia") else 1)  # la NVIDIA, si hay, primero
    for x in graficas[:3]:
        anadir("Gráfica", x)

    candidatos = [x for x in de_clase("SYSTEM")
                  if con(x, _RE_CHIPSET) and not es_windows(x) and clave_web(x.get("fab") or x.get("prov")) in ("amd", "intel")
                  and fecha_de(x)]
    if candidatos:
        x = max(candidatos, key=fecha_de)
        cl = clave_web(x.get("fab") or x.get("prov"))
        anadir("Chipset", dict(x, nombre="Chipset %s · %s" % (WEBS[cl][0], x.get("nombre") or "")), cl)

    red = [x for x in de_clase("NET") if sin(x, _RE_VIRTUAL) and sin(x, _RE_WIFI) and sin(x, "bluetooth")]
    if red:
        anadir("Red", red[0])
    wifi = [x for x in de_clase("NET") if con(x, _RE_WIFI) and sin(x, _RE_VIRTUAL.replace("remote|", ""))]
    if wifi:
        anadir("Wi-Fi", wifi[0])
    audio = [x for x in de_clase("MEDIA") if sin(x, r"nvidia|amd high definition|hdmi|virtual|steam|oculus|displayport|bluetooth")]
    # Primero el audio de la placa; los dispositivos USB (auriculares, DAC...) solo si no hay otro.
    placa_audio = [x for x in audio if sin(x, r"usb")]
    elegidos = placa_audio or audio
    elegidos.sort(key=es_windows)
    if elegidos:
        anadir("Audio", elegidos[0])
    usb = [x for x in de_clase("USB") if con(x, r"host controller|xhci")]
    usb.sort(key=es_windows)
    if usb:
        anadir("Controlador USB", usb[0])

    return {
        "filas": filas,
        "antiguos": len([f for f in filas if f["estado"] == "revisar"]),
        "placa": {"texto": placa_txt, "web": ({"clave": placa_clave, "texto": "Web de " + WEBS[placa_clave][0]}
                                              if placa_clave else None)},
    }


# ---------- Limpieza: medir (esta versión NO borra nada) ----------
CATEGORIAS_LIMPIEZA = [
    {"id": "temp", "titulo": "Archivos temporales de Windows",
     "detalle": "Carpetas Temp del sistema y del usuario.", "riesgo": None, "defecto": True,
     "rutas": ["%TEMP%", "%SystemRoot%\\Temp"]},
    {"id": "navegadores", "titulo": "Caché de navegadores",
     "detalle": "Chrome, Edge y Firefox. No borra contraseñas ni historial.", "riesgo": None, "defecto": True,
     "rutas": [
         "%LOCALAPPDATA%\\Google\\Chrome\\User Data\\*\\Cache", "%LOCALAPPDATA%\\Google\\Chrome\\User Data\\*\\Code Cache",
         "%LOCALAPPDATA%\\Google\\Chrome\\User Data\\*\\GPUCache",
         "%LOCALAPPDATA%\\Microsoft\\Edge\\User Data\\*\\Cache", "%LOCALAPPDATA%\\Microsoft\\Edge\\User Data\\*\\Code Cache",
         "%LOCALAPPDATA%\\Microsoft\\Edge\\User Data\\*\\GPUCache",
         "%LOCALAPPDATA%\\Mozilla\\Firefox\\Profiles\\*\\cache2"]},
    {"id": "graficos", "titulo": "Caché de gráficos y sombreadores",
     "detalle": "DirectX, NVIDIA y AMD. Se vuelve a generar sola; el primer arranque de un juego puede tardar algo más.",
     "riesgo": None, "defecto": True,
     "rutas": ["%LOCALAPPDATA%\\D3DSCache", "%LOCALAPPDATA%\\NVIDIA\\DXCache", "%LOCALAPPDATA%\\NVIDIA\\GLCache",
               "%ProgramData%\\NVIDIA Corporation\\NV_Cache", "%LOCALAPPDATA%\\AMD\\DxCache", "%LOCALAPPDATA%\\AMD\\GLCache"]},
    {"id": "papelera", "titulo": "Papelera de reciclaje",
     "detalle": "Archivos que ya borraste.", "riesgo": None, "defecto": True, "rutas": []},
    {"id": "informes", "titulo": "Informes de errores y registros",
     "detalle": "Datos de diagnóstico antiguos de Windows.", "riesgo": None, "defecto": True,
     "rutas": ["%ProgramData%\\Microsoft\\Windows\\WER\\ReportArchive", "%ProgramData%\\Microsoft\\Windows\\WER\\ReportQueue",
               "%LOCALAPPDATA%\\Microsoft\\Windows\\WER", "%SystemRoot%\\Minidump", "%SystemRoot%\\MEMORY.DMP"]},
    {"id": "wupdate", "titulo": "Descargas de Windows Update",
     "detalle": "Archivos ya descargados. Windows los vuelve a bajar si hacen falta.", "riesgo": None, "defecto": True,
     "rutas": ["%SystemRoot%\\SoftwareDistribution\\Download"]},
    {"id": "windowsold", "titulo": "Instalación anterior de Windows",
     "detalle": "Después no podrás volver a la versión anterior. Nanix todavía no la borra: se hace desde Configuración de Windows.", "riesgo": "alto", "defecto": False,
     "rutas": ["%SystemDrive%\\Windows.old"], "solo_si_existe": True},
]


def _expandir_ruta(ruta):
    """Expande variables (%TEMP%...) y comodines (*). Devuelve rutas que existen."""
    import glob
    r = os.path.expandvars(ruta)
    if "%" in r:  # variable que no existe en este PC
        return []
    return glob.glob(r) if "*" in r else [r]


def medir_categoria(cat, unidad):
    """Mide cuánto ocupa una categoría. Devuelve un diccionario listo para la pantalla."""
    if cat["id"] == "papelera":
        rutas = [os.path.join(unidad + "\\", "$Recycle.Bin")]
    else:
        rutas = []
        for r in cat["rutas"]:
            rutas += _expandir_ruta(r)
    vistas, total, completo, presente = set(), 0, True, False
    for p in rutas:
        clave = os.path.normcase(os.path.abspath(p))
        if clave in vistas:
            continue
        vistas.add(clave)
        try:
            if os.path.islink(p):
                continue
            if os.path.isfile(p):
                presente = True
                total += os.path.getsize(p)
            elif os.path.isdir(p):
                presente = True
                t, ok = tamano_carpeta(p, 20)
                total += t
                completo = completo and ok
        except OSError:
            pass
    return {"id": cat["id"], "titulo": cat["titulo"], "detalle": cat["detalle"], "riesgo": cat["riesgo"],
            "defecto": cat["defecto"], "bytes": total, "completo": completo, "presente": presente}


def etiqueta_volumen(unidad):
    try:
        buf = ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(unidad + "\\", buf, 261, None, None, None, None, 0)
        return buf.value if ok else ""
    except Exception:
        return ""


# ---------- Limpieza: borrar (con todas las salvaguardas) ----------
def bases_permitidas():
    """Carpetas dentro de las cuales Nanix puede borrar. Todo lo demás está prohibido."""
    bases = []
    for v in ("LOCALAPPDATA", "ProgramData", "SystemRoot"):
        r = os.environ.get(v)
        if r:
            bases.append(os.path.normcase(os.path.abspath(r)))
    return bases


def ruta_permitida(p, bases=None):
    """True solo si p está DENTRO de una base permitida y no hay enlaces/accesos directos por el medio."""
    bases = bases if bases is not None else bases_permitidas()
    a = os.path.normcase(os.path.abspath(p))
    if os.path.normcase(os.path.realpath(p)) != a:
        return False
    return any(a.startswith(b + os.sep) and a != b for b in bases)


def es_propio(nombre):
    """Cosas de Nanix y de su ventana que no hay que tocar en Temp."""
    return nombre.lower().startswith(("pywebview", "nanix", "_mei"))


def borrar_dentro(ruta, est, min_edad=0, ahora=None, nivel=0):
    """Borra el CONTENIDO de una carpeta (no la carpeta). Salta lo que esté en uso y no sigue enlaces."""
    import stat
    import time
    ahora = ahora if ahora is not None else time.time()
    try:
        entradas = list(os.scandir(ruta))
    except OSError:
        est["saltados"] += 1
        return
    for e in entradas:
        try:
            if nivel == 0 and es_propio(e.name):
                est["saltados"] += 1
                continue
            es_enlace = e.is_symlink() or getattr(e, "is_junction", lambda: False)()
            if es_enlace:
                est["saltados"] += 1
                continue
            if e.is_dir(follow_symlinks=False):
                if nivel > 40:
                    est["saltados"] += 1
                    continue
                borrar_dentro(e.path, est, min_edad, ahora, nivel + 1)
                try:
                    os.rmdir(e.path)  # solo se quita si ha quedado vacía
                except OSError:
                    pass
            else:
                info = e.stat(follow_symlinks=False)
                if min_edad and ahora - info.st_mtime < min_edad:
                    est["saltados"] += 1
                    continue
                try:
                    os.chmod(e.path, stat.S_IWRITE)
                except OSError:
                    pass
                os.remove(e.path)
                est["bytes"] += info.st_size
                est["archivos"] += 1
        except OSError:
            est["saltados"] += 1


def limpiar_categoria(cat, unidad):
    """Limpia una categoría. Devuelve {id, liberado, archivos, saltados}."""
    est = {"bytes": 0, "archivos": 0, "saltados": 0}
    if cat["id"] == "papelera":
        antes = medir_categoria(cat, unidad)["bytes"]
        letra = unidad[0] if unidad and unidad[0].isalpha() else "C"
        powershell("try{Clear-RecycleBin -DriveLetter '%s' -Force}catch{}" % letra, 90)
        despues = medir_categoria(cat, unidad)["bytes"]
        est["bytes"] = max(0, antes - despues)
    else:
        vistas = set()
        for r in cat["rutas"]:
            for p in _expandir_ruta(r):
                clave = os.path.normcase(os.path.abspath(p))
                if clave in vistas:
                    continue
                vistas.add(clave)
                if not os.path.lexists(p):
                    continue
                if not ruta_permitida(p):
                    est["saltados"] += 1
                    continue
                try:
                    if os.path.isfile(p):
                        tam = os.path.getsize(p)
                        os.remove(p)
                        est["bytes"] += tam
                        est["archivos"] += 1
                    elif os.path.isdir(p):
                        borrar_dentro(p, est, min_edad=3600 if cat["id"] == "temp" else 0)
                except OSError:
                    est["saltados"] += 1
    return {"id": cat["id"], "titulo": cat["titulo"], "liberado": est["bytes"],
            "archivos": est["archivos"], "saltados": est["saltados"]}


def anotar_registro(linea):
    """Apunta lo que hace Nanix en un archivo de texto, para que se pueda revisar."""
    try:
        carpeta = os.path.join(os.environ.get("LOCALAPPDATA", BASE), "Nanix")
        os.makedirs(carpeta, exist_ok=True)
        with open(os.path.join(carpeta, "registro.txt"), "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except OSError:
        pass


# ---------- Historial de cambios de Nanix (para poder revertir uno a uno) ----------
def ruta_cambios():
    return os.path.join(os.environ.get("LOCALAPPDATA", BASE), "Nanix", "cambios.json")


AJUSTES_NANIX_BASE = {"telaranas": True, "brillo": True}


def ruta_ajustes_nanix():
    return os.path.join(os.environ.get("LOCALAPPDATA", BASE), "Nanix", "ajustes.json")


def leer_ajustes_nanix():
    r = dict(AJUSTES_NANIX_BASE)
    try:
        with open(ruta_ajustes_nanix(), "r", encoding="utf-8") as f:
            d = json.load(f)
        for k in r:
            if isinstance(d.get(k), bool):
                r[k] = d[k]
        if d.get("idioma") in ("es", "en"):
            r["idioma"] = d["idioma"]
    except (OSError, ValueError, AttributeError):
        pass
    return r


def cargar_cambios():
    try:
        with open(ruta_cambios(), "r", encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, list) else []
    except (OSError, ValueError):
        return []


def guardar_cambios(lista):
    try:
        os.makedirs(os.path.dirname(ruta_cambios()), exist_ok=True)
        with open(ruta_cambios(), "w", encoding="utf-8") as f:
            json.dump(lista[-300:], f, ensure_ascii=False, indent=1)
        return True
    except OSError:
        return False


def registrar_cambio(area, ref, titulo, antes, despues):
    import time
    import uuid
    lista = cargar_cambios()
    c = {"id": uuid.uuid4().hex[:10], "fecha": time.strftime("%Y-%m-%d %H:%M:%S"), "area": area, "ref": ref,
         "titulo": titulo, "antes": antes, "despues": despues, "revertido": False}
    lista.append(c)
    guardar_cambios(lista)
    return c


# ---------- Programas de inicio ----------
_HIVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_HIVE_APR = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"

FUENTES_INICIO = [
    {"clave": "hkcu_run", "hive": "HKCU", "ruta": _HIVE_RUN, "aprobado": _HIVE_APR + r"\Run"},
    {"clave": "hklm_run", "hive": "HKLM", "ruta": _HIVE_RUN, "aprobado": _HIVE_APR + r"\Run"},
    {"clave": "hklm_run32", "hive": "HKLM", "ruta": r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
     "aprobado": _HIVE_APR + r"\Run32"},
]

PS_TAREAS = (
    "$r=@(Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft\\*' -and "
    "($_.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' }) } | ForEach-Object {"
    "$a=$_.Actions | Select-Object -First 1;"
    "@{nombre=$_.TaskName;ruta=$_.TaskPath;activo=($_.State -ne 'Disabled');cmd=$a.Execute;args=$a.Arguments}});"
    "ConvertTo-Json -InputObject $r -Compress -Depth 3"
)

_RE_PROTEGIDO = r"securityhealth|windows ?defender|msmpeng|windowssecurity"
_RE_RECOMENDADO = (r"discord|steam|spotify|teams|skype|epic ?games|adobe|creative ?cloud|zoom|torrent|"
                   r"ubisoft|\borigin\b|ea ?app|battle\.net|cortana|yourphone|phone ?link")


def _hive_winreg(nombre):
    import winreg
    return {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[nombre]


def reg_leer(hive, ruta):
    """Valores de una clave del registro: {nombre: dato}. Vacío si no existe."""
    import winreg
    salida = {}
    try:
        with winreg.OpenKey(_hive_winreg(hive), ruta) as k:
            i = 0
            while True:
                try:
                    nombre, dato, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                salida[nombre] = dato
                i += 1
    except OSError:
        pass
    return salida


def reg_escribir_binario(hive, ruta, nombre, datos):
    import winreg
    with winreg.CreateKeyEx(_hive_winreg(hive), ruta, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, nombre, 0, winreg.REG_BINARY, bytes(datos))


def aprobado_activo(dato):
    """En StartupApproved, un primer byte impar (03, 07...) significa desactivado."""
    return not (isinstance(dato, (bytes, bytearray)) and len(dato) > 0 and dato[0] % 2 == 1)


def datos_aprobado(activo):
    import struct
    import time
    if activo:
        return b"\x02" + b"\x00" * 11
    filetime = int((time.time() + 11644473600) * 10000000)
    return b"\x03\x00\x00\x00" + struct.pack("<Q", filetime)


def exe_de_comando(cmd):
    """Saca la ruta del programa de una línea de comando del registro."""
    import re
    c = os.path.expandvars((cmd or "").strip())
    if c.startswith('"'):
        fin = c.find('"', 1)
        return c[1:fin] if fin > 1 else ""
    m = re.match(r"(.+?\.(?:exe|bat|cmd|com|lnk))(?:\s|$)", c, re.I)
    return m.group(1) if m else c.split(" ")[0]


def _dirs_genericos():
    g = {os.path.normcase(os.path.abspath("C:\\"))}
    for v in ("ProgramFiles", "ProgramFiles(x86)", "SystemRoot", "LOCALAPPDATA", "APPDATA", "ProgramData", "USERPROFILE"):
        r = os.environ.get(v)
        if r:
            g.add(os.path.normcase(os.path.abspath(r)))
    r = os.environ.get("SystemRoot")
    if r:
        g.add(os.path.normcase(os.path.abspath(os.path.join(r, "System32"))))
    return g


def ram_por_programa(exes):
    """Suma la RAM de los procesos abiertos que pertenecen a cada programa. {exe: bytes o None}."""
    procesos = []
    try:
        for p in psutil.process_iter(["exe", "memory_info"]):
            inf = p.info
            if inf.get("exe") and inf.get("memory_info"):
                procesos.append((os.path.normcase(inf["exe"]), inf["memory_info"].rss))
    except Exception:
        pass
    genericos = _dirs_genericos()
    res = {}
    for exe in exes:
        if not exe:
            res[exe] = None
            continue
        e = os.path.normcase(os.path.abspath(exe))
        d = os.path.dirname(e)
        total, hay = 0, False
        for ruta, rss in procesos:
            if ruta == e or (d not in genericos and ruta.startswith(d + os.sep)):
                total += rss
                hay = True
        res[exe] = total if hay else None
    return res


def editores_de(exes):
    """Fabricante de cada programa (campo 'Compañía' del .exe). {exe: texto}."""
    rutas = [e for e in dict.fromkeys(exes) if e and os.path.isfile(e)]
    if not rutas:
        return {}
    lista = ",".join("'%s'" % r.replace("'", "''") for r in rutas)
    codigo, salida, _ = powershell(
        "$p=@(%s);$o=@{};foreach($x in $p){try{$o[$x]=[string](Get-Item -LiteralPath $x).VersionInfo.CompanyName}"
        "catch{$o[$x]=''}};ConvertTo-Json -InputObject $o -Compress" % lista, 40)
    try:
        return json.loads(salida) if codigo == 0 and salida else {}
    except ValueError:
        return {}


def impacto_por_ram(b):
    if b is None:
        return "sindato"
    if b >= 300 * 1048576:
        return "alto"
    if b >= 100 * 1048576:
        return "medio"
    return "bajo"


def listar_inicio(con_extras=True):
    """Todos los programas que arrancan con Windows (registro, carpetas de inicio y tareas)."""
    import re
    entradas = []

    def nueva(**kw):
        nombre = kw["nombre"]
        base = "%s %s" % (nombre, kw.get("comando", ""))
        kw["protegido"] = bool(re.search(_RE_PROTEGIDO, base, re.I))
        kw["recomendado"] = (not kw["protegido"]) and bool(re.search(_RE_RECOMENDADO, base, re.I))
        entradas.append(kw)

    for f in FUENTES_INICIO:
        valores = reg_leer(f["hive"], f["ruta"])
        aprob = reg_leer(f["hive"], f["aprobado"])
        for nombre, cmd in valores.items():
            if not nombre or not isinstance(cmd, str):
                continue
            nueva(id="reg|%s|%s" % (f["clave"], nombre), nombre=nombre, comando=cmd, origen="Registro",
                  activo=aprobado_activo(aprob.get(nombre)), tipo="reg", hive=f["hive"],
                  aprobado=f["aprobado"], clave_reg=nombre, exe=exe_de_comando(cmd))
    carpetas = [
        ("carpeta_usuario", "HKCU", os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")),
        ("carpeta_comun", "HKLM", os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs\StartUp")),
    ]
    for clave, hive, carpeta in carpetas:
        aprob = reg_leer(hive, _HIVE_APR + r"\StartupFolder")
        try:
            archivos = os.listdir(carpeta)
        except OSError:
            archivos = []
        for fn in archivos:
            if fn.lower() == "desktop.ini":
                continue
            nueva(id="car|%s|%s" % (clave, fn), nombre=os.path.splitext(fn)[0], comando=os.path.join(carpeta, fn),
                  origen="Carpeta de inicio", activo=aprobado_activo(aprob.get(fn)), tipo="reg", hive=hive,
                  aprobado=_HIVE_APR + r"\StartupFolder", clave_reg=fn, exe="")
    codigo, salida, _ = powershell(PS_TAREAS, 40)
    tareas = []
    if codigo == 0 and salida:
        try:
            tareas = json.loads(salida)
            if isinstance(tareas, dict):
                tareas = [tareas]
        except ValueError:
            tareas = []
    for t in tareas:
        cmd = ('"%s" %s' % (t.get("cmd") or "", t.get("args") or "")).strip()
        nueva(id="tar|%s%s" % (t.get("ruta") or "\\", t.get("nombre") or ""), nombre=t.get("nombre") or "(tarea)",
              comando=cmd, origen="Tarea programada", activo=bool(t.get("activo")), tipo="tarea",
              ruta_tarea=t.get("ruta") or "\\", nombre_tarea=t.get("nombre") or "", exe=exe_de_comando(cmd))
    if con_extras:
        exes = [e["exe"] for e in entradas]
        ed = editores_de(exes)
        ram = ram_por_programa(exes)
        for e in entradas:
            e["editor"] = (ed.get(e["exe"]) or "").strip()
            e["ram"] = ram.get(e["exe"])
            e["impacto"] = impacto_por_ram(e["ram"])
    return entradas


def nombre_legible(nombre, origen):
    """Quita códigos raros de los nombres de tareas programadas (solo para mostrar)."""
    n = nombre or ""
    if origen != "Tarea programada":
        return n
    n = re.sub(r"\{[0-9A-Fa-f-]{8,}\}", "", n)
    n = re.sub(r"[-_ ]?S-1-5-[\d-]+", "", n)
    n = re.sub(r"Task(MachineCore|MachineUA|User)?$", "", n).strip(" -_")
    if " " not in n:
        n = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n)
    return n or nombre


def publico_inicio(e):
    """Lo que ve la pantalla de cada programa (sin datos internos del registro)."""
    d = {k: e.get(k) for k in ("id", "nombre", "editor", "origen", "activo", "protegido", "recomendado", "ram", "impacto")}
    d["nombre"] = nombre_legible(e.get("nombre"), e.get("origen"))
    return d


# ---------- Rendimiento ----------
def _V(hive, ruta, nombre, tipo, on, off, defecto):
    """Un valor del registro que forma parte de un ajuste. off=None significa 'borrar el valor'."""
    return {"hive": hive, "ruta": ruta, "nombre": nombre, "tipo": tipo, "on": on, "off": off, "defecto": defecto}


_GB = r"Software\Microsoft\GameBar"
_GCS = r"System\GameConfigStore"
_GDVR = r"Software\Microsoft\Windows\CurrentVersion\GameDVR"
_PERS = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_SYSMAIN = r"SYSTEM\CurrentControlSet\Services\SysMain"
_GFX = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"

AJUSTES = [
    {"id": "plan_nanix", "tipo": "plan", "cat": "Energía", "riesgo": 1, "win": "10·11", "reinicio": False,
     "titulo": "Plan de energía Nanix",
     "desc": "Crea un plan propio de máximo rendimiento y lo activa. No toca tu plan actual y se puede quitar. En un portátil gasta más batería."},
    {"id": "modo_juego", "tipo": "registro", "cat": "Gaming", "riesgo": 1, "win": "10·11", "reinicio": False,
     "titulo": "Modo de juego de Windows",
     "desc": "Da prioridad a los juegos y evita interrupciones mientras juegas. Suele venir activado ya.",
     "valores": [_V("HKCU", _GB, "AutoGameModeEnabled", "dword", 1, 0, 1),
                 _V("HKCU", _GB, "AllowAutoGameMode", "dword", 1, 0, 1)]},
    {"id": "game_dvr", "tipo": "registro", "cat": "Gaming", "riesgo": 1, "win": "10·11", "reinicio": False,
     "titulo": "Desactivar grabación en segundo plano de Xbox",
     "desc": "Libera algo de CPU y GPU si no grabas partidas con Windows. Con mando de Xbox, puede salir un aviso al pulsar su botón central.",
     "valores": [_V("HKCU", _GCS, "GameDVR_Enabled", "dword", 0, 1, 1),
                 _V("HKCU", _GDVR, "AppCaptureEnabled", "dword", 0, 1, 1)]},
    {"id": "hags", "tipo": "registro", "cat": "GPU", "riesgo": 2, "win": "10·11", "reinicio": True,
     "titulo": "Programación de GPU acelerada por hardware",
     "desc": "Puede mejorar los FPS en gráficas recientes y empeorarlos en otras. Hay que reiniciar el PC. Si notas problemas, se revierte desde el Historial.",
     "valores": [_V("HKLM", _GFX, "HwSchMode", "dword", 2, None, None)]},
    {"id": "sysmain", "tipo": "registro", "cat": "Sistema", "riesgo": 2, "win": "10·11", "reinicio": False,
     "servicio": "SysMain",
     "titulo": "Desactivar SysMain (Superfetch)",
     "desc": "Útil con SSD, donde casi no aporta. En un disco duro puede empeorar la carga de programas.",
     "valores": [_V("HKLM", _SYSMAIN, "Start", "dword", 4, 2, 2)]},
    {"id": "transparencias", "tipo": "registro", "cat": "Visual", "riesgo": 1, "win": "10·11", "reinicio": False,
     "titulo": "Reducir transparencias y animaciones",
     "desc": "Interfaz más ágil, con menos efectos visuales. Se nota del todo al cerrar sesión y volver a entrar.",
     "valores": [_V("HKCU", _PERS, "EnableTransparency", "dword", 0, 1, 1),
                 _V("HKCU", r"Control Panel\Desktop\WindowMetrics", "MinAnimate", "sz", "0", "1", "1")]},
]
_AJ_POR_ID = {a["id"]: a for a in AJUSTES}

# ---------- Privacidad (mismo motor que Rendimiento) ----------
_CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
_POL_DC = r"SOFTWARE\Policies\Microsoft\Windows\DataCollection"
_POL_SYS = r"SOFTWARE\Policies\Microsoft\Windows\System"
_SUGERENCIAS = ["ContentDeliveryAllowed", "SystemPaneSuggestionsEnabled", "SoftLandingEnabled",
                "RotatingLockScreenOverlayEnabled", "OemPreInstalledAppsEnabled", "PreInstalledAppsEnabled",
                "SilentInstalledAppsEnabled", "SubscribedContent-310093Enabled", "SubscribedContent-338388Enabled",
                "SubscribedContent-338389Enabled", "SubscribedContent-338393Enabled", "SubscribedContent-353694Enabled",
                "SubscribedContent-353696Enabled"]

AJUSTES_PRIV = [
    {"id": "p_telemetria", "tipo": "registro", "cat": "Telemetría", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "Telemetría al mínimo permitido",
     "desc": "Reduce los datos de diagnóstico que Windows envía. En Home y Pro no se puede apagar del todo: Windows siempre envía un mínimo.",
     "nota": "No afecta al uso normal del PC.",
     "valores": [_V("HKLM", _POL_DC, "AllowTelemetry", "dword", 0, None, None)]},
    {"id": "p_diagtrack", "tipo": "registro", "cat": "Telemetría", "riesgo": 2, "win": "10·11", "reinicio": False, "rec": False,
     "estricto": True, "servicio": "DiagTrack",
     "titulo": "Servicio DiagTrack",
     "desc": "Detiene el servicio de experiencias del usuario conectado y telemetría.",
     "nota": "Puede afectar a algunas funciones de diagnóstico.",
     "valores": [_V("HKLM", r"SYSTEM\CurrentControlSet\Services\DiagTrack", "Start", "dword", 4, 2, 2)]},
    {"id": "p_publicidad", "tipo": "registro", "cat": "Anuncios", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "ID de publicidad",
     "desc": "Evita que las apps te sigan con un identificador para mostrarte anuncios.",
     "nota": "Solo quita anuncios personalizados.",
     "valores": [_V("HKCU", r"Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo", "Enabled", "dword", 0, 1, 1)]},
    {"id": "p_sugerencias", "tipo": "registro", "cat": "Anuncios", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "Sugerencias y anuncios de Windows",
     "desc": "Quita sugerencias en Inicio, en la pantalla de bloqueo y en las notificaciones, y las apps promocionadas.",
     "nota": "Interfaz más limpia, sin perder funciones.",
     "valores": [_V("HKCU", _CDM, n, "dword", 0, 1, 1) for n in _SUGERENCIAS]},
    {"id": "p_actividad", "tipo": "registro", "cat": "Historial", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": False,
     "estricto": True,
     "titulo": "Historial de actividad",
     "desc": "Deja de registrar qué apps y archivos abres y de enviarlo a Microsoft.",
     "nota": "Quita la función de línea de tiempo.",
     "valores": [_V("HKLM", _POL_SYS, "EnableActivityFeed", "dword", 0, None, None),
                 _V("HKLM", _POL_SYS, "PublishUserActivities", "dword", 0, None, None),
                 _V("HKLM", _POL_SYS, "UploadUserActivities", "dword", 0, None, None)]},
    {"id": "p_busqueda_web", "tipo": "registro", "cat": "Búsqueda", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "Búsqueda web en el menú Inicio",
     "desc": "Lo que escribes en el buscador de Windows no se envía a Bing.",
     "nota": "La búsqueda local sigue igual.",
     "valores": [_V("HKCU", r"Software\Policies\Microsoft\Windows\Explorer", "DisableSearchBoxSuggestions", "dword", 1, None, None),
                 _V("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Search", "BingSearchEnabled", "dword", 0, 1, 1)]},
    {"id": "p_errores", "tipo": "registro", "cat": "Servicios", "riesgo": 2, "win": "10·11", "reinicio": False, "rec": False,
     "estricto": True,
     "titulo": "Informes de errores de Windows",
     "desc": "No envía informes de fallos a Microsoft. Puede dificultar diagnosticar problemas.",
     "nota": "Más difícil resolver cierres inesperados.",
     "valores": [_V("HKLM", r"SOFTWARE\Microsoft\Windows\Windows Error Reporting", "Disabled", "dword", 1, None, None)]},
    {"id": "p_recall", "tipo": "registro", "cat": "Servicios", "riesgo": 1, "win": "11", "reinicio": False, "rec": True,
     "min_build": 22000,
     "titulo": "Recall y capturas con IA",
     "desc": "Evita que Windows guarde capturas periódicas de tu pantalla. Solo existe en equipos Copilot+.",
     "nota": "Probablemente no está en tu equipo: se deja por si acaso.",
     "valores": [_V("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsAI", "DisableAIDataAnalysis", "dword", 1, None, None)]},
]
for _a in AJUSTES_PRIV:
    _AJ_POR_ID[_a["id"]] = _a

_PLAN_ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
_PLAN_ALTO = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
_PLAN_EQUILIBRADO = "381b4222-f694-41f0-9685-ff5bb260df2e"
_RE_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _tipo_reg(nombre):
    import winreg
    return winreg.REG_DWORD if nombre == "dword" else winreg.REG_SZ


def reg_info(hive, ruta, nombre):
    """(existe, dato, tipo) de un valor del registro."""
    import winreg
    try:
        with winreg.OpenKey(_hive_winreg(hive), ruta) as k:
            dato, tipo = winreg.QueryValueEx(k, nombre)
        return True, dato, tipo
    except OSError:
        return False, None, None


def reg_poner(hive, ruta, nombre, tipo, dato):
    import winreg
    with winreg.CreateKeyEx(_hive_winreg(hive), ruta, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, nombre, 0, tipo, dato)


def reg_quitar(hive, ruta, nombre):
    import winreg
    try:
        with winreg.OpenKey(_hive_winreg(hive), ruta, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, nombre)
    except OSError:
        pass


def powercfg(args, tiempo=20):
    """Ejecuta powercfg y devuelve (código, texto con salida y errores)."""
    try:
        try:
            pagina = "cp%d" % ctypes.windll.kernel32.GetOEMCP()
        except Exception:
            pagina = "cp850"
        r = subprocess.run(["powercfg"] + list(args), capture_output=True, text=True, encoding=pagina,
                           errors="replace", timeout=tiempo, creationflags=SIN_VENTANA)
        return r.returncode, ((r.stdout or "") + " " + (r.stderr or "")).strip()
    except Exception as ex:
        return -1, str(ex)


def planes_energia():
    """Lista [(guid, nombre, activo)] de los planes de energía de Windows."""
    salida = []
    for linea in powercfg(["/list"])[1].splitlines():
        g = _RE_GUID.search(linea)
        if not g:
            continue
        m = re.search(r"\((.*)\)", linea)
        salida.append((g.group(0).lower(), (m.group(1) if m else "").strip(), linea.rstrip().endswith("*")))
    return salida


def plan_activo():
    for g, n, act in planes_energia():
        if act:
            return g, n
    return None, ""


def estado_ajuste(t):
    """True si el ajuste está aplicado ahora mismo."""
    if t["tipo"] == "plan":
        return plan_activo()[1].lower() == "nanix"
    if t["tipo"] == "energia_adaptador":
        return energia_adaptador(adaptador_activo()) == "Disabled"
    if t["tipo"] == "adaptador_prop":
        p = props_adaptador(adaptador_activo(), t["claves"])
        return bool(p) and all(v == "0" for v in p.values())
    for v in t["valores"]:
        existe, dato, _ = reg_info(v["hive"], v["ruta"], v["nombre"])
        actual = dato if existe else v["defecto"]
        if actual != v["on"]:
            return False
    return True


def estado_servicio(nombre):
    """'running', 'stopped', 'stop_pending'... o '' si no se puede leer."""
    try:
        return psutil.win_service_get(nombre).status()
    except Exception:
        return ""


def _esperar_servicio(nombre, valen, segundos):
    """Espera a que el servicio llegue a uno de esos estados. Devuelve el último estado leído."""
    fin = time.time() + segundos
    while True:
        s = estado_servicio(nombre)
        if s in valen or not s or time.time() >= fin:
            return s
        time.sleep(0.3)


def _servicio(nombre, arrancar, inicio=2):
    """Arranca o detiene un servicio y espera a que termine: en PCs lentos tarda varios segundos."""
    if not arrancar:
        ejecutar(["sc", "stop", nombre], 20)
        _esperar_servicio(nombre, ("stopped",), 30)
        return
    _esperar_servicio(nombre, ("stopped", "running"), 30)   # si aún se está deteniendo, Windows rechaza arrancarlo
    ejecutar(["sc", "start", nombre], 20)
    if _esperar_servicio(nombre, ("running",), 5) == "running":
        return
    if estado_servicio(nombre) == "stopped":
        # Si Windows arrancó con el servicio desactivado, hay que decirle que ya no lo está.
        ejecutar(["sc", "config", nombre, "start=", "demand" if inicio == 3 else "auto"], 20)
        ejecutar(["sc", "start", nombre], 20)
    _esperar_servicio(nombre, ("running",), 20)


def aplicar_ajuste(t, activar):
    """Aplica o quita un ajuste. Devuelve cómo estaba antes (para poder revertir)."""
    if t["tipo"] == "energia_adaptador":
        ad = adaptador_activo()
        previo = energia_adaptador(ad)
        if previo == "Unsupported":
            raise RuntimeError("tu adaptador no permite este ajuste")
        objetivo = "Disabled" if activar else "Enabled"
        try:
            wmi_energia(ad["nombre"], not activar)
            if energia_adaptador(ad) == objetivo:
                return {"nombre": ad["nombre"], "metodo": "wmi", "valor": previo}
        except Exception:
            pass
        sub, pnp = clave_pnp(ad["guid"])
        if not sub:
            raise RuntimeError("Windows no permite cambiar este ajuste en tu tarjeta")
        base = pnp or 0
        poner_pnp(sub, (base | 0x18) if activar else (base & ~0x18))
        reiniciar_adaptador(ad["nombre"])
        return {"nombre": ad["nombre"], "metodo": "registro", "guid": ad["guid"], "sub": sub, "pnp": pnp}
    if t["tipo"] == "adaptador_prop":
        ad = adaptador_activo()
        previo = props_adaptador(ad, t["claves"])
        if not previo:
            raise RuntimeError("tu tarjeta de red no tiene este ajuste")
        objetivo = {k: ("0" if activar else "1") for k in previo}
        poner_props_adaptador(ad["nombre"], objetivo)
        esperar_adaptador(ad["nombre"])
        if props_por_nombre(ad["nombre"], t["claves"]) != objetivo:
            try:
                poner_props_adaptador(ad["nombre"], previo)
                esperar_adaptador(ad["nombre"])
            except Exception:
                pass
            raise RuntimeError("el cambio no quedó aplicado (se ha dejado como estaba)")
        return {"nombre": ad["nombre"], "props": previo}
    if t["tipo"] == "plan":
        if activar:
            anterior, _ = plan_activo()
            nuevo, detalle = None, ""
            for origen in (_PLAN_ULTIMATE, _PLAN_ALTO):
                cod, salida = powercfg(["-duplicatescheme", origen])
                nuevo = _RE_GUID.search(salida or "")
                if nuevo:
                    break
                detalle = (salida or "sin respuesta")[:160]
            if not nuevo:
                raise RuntimeError("Windows no permite crear este plan en tu equipo (powercfg dijo: %s)" % detalle)
            guid = nuevo.group(0).lower()
            powercfg(["-changename", guid, "Nanix", "Plan de energía de Nanix"])
            powercfg(["-setactive", guid])
            if plan_activo()[0] != guid:
                powercfg(["-delete", guid])
                raise RuntimeError("no se pudo activar el plan")
            return {"anterior": anterior, "nanix": guid}
        return revertir_ajuste(t, {"anterior": None, "nanix": None}) or {}
    antes = []
    for v in t["valores"]:
        existe, dato, tipo = reg_info(v["hive"], v["ruta"], v["nombre"])
        antes.append({"hive": v["hive"], "ruta": v["ruta"], "nombre": v["nombre"], "existia": existe,
                      "dato": dato, "tipo": tipo})
    for v in t["valores"]:
        objetivo = v["on"] if activar else v["off"]
        if objetivo is None:
            reg_quitar(v["hive"], v["ruta"], v["nombre"])
        else:
            reg_poner(v["hive"], v["ruta"], v["nombre"], _tipo_reg(v["tipo"]), objetivo)
    if t.get("servicio"):
        _servicio(t["servicio"], not activar)
    return antes


def revertir_ajuste(t, antes):
    """Deja el ajuste como estaba según lo guardado."""
    if t["tipo"] == "energia_adaptador":
        antes = antes or {}
        if antes.get("metodo") == "wmi":
            wmi_energia(antes["nombre"], antes.get("valor") != "Disabled")
        elif antes.get("sub"):
            poner_pnp(antes["sub"], antes.get("pnp"))
            reiniciar_adaptador(antes["nombre"])
        return None
    if t["tipo"] == "adaptador_prop":
        if (antes or {}).get("props"):
            poner_props_adaptador(antes["nombre"], antes["props"])
            esperar_adaptador(antes["nombre"])
        return None
    if t["tipo"] == "plan":
        planes = planes_energia()
        existentes = {g for g, _, _ in planes}
        destino = (antes or {}).get("anterior")
        if destino not in existentes:
            destino = _PLAN_EQUILIBRADO if _PLAN_EQUILIBRADO in existentes else None
        if destino:
            powercfg(["-setactive", destino])
        for g, n, _ in planes:
            if n.lower() == "nanix" and g != plan_activo()[0]:
                powercfg(["-delete", g])
        return None
    for a in antes:
        if a["existia"]:
            reg_poner(a["hive"], a["ruta"], a["nombre"], a["tipo"], a["dato"])
        else:
            reg_quitar(a["hive"], a["ruta"], a["nombre"])
    if t.get("servicio"):
        arrancado = next((a["dato"] for a in antes if a["nombre"] == "Start"), 2)
        _servicio(t["servicio"], arrancado != 4, arrancado)
    return None


def info_hardware_rend():
    """Datos para saber qué conviene recomendar: ¿SSD? ¿sobremesa?"""
    ssd = False
    try:
        d = lista_json(powershell(PS_DISCO_C, 30)[1])
        d = d[0] if d else {}
        ssd = (d.get("bus") or "").lower() == "nvme" or (d.get("tipo") or "").upper() == "SSD"
    except Exception:
        pass
    try:
        escritorio = psutil.sensors_battery() is None
    except Exception:
        escritorio = True
    return {"ssd": ssd, "escritorio": escritorio}


def recomendar_ajuste(t, hw):
    """(¿recomendado?, nota corta para el usuario)."""
    i = t["id"]
    if "rec" in t:
        return t["rec"], t.get("nota", "")
    if i in ("modo_juego", "game_dvr"):
        return True, ""
    if i == "plan_nanix":
        if re.search(r"m.{1,2}ximo|ultimate|alto rendimiento|high performance", hw.get("plan", ""), re.I):
            return False, "Ya usas «%s»: no hace falta cambiarlo." % hw["plan"]
        return (True, "Tu equipo es de sobremesa: aprovecha el plan sin límites.") if hw["escritorio"] else (False, "Parece un portátil: gastará más batería.")
    if i == "sysmain":
        return (True, "Tu disco de Windows es SSD.") if hw["ssd"] else (False, "Tu disco no parece SSD: mejor déjalo como está.")
    return False, ""


# ---------- Debloat ----------
def _D(id, titulo, editor, cat, riesgo, rec, desc, nota):
    return {"id": id, "titulo": titulo, "editor": editor, "cat": cat, "riesgo": riesgo, "rec": rec, "desc": desc, "nota": nota}


# Lista CERRADA: Nanix solo puede desinstalar estas apps. Nunca Edge, OneDrive ni nada que no sea una app de la Store.
CATALOGO_DEBLOAT = [
    _D("Microsoft.MicrosoftSolitaireCollection", "Microsoft Solitaire Collection", "Microsoft", "Juegos", 1, True,
       "Juegos de cartas con anuncios que se instalan solos con Windows.", "Se puede volver a instalar cuando quieras."),
    _D("king.com.CandyCrushSaga", "Candy Crush Saga", "Terceros", "Juegos", 1, True,
       "Juego promocional que Windows o el fabricante instalan por defecto.", "Típico bloatware de fábrica."),
    _D("king.com.CandyCrushSodaSaga", "Candy Crush Soda Saga", "Terceros", "Juegos", 1, True,
       "Juego promocional que Windows o el fabricante instalan por defecto.", "Típico bloatware de fábrica."),
    _D("king.com.CandyCrushFriends", "Candy Crush Friends", "Terceros", "Juegos", 1, True,
       "Juego promocional que Windows o el fabricante instalan por defecto.", "Típico bloatware de fábrica."),
    _D("Microsoft.BingNews", "Noticias de Microsoft", "Microsoft", "Microsoft", 1, True,
       "App de noticias que recibe contenido y anuncios en segundo plano.", "Sin pérdida de funciones del sistema."),
    _D("Microsoft.BingWeather", "El Tiempo de Microsoft", "Microsoft", "Microsoft", 1, True,
       "App del tiempo. Si usas otra, esta solo ocupa espacio.", "Sin pérdida de funciones del sistema."),
    _D("Clipchamp.Clipchamp", "Clipchamp", "Microsoft", "Microsoft", 1, True,
       "Editor de vídeo preinstalado. Si no lo usas, solo ocupa espacio.", "Sin pérdida de funciones del sistema."),
    _D("Microsoft.549981C3F5F10", "Cortana", "Microsoft", "Microsoft", 1, True,
       "Asistente que Microsoft ya ha dejado de desarrollar.", "Obsoleto: no afecta al uso normal."),
    _D("MicrosoftTeams", "Microsoft Teams (personal)", "Microsoft", "Microsoft", 1, True,
       "Versión de chat personal que se inicia con Windows.", "También puede salir en Programas de inicio."),
    _D("Microsoft.Getstarted", "Consejos de Windows", "Microsoft", "Microsoft", 1, True,
       "App de consejos de bienvenida que casi nadie abre.", "Sin pérdida de funciones del sistema."),
    _D("Microsoft.WindowsFeedbackHub", "Centro de opiniones", "Microsoft", "Microsoft", 1, True,
       "Sirve para enviar comentarios a Microsoft.", "Sin pérdida de funciones del sistema."),
    _D("Microsoft.MixedReality.Portal", "Portal de realidad mixta", "Microsoft", "Microsoft", 1, True,
       "Solo sirve si usas gafas de realidad mixta de Windows.", "Sin gafas de realidad mixta, no se usa."),
    _D("Microsoft.SkypeApp", "Skype", "Microsoft", "Microsoft", 1, True,
       "Skype ha sido sustituido por Teams. Solo quítalo si no lo usas.", "Comprueba que no lo usas para llamadas."),
    _D("Microsoft.MicrosoftOfficeHub", "Aplicación de Microsoft 365", "Microsoft", "Microsoft", 1, False,
       "Acceso rápido a Office con anuncios. No es Office en sí.", "Tus programas de Office no se tocan."),
    _D("Microsoft.GetHelp", "Obtener ayuda", "Microsoft", "Microsoft", 1, False,
       "Sirve para hablar con el soporte de Microsoft.", "Algunas soluciones de problemas la usan."),
    _D("Microsoft.BingSearch", "Búsqueda de Bing", "Microsoft", "Microsoft", 1, False,
       "Resultados web en el buscador de Windows.", "La búsqueda local sigue funcionando."),
    _D("Microsoft.People", "Contactos", "Microsoft", "Microsoft", 1, False,
       "Libreta de contactos de Microsoft.", "Comprueba que no la usas con el correo."),
    _D("Microsoft.YourPhone", "Enlace con el móvil", "Microsoft", "Microsoft", 2, False,
       "Conecta tu móvil con el PC. Si lo usas, no lo quites.", "Perderás la conexión con el móvil."),
    _D("Microsoft.ZuneVideo", "Películas y TV", "Microsoft", "Microsoft", 1, False,
       "Reproductor de vídeo antiguo de Microsoft.", "Comprueba que no es tu reproductor."),
    _D("Microsoft.WindowsMaps", "Mapas de Windows", "Microsoft", "Microsoft", 1, False,
       "App de mapas de Microsoft.", "Sin pérdida de funciones del sistema."),
    _D("Microsoft.Todos", "Microsoft To Do", "Microsoft", "Microsoft", 1, False,
       "App de listas de tareas. Quítala solo si no la usas.", "Se pierden las listas no sincronizadas."),
    _D("Microsoft.PowerAutomateDesktop", "Power Automate", "Microsoft", "Microsoft", 1, False,
       "Automatización de tareas. Solo la usa quien la configura.", "Se pierden las automatizaciones guardadas."),
]
_DEB_POR_ID = {d["id"]: d for d in CATALOGO_DEBLOAT}

PS_DEBLOAT = (
    "$n=@(%s);"
    "$r=@(Get-AppxPackage | Where-Object { ($n -contains $_.Name) -and (-not $_.NonRemovable) } | ForEach-Object {"
    "@{nombre=$_.Name;completo=$_.PackageFullName;carpeta=$_.InstallLocation;version=[string]$_.Version}});"
    "ConvertTo-Json -InputObject $r -Compress"
) % ",".join("'%s'" % d["id"] for d in CATALOGO_DEBLOAT)


def apps_instaladas():
    """{nombre_paquete: {completo, carpeta, version}} solo de apps del catálogo."""
    codigo, salida, err = powershell(PS_DEBLOAT, 60)
    if codigo != 0:
        raise RuntimeError(err or "No se pudo leer la lista de apps")
    datos = {}
    for x in lista_json(salida):
        if isinstance(x, dict) and x.get("nombre") in _DEB_POR_ID and x.get("completo"):
            datos.setdefault(x["nombre"], x)
    return datos


def tamano_apps(datos):
    """{nombre: bytes o None}. Mide cada carpeta unos segundos como máximo; None si no se pudo leer."""
    from concurrent.futures import ThreadPoolExecutor

    def medir(item):
        nombre, x = item
        ruta = x.get("carpeta") or ""
        if not ruta or not os.path.isdir(ruta):
            return nombre, None
        total, completo = tamano_carpeta(ruta, 4)
        return nombre, (total if completo and total > 0 else None)

    with ThreadPoolExecutor(max_workers=6) as ex:
        return dict(ex.map(medir, list(datos.items())))


# ---------- Red ----------
_SYSPROF = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
AJUSTES_RED = [
    {"id": "r_throttling", "tipo": "registro", "cat": "Latencia", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "Quitar la limitación de red de Windows",
     "desc": "Windows frena un poco el tráfico mientras reproduce multimedia. Se puede desactivar. El efecto es pequeño.",
     "nota": "Sin coste en un PC de escritorio.",
     "valores": [_V("HKLM", _SYSPROF, "NetworkThrottlingIndex", "dword", 4294967295, None, None)]},
    {"id": "r_adaptador", "tipo": "energia_adaptador", "cat": "Adaptador", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "Evitar que el adaptador se apague",
     "desc": "Impide que Windows apague la tarjeta de red para ahorrar energía, lo que a veces causa cortes. La conexión se reinicia unos segundos al aplicarlo.",
     "nota": "Con cable, sin pérdida de funciones."},
]
AJUSTES_RED += [
    {"id": "r_delivery", "tipo": "registro", "cat": "Descargas", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "titulo": "No compartir tu conexión para actualizaciones",
     "desc": "Windows puede usar tu subida para enviar actualizaciones a otros PCs de Internet. Así solo descarga de Microsoft.",
     "nota": "Las actualizaciones siguen funcionando igual.",
     "valores": [_V("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode", "dword", 0, None, None)]},
    {"id": "r_eee", "tipo": "adaptador_prop", "cat": "Adaptador", "riesgo": 1, "win": "10·11", "reinicio": False, "rec": True,
     "claves": ["*EEE", "EEE", "EnableGreenEthernet", "GreenEthernet", "AdvancedEEE", "EEELinkAdvertisement"],
     "titulo": "Desactivar el Ethernet de bajo consumo",
     "desc": "Quita el ahorro de energía (EEE / Green Ethernet) de la tarjeta, que a veces provoca microcortes. La conexión se corta unos segundos al aplicarlo (puede llegar a 15).",
     "nota": "Solo en cable. Sin pérdida de velocidad."},
    {"id": "r_interrupciones", "tipo": "adaptador_prop", "cat": "Adaptador", "riesgo": 2, "win": "10·11", "reinicio": False, "rec": False,
     "claves": ["*InterruptModeration"],
     "titulo": "Desactivar la moderación de interrupciones",
     "desc": "La tarjeta avisa al procesador de cada paquete sin agruparlos. Baja un poco la latencia, a cambio de algo más de CPU. La conexión se corta unos segundos al aplicarlo (puede llegar a 15).",
     "nota": "Solo para jugadores muy exigentes. No marcado por defecto."},
]
for _a in AJUSTES_RED:
    _AJ_POR_ID[_a["id"]] = _a

DNS_OPCIONES = {
    "auto": {"nombre": "Automático (tu operador)", "servidores": []},
    "cloudflare": {"nombre": "Cloudflare", "servidores": ["1.1.1.1", "1.0.0.1"]},
    "google": {"nombre": "Google", "servidores": ["8.8.8.8", "8.8.4.4"]},
    "quad9": {"nombre": "Quad9", "servidores": ["9.9.9.9", "149.112.112.112"]},
}

PS_ADAPTADOR = (
    "$r=Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | ForEach-Object {"
    "$i=Get-NetIPInterface -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue;"
    "$n=Get-NetAdapter -InterfaceIndex $_.InterfaceIndex -ErrorAction SilentlyContinue;"
    "if($n -and $n.Status -eq 'Up' -and $i){[pscustomobject]@{I=$_.InterfaceIndex;M=[int]$_.RouteMetric+[int]$i.InterfaceMetric}}} "
    "| Sort-Object M | Select-Object -First 1;"
    "$a=Get-NetAdapter -InterfaceIndex $r.I;"
    "@{nombre=[string]$a.Name;indice=[int]$a.ifIndex;guid=[string]$a.InterfaceGuid;desc=[string]$a.InterfaceDescription;"
    "vel=[string]$a.LinkSpeed;medio=[string]$a.PhysicalMediaType} | ConvertTo-Json -Compress"
)


def adaptador_activo():
    """El adaptador por el que sale tu tráfico a Internet (o None)."""
    codigo, salida, _ = powershell(PS_ADAPTADOR, 30)
    if codigo != 0:
        return None
    d = lista_json(salida)
    d = d[0] if d else {}
    if not d.get("guid"):
        return None
    medio = d.get("medio") or ""
    d["tipo"] = "Wi-Fi" if "802.11" in medio else ("Ethernet" if "802.3" in medio else (medio or "Red"))
    return d


def _ps_texto(valor):
    return str(valor).replace("'", "''")


def leer_dns(ad):
    """{estatico, servidores, opcion} del adaptador."""
    codigo, salida, _ = powershell(
        "$ns=(Get-ItemProperty ('HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters\\Interfaces\\'+'%s') "
        "-ErrorAction SilentlyContinue).NameServer;"
        "$s=@((Get-DnsClientServerAddress -InterfaceIndex %d -AddressFamily IPv4).ServerAddresses);"
        "@{estatico=[bool]$ns;servidores=$s} | ConvertTo-Json -Compress" % (_ps_texto(ad["guid"]), int(ad["indice"])), 30)
    if codigo != 0:
        raise RuntimeError("No se pudo leer el DNS")
    d = lista_json(salida)
    d = d[0] if d else {}
    serv = d.get("servidores") or []
    if isinstance(serv, str):
        serv = [serv]
    est = bool(d.get("estatico"))
    opcion = "otro"
    if not est:
        opcion = "auto"
    else:
        for k, v in DNS_OPCIONES.items():
            if v["servidores"] and set(v["servidores"]) == set(serv):
                opcion = k
    return {"estatico": est, "servidores": serv, "opcion": opcion}


def poner_dns(ad, servidores):
    """servidores=[] -> automático."""
    if servidores:
        lista = ",".join("'%s'" % _ps_texto(s) for s in servidores)
        cod, _, err = powershell("Set-DnsClientServerAddress -InterfaceIndex %d -ServerAddresses (%s);Clear-DnsClientCache"
                                 % (int(ad["indice"]), lista), 40)
    else:
        cod, _, err = powershell("Set-DnsClientServerAddress -InterfaceIndex %d -ResetServerAddresses;Clear-DnsClientCache"
                                 % int(ad["indice"]), 40)
    if cod != 0:
        raise RuntimeError(err or "Windows no aceptó el cambio de DNS")


_CLASE_RED = r"HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e972-e325-11ce-bfc1-08002be10318}"


def esperar_adaptador(nombre, segundos=40):
    """Espera a que la tarjeta vuelva a estar conectada tras reiniciarse. True si volvió."""
    fin = time.time() + segundos
    time.sleep(2)
    while time.time() < fin:
        cod, salida, _ = powershell("(Get-NetAdapter -Name '%s' -ErrorAction SilentlyContinue).Status" % _ps_texto(nombre), 15)
        if cod == 0 and (salida or "").strip() == "Up" and adaptador_activo():
            return True
        time.sleep(2)
    return False


def props_por_nombre(nombre, claves):
    lista = ",".join("'%s'" % c for c in claves)
    cod, salida, _ = powershell(
        "Get-NetAdapterAdvancedProperty -Name '%s' -ErrorAction SilentlyContinue | Where-Object {@(%s) -contains $_.RegistryKeyword} | "
        "ForEach-Object {$_.RegistryKeyword + '=' + $_.RegistryValue[0]}" % (_ps_texto(nombre), lista), 30)
    r = {}
    if cod == 0 and salida:
        for linea in salida.splitlines():
            if "=" in linea:
                k, v = linea.strip().split("=", 1)
                r[k] = v.strip()
    return r


def clave_pnp(guid):
    """Subclave del registro de la tarjeta (0001, 0002…) y su valor PnPCapabilities (None si no existe)."""
    cod, salida, _ = powershell(
        "Get-ChildItem '%s' -ErrorAction SilentlyContinue | ForEach-Object {$p=Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue;"
        "if($p.NetCfgInstanceId -eq '%s'){$_.PSChildName + '|' + $p.PnPCapabilities}}" % (_CLASE_RED, _ps_texto(guid)), 30)
    linea = next((l for l in (salida or "").splitlines() if "|" in l), "")
    if not linea:
        return None, None
    sub, _, val = linea.strip().partition("|")
    return sub, (int(val) if val.strip().isdigit() else None)


def poner_pnp(sub, valor):
    ruta = "%s\\%s" % (_CLASE_RED, sub)
    if valor is None:
        cod, _, err = powershell("Remove-ItemProperty -Path '%s' -Name PnPCapabilities -ErrorAction SilentlyContinue" % ruta, 30)
    else:
        cod, _, err = powershell("New-ItemProperty -Path '%s' -Name PnPCapabilities -PropertyType DWord -Value %d -Force | Out-Null" % (ruta, int(valor)), 30)
    if cod != 0:
        raise RuntimeError(err or "Windows no aceptó el cambio")


def wmi_energia(nombre, permitir):
    """Pone «permitir que el equipo apague este dispositivo» (Enable) con la misma vía que usa Windows. Lanza error si no puede."""
    cod, _, err = powershell(
        "$a=Get-NetAdapter -Name '%s';$id=[string]$a.PnPDeviceID;"
        "$i=@(Get-CimInstance -Namespace root\\wmi -ClassName MSPower_DeviceEnable | Where-Object {$_.InstanceName -like ($id+'*')});"
        "if($i.Count -eq 0){throw 'sin instancia'};"
        "$i | ForEach-Object {Set-CimInstance -InputObject $_ -Property @{Enable=$%s}}" % (_ps_texto(nombre), "true" if permitir else "false"), 40)
    if cod != 0:
        raise RuntimeError(err or "Windows no aceptó el cambio")


def reiniciar_adaptador(nombre):
    powershell("Restart-NetAdapter -Name '%s'" % _ps_texto(nombre), 60)
    esperar_adaptador(nombre)


def props_adaptador(ad, claves):
    """{clave: valor} de las propiedades avanzadas que tiene la tarjeta, o {}."""
    return props_por_nombre(ad["nombre"], claves) if ad else {}


def poner_props_adaptador(nombre, props):
    for k, v in props.items():
        cod, _, err = powershell("Set-NetAdapterAdvancedProperty -Name '%s' -RegistryKeyword '%s' -RegistryValue '%s'"
                                 % (_ps_texto(nombre), _ps_texto(k), _ps_texto(str(v))), 60)
        if cod != 0:
            raise RuntimeError(err or "Windows no aceptó el cambio")


def energia_adaptador(ad):
    """'Enabled', 'Disabled' o 'Unsupported' para el permiso de apagar el adaptador."""
    if not ad:
        return "Unsupported"
    cod, salida, _ = powershell("(Get-NetAdapterPowerManagement -Name '%s').AllowComputerToTurnOffDevice" % _ps_texto(ad["nombre"]), 30)
    return (salida or "").strip() if cod == 0 and salida else "Unsupported"


def medir_latencia():
    """10 pings a 1.1.1.1. Devuelve ping medio, jitter y pérdida."""
    codigo, salida, err = powershell(
        "$r=@(Test-Connection -ComputerName 1.1.1.1 -Count 10 -ErrorAction SilentlyContinue);"
        "@{t=@($r | ForEach-Object {[int]$_.ResponseTime})} | ConvertTo-Json -Compress", 60)
    t = []
    if codigo == 0:
        d = lista_json(salida)
        t = (d[0] if d else {}).get("t") or []
        if isinstance(t, int):
            t = [t]
    n = len(t)
    if n == 0:
        return {"ok": False, "mensaje": "No hubo respuesta. Comprueba tu conexión."}
    media = sum(t) / n
    jitter = sum(abs(t[i] - t[i - 1]) for i in range(1, n)) / (n - 1) if n > 1 else 0
    return {"ok": True, "ping": round(media), "jitter": round(jitter, 1), "perdida": round((10 - n) * 10)}


class Api:
    def __init__(self):
        psutil.cpu_percent(interval=None)  # la primera lectura siempre es 0
        self._info = None

    def info_estatica(self):
        """Datos que no cambian: modelo de CPU/GPU, núcleos, RAM, Windows."""
        if self._info is not None:
            return self._info
        datos = {}
        texto = ejecutar(["powershell", "-NoProfile", "-Command", PS_INFO])
        try:
            datos = json.loads(texto) if texto else {}
        except Exception:
            datos = {}
        gpus = datos.get("gpus") or []
        if isinstance(gpus, str):
            gpus = [gpus]
        build = getattr(sys, "getwindowsversion", lambda: None)()
        windows = "Windows"
        if build is not None:
            windows = "Windows 11" if build.build >= 22000 else "Windows 10"
        self._info = {
            "cpu": (datos.get("cpu") or "Procesador").strip(),
            "nucleos": datos.get("nucleos") or psutil.cpu_count(logical=False),
            "hilos": datos.get("hilos") or psutil.cpu_count(logical=True),
            "gpu": elegir_gpu(gpus),
            "ram_mhz": datos.get("ram_mhz"),
            "ram_total": psutil.virtual_memory().total,
            "windows": windows,
        }
        return self._info

    def _gpu_nvidia(self):
        """Uso y temperatura de la GPU, solo si hay una NVIDIA con nvidia-smi."""
        texto = ejecutar(
            ["nvidia-smi",
             "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            tiempo=3,
        )
        if not texto:
            return None
        try:
            uso, temp, usada, total = [float(x) for x in texto.splitlines()[0].split(",")]
            return {"pct": uso, "temp": temp,
                    "vram_usada": usada * 1048576, "vram_total": total * 1048576}
        except Exception:
            return None

    # ---------- Punto de restauración ----------
    def estado_restauracion(self):
        """Dice si somos administrador, si la protección está activa y cuál es el último punto."""
        admin = es_admin()
        proteccion = None
        puntos = []
        if admin:
            _, salida, _ = powershell(PS_PROTECCION, 15)
            proteccion = (salida.strip() == "1")
            _, salida, _ = powershell(PS_PUNTOS, 30)
            puntos = lista_json(salida)
        return {"admin": admin, "proteccion": proteccion, "puntos": puntos}

    def activar_proteccion(self):
        """Activa la protección del sistema en la unidad del sistema."""
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        unidad = os.environ.get("SystemDrive", "C:") + "\\"
        codigo, _, err = powershell("Enable-ComputerRestore -Drive '%s'" % unidad, 60)
        if codigo != 0:
            return {"ok": False, "mensaje": err or "No se pudo activar la protección."}
        return {"ok": True, "mensaje": "Protección del sistema activada."}

    def crear_punto(self, descripcion):
        """Crea un punto de restauración y comprueba que de verdad existe."""
        if getattr(self, "_sin_punto", False):   # «Revertir todo» ya creó y comprobó uno para toda la operación
            return {"ok": True, "omitido": True}
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        descripcion = "".join(c for c in str(descripcion) if c.isalnum() or c in " -_:.()")[:120] or "Nanix"
        antes = {p.get("SequenceNumber") for p in lista_json(powershell(PS_PUNTOS, 30)[1])}
        # Windows solo deja crear un punto cada 24 h. Lo desbloqueamos un momento y lo dejamos como estaba.
        codigo, _, err = powershell(
            "$k='HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore';"
            "$n='SystemRestorePointCreationFrequency';"
            "$antes=(Get-ItemProperty -Path $k -Name $n -ErrorAction SilentlyContinue).$n;"
            "Set-ItemProperty -Path $k -Name $n -Value 0 -Type DWord;"
            "try{Checkpoint-Computer -Description '%s' -RestorePointType MODIFY_SETTINGS}"
            "finally{if($antes -eq $null){Remove-ItemProperty -Path $k -Name $n -ErrorAction SilentlyContinue}"
            "else{Set-ItemProperty -Path $k -Name $n -Value $antes -Type DWord}}" % descripcion,
            180,
        )
        if codigo != 0:
            return {"ok": False, "mensaje": err or "Windows no pudo crear el punto."}
        despues = lista_json(powershell(PS_PUNTOS, 30)[1])
        nuevos = [p for p in despues if p.get("SequenceNumber") not in antes]
        if not nuevos:
            return {"ok": False, "mensaje": "Windows dijo que lo creó, pero no aparece en la lista. No se aplicará ningún cambio."}
        return {"ok": True, "mensaje": "Punto creado y comprobado.", "punto": nuevos[0]}

    def restauracion_completa(self):
        """Todo lo de la pantalla Restauración: estado, lista de puntos y espacio reservado."""
        admin = es_admin()
        res = {"admin": admin, "proteccion": None, "puntos": [], "usado": None, "maximo": None}
        if not admin:
            return res
        _, salida, _ = powershell(PS_PROTECCION, 15)
        res["proteccion"] = (salida.strip() == "1")
        _, salida, _ = powershell(PS_PUNTOS_TODOS, 40)
        res["puntos"] = lista_json(salida)
        try:
            _, salida, _ = powershell(PS_ESPACIO, 20)
            datos = json.loads(salida.strip() or "{}")
            res["usado"] = int(datos["usado"]) if datos.get("usado") else None
            res["maximo"] = int(datos["maximo"]) if datos.get("maximo") else None
        except Exception:
            pass
        return res

    def puntos_borrar(self, secuencias):
        """Borra puntos de restauración concretos con la función oficial de Windows. Nunca borra el más reciente."""
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        try:
            pedidos = sorted({int(s) for s in (secuencias or [])})
        except Exception:
            return {"ok": False, "mensaje": "Selección no válida."}
        if not pedidos:
            return {"ok": False, "mensaje": "No has seleccionado ningún punto."}
        existentes = lista_json(powershell(PS_PUNTOS_TODOS, 40)[1])
        nums = [int(p.get("SequenceNumber")) for p in existentes if p.get("SequenceNumber") is not None]
        if not nums:
            return {"ok": False, "mensaje": "No se encontraron puntos de restauración."}
        reciente = max(nums)
        pedidos = [n for n in pedidos if n in nums and n != reciente]
        if not pedidos:
            return {"ok": False, "mensaje": "Nada que borrar: el punto más reciente se conserva siempre."}
        antes_uso = None
        try:
            antes_uso = int(json.loads(powershell(PS_ESPACIO, 20)[1].strip() or "{}").get("usado") or 0) or None
        except Exception:
            pass
        borrados = 0
        for n in pedidos:
            cod, sal, err = powershell(
                "Add-Type -TypeDefinition 'using System.Runtime.InteropServices; "
                "public class NxSR { [DllImport(\"srclient.dll\")] public static extern int SRRemoveRestorePoint(int n); }' "
                "-ErrorAction SilentlyContinue; [NxSR]::SRRemoveRestorePoint(%d)" % n, 60)
            if cod == 0 and sal.strip().splitlines()[-1:] == ["0"]:
                borrados += 1
        quedan = {int(p.get("SequenceNumber")) for p in lista_json(powershell(PS_PUNTOS_TODOS, 40)[1]) if p.get("SequenceNumber") is not None}
        borrados = sum(1 for n in pedidos if n not in quedan)
        despues_uso = None
        try:
            despues_uso = int(json.loads(powershell(PS_ESPACIO, 20)[1].strip() or "{}").get("usado") or 0) or None
        except Exception:
            pass
        anotar_registro("restauración | puntos borrados: %d de %d" % (borrados, len(pedidos)))
        if borrados == 0:
            return {"ok": False, "mensaje": "Windows no permitió borrar los puntos seleccionados."}
        return {"ok": True, "borrados": borrados, "pedidos": len(pedidos), "antes": antes_uso, "despues": despues_uso}

    def _abrir_windows(self, programa):
        ruta = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", programa)
        try:
            subprocess.Popen([ruta])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "mensaje": str(e)}

    def abrir_asistente_restaurar(self):
        """Abre el asistente de Windows para volver a un punto de restauración."""
        return self._abrir_windows("rstrui.exe")

    def abrir_espacio(self):
        """Abre la ventana de Windows donde se elige cuánto espacio usan los puntos."""
        return self._abrir_windows("SystemPropertiesProtection.exe")

    def diagnostico(self):
        """Analiza el PC (solo lectura) y devuelve el resultado listo para pintar."""
        import time
        from concurrent.futures import ThreadPoolExecutor
        info = self.info_estatica()
        unidad = os.environ.get("SystemDrive", "C:") + "\\"
        with ThreadPoolExecutor(max_workers=6) as ex:
            f_sis = ex.submit(powershell, PS_SISTEMA, 25)
            f_disco = ex.submit(powershell, PS_DISCO_C, 25)
            f_bloat = ex.submit(powershell, PS_BLOAT, 45)
            f_temp = ex.submit(medir_temporales)
            f_prot = ex.submit(powershell, PS_PROTECCION, 15) if es_admin() else None
            f_gpu = ex.submit(self._gpu_nvidia)
            f_ini = ex.submit(contar_inicio)
            d = {}

            def esperar(f, por_defecto=None):
                try:
                    return f.result()
                except Exception:
                    return por_defecto

            sis = {}
            try:
                sis = json.loads(esperar(f_sis, (0, "{}", ""))[1] or "{}")
            except Exception:
                sis = {}
            disco = {}
            try:
                disco = json.loads(esperar(f_disco, (0, "{}", ""))[1] or "{}")
            except Exception:
                disco = {}
            bloat = None
            try:
                _, salida, _ = esperar(f_bloat, (1, "", ""))
                if salida:
                    v = json.loads(salida)
                    bloat = len([v] if isinstance(v, str) else v)
            except Exception:
                bloat = None
            temp = esperar(f_temp)
            if temp:
                d["temporales"], d["temporales_completo"] = temp
            d["inicio"] = esperar(f_ini)
            d["bloat"] = bloat
            if f_prot is not None:
                r = esperar(f_prot, (1, "", ""))
                d["proteccion"] = (r[1].strip() == "1") if r[0] == 0 else None
            gpu = esperar(f_gpu)
            d["gpu_temp"] = gpu["temp"] if gpu else None
        try:
            d["telemetria"] = leer_telemetria()
        except Exception:
            d["telemetria"] = "?"
        try:
            uso = psutil.disk_usage(unidad)
            d["disco_libre"], d["disco_total"] = uso.free, uso.total
        except Exception:
            uso = None
        tipo_disco = ""
        bus, media = (disco.get("bus") or ""), (disco.get("tipo") or "")
        if bus.lower() == "nvme":
            tipo_disco = "NVMe SSD" if media.upper() != "HDD" else "NVMe"
        elif media.upper() in ("SSD", "HDD"):
            tipo_disco = media.upper()
        elif bus:
            tipo_disco = bus
        ram = "%d GB" % tam_ram_comercial(info["ram_total"])
        if sis.get("ram_tipo"):
            ram += " " + sis["ram_tipo"]
        if info.get("ram_mhz"):
            ram += " · %s MHz" % info["ram_mhz"]
        windows = (sis.get("windows") or info["windows"]).replace("Microsoft ", "").strip()
        sistema = {
            "windows": windows, "cpu": info["cpu"], "gpu": info["gpu"] or "No detectada", "ram": ram,
            "disco": ((tipo_disco + " · ") if tipo_disco else "") + ("%d GB" % round(uso.total / GB) if uso else "—"),
        }
        checks = construir_checks(d)
        nota = puntuar(checks, d)
        res = {
            "nota": nota, "etiqueta": etiqueta_nota(nota), "sistema": sistema, "checks": checks,
            "avisos": len([c for c in checks if c["nivel"] == "aviso"]),
            "correctos": len([c for c in checks if c["nivel"] == "ok"]),
            "fecha": time.strftime("%Y-%m-%d %H:%M"),
        }
        self._diag = res
        return res

    def exportar_informe(self):
        """Guarda el último diagnóstico como archivo de texto en el Escritorio."""
        import time
        if not getattr(self, "_diag", None):
            return {"ok": False, "mensaje": "Primero hay que analizar el PC."}
        carpeta = ""
        codigo, salida, _ = powershell("[Environment]::GetFolderPath('Desktop')", 10)
        if codigo == 0 and salida and os.path.isdir(salida):
            carpeta = salida
        if not carpeta:
            carpeta = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(carpeta):
            carpeta = os.path.expanduser("~")
        ruta = os.path.join(carpeta, "Nanix-informe-%s.txt" % time.strftime("%Y-%m-%d_%H%M"))
        try:
            with open(ruta, "w", encoding="utf-8-sig") as f:
                f.write(texto_informe(self._diag))
        except OSError as e:
            return {"ok": False, "mensaje": "No se pudo guardar el informe: %s" % e}
        try:
            subprocess.Popen(["explorer", "/select," + ruta])
        except Exception:
            pass
        return {"ok": True, "ruta": ruta}

    def drivers(self):
        """Detecta los drivers de los componentes principales (solo lectura)."""
        import time
        codigo, salida, err = powershell(PS_DRIVERS, 90)
        if codigo != 0 or not salida:
            return {"ok": False, "mensaje": err or "Windows no devolvió la lista de drivers."}
        try:
            res = clasificar_drivers(json.loads(salida))
        except Exception as e:
            return {"ok": False, "mensaje": "No se pudo leer la lista de drivers: %s" % e}
        res["ok"] = True
        res["hora"] = time.strftime("%H:%M")
        return res

    def comunidad_enlaces(self):
        """Dice qué enlaces de la comunidad están configurados (sin darlos)."""
        return {k: bool(v) for k, v in COMUNIDAD.items()}

    def abrir_comunidad(self, clave):
        """Abre en el navegador un enlace https de la lista cerrada COMUNIDAD."""
        import webbrowser
        url = COMUNIDAD.get(clave, "")
        if not url:
            return {"ok": False, "mensaje": "Este enlace todavía no está disponible."}
        if not url.lower().startswith("https://"):
            return {"ok": False, "mensaje": "Enlace no válido."}
        try:
            webbrowser.open(url)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "mensaje": str(e)}

    def abrir_web(self, clave):
        """Abre en el navegador una de las webs oficiales de la lista cerrada WEBS."""
        import webbrowser
        if clave not in WEBS:
            return {"ok": False, "mensaje": "Web desconocida."}
        try:
            webbrowser.open(WEBS[clave][1])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "mensaje": str(e)}

    def limpieza_discos(self):
        """Discos fijos del PC. El del sistema va primero."""
        sistema = os.environ.get("SystemDrive", "C:").upper()
        discos = []
        try:
            particiones = psutil.disk_partitions(all=False)
        except Exception:
            particiones = []
        for p in particiones:
            if "cdrom" in (p.opts or "").lower() or not p.fstype:
                continue
            unidad = p.mountpoint[:2].upper()
            try:
                total = psutil.disk_usage(p.mountpoint).total
            except Exception:
                continue
            nombre = etiqueta_volumen(unidad) or ("Sistema" if unidad == sistema else "Disco local")
            discos.append({"unidad": unidad, "nombre": nombre, "total": total, "sistema": unidad == sistema})
        discos.sort(key=lambda d: (not d["sistema"], d["unidad"]))
        return discos

    def limpieza_escanear(self, unidad):
        """Mide lo que se puede limpiar en un disco. SOLO LEE: no borra nada."""
        from concurrent.futures import ThreadPoolExecutor
        validas = {d["unidad"]: d for d in self.limpieza_discos()}
        unidad = str(unidad).upper()
        if unidad not in validas:
            return {"ok": False, "mensaje": "Ese disco no está disponible."}
        if validas[unidad]["sistema"]:
            cats = CATEGORIAS_LIMPIEZA
        else:
            cats = [c for c in CATEGORIAS_LIMPIEZA if c["id"] == "papelera"]
        with ThreadPoolExecutor(max_workers=6) as ex:
            res = list(ex.map(lambda c: medir_categoria(c, unidad), cats))
        res = [r for r in res if r["presente"] or not next(c for c in cats if c["id"] == r["id"]).get("solo_si_existe")]
        uso = psutil.disk_usage(unidad + "\\")
        return {"ok": True, "unidad": unidad, "categorias": res, "libre": uso.free, "total": uso.total,
                "sistema": validas[unidad]["sistema"]}

    def limpieza_borrar(self, unidad, ids):
        """Limpia las categorías elegidas. Primero crea y COMPRUEBA un punto de restauración."""
        import time
        if not es_admin():
            return {"ok": False, "borrado": False, "mensaje": "Nanix necesita permisos de administrador."}
        validas = {d["unidad"]: d for d in self.limpieza_discos()}
        unidad = str(unidad).upper()
        if unidad not in validas:
            return {"ok": False, "borrado": False, "mensaje": "Ese disco no está disponible."}
        ids = set(ids or [])
        sistema = validas[unidad]["sistema"]
        elegidas = [c for c in CATEGORIAS_LIMPIEZA
                    if c["id"] in ids and c["id"] != "windowsold" and (sistema or c["id"] == "papelera")]
        manual = "windowsold" in ids
        if not elegidas:
            return {"ok": False, "borrado": False, "manual": manual,
                    "mensaje": "No hay nada elegido que Nanix pueda borrar."}
        punto = self.crear_punto("Nanix: antes de limpiar %s" % unidad)
        if not punto.get("ok"):
            return {"ok": False, "borrado": False,
                    "mensaje": "No se ha borrado nada, porque no se pudo crear el punto de restauración. "
                               + (punto.get("mensaje") or "")}
        resultados = []
        for c in elegidas:
            try:
                resultados.append(limpiar_categoria(c, unidad))
            except Exception as e:
                resultados.append({"id": c["id"], "titulo": c["titulo"], "liberado": 0, "archivos": 0,
                                   "saltados": 1, "error": str(e)})
        total = sum(r["liberado"] for r in resultados)
        anotar_registro("%s | limpieza %s | liberado %d bytes | %s" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), unidad, total,
            ", ".join("%s=%d" % (r["id"], r["liberado"]) for r in resultados)))
        return {"ok": True, "borrado": True, "liberado": total, "resultados": resultados,
                "saltados": sum(r["saltados"] for r in resultados), "manual": manual}

    # ---------- Programas de inicio ----------
    def inicio_listar(self):
        """Lista los programas de inicio (solo lectura)."""
        try:
            lista = listar_inicio()
        except Exception as e:
            return {"ok": False, "mensaje": "No se pudo leer la lista: %s" % e}
        return {"ok": True, "programas": [publico_inicio(e) for e in lista]}

    def _poner_estado_inicio(self, e, activo):
        if e["tipo"] == "reg":
            reg_escribir_binario(e["hive"], e["aprobado"], e["clave_reg"], datos_aprobado(activo))
        else:
            verbo = "Enable" if activo else "Disable"
            ruta = e["ruta_tarea"].replace("'", "''")
            nombre = e["nombre_tarea"].replace("'", "''")
            codigo, _, err = powershell("%s-ScheduledTask -TaskPath '%s' -TaskName '%s' | Out-Null" % (verbo, ruta, nombre), 30)
            if codigo != 0:
                raise OSError(err or "No se pudo cambiar la tarea.")

    def _cambiar_inicio(self, pedidos, descripcion_punto, registrar=True):
        """Aplica cambios de inicio. Primero crea y COMPRUEBA un punto de restauración; si falla, no toca nada."""
        if not es_admin():
            return {"ok": False, "aplicados": 0, "mensaje": "Nanix necesita permisos de administrador."}
        actuales = {e["id"]: e for e in listar_inicio(con_extras=False)}
        validos = []
        for p in pedidos or []:
            e = actuales.get(p.get("id"))
            if e is None or e["protegido"]:
                continue
            if bool(p.get("activo")) == e["activo"]:
                continue
            validos.append((e, bool(p.get("activo"))))
        if not validos:
            return {"ok": True, "aplicados": 0, "sin_cambios": True, "mensaje": "No había nada que cambiar."}
        punto = self.crear_punto(descripcion_punto % len(validos) if "%d" in descripcion_punto else descripcion_punto)
        if not punto.get("ok"):
            return {"ok": False, "aplicados": 0,
                    "mensaje": "No se ha cambiado nada, porque no se pudo crear el punto de restauración. "
                               + (punto.get("mensaje") or "")}
        hechos, fallos = [], []
        for e, activo in validos:
            try:
                self._poner_estado_inicio(e, activo)
                hechos.append((e, e["activo"], activo))
            except Exception as ex:
                fallos.append("%s: %s" % (e["nombre"], ex))
        despues = {x["id"]: x for x in listar_inicio(con_extras=False)}
        n = 0
        for e, antes, activo in hechos:
            d = despues.get(e["id"])
            if d is not None and d["activo"] == activo:
                n += 1
                if registrar:
                    registrar_cambio("inicio", e["id"], e["nombre"], antes, activo)
            else:
                fallos.append("%s: el cambio no quedó aplicado" % e["nombre"])
        anotar_registro("inicio | %d cambios aplicados, %d fallos" % (n, len(fallos)))
        return {"ok": not fallos, "aplicados": n, "fallos": fallos,
                "mensaje": "" if not fallos else "Algunos cambios no se pudieron aplicar."}

    def inicio_aplicar(self, cambios):
        """cambios = [{id, activo}]. Aplica los que corresponda, con punto de restauración previo."""
        return self._cambiar_inicio(cambios, "Nanix: antes de cambiar programas de inicio (%d)")

    # ---------- Rendimiento ----------
    def _listar_ajustes(self, tabla, estados=None):
        estados = estados or {}  # {id: activo} de los que ya se han leído
        try:
            if getattr(self, "_hw_rend", None) is None:
                self._hw_rend = info_hardware_rend()
            hw = dict(self._hw_rend, plan=plan_activo()[1])
            build = sys.getwindowsversion().build if os.name == "nt" else 99999
            filas = []
            for t in tabla:
                if build < t.get("min_build", 0):
                    continue
                rec, nota = recomendar_ajuste(t, hw)
                filas.append({"id": t["id"], "titulo": t["titulo"], "desc": t["desc"], "cat": t["cat"],
                              "riesgo": t["riesgo"], "win": t["win"], "reinicio": t["reinicio"],
                              "estricto": bool(t.get("estricto")), "activo": estados[t["id"]] if t["id"] in estados else estado_ajuste(t),
                              "recomendado": rec, "nota": nota})
            return {"ok": True, "ajustes": filas, "ssd": hw["ssd"], "escritorio": hw["escritorio"]}
        except Exception as ex:
            return {"ok": False, "mensaje": str(ex)}

    def rendimiento_listar(self):
        return self._listar_ajustes(AJUSTES)

    def privacidad_listar(self):
        r = self._listar_ajustes(AJUSTES_PRIV)
        if r.get("ok"):
            if getattr(self, "_edicion", None) is None:
                try:
                    self._edicion = (powershell("(Get-CimInstance Win32_OperatingSystem).Caption", 20)[1] or "").replace("Microsoft ", "").strip()
                except Exception:
                    self._edicion = ""
            r["edicion"] = self._edicion
        return r

    def _cambiar_rendimiento(self, pedidos, descripcion_punto, area="rendimiento", tabla=None, dns=None):
        """Aplica ajustes (y, en Red, el DNS). Primero crea y COMPRUEBA un punto de restauración; si falla, no toca nada."""
        if not es_admin():
            return {"ok": False, "aplicados": 0, "mensaje": "Nanix necesita permisos de administrador."}
        permitidos = {t["id"] for t in (tabla if tabla is not None else AJUSTES)}
        validos = []
        for p in pedidos or []:
            t = _AJ_POR_ID.get(p.get("id"))
            if t is None or t["id"] not in permitidos:
                continue
            activar = bool(p.get("activo"))
            if estado_ajuste(t) == activar:
                continue
            validos.append((t, activar))
        dns_cambio = None
        if dns in DNS_OPCIONES:
            try:
                ad = adaptador_activo()
                actual = leer_dns(ad) if ad else None
                if ad and actual and actual["opcion"] != dns:
                    dns_cambio = (ad, actual)
            except Exception:
                dns_cambio = None
        if not validos and dns_cambio is None:
            return {"ok": True, "aplicados": 0, "sin_cambios": True, "mensaje": "No había nada que cambiar."}
        total = len(validos) + (1 if dns_cambio else 0)
        punto = self.crear_punto(descripcion_punto % total if "%d" in descripcion_punto else descripcion_punto)
        if not punto.get("ok"):
            return {"ok": False, "aplicados": 0,
                    "mensaje": "No se ha cambiado nada, porque no se pudo crear el punto de restauración. "
                               + (punto.get("mensaje") or "")}
        n, fallos, reinicio = 0, [], False
        for t, activar in validos:
            try:
                antes = aplicar_ajuste(t, activar)
            except Exception as ex:
                fallos.append("%s: %s" % (t["titulo"], ex))
                continue
            if estado_ajuste(t) == activar:
                n += 1
                reinicio = reinicio or t["reinicio"]
                registrar_cambio(area, t["id"], t["titulo"], antes, activar)
            else:
                fallos.append("%s: el cambio no quedó aplicado" % t["titulo"])
        if dns_cambio:
            ad, actual = dns_cambio
            nombre = DNS_OPCIONES[dns]["nombre"]
            try:
                poner_dns(ad, DNS_OPCIONES[dns]["servidores"])
                nuevo_dns = leer_dns(ad)
                if nuevo_dns["opcion"] == dns:
                    n += 1
                    registrar_cambio("red", "dns", "Servidor DNS: %s" % nombre,
                                     {"guid": ad["guid"], "estatico": actual["estatico"], "servidores": actual["servidores"]},
                                     nombre)
                else:
                    fallos.append("Servidor DNS: el cambio no quedó aplicado")
            except Exception as ex:
                fallos.append("Servidor DNS: %s" % ex)
        anotar_registro("%s | %d cambios aplicados, %d fallos" % (area, n, len(fallos)))
        return {"ok": not fallos, "aplicados": n, "fallos": fallos, "reinicio": reinicio,
                "mensaje": "" if not fallos else "Algunos cambios no se pudieron aplicar."}

    def rendimiento_aplicar(self, cambios):
        """cambios = [{id, activo}]."""
        return self._cambiar_rendimiento(cambios, "Nanix: antes de cambiar ajustes de rendimiento (%d)")

    def privacidad_aplicar(self, cambios):
        return self._cambiar_rendimiento(cambios, "Nanix: antes de cambiar ajustes de privacidad (%d)", "privacidad", AJUSTES_PRIV)

    def _revertir_rendimiento(self, c):
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        t = _AJ_POR_ID.get(c.get("ref"))
        if t is None:
            return {"ok": False, "mensaje": "Ese ajuste ya no existe en esta versión de Nanix."}
        punto = self.crear_punto("Nanix: antes de revertir un cambio")
        if not punto.get("ok"):
            return {"ok": False, "mensaje": "No se ha cambiado nada, porque no se pudo crear el punto de restauración. "
                                           + (punto.get("mensaje") or "")}
        try:
            revertir_ajuste(t, c.get("antes"))
        except Exception as ex:
            return {"ok": False, "mensaje": "No se pudo revertir: %s" % ex}
        return {"ok": True, "reinicio": t["reinicio"]}

    # ---------- Red ----------
    def red_estado(self):
        """Lee la pestaña Red. Primero por la vía rápida; si algo falla, paso a paso como siempre."""
        try:
            return self._red_estado_rapido()
        except Exception:
            return self._red_estado_seguro()

    def _red_estado_rapido(self):
        """Cada consulta a Windows se hace una sola vez y todas a la vez. SOLO LEE."""
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=6) as ex:
            f_hw = ex.submit(info_hardware_rend) if getattr(self, "_hw_rend", None) is None else None
            ad = adaptador_activo()
            if ad is None:
                raise RuntimeError("sin adaptador")
            f_en = ex.submit(energia_adaptador, ad)
            f_dns = ex.submit(leer_dns, ad)
            f_pr = {t["id"]: ex.submit(props_adaptador, ad, t["claves"]) for t in AJUSTES_RED if t["tipo"] == "adaptador_prop"}
            energia, dns = f_en.result(), f_dns.result()
            props = {k: f.result() for k, f in f_pr.items()}
            if f_hw is not None:
                self._hw_rend = f_hw.result()
        estados = {k: bool(v) and all(x == "0" for x in v.values()) for k, v in props.items()}
        estados.update({t["id"]: energia == "Disabled" for t in AJUSTES_RED if t["tipo"] == "energia_adaptador"})
        r = self._listar_ajustes(AJUSTES_RED, estados)
        if not r.get("ok"):
            raise RuntimeError(r.get("mensaje") or "error")
        fuera = {k for k, v in props.items() if not v}
        if energia == "Unsupported":
            fuera.add("r_adaptador")
        return {"ok": True, "ajustes": [a for a in r["ajustes"] if a["id"] not in fuera],
                "adaptador": {"nombre": ad["nombre"], "tipo": ad["tipo"], "vel": ad.get("vel"), "desc": ad.get("desc")},
                "dns": dns, "dns_opciones": {k: v["nombre"] for k, v in DNS_OPCIONES.items()}}

    def _red_estado_seguro(self):
        try:
            ad = adaptador_activo()
            r = self._listar_ajustes(AJUSTES_RED)
            if not r.get("ok"):
                return r
            if ad is None or energia_adaptador(ad) == "Unsupported":
                r["ajustes"] = [a for a in r["ajustes"] if a["id"] != "r_adaptador"]
            for _t in AJUSTES_RED:
                if _t["tipo"] == "adaptador_prop" and (ad is None or not props_adaptador(ad, _t["claves"])):
                    r["ajustes"] = [a for a in r["ajustes"] if a["id"] != _t["id"]]
            dns = leer_dns(ad) if ad else None
            return {"ok": True, "ajustes": r["ajustes"],
                    "adaptador": ({"nombre": ad["nombre"], "tipo": ad["tipo"], "vel": ad.get("vel"), "desc": ad.get("desc")} if ad else None),
                    "dns": dns, "dns_opciones": {k: v["nombre"] for k, v in DNS_OPCIONES.items()}}
        except Exception as ex:
            return {"ok": False, "mensaje": str(ex)}

    def red_medir(self):
        try:
            return medir_latencia()
        except Exception as ex:
            return {"ok": False, "mensaje": str(ex)}

    def red_renovar(self):
        """Acción puntual: limpia la caché DNS y renueva la IP. No guarda ningún ajuste, por eso no usa punto de restauración."""
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        try:
            ad = adaptador_activo()
            cod, _, err = powershell("Clear-DnsClientCache", 30)
            if cod != 0:
                return {"ok": False, "mensaje": err or "No se pudo limpiar la caché DNS."}
            if ad:
                ejecutar(["ipconfig", "/renew", ad["nombre"]], 40)
            anotar_registro("red | caché DNS limpiada y IP renovada")
            return {"ok": True}
        except Exception as ex:
            return {"ok": False, "mensaje": str(ex)}

    def red_aplicar(self, cambios, dns):
        return self._cambiar_rendimiento(cambios, "Nanix: antes de cambiar ajustes de red (%d)", "red", AJUSTES_RED, dns)

    def _revertir_dns(self, c):
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        antes = c.get("antes") or {}
        ad = adaptador_activo()
        if not ad or ad.get("guid") != antes.get("guid"):
            return {"ok": False, "mensaje": "El adaptador de red ha cambiado y no se puede revertir con seguridad."}
        punto = self.crear_punto("Nanix: antes de revertir un cambio")
        if not punto.get("ok"):
            return {"ok": False, "mensaje": "No se ha cambiado nada, porque no se pudo crear el punto de restauración. "
                                           + (punto.get("mensaje") or "")}
        try:
            poner_dns(ad, antes.get("servidores") if antes.get("estatico") else [])
        except Exception as ex:
            return {"ok": False, "mensaje": "No se pudo revertir: %s" % ex}
        return {"ok": True}

    # ---------- Debloat ----------
    def debloat_listar(self):
        try:
            datos = apps_instaladas()
            tam = tamano_apps(datos)
            filas = []
            for d in CATALOGO_DEBLOAT:
                if d["id"] in datos:
                    filas.append({"id": d["id"], "titulo": d["titulo"], "editor": d["editor"], "cat": d["cat"],
                                  "riesgo": d["riesgo"], "recomendado": d["rec"], "desc": d["desc"], "nota": d["nota"],
                                  "tam": tam.get(d["id"])})
            return {"ok": True, "apps": filas}
        except Exception as ex:
            return {"ok": False, "mensaje": str(ex)}

    def debloat_aplicar(self, ids):
        """Desinstala las apps pedidas (solo las del catálogo). Antes crea y COMPRUEBA un punto de restauración."""
        if not es_admin():
            return {"ok": False, "aplicados": 0, "mensaje": "Nanix necesita permisos de administrador."}
        try:
            datos = apps_instaladas()
        except Exception as ex:
            return {"ok": False, "aplicados": 0, "mensaje": "No se pudo leer la lista de apps: %s" % ex}
        pedidas = []
        for i in ids or []:
            if i in _DEB_POR_ID and i in datos and i not in pedidas:
                pedidas.append(i)
        if not pedidas:
            return {"ok": True, "aplicados": 0, "sin_cambios": True, "mensaje": "No había nada que desinstalar."}
        punto = self.crear_punto("Nanix: antes de desinstalar apps (%d)" % len(pedidas))
        if not punto.get("ok"):
            return {"ok": False, "aplicados": 0,
                    "mensaje": "No se ha desinstalado nada, porque no se pudo crear el punto de restauración. "
                               + (punto.get("mensaje") or "")}
        fallos = []
        for i in pedidas:
            completo = datos[i]["completo"].replace("'", "''")
            codigo, _, err = powershell("Remove-AppxPackage -Package '%s'" % completo, 180)
            if codigo != 0:
                fallos.append("%s: %s" % (_DEB_POR_ID[i]["titulo"], (err or "no se pudo desinstalar")[:140]))
        try:
            quedan = apps_instaladas()
        except Exception:
            quedan = {}
        n = 0
        for i in pedidas:
            if i in quedan:
                if not any(f.startswith(_DEB_POR_ID[i]["titulo"] + ":") for f in fallos):
                    fallos.append("%s: sigue instalada" % _DEB_POR_ID[i]["titulo"])
            else:
                n += 1
                registrar_cambio("debloat", i, _DEB_POR_ID[i]["titulo"],
                                 {"version": datos[i].get("version")}, False)
        anotar_registro("debloat | %d apps desinstaladas, %d fallos" % (n, len(fallos)))
        return {"ok": not fallos, "aplicados": n, "fallos": fallos,
                "mensaje": "" if not fallos else "Algunas apps no se pudieron desinstalar."}

    def abrir_store(self):
        try:
            os.startfile("ms-windows-store://home")
            return True
        except Exception:
            return False

    # ---------- Historial de cambios ----------
    def cambios_listar(self):
        lista = cargar_cambios()
        return [{k: c.get(k) for k in ("id", "fecha", "area", "titulo", "antes", "despues", "revertido")} for c in reversed(lista)][:30]

    def cambios_revertir(self, id_cambio):
        """Deja un ajuste como estaba antes del cambio. También crea un punto de restauración primero."""
        lista = cargar_cambios()
        c = next((x for x in lista if x.get("id") == id_cambio and not x.get("revertido")), None)
        if c is None:
            return {"ok": False, "mensaje": "Ese cambio ya no está en el historial."}
        if c.get("area") == "debloat":
            return {"ok": False, "mensaje": "Las apps no se reinstalan desde Nanix: búscala en la Microsoft Store."}
        if c.get("area") == "red" and c.get("ref") == "dns":
            r = self._revertir_dns(c)
            if r.get("ok"):
                c["revertido"] = True
                guardar_cambios(lista)
                r["mensaje"] = "Ajuste revertido: %s." % c.get("titulo")
            return r
        if c.get("area") in ("rendimiento", "privacidad", "red"):
            r = self._revertir_rendimiento(c)
            if r.get("ok"):
                c["revertido"] = True
                guardar_cambios(lista)
                r["mensaje"] = "Ajuste revertido: %s." % c.get("titulo") + (" Reinicia el PC para que se note." if r.get("reinicio") else "")
            return r
        if c.get("area") != "inicio":
            return {"ok": False, "mensaje": "Este tipo de cambio todavía no se puede revertir desde aquí."}
        r = self._cambiar_inicio([{"id": c["ref"], "activo": bool(c["antes"])}], "Nanix: antes de revertir un cambio",
                                 registrar=False)
        if r.get("ok"):
            c["revertido"] = True
            guardar_cambios(lista)
            r["mensaje"] = "Ajuste revertido: %s." % c.get("titulo")
        return r

    # ---------- Bienvenida (solo la primera vez) ----------
    def bienvenida_estado(self):
        """Muestra la bienvenida con el Discord solo si es la primera vez y el enlace ya existe."""
        ruta = os.path.join(os.environ.get("LOCALAPPDATA", BASE), "Nanix", "bienvenida.json")
        vista = os.path.exists(ruta)
        return {"mostrar": (not vista) and bool(COMUNIDAD.get("discord"))}

    def bienvenida_hecha(self):
        ruta = os.path.join(os.environ.get("LOCALAPPDATA", BASE), "Nanix", "bienvenida.json")
        try:
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump({"vista": True}, f)
        except OSError:
            pass
        return {"ok": True}

    # ---------- Ajustes de Nanix ----------
    def ajustes_leer(self):
        pend = [c for c in cargar_cambios() if not c.get("revertido") and c.get("area") != "debloat"]
        return {"ok": True, "prefs": leer_ajustes_nanix(), "revertibles": len(pend), "version": "0.1"}

    def ajustes_guardar(self, prefs):
        actual = leer_ajustes_nanix()
        for k in AJUSTES_NANIX_BASE:
            if isinstance((prefs or {}).get(k), bool):
                actual[k] = prefs[k]
        if (prefs or {}).get("idioma") in ("es", "en"):
            actual["idioma"] = prefs["idioma"]
        try:
            os.makedirs(os.path.dirname(ruta_ajustes_nanix()), exist_ok=True)
            with open(ruta_ajustes_nanix(), "w", encoding="utf-8") as f:
                json.dump(actual, f)
        except OSError as ex:
            return {"ok": False, "mensaje": "No se pudo guardar: %s" % ex}
        return {"ok": True, "prefs": actual}

    def ajustes_restablecer(self):
        """Vuelve a los valores iniciales de la apariencia de Nanix. No toca Windows ni el historial."""
        idioma = leer_ajustes_nanix().get("idioma")
        try:
            os.remove(ruta_ajustes_nanix())
        except FileNotFoundError:
            pass
        except OSError as ex:
            return {"ok": False, "mensaje": "No se pudo restablecer: %s" % ex}
        if idioma:  # el idioma elegido se conserva
            return self.ajustes_guardar({"idioma": idioma})
        return {"ok": True, "prefs": dict(AJUSTES_NANIX_BASE)}

    def registro_exportar(self):
        """Guarda en el Escritorio un texto con todo lo que ha hecho Nanix."""
        import time
        try:
            lista = cargar_cambios()
            etiquetas = {"rendimiento": "Rendimiento", "privacidad": "Privacidad", "red": "Red", "debloat": "Debloat", "inicio": "Programa de inicio"}
            lineas = ["Registro de cambios de Nanix v0.1", "Exportado: " + time.strftime("%Y-%m-%d %H:%M:%S"), ""]
            if not lista:
                lineas.append("Nanix todavía no ha hecho ningún cambio en este PC.")
            for c in lista:
                lineas.append("%s | %s | %s%s" % (c.get("fecha", "?"), etiquetas.get(c.get("area"), c.get("area", "?")), c.get("titulo", "?"),
                                                    "  [revertido]" if c.get("revertido") else ""))
            carpeta = os.path.join(os.path.expanduser("~"), "Desktop")
            if not os.path.isdir(carpeta):
                carpeta = os.path.expanduser("~")
            ruta = os.path.join(carpeta, "Nanix-registro-%s.txt" % time.strftime("%Y%m%d-%H%M%S"))
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("\n".join(lineas) + "\n")
            try:
                subprocess.Popen(["explorer", "/select,", ruta], creationflags=SIN_VENTANA)
            except Exception:
                pass
            return {"ok": True, "ruta": ruta}
        except Exception as ex:
            return {"ok": False, "mensaje": "No se pudo exportar: %s" % ex}

    def revertir_todo(self):
        """Revierte todos los cambios de Nanix que se pueden revertir. Un único punto de restauración, comprobado, antes de empezar."""
        if not es_admin():
            return {"ok": False, "mensaje": "Nanix necesita permisos de administrador."}
        lista = cargar_cambios()
        activos = [c for c in lista if not c.get("revertido")]
        revertibles = [c for c in activos if c.get("area") != "debloat"]
        apps = len(activos) - len(revertibles)
        if not revertibles:
            return {"ok": True, "revertidos": 0, "fallos": [], "apps": apps,
                    "mensaje": "No hay cambios que revertir." + (" Las apps quitadas con Debloat se reinstalan desde la Microsoft Store." if apps else "")}
        punto = self.crear_punto("Nanix: antes de revertir todo (%d)" % len(revertibles))
        if not punto.get("ok"):
            return {"ok": False, "revertidos": 0, "fallos": [],
                    "mensaje": "No se ha cambiado nada, porque no se pudo crear el punto de restauración. " + (punto.get("mensaje") or "")}
        n, fallos = 0, []
        self._sin_punto = True
        try:
            for c in reversed(revertibles):   # del más nuevo al más antiguo
                try:
                    r = self.cambios_revertir(c["id"])
                except Exception as ex:
                    r = {"ok": False, "mensaje": str(ex)}
                if r.get("ok"):
                    n += 1
                else:
                    fallos.append("%s: %s" % (c.get("titulo"), r.get("mensaje") or "no se pudo"))
        finally:
            self._sin_punto = False
        anotar_registro("revertir todo | %d revertidos, %d fallos" % (n, len(fallos)))
        return {"ok": not fallos, "revertidos": n, "fallos": fallos, "apps": apps, "mensaje": ""}

    def lectura(self):
        """Datos que cambian cada segundo."""
        mem = psutil.virtual_memory()
        unidad = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
        disco = psutil.disk_usage(unidad)
        freq = psutil.cpu_freq()
        return {
            "cpu": {"pct": psutil.cpu_percent(interval=None),
                    "ghz": (freq.current / 1000) if freq else None},
            "ram": {"usada": mem.used, "total": mem.total, "libre": mem.available,
                    "pct": mem.percent},
            "disco": {"unidad": unidad.rstrip("\\/") or "/", "usado": disco.used,
                      "total": disco.total, "libre": disco.free, "pct": disco.percent},
            "gpu": self._gpu_nvidia(),
        }


def poner_icono(ventana):
    """Pone el icono de Nanix en la ventana y en la barra de tareas (Windows). Si algo falla, no pasa nada."""
    try:
        ruta = os.path.join(BASE, "nanix.ico")
        if os.name != "nt" or not os.path.exists(ruta):
            return
        u32 = ctypes.windll.user32
        hwnd = u32.FindWindowW(None, "Nanix")
        if not hwnd:
            return
        for tam, tipo in ((32, 1), (16, 0)):   # grande (barra de tareas) y pequeño (esquina de la ventana)
            icono = u32.LoadImageW(None, ruta, 1, tam, tam, 0x10)
            if icono:
                u32.SendMessageW(hwnd, 0x80, tipo, icono)
    except Exception:
        pass


# ---------- WebView2: el componente de Microsoft que dibuja la ventana ----------
_WV2_CLAVE = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_WV2_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"          # instalador oficial de Microsoft
_WV2_WEB = "https://developer.microsoft.com/microsoft-edge/webview2"
_WV2_TEXTOS = {
    "es": ("A este Windows le falta WebView2, un componente gratuito de Microsoft que Nanix necesita para mostrar su ventana.\n\n"
           "¿Quieres que Nanix lo descargue de Microsoft y lo instale ahora?\n\nHace falta internet y puede tardar unos minutos.",
           "Instalando WebView2 de Microsoft. Puede tardar unos minutos.\n\nNanix se abrirá solo cuando termine.",
           "No se pudo instalar WebView2.\n\nSe abrirá la página oficial de Microsoft: descarga «Evergreen Bootstrapper», instálalo y vuelve a abrir Nanix."),
    "en": ("This Windows is missing WebView2, a free Microsoft component Nanix needs to show its window.\n\n"
           "Do you want Nanix to download it from Microsoft and install it now?\n\nInternet is required and it may take a few minutes.",
           "Installing Microsoft WebView2. It may take a few minutes.\n\nNanix will open by itself when it finishes.",
           "WebView2 could not be installed.\n\nThe official Microsoft page will open: download the \"Evergreen Bootstrapper\", install it and open Nanix again."),
}


def hay_webview2():
    """True si WebView2 está instalado (la comprobación que recomienda Microsoft)."""
    for hive, ruta in (("HKLM", "SOFTWARE\\WOW6432Node\\" + _WV2_CLAVE), ("HKLM", "SOFTWARE\\" + _WV2_CLAVE),
                       ("HKCU", "Software\\" + _WV2_CLAVE)):
        existe, version, _ = reg_info(hive, ruta, "pv")
        if existe and str(version or "").strip() not in ("", "0.0.0.0"):
            return True
    return False


def instalar_webview2():
    """Descarga el instalador oficial, comprueba que lo firma Microsoft y lo ejecuta. True si queda instalado."""
    import shutil
    import tempfile
    carpeta = tempfile.mkdtemp(prefix="nanix-wv2-")
    exe = os.path.join(carpeta, "MicrosoftEdgeWebview2Setup.exe")
    try:
        cod, salida, _ = powershell(
            "$ProgressPreference='SilentlyContinue';"
            "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;"
            "Invoke-WebRequest -UseBasicParsing -Uri '%s' -OutFile '%s';"
            "$f=Get-AuthenticodeSignature -LiteralPath '%s';"
            "if($f.Status -eq 'Valid' -and $f.SignerCertificate.Subject -match 'O=Microsoft Corporation'){'FIRMA-OK'}"
            % (_WV2_URL, exe.replace("'", "''"), exe.replace("'", "''")), 180)
        if cod != 0 or "FIRMA-OK" not in salida:
            return False
        subprocess.run([exe, "/silent", "/install"], timeout=900, creationflags=SIN_VENTANA)
        return hay_webview2()
    except Exception:
        return False
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def asegurar_webview2():
    """Sin WebView2 la ventana saldría rota. Pregunta, lo instala y devuelve True si se puede seguir."""
    if os.name != "nt" or hay_webview2():
        return True
    import threading
    import webbrowser
    u32 = ctypes.windll.user32
    idioma = leer_ajustes_nanix().get("idioma")
    if idioma not in _WV2_TEXTOS:
        idioma = "es" if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x0A else "en"
    pregunta, espera, fallo = _WV2_TEXTOS[idioma]
    if u32.MessageBoxW(None, pregunta, "Nanix", 0x4 | 0x40 | 0x10000) != 6:   # 6 = Sí
        return False
    titulo = "Nanix · WebView2"
    threading.Thread(target=lambda: u32.MessageBoxW(None, espera, titulo, 0x40 | 0x10000), daemon=True).start()
    ok = instalar_webview2()
    aviso = u32.FindWindowW(None, titulo)
    if aviso:
        u32.PostMessageW(aviso, 0x10, 0, 0)   # cierra el aviso de espera
    if not ok:
        u32.MessageBoxW(None, fallo, "Nanix", 0x30 | 0x10000)
        webbrowser.open(_WV2_WEB)
    return ok


def main():
    pedir_admin()
    if not asegurar_webview2():
        return
    ventana = webview.create_window(
        "Nanix",
        url=os.path.join(BASE, "ui", "index.html"),
        js_api=Api(),
        width=1280, height=800, min_size=(1100, 700),
        background_color="#050507",
    )
    try:
        ventana.events.shown += lambda: poner_icono(ventana)
    except Exception:
        pass
    webview.start()


if __name__ == "__main__":
    main()
