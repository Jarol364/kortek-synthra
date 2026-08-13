import datetime
import hmac
import math
import os
import uuid
from functools import wraps

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from markupsafe import Markup, escape
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from database import get_db, init_db


app = Flask(__name__)

SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY and os.environ.get("FLASK_ENV") == "production":
    raise RuntimeError("Configura SECRET_KEY antes de ejecutar en producción.")

app.config.update(
    SECRET_KEY=SECRET_KEY or "kortek-dev-local-change-me",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("FLASK_ENV") == "production",
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
)

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


class CheckoutError(Exception):
    pass


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_float(value, default=None):
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_next(target, fallback="index"):
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(fallback)


def get_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = uuid.uuid4().hex + uuid.uuid4().hex
        session["_csrf_token"] = token
    return token


def csrf_field():
    token = escape(get_csrf_token())
    return Markup(f'<input type="hidden" name="csrf_token" value="{token}">')


def save_product_image(file_storage, prefix):
    if not file_storage or file_storage.filename == "":
        return None
    if not allowed_file(file_storage.filename):
        raise ValueError("Formato de imagen no permitido.")
    if file_storage.mimetype and not file_storage.mimetype.startswith("image/"):
        raise ValueError("El archivo seleccionado no parece ser una imagen.")

    ext = file_storage.filename.rsplit(".", 1)[1].lower()
    clean_prefix = secure_filename(prefix)[:45] or "producto"
    filename = secure_filename(f"{clean_prefix}_{uuid.uuid4().hex[:12]}.{ext}")
    file_storage.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
    return filename


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "usuario_id" not in session:
            flash("Debes iniciar sesión para acceder.", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)

    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("rol") != "administrador":
            flash("No tienes permisos para acceder a esta sección.", "danger")
            return redirect(url_for("index"))
        return f(*args, **kwargs)

    return decorated


@app.before_request
def csrf_protect():
    if request.method != "POST":
        return None

    token = session.get("_csrf_token")
    form_token = request.form.get("csrf_token")
    if not token or not form_token or not hmac.compare_digest(token, form_token):
        flash("La solicitud expiró o no es válida. Inténtalo de nuevo.", "danger")
        return redirect(request.referrer or url_for("index"))
    return None


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.context_processor
def inject_template_helpers():
    return {"csrf_token": get_csrf_token, "csrf_field": csrf_field}


@app.template_filter("money")
def money_filter(value):
    return "₡{:,.0f}".format(value or 0)


@app.template_filter("product_icon")
def product_icon_filter(nombre):
    nombre = nombre or ""
    if "Laptop" in nombre:
        return ""
    if any(x in nombre for x in ["iPhone", "Galaxy", "Xiaomi", "celular", "Celular"]):
        return ""
    if "PC" in nombre or "Escritorio" in nombre or "Monitor" in nombre:
        return ""
    if "Mouse" in nombre:
        return ""
    if "Teclado" in nombre:
        return ""
    if "Audí" in nombre or "Audi" in nombre:
        return ""
    return ""


@app.template_filter("product_img")
def product_img_filter(producto):
    try:
        img = producto["imagen"]
        nombre = producto["nombre"]
    except (KeyError, TypeError):
        img = "default.png"
        nombre = ""

    if img and img != "default.png":
        src = escape(url_for("uploaded_file", filename=img))
        return Markup(f'<img src="{src}" class="prod-img-real" alt="producto">')
    return Markup(f'<span style="font-size:4rem;">{product_icon_filter(nombre)}</span>')


