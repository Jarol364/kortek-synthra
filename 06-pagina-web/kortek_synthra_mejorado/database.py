import os
import sqlite3

from werkzeug.security import generate_password_hash


DB_PATH = os.environ.get("KORTEK_DB_PATH", os.path.join(os.path.dirname(__file__), "kortek.db"))


ROLES = [("administrador",), ("vendedor",), ("cliente",)]

USUARIOS_DEMO = [
    ("Administrador", "admin@korteksynthra.com", "admin123", 1),
    ("Carlos Vendedor", "vendedor@korteksynthra.com", "vendedor123", 2),
    ("María Cliente", "cliente@gmail.com", "cliente123", 3),
]

CATEGORIAS = [
    ("Laptops", "Computadoras portátiles de todas las marcas"),
    ("Computadoras de escritorio", "PCs de escritorio para hogar y oficina"),
    ("Celulares", "Smartphones y teléfonos móviles"),
    ("Accesorios", "Teclados, mouse, audífonos y más"),
    ("Periféricos", "Monitores, impresoras y dispositivos externos"),
]

PROVEEDORES = [
    ("Tech Distribuidores CR", "2222-3333", "ventas@techdist.cr", "San José, Costa Rica"),
    ("Digital Supply S.A.", "2444-5555", "info@digitalsupply.cr", "Alajuela, Costa Rica"),
    ("MegaTech Importaciones", "2666-7777", "contacto@megatech.cr", "Heredia, Costa Rica"),
]

