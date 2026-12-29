<p align="center"><img src="docs/img/mascota.png" width="140" alt="Nanix"></p>
<h1 align="center">NANIX</h1>
<p align="center"><b>Optimizador gratis para Windows 10 y 11 · Free Windows 10 & 11 optimizer</b></p>
<p align="center">
<a href="https://github.com/666Nano/Nanix/releases/latest"><img src="https://img.shields.io/github/v/release/666Nano/Nanix?label=version&color=FF3355" alt="Version"></a>
<a href="https://github.com/666Nano/Nanix/releases"><img src="https://img.shields.io/github/downloads/666Nano/Nanix/total?label=descargas&color=FF3355" alt="Descargas"></a>
<a href="https://discord.gg/hdn3SGBmka"><img src="https://img.shields.io/badge/Discord-unirse-5865F2" alt="Discord"></a>
</p>
<p align="center"><a href="#español">Español</a> · <a href="#english">English</a></p>

![Nanix](docs/img/panel.webp)

## Español

Antes de cambiar un ajuste, Nanix crea un punto de restauración y comprueba que existe. Si no puede, no toca nada.

### Descargar

1. Descarga `Nanix.exe` desde [**Releases**](https://github.com/666Nano/Nanix/releases/latest). No se instala: ábrelo y listo.
2. Si sale "Windows protegió su PC", pulsa **Más información → Ejecutar de todas formas**. Pasa porque el programa no lleva firma de pago.
3. Acepta los permisos de administrador. Hacen falta para crear puntos de restauración y cambiar ajustes.

Descárgalo solo desde aquí. Para actualizar, sustituye el `.exe` por el nuevo: tus ajustes y el historial se conservan.

### Qué hace

- **Inicio y Diagnóstico**: estado del PC en tiempo real y análisis de solo lectura.
- **Limpieza**: eliges qué se borra y ves cuánto ocupa.
- **Programas de inicio** y **Drivers**: controla lo que arranca con Windows y revisa tus controladores.
- **Rendimiento, Privacidad y Red**: cada ajuste explica qué hace y su nivel de riesgo.
- **Debloat**: quita apps preinstaladas que no uses.
- **Restauración**: deshaz los ajustes uno a uno o todos a la vez.

### Seguridad y privacidad

- Guarda el valor anterior de cada ajuste para poder devolverlo a como lo tenías.
- Sin cuentas, sin anuncios y sin enviarnos datos.
- Los puntos de restauración **no recuperan** los archivos borrados con Limpieza ni las apps quitadas con Debloat.

### Limitaciones

- En Windows Home y Pro la telemetría no se puede apagar del todo: Nanix la deja en el mínimo permitido.
- No prometemos una mejora concreta de FPS: depende de cada PC.
- Si falta WebView2, un componente gratuito de Microsoft, Nanix pregunta y lo instala.

### Ayuda y sugerencias

Entra en el [**Discord**](https://discord.gg/hdn3SGBmka) o abre un [**Issue**](https://github.com/666Nano/Nanix/issues).

## English

Before changing any setting, Nanix creates a restore point and verifies that it exists. If it can't, it changes nothing.

### Download

1. Get `Nanix.exe` from [**Releases**](https://github.com/666Nano/Nanix/releases/latest). No installation: just open it.
2. If you see "Windows protected your PC", click **More info → Run anyway**. It appears because the app has no paid signature.
3. Accept the administrator prompt. It is needed to create restore points and change settings.

Only download it from here. To update, replace the `.exe` with the new one: your settings and history are kept.

### What it does

- **Home and Diagnostics**: live PC status and a read-only scan.
- **Cleanup**: choose what gets deleted and see how much space it takes.
- **Startup apps** and **Drivers**: control what starts with Windows and check your drivers.
- **Performance, Privacy and Network**: every setting explains what it does and its risk level.
- **Debloat**: remove preinstalled apps you don't use.
- **Restore**: undo settings one by one or all at once.

### Good to know

- No accounts, no ads, and none of your data is sent to us.
- Restore points **do not recover** files deleted with Cleanup or apps removed with Debloat.
- On Windows Home and Pro, telemetry can't be turned off completely: Nanix sets it to the allowed minimum.
- We don't promise a specific FPS gain: it depends on each PC.

Help and suggestions: [**Discord**](https://discord.gg/hdn3SGBmka) or [**Issues**](https://github.com/666Nano/Nanix/issues).

## Código / Source

```
pip install pywebview psutil
python main.py
```

`crear_exe.bat` crea el `.exe`. `probar_todo.bat` prueba los ajustes y los deja como estaban.

## Licencia / License

Gratis para usar y compartir sin modificar. No se permite venderlo ni publicar versiones modificadas sin permiso. / Free to use and share unmodified. Selling it or publishing modified versions requires permission. → [LICENSE](LICENSE)
