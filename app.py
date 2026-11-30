import os
import io
import xml.etree.ElementTree as ET

import cloudinary
import cloudinary.uploader

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, abort, jsonify, send_from_directory, Response
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)
from werkzeug.exceptions import RequestEntityTooLarge
from functools import wraps
from dotenv import load_dotenv

from conexion import obtener_conexion
from asistente import asistente_bp
from biblioteca_rutas import biblioteca_bp
from recomendaciones_colaborativas import obtener_recomendaciones_colaborativas


# =====================================
# CONFIGURACIÓN DE LA APLICACIÓN
# =====================================

load_dotenv()

app = Flask(__name__)

app.register_blueprint(asistente_bp)
app.register_blueprint(biblioteca_bp)

app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

app.secret_key = os.getenv("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError(
        "No se ha configurado la variable SECRET_KEY en el archivo .env"
    )


# =====================================
# CONFIGURACIÓN DE CLOUDINARY
# =====================================

CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME")
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY")
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET")

CLOUDINARY_CONFIGURADO = all([
    CLOUDINARY_CLOUD_NAME,
    CLOUDINARY_API_KEY,
    CLOUDINARY_API_SECRET
])

if CLOUDINARY_CONFIGURADO:
    cloudinary.config(
        cloud_name=CLOUDINARY_CLOUD_NAME,
        api_key=CLOUDINARY_API_KEY,
        api_secret=CLOUDINARY_API_SECRET,
        secure=True
    )
else:
    print(
        "ADVERTENCIA: Cloudinary no está configurado. "
        "La subida de fotografías de turistas estará deshabilitada."
    )


# =====================================
# MANEJO DE ARCHIVOS DEMASIADO GRANDES
# =====================================

@app.errorhandler(RequestEntityTooLarge)
def archivo_demasiado_grande(error):
    flash("La fotografía supera el límite permitido de 8 MB.")
    return redirect(url_for("inicio"))


# =====================================
# SERVICE WORKER
# =====================================

@app.route("/service-worker.js")
def service_worker():
    return app.send_static_file("service-worker.js"), 200, {
        "Content-Type": "application/javascript",
        "Service-Worker-Allowed": "/",
        "Cache-Control": "no-cache"
    }


# =====================================
# VERIFICACIÓN DE ANDROID TWA
# =====================================

@app.route("/.well-known/assetlinks.json")
def assetlinks():

    return jsonify([
        {
            "relation": [
                "delegate_permission/common.handle_all_urls"
            ],
            "target": {
                "namespace": "android_app",
                "package_name": "com.onrender.sistema_turistico.twa",
                "sha256_cert_fingerprints": [
                    "00:F4:95:5C:12:BC:4C:8F:B7:12:81:59:75:96:FE:9C:70:F3:3D:2E:52:8C:A8:18:71:28:77:0D:99:EF:33:B4"
                ]
            }
        }
    ])


# =====================================
# =====================================
# VERIFICACION DE GOOGLE SEARCH CONSOLE
# =====================================



@app.route("/sitemap.xml")
def sitemap():
    conexion = obtener_conexion()

    if not conexion:
        return Response(
            "No se pudo consultar el cat?logo.",
            status=503,
            mimetype="text/plain"
        )

    cursor = None

    try:
        cursor = conexion.cursor(dictionary=True)
        cursor.execute("""
            SELECT id_destino
            FROM destinos
            WHERE COALESCE(estado, 'disponible') != 'clausurado'
            ORDER BY id_destino ASC
        """)

        destinos_publicos = cursor.fetchall()

        namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
        ET.register_namespace("", namespace)

        urlset = ET.Element(f"{{{namespace}}}urlset")

        urls = [
            "https://sistema-turistico.onrender.com/",
            "https://sistema-turistico.onrender.com/destinos"
        ]

        urls.extend(
            f"https://sistema-turistico.onrender.com/destino/{destino['id_destino']}"
            for destino in destinos_publicos
        )

        for url in urls:
            elemento_url = ET.SubElement(
                urlset,
                f"{{{namespace}}}url"
            )
            ET.SubElement(
                elemento_url,
                f"{{{namespace}}}loc"
            ).text = url

        contenido_xml = ET.tostring(
            urlset,
            encoding="utf-8",
            xml_declaration=True
        )

        return Response(
            contenido_xml,
            mimetype="application/xml"
        )

    except Exception as error:
        print("Error al generar sitemap:", error)
        return Response(
            "Error al generar sitemap.",
            status=500,
            mimetype="text/plain"
        )

    finally:
        if cursor:
            cursor.close()
        conexion.close()


@app.route("/robots.txt")
def robots_txt():
    contenido = (
        "User-agent: *\n"
        "Allow: /\n"
        "Sitemap: https://sistema-turistico.onrender.com/sitemap.xml\n"
    )

    return Response(
        contenido,
        mimetype="text/plain"
    )

@app.route("/google49be19894b7c3eda.html")
def google_site_verification():
    return send_from_directory(
        app.root_path,
        "google49be19894b7c3eda.html",
        mimetype="text/html"
    )


# ESTADOS Y TIPOS DE ALERTA
# =====================================

ESTADOS_VALIDOS = [
    "disponible",
    "precaucion",
    "clausurado"
]

ALERTAS_VALIDAS = [
    "Lluvias intensas",
    "Huaicos",
    "Inundaciones y desbordes",
    "Sismos",
    "Oleajes anómalos",
    "Incendios forestales",
    "Heladas y friaje",
    "Actividad volcánica",
    "Deslizamientos",
    "Otros"
]


# =====================================
# PROTECCIÓN DE RUTAS
# =====================================

def usuario_requerido(funcion):

    @wraps(funcion)
    def decorador(*args, **kwargs):

        if "id_usuario" not in session:
            flash("Debes iniciar sesión primero.")
            return redirect(url_for("login"))

        return funcion(*args, **kwargs)

    return decorador