PRODUCTOS = [
    ("Laptop HP Pavilion 15", "Intel Core i5, 8GB RAM, 512GB SSD, Windows 11", 450000, 12, 3, 1, 1),
    ("Laptop Lenovo IdeaPad 3", "AMD Ryzen 5, 8GB RAM, 256GB SSD, Windows 11", 380000, 8, 3, 1, 2),
    ("Laptop Dell Inspiron 14", "Intel Core i7, 16GB RAM, 1TB SSD, Windows 11", 680000, 5, 2, 1, 1),
    ("PC Escritorio Gamer", "Intel Core i7, RTX 3060, 16GB RAM, 1TB SSD", 850000, 4, 2, 2, 3),
    ("PC Escritorio Oficina", "Intel Core i5, 8GB RAM, 500GB HDD, Windows 11", 320000, 7, 3, 2, 2),
    ("Samsung Galaxy A54", 'Pantalla 6.4", 128GB, 6GB RAM, Triple cámara', 280000, 15, 5, 3, 2),
    ("iPhone 14", 'Pantalla 6.1", 128GB, Chip A15 Bionic, iOS 17', 720000, 6, 2, 3, 1),
    ("Xiaomi Redmi Note 12", 'Pantalla 6.67", 128GB, 4GB RAM, MIUI 14', 180000, 20, 5, 3, 3),
    ("Mouse Logitech MX Master 3", "Inalámbrico, ergonómico, 7 botones", 45000, 25, 5, 4, 1),
    ("Teclado Mecánico Redragon", "RGB, switches azules, USB", 35000, 18, 5, 4, 3),
    ('Monitor LG 24" Full HD', "IPS, 75Hz, HDMI, VGA", 185000, 10, 3, 5, 2),
    ("Audífonos Sony WH-1000XM5", "Cancelación de ruido, Bluetooth 5.2, 30h batería", 95000, 8, 3, 4, 1),
]


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_schema(conn):
    c = conn.cursor()

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            correo TEXT NOT NULL UNIQUE,
            contrasena TEXT NOT NULL,
            rol_id INTEGER NOT NULL,
            activo INTEGER DEFAULT 1,
            fecha_registro TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (rol_id) REFERENCES roles(id)
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS categorias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE,
            descripcion TEXT
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS proveedores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE,
            telefono TEXT,
            correo TEXT,
            direccion TEXT,
            activo INTEGER DEFAULT 1
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE,
            descripcion TEXT,
            precio REAL NOT NULL CHECK(precio >= 0),
            stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
            stock_minimo INTEGER NOT NULL DEFAULT 5 CHECK(stock_minimo >= 0),
            categoria_id INTEGER,
            proveedor_id INTEGER,
            imagen TEXT DEFAULT 'default.png',
            activo INTEGER DEFAULT 1,
            fecha_registro TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (categoria_id) REFERENCES categorias(id),
            FOREIGN KEY (proveedor_id) REFERENCES proveedores(id)
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS movimientos_inventario (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            producto_id INTEGER NOT NULL,
            tipo TEXT NOT NULL CHECK(tipo IN ('entrada','salida')),
            cantidad INTEGER NOT NULL CHECK(cantidad > 0),
            motivo TEXT,
            usuario_id INTEGER,
            fecha TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (producto_id) REFERENCES productos(id),
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS pedidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL,
            estado TEXT DEFAULT 'pendiente' CHECK(estado IN ('pendiente','confirmado','cancelado')),
            total REAL DEFAULT 0 CHECK(total >= 0),
            fecha TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS detalle_pedido (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pedido_id INTEGER NOT NULL,
            producto_id INTEGER NOT NULL,
            cantidad INTEGER NOT NULL CHECK(cantidad > 0),
            precio_unitario REAL NOT NULL CHECK(precio_unitario >= 0),
            subtotal REAL NOT NULL CHECK(subtotal >= 0),
            FOREIGN KEY (pedido_id) REFERENCES pedidos(id),
            FOREIGN KEY (producto_id) REFERENCES productos(id)
        )
        """
    )

    c.execute(
        """
        CREATE TABLE IF NOT EXISTS facturas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pedido_id INTEGER NOT NULL UNIQUE,
            numero_factura TEXT NOT NULL UNIQUE,
            total REAL NOT NULL CHECK(total >= 0),
            fecha TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
        )
        """
    )


def seed_data(conn):
    c = conn.cursor()
    c.executemany("INSERT OR IGNORE INTO roles (nombre) VALUES (?)", ROLES)

    for nombre, correo, contrasena, rol_id in USUARIOS_DEMO:
        exists = c.execute("SELECT id FROM usuarios WHERE lower(correo) = lower(?)", (correo,)).fetchone()
        if not exists:
            c.execute(
                "INSERT INTO usuarios (nombre, correo, contrasena, rol_id) VALUES (?,?,?,?)",
                (nombre, correo, generate_password_hash(contrasena), rol_id),
            )

    c.executemany("INSERT OR IGNORE INTO categorias (nombre, descripcion) VALUES (?,?)", CATEGORIAS)

    for proveedor in PROVEEDORES:
        exists = c.execute("SELECT id FROM proveedores WHERE nombre = ?", (proveedor[0],)).fetchone()
        if not exists:
            c.execute(
                "INSERT INTO proveedores (nombre, telefono, correo, direccion) VALUES (?,?,?,?)",
                proveedor,
            )

    for producto in PRODUCTOS:
        exists = c.execute("SELECT id FROM productos WHERE nombre = ?", (producto[0],)).fetchone()
        if not exists:
            c.execute(
                """
                INSERT INTO productos
                    (nombre, descripcion, precio, stock, stock_minimo, categoria_id, proveedor_id)
                VALUES (?,?,?,?,?,?,?)
                """,
                producto,
            )


def has_product_refs(conn, product_id):
    orders = conn.execute(
        "SELECT 1 FROM detalle_pedido WHERE producto_id = ? LIMIT 1",
        (product_id,),
    ).fetchone()
    movements = conn.execute(
        "SELECT 1 FROM movimientos_inventario WHERE producto_id = ? LIMIT 1",
        (product_id,),
    ).fetchone()
    return bool(orders), bool(movements)


def cleanup_duplicate_seed_rows(conn):
    c = conn.cursor()

    duplicate_products = c.execute(
        """
        SELECT nombre
        FROM productos
        GROUP BY nombre
        HAVING COUNT(*) > 1
        """
    ).fetchall()

    for row in duplicate_products:
        productos = c.execute("SELECT * FROM productos WHERE nombre = ?", (row["nombre"],)).fetchall()
        scored = []
        for producto in productos:
            has_orders, has_movements = has_product_refs(conn, producto["id"])
            has_image = bool(producto["imagen"] and producto["imagen"] != "default.png")
            scored.append(((has_orders, has_movements, has_image, -producto["id"]), producto))

        keep_id = sorted(scored, reverse=True)[0][1]["id"]
        for _, producto in scored:
            if producto["id"] == keep_id:
                continue
            has_orders, has_movements = has_product_refs(conn, producto["id"])
            if not has_orders and not has_movements:
                c.execute("DELETE FROM productos WHERE id = ?", (producto["id"],))

    duplicate_providers = c.execute(
        """
        SELECT nombre
        FROM proveedores
        GROUP BY nombre
        HAVING COUNT(*) > 1
        """
    ).fetchall()

    for row in duplicate_providers:
        proveedores = c.execute("SELECT id FROM proveedores WHERE nombre = ? ORDER BY id", (row["nombre"],)).fetchall()
        keep_id = proveedores[0]["id"]
        for proveedor in proveedores[1:]:
            used = c.execute(
                "SELECT 1 FROM productos WHERE proveedor_id = ? LIMIT 1",
                (proveedor["id"],),
            ).fetchone()
            if not used:
                c.execute("DELETE FROM proveedores WHERE id = ?", (proveedor["id"],))


def create_indexes(conn):
    c = conn.cursor()
    c.execute("CREATE INDEX IF NOT EXISTS idx_productos_activo_categoria ON productos(activo, categoria_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_productos_nombre ON productos(nombre)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pedidos_usuario_fecha ON pedidos(usuario_id, fecha)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_movimientos_producto_fecha ON movimientos_inventario(producto_id, fecha)")

    try:
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_proveedores_nombre ON proveedores(nombre)")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_productos_nombre ON productos(nombre)")
    except sqlite3.IntegrityError:
        # Si hay datos historicos con duplicados referenciados, la app sigue funcionando
        # y el seed idempotente evita crear mas duplicados.
        pass


def init_db():
    conn = get_db()
    try:
        create_schema(conn)
        seed_data(conn)
        cleanup_duplicate_seed_rows(conn)
        create_indexes(conn)
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    print("Base de datos inicializada correctamente.")