@app.route("/static/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


with app.app_context():
    init_db()


def fetch_categories(db):
    return db.execute(
        """
        SELECT c.*, COUNT(p.id) AS product_count
        FROM categorias c
        LEFT JOIN productos p ON p.categoria_id = c.id AND p.activo = 1
        GROUP BY c.id
        ORDER BY c.nombre
        """
    ).fetchall()


def load_cart_items(db):
    raw_cart = session.get("carrito", {})
    clean_cart = {}
    for pid, cantidad in raw_cart.items():
        pid_int = parse_int(pid)
        cantidad_int = parse_int(cantidad)
        if pid_int > 0 and cantidad_int > 0:
            clean_cart[str(pid_int)] = cantidad_int

    if not clean_cart:
        session["carrito"] = {}
        return [], 0

    placeholders = ",".join("?" for _ in clean_cart)
    productos = db.execute(
        f"SELECT * FROM productos WHERE id IN ({placeholders}) AND activo = 1",
        list(clean_cart.keys()),
    ).fetchall()

    items = []
    total = 0
    adjusted_cart = {}

    for producto in productos:
        pid = str(producto["id"])
        cantidad = clean_cart.get(pid, 0)
        if producto["stock"] <= 0:
            continue
        if cantidad > producto["stock"]:
            cantidad = producto["stock"]
        subtotal = producto["precio"] * cantidad
        total += subtotal
        adjusted_cart[pid] = cantidad
        items.append({"producto": producto, "cantidad": cantidad, "subtotal": subtotal})

    if adjusted_cart != raw_cart:
        session["carrito"] = adjusted_cart
    return items, total


# RUTAS PUBLICAS
@app.route("/")
def index():
    db = get_db()
    productos = db.execute(
        """
        SELECT p.*, c.nombre AS categoria_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE p.activo = 1 AND p.stock > 0
        ORDER BY
            CASE WHEN p.imagen IS NOT NULL AND p.imagen != 'default.png' THEN 0 ELSE 1 END,
            p.id DESC
        LIMIT 8
        """
    ).fetchall()
    destacados = db.execute(
        """
        SELECT p.*, c.nombre AS categoria_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE p.activo = 1 AND p.stock > 0
        ORDER BY p.stock DESC, p.id DESC
        LIMIT 4
        """
    ).fetchall()
    liquidacion = db.execute(
        """
        SELECT p.*, c.nombre AS categoria_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE p.activo = 1 AND p.stock > 0 AND p.stock <= p.stock_minimo
        ORDER BY p.stock ASC, p.id DESC
        LIMIT 4
        """
    ).fetchall()
    categorias = fetch_categories(db)
    stats = {
        "productos": db.execute("SELECT COUNT(*) AS c FROM productos WHERE activo = 1").fetchone()["c"],
        "categorias": db.execute("SELECT COUNT(*) AS c FROM categorias").fetchone()["c"],
        "proveedores": db.execute("SELECT COUNT(*) AS c FROM proveedores WHERE activo = 1").fetchone()["c"],
    }
    db.close()
    return render_template(
        "index.html",
        productos=productos,
        destacados=destacados,
        liquidacion=liquidacion,
        categorias=categorias,
        stats=stats,
    )


@app.route("/catalogo")
def catalogo():
    db = get_db()
    categoria_id = request.args.get("categoria", "").strip()
    if categoria_id and not categoria_id.isdigit():
        categoria_id = ""

    busqueda = request.args.get("q", "").strip()
    precio_min_raw = request.args.get("precio_min", "").strip()
    precio_max_raw = request.args.get("precio_max", "").strip()
    stock = request.args.get("stock", "").strip()
    orden = request.args.get("orden", "nombre").strip()
    page = max(parse_int(request.args.get("page"), 1), 1)
    per_page = 12

    precio_min = parse_float(precio_min_raw)
    precio_max = parse_float(precio_max_raw)

    where = ["p.activo = 1"]
    params = []

    if categoria_id:
        where.append("p.categoria_id = ?")
        params.append(categoria_id)
    if busqueda:
        where.append("(p.nombre LIKE ? OR p.descripcion LIKE ?)")
        params.extend([f"%{busqueda}%", f"%{busqueda}%"])
    if precio_min is not None:
        where.append("p.precio >= ?")
        params.append(precio_min)
    if precio_max is not None:
        where.append("p.precio <= ?")
        params.append(precio_max)
    if stock == "disponible":
        where.append("p.stock > 0")
    elif stock == "bajo":
        where.append("p.stock > 0 AND p.stock <= p.stock_minimo")

    order_map = {
        "nombre": "p.nombre COLLATE NOCASE ASC",
        "recientes": "p.id DESC",
        "precio_asc": "p.precio ASC",
        "precio_desc": "p.precio DESC",
        "stock": "p.stock DESC",
    }
    order_by = order_map.get(orden, order_map["nombre"])
    where_sql = " AND ".join(where)

    total_resultados = db.execute(
        f"""
        SELECT COUNT(*) AS c
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE {where_sql}
        """,
        params,
    ).fetchone()["c"]
    total_pages = max(math.ceil(total_resultados / per_page), 1)
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    productos = db.execute(
        f"""
        SELECT p.*, c.nombre AS categoria_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE {where_sql}
        ORDER BY {order_by}
        LIMIT ? OFFSET ?
        """,
        params + [per_page, offset],
    ).fetchall()
    categorias = fetch_categories(db)
    categoria_actual = None
    if categoria_id:
        categoria_actual = db.execute("SELECT * FROM categorias WHERE id = ?", (categoria_id,)).fetchone()
    db.close()
    return render_template(
        "catalogo.html",
        productos=productos,
        categorias=categorias,
        categoria_id=categoria_id,
        categoria_actual=categoria_actual,
        busqueda=busqueda,
        precio_min=precio_min_raw,
        precio_max=precio_max_raw,
        stock=stock,
        orden=orden,
        page=page,
        total_pages=total_pages,
        total_resultados=total_resultados,
    )


@app.route("/producto/<int:id>")
def producto_detalle(id):
    db = get_db()
    producto = db.execute(
        """
        SELECT p.*, c.nombre AS categoria_nombre, pr.nombre AS proveedor_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        LEFT JOIN proveedores pr ON p.proveedor_id = pr.id
        WHERE p.id = ? AND p.activo = 1
        """,
        (id,),
    ).fetchone()
    if not producto:
        db.close()
        flash("Producto no encontrado.", "danger")
        return redirect(url_for("catalogo"))

    relacionados = db.execute(
        """
        SELECT p.*, c.nombre AS categoria_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        WHERE p.activo = 1 AND p.stock > 0 AND p.categoria_id = ? AND p.id != ?
        ORDER BY p.id DESC
        LIMIT 4
        """,
        (producto["categoria_id"], id),
    ).fetchall()
    db.close()
    return render_template("producto_detalle.html", producto=producto, relacionados=relacionados)


# AUTH
@app.route("/login", methods=["GET", "POST"])
def login():
    if "usuario_id" in session:
        return redirect(url_for("index"))

    next_url = request.args.get("next", "")
    if request.method == "POST":
        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena", "")
        next_url = request.form.get("next", "")
        db = get_db()
        usuario = db.execute(
            """
            SELECT u.*, r.nombre AS rol_nombre
            FROM usuarios u
            JOIN roles r ON u.rol_id = r.id
            WHERE lower(u.correo) = ? AND u.activo = 1
            """,
            (correo,),
        ).fetchone()
        db.close()
        if usuario and check_password_hash(usuario["contrasena"], contrasena):
            session.clear()
            session["usuario_id"] = usuario["id"]
            session["nombre"] = usuario["nombre"]
            session["correo"] = usuario["correo"]
            session["rol"] = usuario["rol_nombre"]
            get_csrf_token()
            flash(f"¡Bienvenido, {usuario['nombre']}!", "success")
            if usuario["rol_nombre"] == "administrador":
                return redirect(url_for("admin_dashboard"))
            return redirect(safe_next(next_url))
        flash("Correo o contraseña incorrectos.", "danger")
    return render_template("login.html", next=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Sesión cerrada correctamente.", "info")
    return redirect(url_for("index"))


@app.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena", "")

        if len(nombre) < 3:
            flash("Ingresa tu nombre completo.", "warning")
            return render_template("registro.html")
        if len(contrasena) < 6:
            flash("La contraseña debe tener al menos 6 caracteres.", "warning")
            return render_template("registro.html")

        db = get_db()
        existe = db.execute("SELECT id FROM usuarios WHERE lower(correo) = ?", (correo,)).fetchone()
        if existe:
            db.close()
            flash("El correo ya se encuentra registrado.", "danger")
            return render_template("registro.html")

        hash_pw = generate_password_hash(contrasena)
        db.execute(
            "INSERT INTO usuarios (nombre, correo, contrasena, rol_id) VALUES (?,?,?,3)",
            (nombre, correo, hash_pw),
        )
        db.commit()
        db.close()
        flash("Cuenta creada exitosamente. Ahora puedes iniciar sesión.", "success")
        return redirect(url_for("login"))
    return render_template("registro.html")


# CARRITO
@app.route("/carrito")
@login_required
def carrito():
    db = get_db()
    items, total = load_cart_items(db)
    db.close()
    return render_template("carrito.html", items=items, total=total)


@app.route("/carrito/agregar/<int:id>", methods=["POST"])
@login_required
def agregar_carrito(id):
    cantidad = max(parse_int(request.form.get("cantidad"), 1), 1)
    next_url = safe_next(request.form.get("next"), "catalogo")

    db = get_db()
    producto = db.execute("SELECT * FROM productos WHERE id = ? AND activo = 1", (id,)).fetchone()
    db.close()
    if not producto:
        flash("Producto no disponible.", "danger")
        return redirect(url_for("catalogo"))

    carrito_actual = session.get("carrito", {})
    pid = str(id)
    cantidad_actual = parse_int(carrito_actual.get(pid), 0)
    nueva_cantidad = cantidad_actual + cantidad
    if nueva_cantidad > producto["stock"]:
        flash("No hay suficiente stock disponible.", "warning")
        return redirect(next_url)

    carrito_actual[pid] = nueva_cantidad
    session["carrito"] = carrito_actual
    flash(f'"{producto["nombre"]}" agregado al carrito.', "success")
    return redirect(next_url)


@app.route("/carrito/actualizar/<int:id>", methods=["POST"])
@login_required
def actualizar_carrito(id):
    cantidad = parse_int(request.form.get("cantidad"), 1)
    carrito_actual = session.get("carrito", {})
    pid = str(id)

    db = get_db()
    producto = db.execute("SELECT stock FROM productos WHERE id = ? AND activo = 1", (id,)).fetchone()
    db.close()
    if not producto:
        carrito_actual.pop(pid, None)
        session["carrito"] = carrito_actual
        flash("Producto removido porque ya no está disponible.", "warning")
        return redirect(url_for("carrito"))

    if cantidad <= 0:
        carrito_actual.pop(pid, None)
        flash("Producto eliminado del carrito.", "info")
    elif cantidad > producto["stock"]:
        carrito_actual[pid] = producto["stock"]
        flash("Cantidad ajustada al stock disponible.", "warning")
    else:
        carrito_actual[pid] = cantidad
        flash("Carrito actualizado.", "success")

    session["carrito"] = carrito_actual
    return redirect(url_for("carrito"))


@app.route("/carrito/eliminar/<int:id>", methods=["POST"])
@login_required
def eliminar_carrito(id):
    carrito_actual = session.get("carrito", {})
    carrito_actual.pop(str(id), None)
    session["carrito"] = carrito_actual
    flash("Producto eliminado del carrito.", "info")
    return redirect(url_for("carrito"))


@app.route("/carrito/confirmar", methods=["POST"])
@login_required
def confirmar_pedido():
    db = get_db()
    items, total = load_cart_items(db)
    if not items:
        db.close()
        flash("Tu carrito está vacío.", "warning")
        return redirect(url_for("carrito"))

    try:
        db.execute("BEGIN IMMEDIATE")
        cur = db.execute(
            "INSERT INTO pedidos (usuario_id, estado, total) VALUES (?,?,?)",
            (session["usuario_id"], "confirmado", total),
        )
        pedido_id = cur.lastrowid

        checked_total = 0
        for item in items:
            p = db.execute(
                "SELECT * FROM productos WHERE id = ? AND activo = 1",
                (item["producto"]["id"],),
            ).fetchone()
            cantidad = item["cantidad"]
            if not p:
                raise CheckoutError("Uno de los productos ya no está disponible.")
            if p["stock"] < cantidad:
                raise CheckoutError(f'Stock insuficiente para "{p["nombre"]}".')

            subtotal = p["precio"] * cantidad
            checked_total += subtotal
            updated = db.execute(
                "UPDATE productos SET stock = stock - ? WHERE id = ? AND stock >= ?",
                (cantidad, p["id"], cantidad),
            )
            if updated.rowcount != 1:
                raise CheckoutError(f'Stock insuficiente para "{p["nombre"]}".')

            db.execute(
                """
                INSERT INTO detalle_pedido
                    (pedido_id, producto_id, cantidad, precio_unitario, subtotal)
                VALUES (?,?,?,?,?)
                """,
                (pedido_id, p["id"], cantidad, p["precio"], subtotal),
            )
            db.execute(
                """
                INSERT INTO movimientos_inventario
                    (producto_id, tipo, cantidad, motivo, usuario_id)
                VALUES (?,?,?,?,?)
                """,
                (p["id"], "salida", cantidad, f"Venta pedido #{pedido_id}", session["usuario_id"]),
            )

        if checked_total != total:
            total = checked_total
            db.execute("UPDATE pedidos SET total = ? WHERE id = ?", (total, pedido_id))

        num_factura = f"KS-{datetime.datetime.now().strftime('%Y%m%d')}-{pedido_id:04d}"
        db.execute(
            "INSERT INTO facturas (pedido_id, numero_factura, total) VALUES (?,?,?)",
            (pedido_id, num_factura, total),
        )
        db.commit()
    except CheckoutError as exc:
        db.rollback()
        db.close()
        flash(str(exc), "danger")
        return redirect(url_for("carrito"))
    except Exception:
        db.rollback()
        db.close()
        flash("No pudimos confirmar el pedido. Inténtalo de nuevo.", "danger")
        return redirect(url_for("carrito"))

    db.close()
    session.pop("carrito", None)
    flash(f"¡Pedido confirmado! Factura generada: {num_factura}", "success")
    return redirect(url_for("mis_pedidos"))


@app.route("/mis-pedidos")
@login_required
def mis_pedidos():
    db = get_db()
    pedidos = db.execute(
        """
        SELECT p.*, f.numero_factura
        FROM pedidos p
        LEFT JOIN facturas f ON p.id = f.pedido_id
        WHERE p.usuario_id = ?
        ORDER BY p.fecha DESC
        """,
        (session["usuario_id"],),
    ).fetchall()
    db.close()
    return render_template("mis_pedidos.html", pedidos=pedidos)


# ADMIN
@app.route("/admin")
@login_required
@admin_required
def admin_dashboard():
    db = get_db()
    total_productos = db.execute("SELECT COUNT(*) AS c FROM productos WHERE activo=1").fetchone()["c"]
    total_usuarios = db.execute("SELECT COUNT(*) AS c FROM usuarios").fetchone()["c"]
    total_pedidos = db.execute("SELECT COUNT(*) AS c FROM pedidos").fetchone()["c"]
    ventas_total = db.execute(
        "SELECT COALESCE(SUM(total),0) AS s FROM pedidos WHERE estado='confirmado'"
    ).fetchone()["s"]
    alertas = db.execute("SELECT * FROM productos WHERE stock <= stock_minimo AND activo=1").fetchall()
    ultimos_pedidos = db.execute(
        """
        SELECT p.*, u.nombre AS cliente
        FROM pedidos p
        JOIN usuarios u ON p.usuario_id = u.id
        ORDER BY p.fecha DESC
        LIMIT 5
        """
    ).fetchall()
    db.close()
    return render_template(
        "admin/dashboard.html",
        total_productos=total_productos,
        total_usuarios=total_usuarios,
        total_pedidos=total_pedidos,
        ventas_total=ventas_total,
        alertas=alertas,
        ultimos_pedidos=ultimos_pedidos,
    )


@app.route("/admin/productos")
@login_required
@admin_required
def admin_productos():
    db = get_db()
    productos = db.execute(
        """
        SELECT p.*, c.nombre AS categoria_nombre, pr.nombre AS proveedor_nombre
        FROM productos p
        LEFT JOIN categorias c ON p.categoria_id = c.id
        LEFT JOIN proveedores pr ON p.proveedor_id = pr.id
        ORDER BY p.activo DESC, p.nombre
        """
    ).fetchall()
    db.close()
    return render_template("admin/productos.html", productos=productos)


@app.route("/admin/productos/nuevo", methods=["GET", "POST"])
@login_required
@admin_required
def admin_producto_nuevo():
    db = get_db()
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        descripcion = request.form.get("descripcion", "").strip()
        precio = parse_float(request.form.get("precio"), -1)
        stock = parse_int(request.form.get("stock"), -1)
        stock_minimo = parse_int(request.form.get("stock_minimo"), 0)
        categoria_id = parse_int(request.form.get("categoria_id"))
        proveedor_id = parse_int(request.form.get("proveedor_id"))

        if not nombre or precio < 0 or stock < 0 or stock_minimo < 0 or not categoria_id or not proveedor_id:
            flash("Revisa los datos del producto antes de guardar.", "warning")
        else:
            imagen = "default.png"
            try:
                imagen_subida = save_product_image(request.files.get("imagen"), f"prod_{nombre.lower()}")
                if imagen_subida:
                    imagen = imagen_subida
                cur = db.execute(
                    """
                    INSERT INTO productos
                        (nombre, descripcion, precio, stock, stock_minimo, categoria_id, proveedor_id, imagen)
                    VALUES (?,?,?,?,?,?,?,?)
                    """,
                    (nombre, descripcion, precio, stock, stock_minimo, categoria_id, proveedor_id, imagen),
                )
                producto_id = cur.lastrowid
                if stock > 0:
                    db.execute(
                        """
                        INSERT INTO movimientos_inventario
                            (producto_id, tipo, cantidad, motivo, usuario_id)
                        VALUES (?,?,?,?,?)
                        """,
                        (producto_id, "entrada", stock, "Stock inicial", session["usuario_id"]),
                    )
                db.commit()
                db.close()
                flash("Producto registrado exitosamente.", "success")
                return redirect(url_for("admin_productos"))
            except ValueError as exc:
                flash(str(exc), "warning")
            except Exception:
                db.rollback()
                flash("No se pudo guardar el producto.", "danger")

    categorias = db.execute("SELECT * FROM categorias ORDER BY nombre").fetchall()
    proveedores = db.execute("SELECT * FROM proveedores WHERE activo=1 ORDER BY nombre").fetchall()
    db.close()
    return render_template("admin/producto_form.html", categorias=categorias, proveedores=proveedores, producto=None)


@app.route("/admin/productos/editar/<int:id>", methods=["GET", "POST"])
@login_required
@admin_required
def admin_producto_editar(id):
    db = get_db()
    producto = db.execute("SELECT * FROM productos WHERE id=?", (id,)).fetchone()
    if not producto:
        db.close()
        flash("Producto no encontrado.", "danger")
        return redirect(url_for("admin_productos"))

    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        descripcion = request.form.get("descripcion", "").strip()
        precio = parse_float(request.form.get("precio"), -1)
        stock_minimo = parse_int(request.form.get("stock_minimo"), 0)
        categoria_id = parse_int(request.form.get("categoria_id"))
        proveedor_id = parse_int(request.form.get("proveedor_id"))

        if not nombre or precio < 0 or stock_minimo < 0 or not categoria_id or not proveedor_id:
            flash("Revisa los datos del producto antes de guardar.", "warning")
        else:
            imagen = producto["imagen"] or "default.png"
            try:
                imagen_subida = save_product_image(request.files.get("imagen"), f"prod_{id}_{nombre.lower()}")
                if imagen_subida:
                    imagen = imagen_subida
                db.execute(
                    """
                    UPDATE productos
                    SET nombre=?, descripcion=?, precio=?, stock_minimo=?,
                        categoria_id=?, proveedor_id=?, imagen=?
                    WHERE id=?
                    """,
                    (nombre, descripcion, precio, stock_minimo, categoria_id, proveedor_id, imagen, id),
                )
                db.commit()
                db.close()
                flash("Producto actualizado correctamente.", "success")
                return redirect(url_for("admin_productos"))
            except ValueError as exc:
                flash(str(exc), "warning")
            except Exception:
                db.rollback()
                flash("No se pudo actualizar el producto.", "danger")

    categorias = db.execute("SELECT * FROM categorias ORDER BY nombre").fetchall()
    proveedores = db.execute("SELECT * FROM proveedores WHERE activo=1 ORDER BY nombre").fetchall()
    db.close()
    return render_template("admin/producto_form.html", categorias=categorias, proveedores=proveedores, producto=producto)


@app.route("/admin/productos/toggle/<int:id>", methods=["POST"])
@login_required
@admin_required
def admin_producto_toggle(id):
    db = get_db()
    producto = db.execute("SELECT activo, nombre FROM productos WHERE id = ?", (id,)).fetchone()
    if not producto:
        db.close()
        flash("Producto no encontrado.", "danger")
        return redirect(url_for("admin_productos"))

    nuevo_estado = 0 if producto["activo"] else 1
    db.execute("UPDATE productos SET activo = ? WHERE id = ?", (nuevo_estado, id))
    db.commit()
    db.close()
    flash(f'Producto "{producto["nombre"]}" {"activado" if nuevo_estado else "desactivado"}.', "success")
    return redirect(url_for("admin_productos"))


@app.route("/admin/inventario")
@login_required
@admin_required
def admin_inventario():
    db = get_db()
    movimientos = db.execute(
        """
        SELECT m.*, p.nombre AS producto_nombre, u.nombre AS usuario_nombre
        FROM movimientos_inventario m
        JOIN productos p ON m.producto_id = p.id
        LEFT JOIN usuarios u ON m.usuario_id = u.id
        ORDER BY m.fecha DESC
        LIMIT 50
        """
    ).fetchall()
    alertas = db.execute("SELECT * FROM productos WHERE stock <= stock_minimo AND activo=1").fetchall()
    db.close()
    return render_template("admin/inventario.html", movimientos=movimientos, alertas=alertas)


@app.route("/admin/proveedores")
@login_required
@admin_required
def admin_proveedores():
    db = get_db()
    proveedores = db.execute("SELECT * FROM proveedores ORDER BY nombre").fetchall()
    db.close()
    return render_template("admin/proveedores.html", proveedores=proveedores)


@app.route("/admin/usuarios")
@login_required
@admin_required
def admin_usuarios():
    db = get_db()
    usuarios = db.execute(
        """
        SELECT u.*, r.nombre AS rol_nombre
        FROM usuarios u
        JOIN roles r ON u.rol_id = r.id
        ORDER BY u.nombre
        """
    ).fetchall()
    roles = db.execute("SELECT * FROM roles").fetchall()
    db.close()
    return render_template("admin/usuarios.html", usuarios=usuarios, roles=roles)


@app.route("/admin/usuarios/rol/<int:id>", methods=["POST"])
@login_required
@admin_required
def cambiar_rol(id):
    rol_id = parse_int(request.form.get("rol_id"))
    db = get_db()
    rol = db.execute("SELECT * FROM roles WHERE id = ?", (rol_id,)).fetchone()
    if not rol:
        db.close()
        flash("Rol no válido.", "danger")
        return redirect(url_for("admin_usuarios"))

    if id == session.get("usuario_id") and rol["nombre"] != "administrador":
        db.close()
        flash("No puedes quitarte tu propio acceso de administrador.", "warning")
        return redirect(url_for("admin_usuarios"))

    db.execute("UPDATE usuarios SET rol_id=? WHERE id=?", (rol_id, id))
    db.commit()
    db.close()
    flash("Rol actualizado correctamente.", "success")
    return redirect(url_for("admin_usuarios"))


@app.route("/admin/reportes")
@login_required
@admin_required
def admin_reportes():
    db = get_db()
    ventas_mes = db.execute(
        """
        SELECT strftime('%Y-%m', fecha) AS mes, COUNT(*) AS pedidos, SUM(total) AS total
        FROM pedidos
        WHERE estado='confirmado'
        GROUP BY mes
        ORDER BY mes DESC
        LIMIT 6
        """
    ).fetchall()
    top_productos = db.execute(
        """
        SELECT p.nombre, SUM(d.cantidad) AS vendidos, SUM(d.subtotal) AS ingresos
        FROM detalle_pedido d
        JOIN productos p ON d.producto_id = p.id
        GROUP BY d.producto_id
        ORDER BY vendidos DESC
        LIMIT 5
        """
    ).fetchall()
    db.close()
    return render_template("admin/reportes.html", ventas_mes=ventas_mes, top_productos=top_productos)


if __name__ == "__main__":
    port = parse_int(os.environ.get("PORT"), 5000)
    debug = os.environ.get("FLASK_DEBUG") == "1"
    app.run(debug=debug, port=port)