def admin_requerido(funcion):

    @wraps(funcion)
    def decorador(*args, **kwargs):

        if "id_usuario" not in session:
            flash("Debes iniciar sesión primero.")
            return redirect(url_for("login"))

        if session.get("rol") != "admin":
            flash(
                "No tienes permiso para acceder "
                "al panel administrativo."
            )
            return redirect(url_for("inicio"))

        return funcion(*args, **kwargs)

    return decorador


# =====================================
# PÁGINA PRINCIPAL Y RECOMENDACIONES
# =====================================

@app.route("/")
def inicio():

    conexion = obtener_conexion()

    if not conexion:
        return render_template("index.html", recomendaciones=[])

    cursor = None

    try:
        cursor = conexion.cursor(dictionary=True)

        id_usuario = session.get("id_usuario")

        # Intentar recomendaciones colaborativas.
        recomendaciones = []

        if id_usuario:
            try:
                recomendaciones = obtener_recomendaciones_colaborativas(
                    cursor,
                    id_usuario,
                    limite=6
                )
            except Exception as error:
                print("Error en recomendaciones colaborativas:", error)
                recomendaciones = []

        # Si no hay suficientes datos, utilizar destinos populares.
        if not recomendaciones:

            exclusiones = set()

            if id_usuario:
                cursor.execute("""
                    SELECT id_destino
                    FROM visitas
                    WHERE id_usuario = %s

                    UNION

                    SELECT id_destino
                    FROM favoritos
                    WHERE id_usuario = %s
                """, (id_usuario, id_usuario))

                exclusiones = {
                    fila["id_destino"]
                    for fila in cursor.fetchall()
                }

            cursor.execute("""
                SELECT
                    d.*,
                    (
                        SELECT COUNT(*)
                        FROM visitas v
                        WHERE v.id_destino = d.id_destino
                    ) AS total_visitas
                FROM destinos d
                WHERE COALESCE(d.estado, 'disponible') != 'clausurado'
                ORDER BY total_visitas DESC, d.nombre ASC
                LIMIT 50
            """)

            destinos_populares = cursor.fetchall()

            destinos_populares = [
                destino
                for destino in destinos_populares
                if destino["id_destino"] not in exclusiones
            ]

            categorias_vistas = set()
            ids_seleccionados = set()

            for destino in destinos_populares:
                categoria = (
                    destino.get("categoria") or ""
                ).strip().lower()

                if categoria and categoria not in categorias_vistas:
                    recomendaciones.append(destino)
                    categorias_vistas.add(categoria)
                    ids_seleccionados.add(destino["id_destino"])

                if len(recomendaciones) >= 6:
                    break

            if len(recomendaciones) < 6:
                for destino in destinos_populares:
                    if destino["id_destino"] not in ids_seleccionados:
                        recomendaciones.append(destino)
                        ids_seleccionados.add(destino["id_destino"])

                    if len(recomendaciones) >= 6:
                        break

        return render_template(
            "index.html",
            recomendaciones=recomendaciones
        )

    except Exception as error:
        print("Error al cargar recomendaciones:", error)
        return render_template("index.html", recomendaciones=[])

    finally:
        if cursor:
            cursor.close()

        conexion.close()

# CATÁLOGO Y BUSCADOR DE DESTINOS
# =================================

@app.route("/destinos")
def destinos():

    conexion = obtener_conexion()

    if not conexion:
        return "Error al conectar con la base de datos."

    cursor = None

    try:
        cursor = conexion.cursor(dictionary=True)

        busqueda = request.args.get("buscar", "").strip()
        ubicacion = request.args.get("ubicacion", "").strip()
        categoria = request.args.get("categoria", "").strip()
        estado = request.args.get("estado", "").strip()

        consulta = """
            SELECT *
            FROM destinos
            WHERE 1 = 1
        """

        parametros = []

        if busqueda:

            consulta += """
                AND (
                    nombre LIKE %s
                    OR descripcion LIKE %s
                    OR ubicacion LIKE %s
                )
            """

            termino = f"%{busqueda}%"

            parametros.extend([
                termino,
                termino,
                termino
            ])

        if ubicacion:
            consulta += " AND ubicacion = %s"
            parametros.append(ubicacion)

        if categoria:
            consulta += " AND categoria = %s"
            parametros.append(categoria)

        if estado in ESTADOS_VALIDOS:
            consulta += " AND estado = %s"
            parametros.append(estado)

        consulta += " ORDER BY nombre ASC"

        cursor.execute(consulta, parametros)
        lista_destinos = cursor.fetchall()

        # DESTINOS PARA EL MAPA GENERAL

        cursor.execute("""
            SELECT
                id_destino,
                nombre,
                ubicacion,
                latitud,
                longitud,
                estado
            FROM destinos
            WHERE latitud IS NOT NULL
            AND longitud IS NOT NULL
            ORDER BY nombre ASC
        """)

        destinos_mapa = cursor.fetchall()

        for destino_mapa in destinos_mapa:

            destino_mapa["latitud"] = float(
                destino_mapa["latitud"]
            )

            destino_mapa["longitud"] = float(
                destino_mapa["longitud"]
            )

        # UBICACIONES PARA LOS FILTROS

        cursor.execute("""
            SELECT DISTINCT ubicacion
            FROM destinos
            WHERE ubicacion IS NOT NULL
            AND ubicacion != ''
            ORDER BY ubicacion ASC
        """)

        ubicaciones = cursor.fetchall()

        # CATEGORÍAS PARA LOS FILTROS

        cursor.execute("""
            SELECT DISTINCT categoria
            FROM destinos
            WHERE categoria IS NOT NULL
            AND categoria != ''
            ORDER BY categoria ASC
        """)

        categorias = cursor.fetchall()

        # FAVORITOS DEL USUARIO

        favoritos_ids = []

        if "id_usuario" in session:

            cursor.execute("""
                SELECT id_destino
                FROM favoritos
                WHERE id_usuario = %s
            """, (session["id_usuario"],))

            favoritos_ids = [
                fila["id_destino"]
                for fila in cursor.fetchall()
            ]

        return render_template(
            "destinos.html",
            destinos=lista_destinos,
            destinos_mapa=destinos_mapa,
            ubicaciones=ubicaciones,
            categorias=categorias,
            buscar=busqueda,
            ubicacion_seleccionada=ubicacion,
            categoria_seleccionada=categoria,
            estado_seleccionado=estado,
            favoritos_ids=favoritos_ids
        )

    except Exception as error:

        print("Error al consultar destinos:", error)

        return "Error al consultar los destinos."

    finally:

        if cursor:
            cursor.close()

        conexion.close()


