# Kortek Synthra

Aplicación Flask para catálogo, carrito, pedidos, inventario y administración de una tienda de tecnología.

## Ejecutar en local

1. Crea un entorno virtual.
2. Instala dependencias:

```powershell
pip install -r requirements.txt
```

3. Define una clave local opcional:

```powershell
$env:SECRET_KEY="cambia-esta-clave-local"
```

4. Inicia la app:

```powershell
python app.py
```

La aplicación abre por defecto en `http://127.0.0.1:5000`.

## Usuarios demo

- Administrador: `admin@korteksynthra.com` / `admin123`
- Vendedor: `vendedor@korteksynthra.com` / `vendedor123`
- Cliente: `cliente@gmail.com` / `cliente123`

## Notas

- En producción debes configurar `SECRET_KEY`.
- La base SQLite se inicializa desde `database.py`.
- Los uploads de productos se guardan en `static/uploads`.