# =====================================
# DETALLE INDIVIDUAL DE UN DESTINO
# =====================================

@app.route("/destino/<int:id_destino>")
def detalle_destino(id_destino):

    conexion = obtener_conexion()

    if not conexion:
        return "Error al conectar con la base de datos."

    cursor = None

    try:
        cursor = conexion.cursor(dictionary=True)

        # INFORMACIÓN DEL DESTINO

        cursor.execute("""
            SELECT *
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        destino = cursor.fetchone()

        if not destino:
            abort(404)

        # REGISTRAR VISITA POR USUARIO Y DESTINO AL DÍA

        if "id_usuario" in session:

            try:

                cursor.execute("""
                    SELECT id_visita
                    FROM visitas
                    WHERE id_usuario = %s
                    AND id_destino = %s
                    AND fecha_visita = CURRENT_DATE
                    LIMIT 1
                """, (
                    session["id_usuario"],
                    id_destino
                ))

                visita_existente = cursor.fetchone()

                if not visita_existente:

                    cursor.execute("""
                        INSERT INTO visitas
                        (id_usuario, id_destino, fecha_visita)
                        VALUES (%s, %s, CURRENT_DATE)
                    """, (
                        session["id_usuario"],
                        id_destino
                    ))

                    conexion.commit()

            except Exception as error_visita:

                conexion.rollback()

                print(
                    "Error al registrar visita:",
                    error_visita
                )

        # CONTAR VISITAS

        cursor.execute("""
            SELECT COUNT(*) AS total_visitas
            FROM visitas
            WHERE id_destino = %s
        """, (id_destino,))

        total_visitas = cursor.fetchone()["total_visitas"]

        # PROMEDIO Y TOTAL DE VALORACIONES

        cursor.execute("""
            SELECT
                COALESCE(AVG(puntuacion), 0) AS promedio,
                COUNT(*) AS total
            FROM valoraciones
            WHERE id_destino = %s
        """, (id_destino,))

        resumen = cursor.fetchone()

        # VALORACIONES Y NOMBRES DE USUARIOS

        cursor.execute("""
            SELECT
                v.puntuacion,
                v.comentario,
                v.fecha_valoracion,
                u.nombre
            FROM valoraciones v
            INNER JOIN usuarios u
                ON v.id_usuario = u.id_usuario
            WHERE v.id_destino = %s
            ORDER BY v.fecha_valoracion DESC
        """, (id_destino,))

        valoraciones = cursor.fetchall()

        # COMPROBAR SI EL USUARIO YA VALORÓ

        ya_valoro = False

        if "id_usuario" in session:

            cursor.execute("""
                SELECT id_valoracion
                FROM valoraciones
                WHERE id_usuario = %s
                AND id_destino = %s
            """, (
                session["id_usuario"],
                id_destino
            ))

            ya_valoro = cursor.fetchone() is not None

        # GALERÍA: SOLO FOTOGRAFÍAS APROBADAS

        cursor.execute("""
            SELECT
                id_imagen,
                id_destino,
                url_imagen,
                descripcion,
                fecha_registro
            FROM imagenes_destino
            WHERE id_destino = %s
            AND estado = 'aprobada'
            ORDER BY id_imagen ASC
        """, (id_destino,))

        imagenes = cursor.fetchall()

        return render_template(
            "destino_detalle.html",
            destino=destino,
            promedio=float(resumen["promedio"]),
            total_valoraciones=resumen["total"],
            total_visitas=total_visitas,
            valoraciones=valoraciones,
            ya_valoro=ya_valoro,
            imagenes=imagenes
        )

    except Exception as error:

        if getattr(error, "code", None) == 404:
            raise

        print("Error al consultar el destino:", error)

        return "Error al consultar el destino."

    finally:

        if cursor:
            cursor.close()

        conexion.close()


# =====================================
# REGISTRAR VALORACIÓN DE UN DESTINO
# =====================================

@app.route("/destino/<int:id_destino>/valorar", methods=["POST"])
@usuario_requerido
def agregar_valoracion(id_destino):

    puntuacion = request.form.get("puntuacion", type=int)
    comentario = request.form.get("comentario", "").strip()

    if puntuacion is None or puntuacion < 1 or puntuacion > 5:

        flash("Selecciona una puntuación válida del 1 al 5.")

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    if len(comentario) > 1000:

        flash("El comentario no puede superar los 1000 caracteres.")

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            SELECT id_destino
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        if not cursor.fetchone():

            flash("El destino seleccionado no existe.")

            return redirect(url_for("destinos"))

        cursor.execute("""
            SELECT id_valoracion
            FROM valoraciones
            WHERE id_usuario = %s
            AND id_destino = %s
        """, (
            session["id_usuario"],
            id_destino
        ))

        if cursor.fetchone():

            flash("Ya has valorado este destino.")

        else:

            cursor.execute("""
                INSERT INTO valoraciones
                (id_usuario, id_destino, puntuacion, comentario)
                VALUES (%s, %s, %s, %s)
            """, (
                session["id_usuario"],
                id_destino,
                puntuacion,
                comentario if comentario else None
            ))

            conexion.commit()

            flash("¡Tu valoración se guardó correctamente!")

    except Exception as error:

        conexion.rollback()

        print("Error al registrar valoración:", error)

        flash("No se pudo guardar tu valoración.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(
        url_for("detalle_destino", id_destino=id_destino)
    )


# =====================================
# REGISTRO DE USUARIOS
# =====================================

@app.route("/registro", methods=["GET", "POST"])
def registro():

    if request.method == "POST":

        nombre = request.form.get("nombre", "").strip()
        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena", "")

        if not nombre or not correo or not contrasena:

            flash("Todos los campos son obligatorios.")

            return redirect(url_for("registro"))

        if len(contrasena) < 8:

            flash("La contraseña debe tener al menos 8 caracteres.")

            return redirect(url_for("registro"))

        contrasena_segura = generate_password_hash(contrasena)

        conexion = obtener_conexion()

        if not conexion:

            flash("No se pudo conectar con MySQL.")

            return redirect(url_for("registro"))

        cursor = None

        try:

            cursor = conexion.cursor()

            cursor.execute("""
                INSERT INTO usuarios
                (nombre, correo, contrasena, rol)
                VALUES (%s, %s, %s, 'usuario')
            """, (
                nombre,
                correo,
                contrasena_segura
            ))

            conexion.commit()

            flash(
                "¡Cuenta creada correctamente! Ahora inicia sesión."
            )

            return redirect(url_for("login"))

        except Exception as error:

            conexion.rollback()

            print("Error al registrar usuario:", error)

            flash(
                "No se pudo registrar. "
                "Comprueba si el correo ya existe."
            )

        finally:

            if cursor:
                cursor.close()

            conexion.close()

        return redirect(url_for("registro"))

    return render_template("registro.html")


# =====================================
# INICIO DE SESIÓN
# =====================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena", "")

        conexion = obtener_conexion()

        if not conexion:

            flash("No se pudo conectar con MySQL.")

            return redirect(url_for("login"))

        cursor = None

        try:

            cursor = conexion.cursor(dictionary=True)

            cursor.execute("""
                SELECT id_usuario, nombre, correo, contrasena, rol
                FROM usuarios
                WHERE correo = %s
            """, (correo,))

            usuario = cursor.fetchone()

            if usuario and check_password_hash(
                usuario["contrasena"],
                contrasena
            ):

                session.clear()

                session["id_usuario"] = usuario["id_usuario"]
                session["nombre"] = usuario["nombre"]
                session["rol"] = usuario["rol"]

                flash(
                    "¡Bienvenido, " + usuario["nombre"] + "!"
                )

                if usuario["rol"] == "admin":
                    return redirect(url_for("admin"))

                return redirect(url_for("inicio"))

            flash("Correo o contraseña incorrectos.")

        except Exception as error:

            print("Error al iniciar sesión:", error)

            flash("Ocurrió un error al iniciar sesión.")

        finally:

            if cursor:
                cursor.close()

            conexion.close()

        return redirect(url_for("login"))

    return render_template("login.html")


# =====================================
# SISTEMA DE FAVORITOS
# =====================================

@app.route("/favoritos")
@usuario_requerido
def favoritos():

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("destinos"))

    cursor = None

    try:

        cursor = conexion.cursor(dictionary=True)

        cursor.execute("""
            SELECT d.*
            FROM favoritos f
            INNER JOIN destinos d
                ON f.id_destino = d.id_destino
            WHERE f.id_usuario = %s
            ORDER BY f.fecha_agregado DESC
        """, (session["id_usuario"],))

        lista_favoritos = cursor.fetchall()

        return render_template(
            "favoritos.html",
            destinos=lista_favoritos
        )

    except Exception as error:

        print("Error al consultar favoritos:", error)

        flash("No se pudieron cargar tus favoritos.")

        return redirect(url_for("destinos"))

    finally:

        if cursor:
            cursor.close()

        conexion.close()


# AGREGAR UN DESTINO A FAVORITOS

@app.route("/favorito/<int:id_destino>/agregar", methods=["POST"])
@usuario_requerido
def agregar_favorito(id_destino):

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("destinos"))

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            SELECT id_destino
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        if not cursor.fetchone():

            flash("El destino seleccionado no existe.")

            return redirect(url_for("destinos"))

        cursor.execute("""
            SELECT id_favorito
            FROM favoritos
            WHERE id_usuario = %s
            AND id_destino = %s
        """, (
            session["id_usuario"],
            id_destino
        ))

        favorito_existente = cursor.fetchone()

        if favorito_existente:

            flash("Este destino ya está en tus favoritos.")

        else:

            cursor.execute("""
                INSERT INTO favoritos (id_usuario, id_destino)
                VALUES (%s, %s)
            """, (
                session["id_usuario"],
                id_destino
            ))

            conexion.commit()

            flash("¡Destino agregado a tus favoritos!")

    except Exception as error:

        conexion.rollback()

        print("Error al agregar favorito:", error)

        flash("No se pudo agregar el destino a favoritos.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    origen = request.form.get("origen", "destinos")

    if origen == "detalle":

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    if origen == "favoritos":
        return redirect(url_for("favoritos"))

    return redirect(url_for("destinos"))


# ELIMINAR UN DESTINO DE FAVORITOS

@app.route("/favorito/<int:id_destino>/eliminar", methods=["POST"])
@usuario_requerido
def eliminar_favorito(id_destino):

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("favoritos"))

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            DELETE FROM favoritos
            WHERE id_usuario = %s
            AND id_destino = %s
        """, (
            session["id_usuario"],
            id_destino
        ))

        conexion.commit()

        if cursor.rowcount > 0:

            flash("Destino eliminado de tus favoritos.")

        else:

            flash("Ese destino no estaba en tus favoritos.")

    except Exception as error:

        conexion.rollback()

        print("Error al eliminar favorito:", error)

        flash("No se pudo eliminar el destino.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    origen = request.form.get("origen", "favoritos")

    if origen == "detalle":

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    if origen == "destinos":
        return redirect(url_for("destinos"))

    return redirect(url_for("favoritos"))


# =====================================
# CERRAR SESIÓN
# =====================================

@app.route("/logout")
def logout():

    session.clear()

    flash("Has cerrado sesión correctamente.")

    return redirect(url_for("inicio"))


# =====================================
# ADMINISTRACIÓN Y DASHBOARD
# =====================================

@app.route("/admin", methods=["GET", "POST"])
@admin_requerido
def admin():

    if request.method == "POST":

        accion = request.form.get("accion", "registrar")
        ancla_redireccion = "#asistente" if accion in ("aprobar_pregunta", "rechazar_pregunta") else ""

        conexion = obtener_conexion()

        if not conexion:

            flash("No se pudo conectar con MySQL.")

            return redirect(url_for("admin") + ancla_redireccion)

        cursor = None

        try:

            cursor = conexion.cursor()

            # REGISTRAR UN NUEVO DESTINO

            if accion == "registrar":

                nombre = request.form.get("nombre", "").strip()
                descripcion = request.form.get("descripcion", "").strip()
                ubicacion = request.form.get("ubicacion", "").strip()
                categoria = request.form.get("categoria", "").strip()
                imagen = request.form.get("imagen", "").strip()

                if not nombre or not ubicacion:

                    flash(
                        "El nombre y la ubicación son obligatorios."
                    )

                    return redirect(url_for("admin"))

                cursor.execute("""
                    INSERT INTO destinos
                    (nombre, descripcion, ubicacion, categoria, imagen)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    nombre,
                    descripcion,
                    ubicacion,
                    categoria,
                    imagen
                ))

                conexion.commit()

                flash("¡Destino registrado correctamente!")

            # ACTUALIZAR ESTADO DE UN DESTINO

            elif accion == "actualizar":

                id_destino = request.form.get(
                    "id_destino",
                    type=int
                )

                estado = request.form.get("estado", "").strip()

                tipo_alerta = request.form.get(
                    "tipo_alerta",
                    ""
                ).strip()

                mensaje_alerta = request.form.get(
                    "mensaje_alerta",
                    ""
                ).strip()

                if not id_destino:

                    flash("No se indicó un destino válido.")

                    return redirect(url_for("admin"))

                if estado not in ESTADOS_VALIDOS:

                    flash("El estado seleccionado no es válido.")

                    return redirect(url_for("admin"))

                if estado == "disponible":

                    tipo_alerta = None
                    mensaje_alerta = None

                else:

                    if tipo_alerta not in ALERTAS_VALIDAS:

                        flash(
                            "Selecciona un tipo de alerta válido."
                        )

                        return redirect(url_for("admin"))

                    if not mensaje_alerta:

                        flash(
                            "Debes escribir el mensaje de advertencia."
                        )

                        return redirect(url_for("admin"))

                cursor.execute("""
                    UPDATE destinos
                    SET estado = %s,
                        tipo_alerta = %s,
                        mensaje_alerta = %s
                    WHERE id_destino = %s
                """, (
                    estado,
                    tipo_alerta,
                    mensaje_alerta,
                    id_destino
                ))

                if cursor.rowcount == 0:

                    cursor.execute("""
                        SELECT id_destino
                        FROM destinos
                        WHERE id_destino = %s
                    """, (id_destino,))

                    if not cursor.fetchone():

                        flash("No se encontró ese destino.")

                        return redirect(url_for("admin"))

                conexion.commit()

                flash(
                    "¡Estado del destino actualizado correctamente!"
                )

            elif accion == "aprobar_pregunta":

                id_pregunta = request.form.get("id_pregunta", type=int)
                id_intencion = request.form.get("id_intencion", type=int)
                respuesta = request.form.get("respuesta", "").strip()

                if not id_pregunta or id_pregunta <= 0:
                    flash("La pregunta seleccionada no es válida.")

                elif not respuesta or len(respuesta) > 5000:
                    flash("Escribe una respuesta de hasta 5000 caracteres.")

                elif not id_intencion or id_intencion <= 0:
                    flash("Selecciona una categoría válida.")

                else:
                    cursor.execute("""
                        SELECT 1
                        FROM intenciones_ia
                        WHERE id_intencion = %s
                          AND activa = TRUE
                    """, (id_intencion,))

                    if not cursor.fetchone():
                        flash("La categoría seleccionada no existe o está inactiva.")

                    else:
                        cursor.execute("""
                            SELECT pregunta
                            FROM preguntas_ia
                            WHERE id_pregunta = %s
                              AND estado = 'pendiente'
                            FOR UPDATE
                        """, (id_pregunta,))

                        pregunta = cursor.fetchone()

                        if not pregunta:
                            flash("La pregunta ya fue revisada o no existe.")

                        else:
                            cursor.execute("""
                                SELECT id_respuesta
                                FROM respuestas_ia
                                WHERE id_pregunta = %s
                                LIMIT 1
                            """, (id_pregunta,))

                            respuesta_existente = cursor.fetchone()

                            if respuesta_existente:
                                flash("Esta pregunta ya tiene una respuesta registrada.")

                            else:
                                pregunta_base = pregunta[0][:500]

                                cursor.execute("""
                                    INSERT INTO respuestas_ia
                                    (id_pregunta, id_intencion, pregunta_base,
                                     respuesta, aprobada)
                                    VALUES (%s, %s, %s, %s, TRUE)
                                """, (
                                    id_pregunta,
                                    id_intencion,
                                    pregunta_base,
                                    respuesta
                                ))

                                cursor.execute("""
                                    UPDATE preguntas_ia
                                    SET estado = 'aprobada'
                                    WHERE id_pregunta = %s
                                      AND estado = 'pendiente'
                                """, (id_pregunta,))

                                if cursor.rowcount != 1:
                                    raise Exception(
                                        "No se pudo actualizar el estado de la pregunta."
                                    )

                                conexion.commit()
                                flash("¡Respuesta aprobada y añadida al conocimiento del asistente!")

            elif accion == "rechazar_pregunta":

                id_pregunta = request.form.get("id_pregunta", type=int)

                if not id_pregunta or id_pregunta <= 0:
                    flash("La pregunta seleccionada no es válida.")

                else:
                    cursor.execute("""
                        UPDATE preguntas_ia
                        SET estado = 'rechazada'
                        WHERE id_pregunta = %s
                          AND estado = 'pendiente'
                    """, (id_pregunta,))

                    if cursor.rowcount == 1:
                        conexion.commit()
                        flash("La pregunta fue rechazada.")
                    else:
                        flash("La pregunta ya fue revisada o no existe.")

            else:

                flash("La operación solicitada no es válida.")

        except Exception as error:

            conexion.rollback()

            print("Error en administración:", error)

            flash(
                "Ocurrió un error al procesar la operación."
            )

        finally:

            if cursor:
                cursor.close()

            conexion.close()

        return redirect(url_for("admin") + ancla_redireccion)

    # =====================================
    # MOSTRAR DESTINOS Y ESTADÍSTICAS
    # =====================================

    conexion = obtener_conexion()

    estadisticas_vacias = {
        "total_destinos": 0,
        "disponibles": 0,
        "precaucion": 0,
        "clausurados": 0,
        "total_usuarios": 0,
        "total_visitas": 0
    }

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return render_template(
            "admin.html",
            destinos=[],
            alertas=ALERTAS_VALIDAS,
            estadisticas=estadisticas_vacias,
            ultimos_destinos=[],
            imagenes_por_destino={},
            destinos_mas_visitados=[],
            fotos_pendientes=[],
            preguntas_ia_pendientes=[],
            intenciones_ia=[]
        )

    cursor = None

    try:

        cursor = conexion.cursor(dictionary=True)

        # TODOS LOS DESTINOS

        cursor.execute("""
            SELECT *
            FROM destinos
            ORDER BY nombre ASC
        """)

        lista_destinos = cursor.fetchall()

        # ESTADÍSTICAS DE DESTINOS

        cursor.execute("""
            SELECT
                COUNT(*) AS total_destinos,
                COALESCE(SUM(estado = 'disponible'), 0) AS disponibles,
                COALESCE(SUM(estado = 'precaucion'), 0) AS precaucion,
                COALESCE(SUM(estado = 'clausurado'), 0) AS clausurados
            FROM destinos
        """)

        estadisticas_destinos = cursor.fetchone()

        # CONTAR USUARIOS

        cursor.execute("""
            SELECT COUNT(*) AS total_usuarios
            FROM usuarios
        """)

        estadistica_usuarios = cursor.fetchone()

        # CONTAR TODAS LAS VISITAS

        cursor.execute("""
            SELECT COUNT(*) AS total_visitas
            FROM visitas
        """)

        estadistica_visitas = cursor.fetchone()

        # CINCO DESTINOS MÁS VISITADOS

        cursor.execute("""
            SELECT
                d.id_destino,
                d.nombre,
                d.ubicacion,
                COUNT(v.id_visita) AS total_visitas
            FROM destinos d
            LEFT JOIN visitas v
                ON d.id_destino = v.id_destino
            GROUP BY
                d.id_destino,
                d.nombre,
                d.ubicacion
            ORDER BY total_visitas DESC, d.nombre ASC
            LIMIT 5
        """)

        destinos_mas_visitados = cursor.fetchall()

        # ÚLTIMOS CINCO DESTINOS

        cursor.execute("""
            SELECT
                id_destino,
                nombre,
                ubicacion,
                estado,
                fecha_registro
            FROM destinos
            ORDER BY fecha_registro DESC
            LIMIT 5
        """)

        ultimos_destinos = cursor.fetchall()

        # FOTOGRAFÍAS APROBADAS

        cursor.execute("""
            SELECT
                id_imagen,
                id_destino,
                url_imagen,
                descripcion
            FROM imagenes_destino
            WHERE estado = 'aprobada'
            ORDER BY id_imagen DESC
        """)

        todas_las_imagenes = cursor.fetchall()

        # ORGANIZAR FOTOGRAFÍAS POR DESTINO

        imagenes_por_destino = {}

        for imagen in todas_las_imagenes:

            id_destino_imagen = imagen["id_destino"]

            if id_destino_imagen not in imagenes_por_destino:

                imagenes_por_destino[id_destino_imagen] = []

            imagenes_por_destino[id_destino_imagen].append(imagen)

        # FOTOGRAFÍAS PENDIENTES DE MODERACIÓN

        cursor.execute("""
            SELECT
                i.id_imagen,
                i.id_destino,
                i.url_imagen,
                i.descripcion,
                i.fecha_registro,
                d.nombre AS nombre_destino,
                u.nombre AS nombre_usuario
            FROM imagenes_destino i
            INNER JOIN destinos d
                ON i.id_destino = d.id_destino
            LEFT JOIN usuarios u
                ON i.id_usuario = u.id_usuario
            WHERE i.estado = 'pendiente'
            ORDER BY i.fecha_registro ASC
        """)

        fotos_pendientes = cursor.fetchall()

        # PREGUNTAS PENDIENTES DEL ASISTENTE

        cursor.execute("""
            SELECT
                p.id_pregunta,
                p.id_usuario,
                p.pregunta,
                p.fecha_registro,
                u.nombre AS nombre_usuario
            FROM preguntas_ia p
            LEFT JOIN usuarios u
                ON p.id_usuario = u.id_usuario
            WHERE p.estado = 'pendiente'
            ORDER BY p.fecha_registro ASC
        """)

        preguntas_ia_pendientes = cursor.fetchall()

        cursor.execute("""
            SELECT id_intencion, nombre
            FROM intenciones_ia
            WHERE activa = TRUE
            ORDER BY id_intencion ASC
        """)

        intenciones_ia = cursor.fetchall()

        # CONSTRUIR ESTADÍSTICAS

        estadisticas = {
            "total_destinos": estadisticas_destinos["total_destinos"],
            "disponibles": estadisticas_destinos["disponibles"],
            "precaucion": estadisticas_destinos["precaucion"],
            "clausurados": estadisticas_destinos["clausurados"],
            "total_usuarios": estadistica_usuarios["total_usuarios"],
            "total_visitas": estadistica_visitas["total_visitas"]
        }

        return render_template(
            "admin.html",
            destinos=lista_destinos,
            alertas=ALERTAS_VALIDAS,
            estadisticas=estadisticas,
            ultimos_destinos=ultimos_destinos,
            imagenes_por_destino=imagenes_por_destino,
            destinos_mas_visitados=destinos_mas_visitados,
            fotos_pendientes=fotos_pendientes,
            preguntas_ia_pendientes=preguntas_ia_pendientes,
            intenciones_ia=intenciones_ia
        )

    except Exception as error:

        print("Error al cargar administración:", error)

        flash(
            "No se pudieron cargar los datos del dashboard."
        )

        return render_template(
            "admin.html",
            destinos=[],
            alertas=ALERTAS_VALIDAS,
            estadisticas=estadisticas_vacias,
            ultimos_destinos=[],
            imagenes_por_destino={},
            destinos_mas_visitados=[],
            fotos_pendientes=[],
            preguntas_ia_pendientes=[],
            intenciones_ia=[]
        )

    finally:

        if cursor:
            cursor.close()

        conexion.close()


# =====================================
# ELIMINAR DESTINOS TURÍSTICOS
# =====================================

@app.route(
    "/admin/destino/<int:id_destino>/eliminar",
    methods=["POST"]
)
@admin_requerido
def eliminar_destino(id_destino):

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("admin") + "#alertas")

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            SELECT id_destino, nombre
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        destino = cursor.fetchone()

        if not destino:

            flash(
                "El destino que intentas eliminar no existe."
            )

            return redirect(url_for("admin") + "#alertas")

        cursor.execute("""
            DELETE FROM favoritos
            WHERE id_destino = %s
        """, (id_destino,))

        cursor.execute("""
            DELETE FROM visitas
            WHERE id_destino = %s
        """, (id_destino,))

        cursor.execute("""
            DELETE FROM valoraciones
            WHERE id_destino = %s
        """, (id_destino,))

        cursor.execute("""
            DELETE FROM imagenes_destino
            WHERE id_destino = %s
        """, (id_destino,))

        cursor.execute("""
            DELETE FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        conexion.commit()

        flash(
            "El destino '" + destino[1] +
            "' y sus registros relacionados fueron "
            "eliminados correctamente."
        )

    except Exception as error:

        conexion.rollback()

        print("Error al eliminar destino:", error)

        flash(
            "No se pudo eliminar el destino. "
            "No se realizaron cambios."
        )

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(url_for("admin") + "#alertas")


# =====================================
# ACTUALIZAR FOTOGRAFÍA PRINCIPAL
# =====================================

@app.route(
    "/admin/destino/<int:id_destino>/imagen",
    methods=["POST"]
)
@admin_requerido
def actualizar_imagen_principal(id_destino):

    url_imagen = request.form.get("imagen", "").strip()

    if not url_imagen:

        flash("Debes ingresar la URL de la fotografía.")

        return redirect(url_for("admin") + "#galeria")

    if not url_imagen.startswith(("https://", "http://")):

        flash(
            "La URL debe comenzar con https:// o http://."
        )

        return redirect(url_for("admin") + "#galeria")

    if len(url_imagen) > 500:

        flash(
            "La URL no puede superar los 500 caracteres."
        )

        return redirect(url_for("admin") + "#galeria")

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("admin") + "#galeria")

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            SELECT id_destino
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        if not cursor.fetchone():

            flash("El destino seleccionado no existe.")

            return redirect(url_for("admin") + "#galeria")

        cursor.execute("""
            UPDATE destinos
            SET imagen = %s
            WHERE id_destino = %s
        """, (url_imagen, id_destino))

        conexion.commit()

        flash(
            "¡Fotografía principal actualizada correctamente!"
        )

    except Exception as error:

        conexion.rollback()

        print(
            "Error al actualizar fotografía principal:",
            error
        )

        flash(
            "No se pudo actualizar la fotografía principal."
        )

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(url_for("admin") + "#galeria")


# =====================================
# AGREGAR IMÁGENES A LA GALERÍA
# =====================================

@app.route("/admin/imagen/agregar", methods=["POST"])
@admin_requerido
def agregar_imagen():

    id_destino = request.form.get("id_destino", type=int)

    url_imagen = request.form.get(
        "url_imagen",
        ""
    ).strip()

    descripcion = request.form.get(
        "descripcion",
        ""
    ).strip()

    if not id_destino or not url_imagen:

        flash(
            "Debes seleccionar un destino e ingresar una URL."
        )

        return redirect(url_for("admin") + "#galeria")

    if not url_imagen.startswith(("https://", "http://")):

        flash(
            "La URL debe comenzar con http:// o https://."
        )

        return redirect(url_for("admin") + "#galeria")

    if len(url_imagen) > 500 or len(descripcion) > 255:

        flash(
            "La URL o descripción supera el límite permitido."
        )

        return redirect(url_for("admin") + "#galeria")

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("admin") + "#galeria")

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            SELECT id_destino
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        if not cursor.fetchone():

            flash("El destino seleccionado no existe.")

            return redirect(url_for("admin") + "#galeria")

        # Las fotografías agregadas por el administrador
        # quedan aprobadas mediante el DEFAULT de la base de datos.

        cursor.execute("""
            INSERT INTO imagenes_destino
            (id_destino, url_imagen, descripcion)
            VALUES (%s, %s, %s)
        """, (
            id_destino,
            url_imagen,
            descripcion if descripcion else None
        ))

        conexion.commit()

        flash("¡Fotografía agregada correctamente!")

    except Exception as error:

        conexion.rollback()

        print("Error al agregar fotografía:", error)

        flash("No se pudo agregar la fotografía.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(url_for("admin") + "#galeria")


# =====================================
# ELIMINAR IMÁGENES DE LA GALERÍA
# =====================================

@app.route(
    "/admin/imagen/<int:id_imagen>/eliminar",
    methods=["POST"]
)
@admin_requerido
def eliminar_imagen(id_imagen):

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con MySQL.")

        return redirect(url_for("admin") + "#galeria")

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            DELETE FROM imagenes_destino
            WHERE id_imagen = %s
        """, (id_imagen,))

        conexion.commit()

        if cursor.rowcount > 0:

            flash("Fotografía eliminada correctamente.")

        else:

            flash("No se encontró esa fotografía.")

    except Exception as error:

        conexion.rollback()

        print("Error al eliminar fotografía:", error)

        flash("No se pudo eliminar la fotografía.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(url_for("admin") + "#galeria")


# =====================================
# SUBIR FOTOGRAFÍA DE UN TURISTA
# =====================================

@app.route(
    "/destino/<int:id_destino>/subir-fotografia",
    methods=["POST"]
)
@usuario_requerido
def subir_imagen_turista(id_destino):

    if not CLOUDINARY_CONFIGURADO:

        flash(
            "El servicio de fotografías no está configurado."
        )

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    archivo = request.files.get("fotografia")

    descripcion = request.form.get(
        "descripcion",
        ""
    ).strip()

    if not archivo or not archivo.filename:

        flash("Debes seleccionar una fotografía.")

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    if len(descripcion) > 255:

        flash(
            "La descripción no puede superar los 255 caracteres."
        )

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    extension = os.path.splitext(
        archivo.filename
    )[1].lower()

    extensiones_validas = {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp"
    }

    if extension not in extensiones_validas:

        flash(
            "Formato no permitido. Usa JPG, PNG o WEBP."
        )

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    # LEER COMO MÁXIMO 8 MB MÁS UN BYTE

    contenido = archivo.read(
        8 * 1024 * 1024 + 1
    )

    if not contenido or len(contenido) > 8 * 1024 * 1024:

        flash(
            "La fotografía está vacía o supera los 8 MB."
        )

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    # VALIDAR LA FIRMA REAL DEL ARCHIVO

    firma_jpeg = contenido.startswith(
        b"\xff\xd8\xff"
    )

    firma_png = contenido.startswith(
        b"\x89PNG\r\n\x1a\n"
    )

    firma_webp = (
        len(contenido) >= 12
        and contenido[:4] == b"RIFF"
        and contenido[8:12] == b"WEBP"
    )

    formato_valido = (
        (
            extension in {".jpg", ".jpeg"}
            and firma_jpeg
        )
        or (
            extension == ".png"
            and firma_png
        )
        or (
            extension == ".webp"
            and firma_webp
        )
    )

    if not formato_valido:

        flash(
            "El archivo no corresponde a una imagen válida."
        )

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con la base de datos.")

        return redirect(
            url_for("detalle_destino", id_destino=id_destino)
        )

    cursor = None
    public_id = None

    try:

        cursor = conexion.cursor()

        # COMPROBAR QUE EL DESTINO EXISTA

        cursor.execute("""
            SELECT id_destino
            FROM destinos
            WHERE id_destino = %s
        """, (id_destino,))

        if not cursor.fetchone():

            flash("El destino seleccionado no existe.")

            return redirect(url_for("inicio"))

        # SUBIR LA IMAGEN A CLOUDINARY

        resultado = cloudinary.uploader.upload(
            io.BytesIO(contenido),
            resource_type="image",
            folder="turismo_peru/fotos_turistas",
            allowed_formats=[
                "jpg",
                "jpeg",
                "png",
                "webp"
            ],
            unique_filename=True,
            overwrite=False
        )

        url_imagen = resultado.get("secure_url")

        public_id = resultado.get("public_id")

        if (
            not url_imagen
            or not public_id
            or len(url_imagen) > 500
        ):

            raise ValueError(
                "Cloudinary no devolvió datos válidos."
            )

        # GUARDAR COMO APROBADA PARA PUBLICACIÓN AUTOMÁTICA

        cursor.execute("""
            INSERT INTO imagenes_destino
            (
                id_destino,
                url_imagen,
                descripcion,
                estado,
                id_usuario,
                cloudinary_public_id
            )
            VALUES (%s, %s, %s, 'aprobada', %s, %s)
        """, (
            id_destino,
            url_imagen,
            descripcion if descripcion else None,
            session["id_usuario"],
            public_id
        ))

        conexion.commit()

        flash(
            "¡Fotografía publicada correctamente en la galería!"
        )

    except Exception as error:

        conexion.rollback()

        print(
            "Error al subir fotografía:",
            error
        )

        # ELIMINAR DE CLOUDINARY SI FALLÓ EL GUARDADO EN MYSQL

        if public_id:

            try:

                cloudinary.uploader.destroy(
                    public_id,
                    resource_type="image"
                )

            except Exception as error_cloudinary:

                print(
                    "Error al limpiar imagen de Cloudinary:",
                    error_cloudinary
                )

        flash(
            "No se pudo publicar la fotografía. "
            "Inténtalo nuevamente."
        )

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(
        url_for("detalle_destino", id_destino=id_destino)
    )


# =====================================
# APROBAR FOTOGRAFÍA DE UN TURISTA
# =====================================

@app.route(
    "/admin/imagen/<int:id_imagen>/aprobar",
    methods=["POST"]
)
@admin_requerido
def aprobar_imagen(id_imagen):

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con la base de datos.")

        return redirect(url_for("admin") + "#moderacion")

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            UPDATE imagenes_destino
            SET estado = 'aprobada'
            WHERE id_imagen = %s
            AND estado = 'pendiente'
        """, (id_imagen,))

        conexion.commit()

        if cursor.rowcount > 0:

            flash(
                "¡Fotografía aprobada y publicada!"
            )

        else:

            flash(
                "La fotografía no existe o ya fue revisada."
            )

    except Exception as error:

        conexion.rollback()

        print(
            "Error al aprobar fotografía:",
            error
        )

        flash("No se pudo aprobar la fotografía.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(url_for("admin") + "#moderacion")


# =====================================
# RECHAZAR FOTOGRAFÍA DE UN TURISTA
# =====================================

@app.route(
    "/admin/imagen/<int:id_imagen>/rechazar",
    methods=["POST"]
)
@admin_requerido
def rechazar_imagen(id_imagen):

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con la base de datos.")

        return redirect(url_for("admin") + "#moderacion")

    cursor = None

    try:

        cursor = conexion.cursor()

        cursor.execute("""
            UPDATE imagenes_destino
            SET estado = 'rechazada'
            WHERE id_imagen = %s
            AND estado = 'pendiente'
        """, (id_imagen,))

        conexion.commit()

        if cursor.rowcount > 0:

            flash("Fotografía rechazada.")

        else:

            flash(
                "La fotografía no existe o ya fue revisada."
            )

    except Exception as error:

        conexion.rollback()

        print(
            "Error al rechazar fotografía:",
            error
        )

        flash("No se pudo rechazar la fotografía.")

    finally:

        if cursor:
            cursor.close()

        conexion.close()

    return redirect(url_for("admin") + "#moderacion")


# =====================================
# EJECUTAR APLICACIÓN
# =====================================

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")